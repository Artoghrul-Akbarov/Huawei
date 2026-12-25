"""Fonda yeni SMS və gələn zəngi izləyir; hadisəni panelə və Telegram-a verir."""
from __future__ import annotations
import hashlib
import json
import threading
import time
from datetime import datetime
from pathlib import Path
import re
from . import extras
from .messaging import storage

STIN_KIND = re.compile(r"\^STIN:\s*(\d+)")


def _stk_pending(m) -> bool:
    """SIM menyusu açıq deyilsə də, SIM-in proaktiv sorğusu (mətn/giriş/zəng) varsa göstər."""
    if not m or not m.stin:
        return False
    for ln in m.stin:
        r = STIN_KIND.search(ln)
        if r and int(r[1]) in (1, 2, 3, 4):   # text/input/inkey/call — SIM-in özü göndərdiyi sorğu
            return True
    return bool(m.stk_on)


def _stk_login(m) -> bool:
    """Tip 5/6 = Asan İmza giriş indikatoru: arxada sorğu gözləyir, menyuda seçim onu önə gətirir.
    Proqram bunu görəndə menyunu açıb təhlükəsiz bənd seçir ki, yoxlama kodu öz-özünə çıxsın."""
    if not m or not m.stin:
        return False
    return any((r := STIN_KIND.search(ln)) and int(r[1]) in (5, 6) for ln in m.stin)


def sms_time(s: str) -> float:
    """'26/12/23,10:00:00+16' (rübsaat) və ya HiLink-in '2026-12-23 10:00:00' vaxtı."""
    try:
        if "/" not in s:
            return datetime.strptime(s, "%Y-%m-%d %H:%M:%S").timestamp()
        zone = int(s[17:] or 0) * 900
        return (datetime.strptime(s[:17] + "+0000", "%y/%m/%d,%H:%M:%S%z")).timestamp() - zone
    except ValueError:
        return 0


class Monitor:
    def __init__(self, mgr, notify, path: Path, on_call=None):
        self.mgr, self.notify, self.path = mgr, notify, path
        self.on_call = on_call or (lambda s: None)
        self.events, self.call, self.count = [], None, 0
        self.box_id, self.box_key = 0, None             # SMS siyahısı dəyişəndə artır
        self.seq, self.next_sms, self.full, self.saved = -1, 0.0, False, 0.0
        try:
            d = json.loads(path.read_text("utf-8"))
            self.seen, self.last = list(d["seen"]), float(d["last"])
        except (OSError, ValueError, KeyError, TypeError):
            self.seen, self.last = [], time.time()      # ilk açılış: köhnə SMS-lər bildirilmir

    def state(self) -> dict:
        m = getattr(self.mgr.modem, "m", None)
        return {"call": self.call, "events": self.events[-30:], "event_id": self.count, "sms_id": self.box_id,
                "stk": _stk_pending(m), "stk_login": _stk_login(m)}

    def _save(self):
        self.saved = time.time()
        try:                                             # mətn yox, yalnız barmaq izi saxlanır
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps({"seen": self.seen[-500:], "last": self.last}), "utf-8")
        except OSError:
            pass

    def _event(self, kind: str, who: str, text: str, message: str):
        self.count += 1
        self.events = (self.events + [{"time": time.strftime("%H:%M:%S"), "kind": kind, "who": who, "text": text}])[-100:]
        self.notify(kind, message)

    def _read(self, modem):
        """Modem kilidi altında: yalnız oxu, heç nə göndərmə."""
        m = getattr(modem, "m", None)
        state = extras.call_state(modem) if m else {"state": "idle", "number": "", "dir": "out"}
        self.on_call(state)
        call = (state["number"] or "gizli nömrə") if state["state"] == "incoming" else None
        box = used = None
        if time.monotonic() >= self.next_sms or (m and m.sms_flag):
            if m:
                m.sms_flag = False
                used = storage(m)
            self.next_sms = time.monotonic() + 10
            box = modem.read_sms()
        return call, box, used

    def tick(self):
        if not self.mgr.modem:
            self.call = None
            self.on_call({"state": "idle", "number": "", "dir": "out"})
            return
        if self.mgr.lock.locked():
            return
        fresh = self.seq != self.mgr.seq
        if fresh:
            self.next_sms = 0
        seq = self.mgr.seq
        call, box, used = self.mgr.run(self._read)
        if call and call != self.call:
            self._event("call", call, "Gələn zəng", f"📞 Gələn zəng: {call}")
        self.call = call
        if box is None:
            return
        self.seq = seq
        key = [(s["index"], s["sender"], s["time"], s["text"]) for s in box]
        if key != self.box_key:
            self.box_id, self.box_key = self.box_id + 1, key
        changed = False
        for s in box:
            h = hashlib.sha1(f"{s['sender']}|{s['time']}|{s['text']}".encode()).hexdigest()
            if h in self.seen:
                continue
            self.seen.append(h)
            changed = True
            # yeni qoşulmada yalnız proqram bağlı olarkən gələnlər bildirilir
            if not fresh or sms_time(s["time"]) > self.last:
                self._event("sms", s["sender"], s["text"], f"✉️ {s['sender']} ({s['time']}):\n{s['text']}")
        full = bool(used and used[1] and used[0] >= used[1])
        if full and not self.full:
            t = f"SMS yaddaşı doludur ({used[0]}/{used[1]}). Yeni SMS gəlməyəcək, köhnələri silin."
            self._event("warn", "Modem", t, "⚠️ " + t)
        self.full = full
        self.last = time.time()
        if changed or self.last - self.saved > 300:
            self._save()

    def start(self, every: float = 2):
        def loop():
            while True:
                try:
                    self.tick()
                except Exception:       # modem çıxarılıb və ya məşğuldur; izləmə dayanmamalıdır
                    self.next_sms = max(self.next_sms, time.monotonic() + 5)
                time.sleep(every)
        threading.Thread(target=loop, daemon=True).start()

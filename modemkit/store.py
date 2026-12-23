"""Telefon yaddaşı (bu kompüterdə): zəng jurnalı, göndərilən SMS-lər, oxunmuşlar, görünüş seçimləri."""
from __future__ import annotations
import hashlib
import json
import os
import threading
import time
import uuid
from pathlib import Path

UI = {"dark": False, "mute": False, "wall": 0, "calls_seen": 0.0}


def sms_id(s: dict) -> str:
    return hashlib.sha1(f"{s['sender']}|{s['time']}|{s['text']}".encode()).hexdigest()[:16]


class Store:
    def __init__(self, path: Path):
        self.path, self.lock, self.rev = path, threading.RLock(), 1
        self.calls, self.sent, self.read, self.ui = [], [], [], dict(UI)
        self.live = None                       # hazırda gedən zəng
        try:
            d = json.loads(path.read_text("utf-8"))
            self.calls, self.sent, self.read = list(d["calls"]), list(d["sent"]), list(d["read"])
            self.ui.update({k: v for k, v in d["ui"].items() if k in UI and type(v) in (type(UI[k]), int)})
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass

    def _save(self):
        self.rev += 1
        self.calls, self.sent, self.read = self.calls[-300:], self.sent[-1000:], self.read[-1000:]
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"calls": self.calls, "sent": self.sent, "read": self.read, "ui": self.ui},
                                      ensure_ascii=False), "utf-8")
            os.replace(tmp, self.path)
        except OSError:
            pass

    def data(self) -> dict:
        with self.lock:
            return {"calls": list(self.calls), "sent": list(self.sent), "read": list(self.read),
                    "ui": dict(self.ui), "rev": self.rev}

    def track(self, s: dict) -> bool:
        """Zəngin hər müşahidəsi buradan keçir. Zəng indicə bitibsə True."""
        with self.lock:
            now, c = time.time(), self.live
            if s["state"] == "idle":
                if not c:
                    return False
                self.live = None
                self.calls.append({"id": uuid.uuid4().hex[:16], "number": c["number"], "dir": c["dir"], "ts": c["start"],
                                   "dur": round(now - c["answered"]) if c["answered"] else 0,
                                   "missed": c["dir"] == "in" and not c["answered"] and not c["ended"],
                                   "answered": bool(c["answered"])})
                self._save()
                return True
            if not c:
                c = self.live = {"number": s["number"], "dir": s["dir"], "start": now, "answered": 0, "ended": False}
            c["number"] = s["number"] or c["number"]
            if s["state"] == "active" and not c["answered"]:
                c["answered"] = now
            return False

    def ended(self):
        """İstifadəçi özü bitirdi/rədd etdi: buraxılmış sayılmır."""
        with self.lock:
            if self.live:
                self.live["ended"] = True

    def seconds(self) -> int:
        c = self.live
        return round(time.time() - c["answered"]) if c and c["answered"] else 0

    def add_sent(self, number: str, text: str):
        with self.lock:
            ts = time.time()
            self.sent.append({"id": uuid.uuid4().hex[:16], "number": number, "text": text, "ts": ts})
            self._save()

    def mark_read(self, ids) -> None:
        with self.lock:
            new = [i for i in dict.fromkeys(x for x in ids or [] if isinstance(x, str)) if i not in self.read]
            if new:
                self.read += new
                self._save()

    def delete(self, calls=None, sent=None) -> dict:
        with self.lock:
            if calls:
                self.calls = [c for c in self.calls if c["id"] not in calls]
            if sent:
                self.sent = [s for s in self.sent if s["id"] not in sent]
            self._save()
            return self.data()

    def set_ui(self, d: dict) -> dict:
        with self.lock:
            for k, v in (d or {}).items():
                if k in ("dark", "mute"):
                    self.ui[k] = bool(v)
                elif k == "wall" and v in range(5):
                    self.ui[k] = v
                elif k == "calls_seen" and isinstance(v, (int, float)):
                    self.ui[k] = float(v)
            self._save()
            return dict(self.ui)

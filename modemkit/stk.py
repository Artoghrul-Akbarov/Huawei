"""SIM menyusu (STK): ^STSF açır, ^STIN xəbər verir, ^STGI məzmunu verir, ^STGR cavab göndərir.

Format Huawei MG323 AT sənədindən götürülüb; firmware-dən asılı olaraq fərqlənə bilər.
PIN sorğuları yalnız göstərilir: cavabın formatı real modemdə yoxlanmayıb,
səhv format PIN cəhdini xərcləyə bilər.
"""
from __future__ import annotations
import csv
import re
import time
from .connection import _at

STIN = re.compile(r"\^STIN:\s*(\d+)(?:,\s*(\d+))?")
KINDS = {0: "menu", 1: "text", 2: "input", 3: "input", 4: "call", 6: "menu"}
SECRET = re.compile(r"\bPIN|PİN|parol|şifrə|sifre|пароль|пин", re.I)


def alpha(h: str) -> str:
    """SIM mətni: 80/81/82 ilə başlayan UCS2, qalanı GSM."""
    try:
        b = bytes.fromhex(h)
    except ValueError:
        return h
    if not b:
        return ""
    if b[0] == 0x80:
        body = b[1:]
        return body[:len(body) // 2 * 2].decode("utf-16-be", "replace").rstrip("\uffff")
    if b[0] in (0x81, 0x82) and len(b) > 3:
        base, body = (b[2] << 7, b[3:]) if b[0] == 0x81 else (b[2] << 8 | b[3], b[4:])
        return "".join(chr(base + (c & 0x7F)) if c & 0x80 else chr(c) for c in body[:b[1]])
    return b.rstrip(b"\xff").decode("latin-1")


def coded(h: str, code: str) -> str:
    try:
        b = bytes.fromhex(h)
    except ValueError:
        return h
    return b.decode("utf-16-be", "replace") if code == "8" else alpha(h)


def _get(m, kind: int, idx: int) -> dict | None:
    raw = m.send(f"AT^STGI={kind},{idx}", 10)
    if not raw.endswith("OK"):
        return None
    rows = [next(csv.reader([x], skipinitialspace=True)) for x in re.findall(r"\^STGI:\s*([^\n]+)", raw)]
    if not rows:
        return None
    g = lambda i: rows[0][i].strip() if len(rows[0]) > i else ""
    s = {"cmd": kind, "idx": idx, "kind": KINDS.get(kind, "text"), "title": "", "items": [], "secret": False}
    if kind in (0, 6):
        s["title"] = alpha(g(2))
        s["items"] = [{"id": int(r[0]), "text": alpha(r[2])} for r in rows[1:] if len(r) > 2 and r[0].isdigit()]
        return s if s["items"] else None
    s["title"] = coded(g(0), g(1))
    if kind == 2:
        s |= {"format": g(2), "min": 1, "max": 1}
    if kind == 3:
        s |= {"format": g(2), "min": int(g(5) or 1), "max": int(g(6) or 255)}
    s["secret"] = kind in (2, 3) and (bool(SECRET.search(s["title"])) or (kind == 3 and g(4) == "0"))
    return s


def _wait(m, timeout: float) -> dict:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if not m.stin:
            m.capture(m.read_until(re.compile(r"\^STIN:[^\n]*\n"), min(1, timeout)))
        while m.stin:
            r = STIN.search(m.stin.pop(0))
            kind, idx = int(r[1]), int(r[2] or 0)
            if kind == 99:
                return {"kind": "end", "title": "SIM əməliyyatı bitdi"}
            if kind in KINDS and (s := _get(m, kind, idx)):
                m.stk = s
                return s
    return {"kind": "end", "title": "SIM-dən davamı gəlmədi"}


def open_menu(modem) -> dict:
    m = _at(modem)
    m.send("AT^CURC=1")                  # ^STIN bildirişləri gəlsin
    r = re.search(r"\^STSF:\s*(\d)", m.value("AT^STSF?"))
    if not r:
        raise RuntimeError("Modem SIM menyusunu dəstəkləmir")
    if r[1] == "0" and not (m.ok("AT^STSF=1,0") or m.ok("AT^STSF=1")):
        raise RuntimeError("SIM menyusu açılmadı")
    s = None
    if m.stin:                               # gözləyən proaktiv sorğu (məs. Asan İmza PIN) varsa, onu göstər
        p = _wait(m, 2)
        if p.get("cmd") in KINDS:
            s = p
    if s is None:
        s = _get(m, 0, 0)
        if not s and r[1] == "0":
            s = _wait(m, 8)
            s = s if s.get("cmd") == 0 else None
    if not s:
        raise RuntimeError("SIM menyusu hələ oxunmur. Modemi çıxarıb yenidən taxın və təkrar açın. "
                           "Yenə alınmasa, bu SIM-də menyu yoxdur.")
    m.stk, m.stk_on = s, True
    return s


def pending(modem) -> dict:
    """SIM özü sorğu göndərib (məs. operator və ya imza sorğusu)."""
    return _wait(_at(modem), 3)


def _meaty(raw: str) -> bool:
    """STGI cavabında həqiqi məzmun (mətn/parametr) varmı — boş `^STGI:,,,` və ya ERROR deyil."""
    s = raw.strip()
    if "ERROR" in s:
        return False
    b = re.sub(r"\^STGI:\s*", "", s).replace("OK", "").strip(" ,\n")
    return bool(re.search(r"[0-9A-Za-z]", b))


def diag(modem) -> dict:
    """Diaqnostika: STK-nı aç, ~15 saniyə gözlə; SIM-dən ^STIN gələndə onun MƏZMUNUNU
    ^STGI ilə OXU (yalnız oxu — heç nə cavab göndərmir, PIN cəhdi xərclənmir) və göstər.
    Asan İmza girişini 2G-də başladıqdan sonra bu düymə basılır."""
    m = _at(modem)
    stsf = m.value("AT^STSF?")
    m.send("AT^CURC=1")
    r = re.search(r"\^STSF:\s*(\d)", stsf)
    if r and r[1] == "0":
        if not (m.ok("AT^STSF=1,0") or m.ok("AT^STSF=1")):
            m.ok("AT^STSF=1,1")
    seen, probe, done, hit = [], [], set(), False
    end = time.monotonic() + 16
    while time.monotonic() < end and not hit:
        m.capture(m.read_until(re.compile(r"\^STIN:[^\n]*\n"), 2))
        if not m.stin:
            m.send("AT")                      # portu boşalt
        fresh = False
        while m.stin:
            rr = STIN.search(m.stin.pop(0))
            if rr:
                seen.append(int(rr[1]))
                fresh = True
        if fresh:                             # hər ^STIN gələndə məzmunu axtar (yalnız oxu)
            for t in (0, 1, 2, 3):            # menyu / mətn / inkey / giriş
                raw = m.send(f"AT^STGI={t},0", 8).strip()
                body = re.sub(r"\s+", " ", raw)
                if f"{t}:{body}" in done:
                    continue
                done.add(f"{t}:{body}")
                probe.append(f"> AT^STGI={t},0\n{raw}")
                if t in (1, 3) and _meaty(raw):   # mətn/giriş məzmunu tapıldı
                    hit = True
    return {"stsf": stsf.strip() or "-", "curc": m.value("AT^CURC?").strip() or "-",
            "seen": seen, "probe": probe, "stin": list(m.stin),
            "log": list(m.stk_log)}


def answer(modem, cmd: int, idx: int, action: str, data="") -> dict:
    m = _at(modem)
    s = m.stk
    if not s or (s["cmd"], s["idx"]) != (cmd, idx):
        raise RuntimeError("Bu SIM sorğusu artıq keçib. Menyunu yenidən açın.")
    if action == "cancel":
        if cmd == 0:
            return s
        tail = "0"
    elif s["kind"] == "menu":
        if data not in [i["id"] for i in s["items"]]:
            raise ValueError("Menyu bəndi düzgün deyil")
        tail = f"1,{data}"
    elif s["kind"] == "text":
        tail = "1"
    elif s["kind"] == "input":
        data = str(data)
        if not s["min"] <= len(data) <= s["max"]:
            raise ValueError(f"{s['min']}-{s['max']} simvol yazın")
        if not re.fullmatch(r"[0-9*#+]+" if s["format"] == "2" else r'[\x20-\x21\x23-\x7e]+', data):
            raise ValueError("Yalnız rəqəm yazın" if s["format"] == "2" else "Yalnız latın hərfləri və rəqəm yazın")
        tail = f'1,"{data}"'
    else:
        raise RuntimeError("SIM zəng etmək istəyir. Bu, proqramdan dəstəklənmir, ləğv edin.")
    m.stin.clear()
    if not m.send(f"AT^STGR={cmd},{idx},{tail}", 15).endswith("OK"):
        raise RuntimeError("SIM cavabı qəbul etmədi")
    m.stk = None
    return _wait(m, 25)


def close_menu(modem) -> str:
    m = _at(modem)
    m.stk, m.stk_on = None, False
    m.stin.clear()
    m.send("AT^STSF=0")
    m.send("AT^CURC=0")
    return "SIM menyusu söndürüldü"

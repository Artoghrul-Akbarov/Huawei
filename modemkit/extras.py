"""Əlavə funksiyalar: şəbəkə rejimi, dəqiq siqnal, trafik, SIM kontaktları, zənglər, yönləndirmə."""
from __future__ import annotations
import re
from .connection import _at
from .messaging import HEX, dec, enc

MODES = {"auto": ("2", "Avtomatik (2G/3G)"), "2g": ("13", "Yalnız 2G"), "3g": ("14", "Yalnız 3G")}
NUMBER = re.compile(r"\+?\d{3,15}")


def number(s: str) -> str:
    """UCS2 rejimində nömrə 002B0039... kimi gələ bilər."""
    if s.startswith("00") and len(s) % 4 == 0 and HEX.fullmatch(s):
        d = dec(s)
        if re.fullmatch(r"[+*#\d]+", d):
            return d
    return s


# --- şəbəkə ---
def radio(modem) -> dict:
    m = _at(modem)
    out = {"mode": "", "mode_text": "oxunmadı", "tech": "-", "signal": [], "cell": "-", "traffic": None}
    r = re.search(r"\^SYSCFG:\s*(\d+)", m.value("AT^SYSCFG?"))
    if r:
        out["mode"], out["mode_text"] = next(((k, t) for k, (c, t) in MODES.items() if c == r[1]), ("", f"kod {r[1]}"))
    names = re.findall(r'"([^"]*)"', m.value("AT^SYSINFOEX"))
    if names:
        out["tech"] = " · ".join(dict.fromkeys(n for n in names if n)) or "-"
    r = re.search(r'\^HCSQ:\s*"([^"]+)"((?:,\d+)*)', m.value("AT^HCSQ?"))
    if r:
        v = [int(x) for x in r[2].split(",") if x]
        rows = [("RSSI", lambda x: f"{x - 121} dBm")]
        if r[1].upper() == "WCDMA":
            rows += [("RSCP", lambda x: f"{x - 121} dBm"), ("Ec/Io", lambda x: f"{x * 0.5 - 32.5:g} dB")]
        out["signal"] = [[n, f(x)] for (n, f), x in zip(rows, v) if x != 255]
    r = re.search(r'\+CREG:\s*\d+,\d+,"?([0-9A-Fa-f]+)"?,"?([0-9A-Fa-f]+)', m.value("AT+CREG?"))
    if r:
        out["cell"] = f"LAC {int(r[1], 16)} · Cell {int(r[2], 16)}"
    r = re.search(r"\^DSFLOWQRY:\s*([0-9A-Fa-f,]+)", m.value("AT^DSFLOWQRY"))
    v = [int(x, 16) for x in r[1].split(",") if x] if r else []
    if len(v) == 6:
        out["traffic"] = dict(zip(("last_time", "last_up", "last_down", "time", "up", "down"), v))
    return out


def set_mode(modem, mode: str) -> dict:
    m = _at(modem)
    if mode not in MODES:
        raise ValueError("Rejim: auto, 2g və ya 3g")
    # 40000000, 2, 4: tezlik, rouminq və xidmət ayarları dəyişmir
    if not m.send(f"AT^SYSCFG={MODES[mode][0]},0,40000000,2,4", 20).endswith("OK"):
        raise RuntimeError("Modem rejimi dəyişmədi")
    return radio(modem)


def clear_traffic(modem) -> dict:
    if not _at(modem).ok("AT^DSFLOWCLR"):
        raise RuntimeError("Sayğac sıfırlanmadı")
    return radio(modem)


# --- SIM kontaktları ---
def _book(m) -> bool:
    m.send('AT+CSCS="GSM"')
    if not m.ok('AT+CPBS="SM"'):
        raise RuntimeError("SIM kontaktları açılmadı")
    return m.ok('AT+CSCS="UCS2"')


def contacts(modem) -> list[dict]:
    m = _at(modem)
    with m.lock:
        ucs2 = _book(m)
        r = re.search(r"\((\d+)-(\d+)\)", m.value("AT+CPBR=?"))
        a, b = (r[1], r[2]) if r else ("1", "250")
        raw = m.send(f"AT+CPBR={a},{b}", 20)
    if not raw.endswith("OK"):
        if re.search(r"ERROR:\s*(22|.*not found)", raw, re.I):
            return []                     # kontakt yoxdur
        raise RuntimeError("SIM kontaktları oxunmadı")
    return [{"index": int(i), "number": number(n), "name": dec(t) if ucs2 else t}
            for i, n, t in re.findall(r'\+CPBR:\s*(\d+),"([^"]*)",\d+,"([^"]*)"', raw)]


def add_contact(modem, name: str, num: str) -> list[dict]:
    m = _at(modem)
    name, num = (name or "").strip(), re.sub(r"[\s\-()]", "", num or "")
    if not NUMBER.fullmatch(num):
        raise ValueError("Nömrə düzgün deyil (məs. +994501234567)")
    if not 1 <= len(name) <= 20 or not name.isprintable():
        raise ValueError("Ad 1-20 simvol olmalıdır")
    before = {c["index"] for c in contacts(modem)}
    with m.lock:
        if not _book(m):
            raise RuntimeError("Modem Unicode dəstəkləmir")
        kind = 145 if num.startswith("+") else 129
        if not any(m.send(f'AT+CPBW=,"{n}",{kind},"{enc(name)}"', 10).endswith("OK") for n in (num, enc(num))):
            raise RuntimeError("Kontakt yazılmadı. SIM dolu ola bilər və ya ad uzundur.")
    after = contacts(modem)
    if not any(c["index"] not in before and c["number"] == num and c["name"] == name for c in after):
        raise RuntimeError("Kontakt SIM-də olduğu kimi görünmür. Siyahını yoxlayın.")
    return after


def delete_contact(modem, item: dict) -> list[dict]:
    m = _at(modem)
    if not isinstance(item, dict) or item not in contacts(modem):   # siyahı köhnə ola bilər
        raise RuntimeError("Kontakt dəyişib. Bölməni yenidən açın.")
    if not m.send(f"AT+CPBW={int(item['index'])}", 10).endswith("OK"):
        raise RuntimeError("Kontakt silinmədi")
    return contacts(modem)


# --- zənglər ---
CALL_STATE = {"0": "active", "1": "held", "2": "dialing", "3": "ringing", "4": "incoming", "5": "incoming"}
PRI = {"idle": 0, "held": 1, "dialing": 2, "ringing": 3, "active": 4, "incoming": 5}


def call_state(modem) -> dict:
    """Aktiv zəngin vəziyyəti: idle/dialing/ringing/active/incoming/held + nömrə."""
    m = _at(modem)
    best = {"state": "idle", "number": "", "dir": "out"}
    for line in m.value("AT+CLCC").splitlines():
        g = re.match(r"\+CLCC:\s*\d+,(\d),(\d)", line.strip())
        if not g:
            continue
        st = CALL_STATE.get(g[2])
        if not st:
            continue
        num = re.search(r'"([^"]*)"', line)
        cand = {"state": st, "number": number(num[1]) if num and num[1] else ("gizli nömrə" if st in ("incoming", "ringing") else ""),
                "dir": "in" if g[1] == "1" else "out"}
        if PRI[st] >= PRI[best["state"]]:
            best = cand
    return best


def incoming(m) -> str | None:
    """Gələn zəngin nömrəsi; zəng yoxdursa None. (bildiriş üçün)"""
    for d, stat, rest in re.findall(r"\+CLCC:\s*\d+,(\d),(\d)([^\n]*)", m.value("AT+CLCC")):
        if d == "1" and stat in "45":
            r = re.search(r'"([^"]*)"', rest)
            return number(r[1]) if r and r[1] else "gizli nömrə"
    return None


def _audio(m) -> None:
    """Zəng qurulandan sonra səsi PCM/USB kanalına yönləndirmə cəhdi.
    Firmware bu əmri dəstəkləməsə, zərərsizdir — sadəcə səs PC-dən getməz."""
    m.send("AT^DDSETEX=2", 5)


def dial(modem, num: str) -> dict:
    m = _at(modem)
    num = re.sub(r"[\s\-()]", "", num or "")
    if not re.fullmatch(r"\+?\d{3,15}", num):
        raise ValueError("Nömrə düzgün deyil (məs. +994501234567)")
    if call_state(modem)["state"] != "idle":
        raise RuntimeError("Artıq aktiv zəng var, əvvəlcə onu bitirin")
    m.send('AT+CSCS="GSM"')
    r = m.send(f"ATD{num};", 20)
    if not r.endswith("OK"):
        if "NO CARRIER" in r or "BUSY" in r or "NO DIALTONE" in r:
            raise RuntimeError("Zəng qurulmadı. SIM-də kontur, nömrə və şəbəkəni yoxlayın.")
        raise RuntimeError("Zəng alınmadı. Səs funksiyası və ya şəbəkə problemi ola bilər.")
    _audio(m)
    s = call_state(modem)       # ilk anda modem zəngi hələ göstərməyə bilər
    return s if s["state"] != "idle" else {"state": "dialing", "number": num, "dir": "out"}


def dtmf(modem, digit: str) -> str:
    """Danışıq vaxtı düymə səsi (avtomatik menyular üçün)."""
    m = _at(modem)
    if not re.fullmatch(r"[0-9*#]", digit or ""):
        raise ValueError("Düymə düzgün deyil")
    if not (m.ok(f"AT+VTS={digit}") or m.ok(f"AT^DTMF=1,{digit}")):
        raise RuntimeError("Modem düymə səsini göndərmədi")
    return "ok"


def answer_call(modem) -> dict:
    m = _at(modem)
    if call_state(modem)["state"] != "incoming":
        raise RuntimeError("Cavab veriləcək gələn zəng yoxdur")
    if not m.send("ATA", 15).endswith("OK"):
        raise RuntimeError("Cavab verilmədi")
    _audio(m)
    return call_state(modem)


def hangup(modem) -> dict:
    m = _at(modem)
    m.send("AT+CHUP", 10)
    return call_state(modem)


def reject(modem) -> str:
    m = _at(modem)
    if not incoming(m):
        raise RuntimeError("Hazırda gələn zəng yoxdur")
    if not m.send("AT+CHUP", 10).endswith("OK"):
        raise RuntimeError("Zəng rədd edilmədi")
    return "Zəng rədd edildi"


FORWARD = {0: "Bütün zənglər", 1: "Məşğul olanda", 2: "Cavab verməyəndə", 3: "Əlçatmaz olanda"}


def _forward_one(m, reason: int) -> dict | None:
    raw = m.send(f"AT+CCFC={reason},2", 30)
    if not raw.endswith("OK"):
        return None
    for st, cls, rest in re.findall(r"\+CCFC:\s*(\d),(\d+)([^\n]*)", raw):
        if st == "1" and int(cls) & 1:
            r = re.search(r'"([^"]*)"', rest)
            return {"active": True, "number": number(r[1]) if r else ""}
    return {"active": False, "number": ""}


def forwarding(modem) -> list[dict]:
    m, out = _at(modem), []
    for k, t in FORWARD.items():
        r = _forward_one(m, k)
        if r is None and k == 0:
            raise RuntimeError("Operator yönləndirmə məlumatı vermədi")
        out.append({"reason": k, "text": t, **(r or {"active": None, "number": ""})})
    return out


def set_forwarding(modem, reason, num: str) -> dict:
    """num boşdursa, yönləndirmə silinir. Nəticə operatordan yenidən soruşulur."""
    m, num = _at(modem), re.sub(r"[\s\-()]", "", num or "")
    if type(reason) is not int or reason not in FORWARD:
        raise ValueError("Yönləndirmə növü düzgün deyil")
    if num and not NUMBER.fullmatch(num):
        raise ValueError("Nömrə düzgün deyil (məs. +994501234567)")
    m.send('AT+CSCS="GSM"')
    cmd = f'AT+CCFC={reason},3,"{num}",{145 if num.startswith("+") else 129},1' if num else f"AT+CCFC={reason},4"
    if not m.send(cmd, 30).endswith("OK"):
        raise RuntimeError("Operator dəyişikliyi qəbul etmədi")
    r = _forward_one(m, reason)
    if not r or r["active"] != bool(num):
        raise RuntimeError("Operator dəyişikliyi təsdiqləmədi. Bir az sonra yenidən yoxlayın.")
    return {"reason": reason, "text": FORWARD[reason], **r}


# Portların tərkibi (yalnız oxuma) — diskin və kart oxuyucunun açıq olub-olmadığını göstərir
PORT_NAMES = {
    "1": "Modem (3G)", "2": "PCUI", "3": "DIAG", "4": "NMEA", "5": "GPS",
    "7": "GPS kontrol", "9": "Şəbəkə kartı (RNDIS)", "10": "Modem (4G)",
    "12": "PCUI (4G)", "13": "DIAG (4G)", "14": "GPS (4G)", "16": "Şəbəkə (NCM)",
    "A": "Bluetooth", "A1": "Disk (CD-ROM, dashboard)", "A2": "Kart oxuyucu (microSD)",
}

def composition(modem) -> dict:
    """Modemin hazırkı port tərkibini oxuyur. Heç nə dəyişmir."""
    m = modem.m
    cur = m.value("AT^SETPORT?")                 # məs: ^SETPORT:A1,A2;10,12,16,A1,A2
    avail = m.value("AT^SETPORT=?")              # dəstəklənən portların siyahısı
    active = ""
    if ":" in cur:
        cur = cur.split(":", 1)[1]
    active = cur.split(";")[-1] if ";" in cur else cur
    codes = [c.strip().upper() for c in active.split(",") if c.strip()]
    ports = [{"code": c, "name": PORT_NAMES.get(c, c)} for c in codes]
    supported = "SETPORT" in (avail or "") or bool(codes)
    return {
        "supported": supported,
        "raw": cur.strip(),
        "ports": ports,
        "cdrom": "A1" in codes,                  # disk (dashboard) açıqdır?
        "sdcard": "A2" in codes,                 # kart oxuyucu açıqdır?
    }

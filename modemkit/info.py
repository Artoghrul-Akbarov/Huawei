"""Modemdən məlumat oxuyan köməkçilər: kimlik, siqnal, SIM, lock vəziyyəti."""
from __future__ import annotations
import re
from .engine import ATModem


def identify(m: ATModem) -> dict:
    model = m.value("AT+CGMM") or m.value("ATI")
    return {
        "manufacturer": m.value("AT+CGMI"),
        "model": model,
        "imei": _digits(m.value("AT+CGSN")),
        "firmware": m.value("AT+CGMR"),
    }


def signal(m: ATModem) -> dict:
    raw = m.value("AT+CSQ")
    match = re.search(r"\+CSQ:\s*(\d+)", raw)
    if not match:
        return {"raw": raw, "dbm": None, "quality": "naməlum"}
    csq = int(match.group(1))
    dbm = None if csq == 99 else -113 + 2 * csq
    if dbm is None:
        q = "siqnal yoxdur"
    elif dbm >= -70:
        q = "əla"
    elif dbm >= -85:
        q = "yaxşı"
    elif dbm >= -100:
        q = "orta"
    else:
        q = "zəif"
    return {"raw": raw, "csq": csq, "dbm": dbm, "quality": q}


def sim_status(m: ATModem) -> str:
    r = m.send("AT+CPIN?")
    if "READY" in r:
        return "SIM hazırdır"
    if "SIM PUK" in r:
        return "PUK kodu istəyir"
    if "SIM PIN" in r:
        return "PIN kodu istəyir"
    return "SIM yoxdur / oxunmur"


def network_registration(m: ATModem) -> str:
    """AT+CREG? -> şəbəkəyə qeydiyyat vəziyyəti."""
    r = m.value("AT+CREG?")
    match = re.search(r"\+CREG:\s*\d+,(\d+)", r)
    codes = {
        "0": "qeydiyyatsız, axtarmır",
        "1": "qeydiyyatlı (öz şəbəkəsi)",
        "2": "qeydiyyatsız, şəbəkə axtarır",
        "3": "qeydiyyat rədd edildi",
        "5": "qeydiyyatlı (roaming)",
    }
    if match:
        return codes.get(match.group(1), f"kod {match.group(1)}")
    return r or "naməlum"


def lock_status(m: ATModem) -> dict:
    """Operator kilidinin vəziyyəti (Huawei AT^CARDLOCK?). Yalnız oxuyur."""
    match = re.search(r"\^CARDLOCK:\s*(\d+),(\d+)", m.value("AT^CARDLOCK?"))
    if not match:
        return {"supported": False, "text": "oxunmadı (modem dəstəkləmir)"}
    status, attempts = match.group(1), int(match.group(2))
    text = {"1": "KİLİDLİ (kod tələb olunur)", "2": "AÇIQ",
            "3": "KİLİDLİ (kod cəhdləri bitib)"}.get(status, f"naməlum status {status}")
    return {"supported": True, "status": status, "attempts_left": attempts,
            "text": f"{text}, qalan cəhd: {attempts}"}


def hardware(m: ATModem) -> str:
    r = re.search(r'\^HWVER:\s*"?([^"\n]+)', m.value("AT^HWVER"))
    return r[1].strip() if r else ""


def operator(m: ATModem) -> str:
    r = re.search(r'\+COPS:\s*\d+,\d+,"([^"]*)"', m.value("AT+COPS?"))
    return r[1] if r else ""


def level(dbm) -> int:
    """0-5 arası siqnal çubuğu."""
    return 0 if dbm is None else 1 + sum(dbm >= x for x in (-100, -90, -80, -70))


def _digits(s: str) -> str:
    return "".join(ch for ch in s if ch.isdigit())


def report(m: ATModem) -> str:
    d, sig = identify(m), signal(m)
    dbm = f"{sig['dbm']} dBm ({sig['quality']})" if sig["dbm"] is not None else sig["quality"]
    rows = [("İstehsalçı", d["manufacturer"]), ("Model", d["model"]), ("IMEI", d["imei"]),
            ("Firmware", d["firmware"]), ("SIM", sim_status(m)),
            ("Şəbəkə", network_registration(m)), ("Siqnal", dbm),
            ("Kilid", lock_status(m)["text"])]
    return "\n".join(f"{k:<11}: {v or '-'}" for k, v in rows)

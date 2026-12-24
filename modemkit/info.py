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


# Hər hal üçün: (paneldəki qısa mətn, nə etmək lazımdır)
SIM = {
    "ready": ("SIM hazırdır", ""),
    "pin": ("PIN kodu istəyir", "SIM-i telefona taxıb PIN sorğusunu söndürün, sonra modemə qaytarın."),
    "puk": ("PUK kodu istəyir", "SIM bloklanıb. PUK kodunu operatordan alın, təxmini kod yazmayın."),
    "netlock": ("Operator kilidi", "Modem bu operatorun SIM-ini qəbul etmir. Unlock kodu lazımdır."),
    "absent": ("SIM taxılmayıb", "Modemi USB-dən çıxarın, SIM-i taxın və yenidən qoşun."),
    "failure": ("SIM oxunmur", "SIM taxılmayıb və ya kontakt yoxdur. Modemi USB-dən çıxarın, SIM-in "
                "istiqamətini və adapteri yoxlayın, kontaktları quru parça ilə silib yenidən qoşun. "
                "Kömək etməsə, başqa SIM ilə yoxlayın."),
    "busy": ("SIM hazırlanır", "10-20 saniyə gözləyin, özü yenilənəcək."),
    "unknown": ("SIM vəziyyəti naməlum", "Modemi çıxarıb yenidən qoşun."),
}
CME = {"10": "absent", "11": "pin", "12": "puk", "13": "failure", "14": "busy", "15": "failure"}


def sim_info(m: ATModem) -> dict:
    """SIM vəziyyəti və oxunmursa, səbəbi. Yalnız oxuyur."""
    r = m.send("AT+CPIN?").upper()
    cme = re.search(r"\+CME ERROR:\s*(\d+)", r)
    if cme:
        key = CME.get(cme[1], "unknown")
    elif "NOT INSERTED" in r:
        key = "absent"
    elif "SIM BUSY" in r:
        key = "busy"
    elif "READY" in r:
        key = "ready"
    elif re.search(r"PH-\w+ P[IU][NK]", r):
        key = "netlock"
    elif "SIM PUK" in r:
        key = "puk"
    elif "SIM PIN" in r:
        key = "pin"
    elif "ERROR" in r:
        key = "failure"
    else:
        key = "unknown"
    text, hint = SIM[key]
    return {"text": text + (f" (kod {cme[1]})" if cme else ""), "hint": hint}


def sim_status(m: ATModem) -> str:
    return sim_info(m)["text"]


def net_tech(m: ATModem) -> str:
    """Hazırkı şəbəkə texnologiyası: 2G / 3G. ^SYSINFO-nun sys_mode/submode sahəsindən."""
    r = re.search(r"\^SYSINFO:\s*\d+,\d+,\d+,(\d+),\d+(?:,\d+,(\d+))?", m.value("AT^SYSINFO"))
    if not r:
        return "-"
    sub = {"1": "2G", "2": "2G", "3": "E", "4": "3G", "5": "H", "6": "H", "7": "H", "9": "H"}.get(r[2] or "")
    return sub or {"3": "2G", "5": "3G"}.get(r[1], "-")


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
            "text": f"{text}, qalan cəhd: {attempts}" if status == "1" else text}


def hardware(m: ATModem) -> str:
    r = re.search(r'\^HWVER:\s*"?([^"\n]+)', m.value("AT^HWVER"))
    return r[1].strip() if r else ""


def operator(m: ATModem) -> str:
    r = re.search(r'\+COPS:\s*\d+,\d+,"([^"]*)"', m.value("AT+COPS?"))
    return r[1] if r else ""


def balance(operator_name: str) -> dict:
    """Operatora uyğun balans kodu. Azercell: azercell.com, 12.2026."""
    if "azercell" in (operator_name or "").lower():
        return {"code": "*111*1*7#", "note": "Azercell: hər balans sorğusu 0,10 AZN-dir. Kontur yoxdursa, "
                                             "cavab gəlməyə bilər. İnternet paketi üçün *100*# pulsuzdur."}
    return {"code": "*100#", "note": ""}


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

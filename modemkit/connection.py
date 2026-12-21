"""İnternet: APN təyini, paket-domen vəziyyəti, Windows-da qoşulma/kəsmə.

APN və vəziyyət AT ilə işləyir (hər platformada).
Faktiki dial-up qoşulma Windows-un öz mexanizmi (rasdial) ilə gedir —
əvvəlcədən yaradılmış bir şəbəkə bağlantısının adını tələb edir.
"""
from __future__ import annotations
import os
import re
import subprocess
import sys
from pathlib import Path

def _at(modem):
    if modem.kind != "COM":
        raise RuntimeError("Bu bölmə yalnız COM rejimində işləyir")
    return modem.m


def get_apn(modem) -> str:
    m = _at(modem)
    r = re.search(r'\+CGDCONT:\s*1,"[^"]*","([^"]*)"', m.value("AT+CGDCONT?"))
    return r[1] if r else ""


def set_apn(modem, apn: str) -> None:
    m = _at(modem)
    if not re.fullmatch(r"[\w.\-]{1,63}", apn or ""):
        raise ValueError("APN düzgün deyil")
    if not m.ok(f'AT+CGDCONT=1,"IP","{apn}"'):
        raise RuntimeError("APN təyin olunmadı")


def packet_status(modem) -> dict:
    """Modem paket şəbəkəsinə qoşulubmu (attach/context)."""
    m = _at(modem)
    att = bool(re.search(r"\+CGATT:\s*1", m.value("AT+CGATT?")))
    act = bool(re.search(r"\+CGACT:\s*\d+,1", m.value("AT+CGACT?")))
    return {"attached": att, "active": act, "apn": get_apn(modem)}


def _rasdial(*args: str) -> tuple[bool, str]:
    if not sys.platform.startswith("win"):
        raise RuntimeError("İnternet qoşulması yalnız Windows-da işləyir")
    r = subprocess.run(["rasdial", *args], capture_output=True, text=True, errors="replace",
                       timeout=90, creationflags=0x08000000)   # əlavə pəncərə açılmasın
    return r.returncode == 0, (r.stdout + r.stderr).strip()


def dialups() -> list[str]:
    """Windows-da yaradılmış bağlantıların adları (rasphone.pbk bölmələri)."""
    names = []
    for var in ("APPDATA", "PROGRAMDATA"):
        pbk = Path(os.environ.get(var, "")) / "Microsoft/Network/Connections/Pbk/rasphone.pbk"
        if os.environ.get(var) and pbk.is_file():
            names += re.findall(r"^\[(.+)\]\s*$", pbk.read_text("utf-8", errors="replace"), re.M)
    return list(dict.fromkeys(names))


def _known(name: str) -> str:
    if name not in dialups():
        raise RuntimeError("Belə bağlantı yoxdur. Windows-da modem üçün dial-up bağlantısı yaradın "
                           "və ya Mobile Partner işlədin.")
    return name


def connect(name: str) -> str:
    ok, out = _rasdial(_known(name))
    if not ok:
        raise RuntimeError(out or "Qoşulma alınmadı")
    return "Qoşuldu"


def disconnect(name: str) -> str:
    ok, out = _rasdial(_known(name), "/disconnect")
    if not ok:
        raise RuntimeError(out or "Kəsilmədi")
    return "Kəsildi"

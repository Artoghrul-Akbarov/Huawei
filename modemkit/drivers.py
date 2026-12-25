"""Huawei drayveri çatmırmı? Quraşdırıcı yalnız istifadəçi düyməni basanda işə düşür."""
from __future__ import annotations
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

NOTE = "Huawei modemi USB-də görünür, amma COM port yoxdur: drayver quraşdırılmayıb."
_cache = (-1e9, False)


def installer() -> Path:
    base = getattr(sys, "_MEIPASS", None)
    return Path(base) / "driver_setup.exe" if base else Path(__file__).parent.parent / "flasher" / "driver_setup.exe"


def usb_huawei() -> bool:
    """Windows USB-də Huawei (VID_12D1) qurğusu görürmü."""
    global _cache
    if sys.platform != "win32":
        return False
    if time.monotonic() - _cache[0] < 15:
        return _cache[1]
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "@(Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -like '*VID_12D1*' -or $_.InstanceId -like '*VEN_HUAWEI*' }).Count"],
            capture_output=True, text=True, timeout=15, creationflags=0x08000000).stdout.strip()
        found = out.isdigit() and int(out) > 0
    except (OSError, subprocess.SubprocessError):
        found = False
    _cache = (time.monotonic(), found)
    return found


def install() -> str:
    src = installer()
    if sys.platform != "win32" or not src.is_file():
        raise RuntimeError("Drayver quraşdırıcısı yoxdur")
    copy = Path(tempfile.gettempdir()) / "HUAWEI_Driver_Setup.exe"   # proqram bağlansa da qalsın
    shutil.copyfile(src, copy)
    os.startfile(copy)          # Windows icazə (UAC) pəncərəsini özü göstərir
    return "Quraşdırıcı açıldı. Bitəndən sonra modemi çıxarıb yenidən taxın."

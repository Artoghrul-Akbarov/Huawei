"""Huawei modemi USB-də görünür, amma COM port yoxdur: səbəbi tap və düzəliş təklif et.

Heç nə istifadəçi düyməni basmadan işə düşmür. Windows qorumalarına toxunulmur.
"""
from __future__ import annotations
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SWITCH = "Modem disk rejimindədir, COM port üçün modem rejiminə keçirilməlidir."
INSTALL = "Huawei modemi USB-də görünür, amma COM port yoxdur: drayver quraşdırılmayıb."
MANUAL = ("COM port yoxdur. Bu kompüterdə köhnə Huawei drayveri Windows qorumasına görə yüklənmir: "
          "Device Manager-də modem portuna Microsoft-un 'USB Serial Device' drayverini seçin.")
NOTES = {SWITCH: "switch", INSTALL: "install", MANUAL: "manual"}
CD_DISK = "USBSTOR\\DISK&VEN_HUAWEI&PROD_TF_CARD_STORAGE"
_cache: tuple[float, list[str]] = (-1e9, [])


def installer() -> Path:
    base = getattr(sys, "_MEIPASS", None)
    return Path(base) / "driver_setup.exe" if base else Path(__file__).parent.parent / "flasher" / "driver_setup.exe"


def _powershell(command: str) -> list[str]:
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
                             capture_output=True, text=True, timeout=15, creationflags=0x08000000).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [x.strip() for x in out.splitlines() if x.strip()]


def devices() -> list[str]:
    """Qoşulu Huawei USB qurğularının Windows identifikatorları."""
    global _cache
    if sys.platform != "win32":
        return []
    if time.monotonic() - _cache[0] >= 15:
        _cache = (time.monotonic(), _powershell(
            "Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -like '*VID_12D1*' -or "
            "$_.InstanceId -like '*VEN_HUAWEI*' } | ForEach-Object InstanceId"))
    return _cache[1]


def memory_integrity() -> bool:
    if sys.platform != "win32":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\DeviceGuard"
                            r"\Scenarios\HypervisorEnforcedCodeIntegrity") as k:
            return winreg.QueryValueEx(k, "Enabled")[0] == 1
    except OSError:
        return False


def problem() -> str | None:
    """COM port olmayanda göstəriləcək mesaj (USB-də Huawei yoxdursa None)."""
    ids = [i.upper() for i in devices()]
    if not ids:
        return None
    if sum(i.startswith(CD_DISK) for i in ids) == 1:
        return SWITCH
    return MANUAL if memory_integrity() else INSTALL


def install() -> str:
    src = installer()
    if sys.platform != "win32" or not src.is_file() or memory_integrity():
        raise RuntimeError("Drayver quraşdırıcısı bu kompüterə uyğun deyil")
    copy = Path(tempfile.gettempdir()) / "HUAWEI_Driver_Setup.exe"   # proqram bağlansa da qalsın
    shutil.copyfile(src, copy)
    os.startfile(copy)          # Windows icazə (UAC) pəncərəsini özü göstərir
    return "Quraşdırıcı açıldı. Bitəndən sonra modemi çıxarıb yenidən taxın."

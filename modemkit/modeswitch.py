"""Modemi disk (CD) rejimindən modem rejiminə keçirir: diskə bir SCSI əmri. Administrator icazəsi ilə.

Windows 11 (Memory integrity açıq) kompüterində 12D1:15CA -> 12D1:1506 keçidi ilə yoxlanılıb.
"""
from __future__ import annotations
import ctypes
import sys
from pathlib import Path
from . import drivers

CDB = bytes.fromhex("11062000000101000100000000000000")
IOCTL_SCSI_PASS_THROUGH = 0x4D004
FLAG = "--switch-modem"


class Request(ctypes.Structure):
    """SCSI_PASS_THROUGH (arxasınca 18 bayt sense)."""
    _fields_ = [("Length", ctypes.c_uint16), ("ScsiStatus", ctypes.c_uint8), ("PathId", ctypes.c_uint8),
                ("TargetId", ctypes.c_uint8), ("Lun", ctypes.c_uint8), ("CdbLength", ctypes.c_uint8),
                ("SenseInfoLength", ctypes.c_uint8), ("DataIn", ctypes.c_uint8),
                ("DataTransferLength", ctypes.c_uint32), ("TimeOutValue", ctypes.c_uint32),
                ("DataBufferOffset", ctypes.c_size_t), ("SenseInfoOffset", ctypes.c_uint32),
                ("Cdb", ctypes.c_uint8 * 16)]


def request() -> Request:
    r = Request(CdbLength=16, SenseInfoLength=18, DataIn=2, TimeOutValue=5,
                Cdb=(ctypes.c_uint8 * 16)(*CDB))
    a = ctypes.alignment(ctypes.c_size_t)
    r.Length = (Request.Cdb.offset + 16 + a - 1) // a * a      # sizeof(SCSI_PASS_THROUGH)
    r.SenseInfoOffset = r.Length                               # sense ondan dərhal sonra
    return r


def disks() -> list[str]:
    """Yalnız modemin öz kart diski (\\\\.\\PHYSICALDRIVEn)."""
    return drivers._powershell("Get-CimInstance Win32_DiskDrive | Where-Object { $_.PNPDeviceID -like '"
                               + drivers.CD_DISK + "*' } | ForEach-Object DeviceID")


def switch() -> str:
    found = disks()
    if len(found) != 1:
        raise RuntimeError("Modem diski tapılmadı (və ya birdən çoxdur), heç nə göndərilmədi")
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = ctypes.c_void_p
    k.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                              ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
    k.DeviceIoControl.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32,
                                  ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    h = k.CreateFileW(found[0], 0xC0000000, 3, None, 3, 0, None)
    if h in (None, ctypes.c_void_p(-1).value):
        raise RuntimeError(f"Disk açılmadı (xəta {ctypes.get_last_error()})")
    try:
        r = request()
        buf = (ctypes.c_uint8 * (r.Length + 18))()
        ctypes.memmove(buf, ctypes.byref(r), r.Length)
        got = ctypes.c_uint32()
        ok = k.DeviceIoControl(h, IOCTL_SCSI_PASS_THROUGH, buf, len(buf), buf, len(buf), ctypes.byref(got), None)
        if not ok or buf[2]:
            raise RuntimeError(f"Keçid alınmadı (xəta {ctypes.get_last_error()}, status {buf[2]})")
    finally:
        k.CloseHandle(h)
    return "Keçid əmri göndərildi. 20-30 saniyə gözləyin."


def elevate() -> str:
    """İstifadəçi düyməni basanda: proqramı administrator kimi yalnız keçid üçün işə sal."""
    if sys.platform != "win32":
        raise RuntimeError("Yalnız Windows-da işləyir")
    args = FLAG if getattr(sys, "frozen", False) else f'"{Path(__file__).parent.parent / "run_panel.py"}" {FLAG}'
    if ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, args, None, 0) <= 32:
        raise RuntimeError("Administrator icazəsi verilmədi")
    return "Keçid başladı. 20-30 saniyə gözləyin."


def main() -> int:
    """--switch-modem: keçidi et, alınmasa səbəbi pəncərədə göstər."""
    try:
        switch()
        return 0
    except Exception as e:
        if sys.platform == "win32":
            ctypes.windll.user32.MessageBoxW(None, str(e), "Modem Paneli", 0x10)
        return 1

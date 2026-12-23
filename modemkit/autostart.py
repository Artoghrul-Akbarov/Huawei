"""Windows ilə birlikdə başlamaq (HKCU\\...\\Run). Yalnız istifadəçi seçəndə yazılır."""
from __future__ import annotations
import sys

KEY, NAME = r"Software\Microsoft\Windows\CurrentVersion\Run", "HuaweiModem"


def supported() -> bool:
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False))


def command() -> str:
    return f'"{sys.executable}" --tray'


def _read() -> str:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as k:
            return winreg.QueryValueEx(k, NAME)[0]
    except OSError:
        return ""


def state() -> dict:
    return {"supported": supported(), "autostart": supported() and bool(_read())}


def set_on(on: bool) -> dict:
    if not supported():
        raise RuntimeError("Bu seçim yalnız Windows-da exe ilə işləyir")
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY) as k:
        if on:
            winreg.SetValueEx(k, NAME, 0, winreg.REG_SZ, command())
        elif _read():
            winreg.DeleteValue(k, NAME)
    return state()


def refresh() -> None:
    """Exe yeni versiya ilə əvəz olunub və ya yeri dəyişibsə, yolu düzəlt. Seçim yoxdursa, toxunma."""
    if supported() and _read() not in ("", command()):
        set_on(True)

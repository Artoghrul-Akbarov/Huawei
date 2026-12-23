"""Paneli ayrıca proqram pəncərəsində göstərir (Windows WebView2). Brauzer lazım deyil."""
from __future__ import annotations
import sys
import threading
import webbrowser
from .server import BOT, MGR, MON, make_server

TITLE = "Modem Paneli"
WEBVIEW2 = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"


def message(text: str) -> None:
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, TITLE, 0x40)
    else:
        print(text)


def has_webview2() -> bool:
    """WebView2 yoxdursa, pywebview köhnə IE-yə keçir və panel işləmir. Əvvəlcədən yoxla."""
    if sys.platform != "win32":
        return False
    import winreg
    for root, base in ((winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node"),
                       (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE"), (winreg.HKEY_CURRENT_USER, "Software")):
        try:
            with winreg.OpenKey(root, base + "\\" + WEBVIEW2) as k:
                if winreg.QueryValueEx(k, "pv")[0] not in ("", "0.0.0.0"):
                    return True
        except OSError:
            pass
    return False


def focus_existing() -> bool:
    """Proqram artıq açıqdırsa, onun pəncərəsini önə gətir."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    u.FindWindowW.restype = wintypes.HWND
    u.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    u.SetForegroundWindow.argtypes = [wintypes.HWND]
    h = u.FindWindowW(None, TITLE)
    if not h:
        return False
    if u.IsIconic(wintypes.HWND(h)):
        u.ShowWindow(h, 9)      # kiçildilmiş pəncərəni bərpa et
    u.SetForegroundWindow(h)
    return True


def run(port: int = 8700) -> int:
    try:
        srv = make_server(port)
    except OSError:
        if not focus_existing():
            message("Proqramın köhnə nüsxəsi hələ açıqdır. Onu bağlayıb yenidən açın.")
        return 1
    MGR.watch()
    MON.start()
    BOT.load()
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    if has_webview2():
        import webview
        webview.create_window(TITLE, url, width=1100, height=760, min_size=(720, 520),
                              background_color="#0b1220", text_select=True)
        webview.start(gui="edgechromium")      # pəncərə bağlanana qədər gözləyir
    else:
        webbrowser.open(url)
        message("Bu kompüterdə Microsoft WebView2 yoxdur, ona görə panel brauzerdə açıldı.\n\n"
                "Proqramı bağlamaq üçün OK basın.")
    return 0


def windowtest() -> int:
    """CI: pəncərə həqiqətən açılır və panelin skripti işləyirmi?"""
    if not has_webview2():
        return 3
    import webview
    srv = make_server(0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    ok = []
    w = webview.create_window(TITLE, f"http://127.0.0.1:{srv.server_address[1]}/")

    def check():
        try:
            if w.events.loaded.wait(40):
                ok.append(w.evaluate_js("typeof showSms === 'function' && document.title") == TITLE)
        finally:
            w.destroy()
    webview.start(check, gui="edgechromium")
    return 0 if ok == [True] else 4

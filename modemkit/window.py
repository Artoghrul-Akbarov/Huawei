"""Paneli ayrıca proqram pəncərəsində göstərir (Windows WebView2). Brauzer lazım deyil."""
from __future__ import annotations
import json
import sys
import threading
import time
import urllib.request
import webbrowser
from . import autostart, server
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


def ask_existing(port: int) -> bool:
    """Açıq nüsxədən pəncərəsini göstərməsini istə (saatın yanında gizli ola bilər)."""
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.AllowSetForegroundWindow(-1)
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/window/show", data=b"{}",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=5) as r:
            return bool(json.load(r).get("ok"))
    except (OSError, ValueError):
        return False


def shutting_down() -> bool:
    """Windows sönürsə, X-dəki kimi gizlənmək olmaz: sönməyə mane olar."""
    if sys.platform != "win32":
        return False
    import ctypes
    return bool(ctypes.windll.user32.GetSystemMetrics(0x2000))


def picture():
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((2, 2, 61, 61), 14, fill=(47, 107, 255, 255))
    for i in range(4):
        d.rounded_rectangle((13 + i * 10, 42 - i * 9, 19 + i * 10, 50), 2, fill="white")
    return im


class App:
    """Pəncərə + saatın yanındakı ikon. X yalnız gizlədir, "Çıxış" bağlayır."""
    def __init__(self, url: str, hidden: bool = False):
        import webview
        self.quitting, self.told, self.icon, self.hidden = False, False, None, hidden
        self.win = webview.create_window(TITLE, url, width=400, height=820, min_size=(340, 600), hidden=hidden,
                                         background_color="#0b1220", text_select=True)
        self.win.events.closing += self.closing

    def tray(self) -> None:
        import pystray
        item = pystray.MenuItem
        self.icon = pystray.Icon("HuaweiModem", picture(), TITLE, pystray.Menu(
            item("Aç", lambda: self.show(), default=True),
            item("Windows ilə başlasın", lambda: self.toggle(),
                 checked=lambda _: autostart.state()["autostart"], enabled=autostart.supported()),
            pystray.Menu.SEPARATOR,
            item("Çıxış", lambda: self.quit())))
        self.icon.run_detached()

    def toggle(self) -> None:
        autostart.set_on(not autostart.state()["autostart"])

    def closing(self):
        if self.quitting or not self.icon or shutting_down():
            return True
        # pəncərə axını bu cavabı gözləyir; gizlətmə ayrıca axında olmalıdır
        threading.Timer(0.05, self.hide).start()
        return False

    def hide(self) -> None:
        self.win.hide()
        self.hidden = True
        if not self.told:
            self.told = True
            try:
                self.icon.notify("Proqram burada işləməyə davam edir. Bağlamaq üçün ikona sağ klik → Çıxış.", TITLE)
            except Exception:
                pass

    def show(self) -> None:
        self.win.show()
        self.win.restore()
        self.hidden = False

    def toast(self, text: str) -> None:
        """Pəncərə gizlidirsə, Windows bildirişi göstər."""
        if self.icon and self.hidden:
            self.icon.notify(text, TITLE)

    def quit(self) -> None:
        self.quitting = True
        if self.icon:
            self.icon.stop()
        self.win.destroy()


def run(port: int = 8700, hidden: bool = False) -> int:
    try:
        srv = make_server(port)
    except OSError:
        if not hidden and not ask_existing(port) and not focus_existing():
            message("Proqramın köhnə nüsxəsi hələ açıqdır. Onu bağlayıb yenidən açın.")
        return 1
    try:
        autostart.refresh()
    except OSError:
        pass
    MGR.watch()
    MON.start()
    BOT.load()
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    if has_webview2():
        import webview
        app = App(url, hidden)
        try:
            app.tray()
        except Exception:                      # ikon alınmasa, pəncərə görünsün və X adi qaydada bağlasın
            app.icon = None
            app.win.hidden = False
        server.SHOW, server.TOAST = app.show, app.toast
        webview.start(gui="edgechromium")      # "Çıxış" basılana qədər gözləyir
    else:
        webbrowser.open(url)
        message("Bu kompüterdə Microsoft WebView2 yoxdur, ona görə panel brauzerdə açıldı.\n\n"
                "Proqramı bağlamaq üçün OK basın.")
    return 0


def windowtest() -> int:
    """CI: pəncərə açılır, X gizlədir, ikon işləyir, yenidən açılır, çıxış bağlayır; avtomatik başlama seçimi."""
    if not has_webview2():
        return 3
    import ctypes
    import webview
    u = ctypes.windll.user32
    u.FindWindowW.restype = ctypes.c_void_p
    u.IsWindowVisible.argtypes = [ctypes.c_void_p]
    u.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
    srv = make_server(0)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    app, bad = App(f"http://127.0.0.1:{port}/"), [10]
    app.tray()
    server.SHOW = app.show

    def visible(want: bool) -> bool:
        for _ in range(50):
            h = u.FindWindowW(None, TITLE)
            if h and bool(u.IsWindowVisible(h)) == want:
                return True
            time.sleep(0.2)
        return False

    def check():
        try:
            app.win.events.loaded.wait(40)
            if app.win.evaluate_js("typeof openApp === 'function' && document.title") != TITLE:
                bad[0] = 4
            elif not visible(True):
                bad[0] = 5
            else:
                u.PostMessageW(u.FindWindowW(None, TITLE), 0x10, None, None)      # X basılması
                if not visible(False):
                    bad[0] = 6
                elif not ask_existing(port) or not visible(True):
                    bad[0] = 7
                elif not autostart.set_on(True)["autostart"] or autostart.set_on(False)["autostart"]:
                    bad[0] = 8
                else:
                    bad[0] = 0
        except Exception:
            bad[0] = 9
        finally:
            app.quit()
    webview.start(check, gui="edgechromium")
    return bad[0]

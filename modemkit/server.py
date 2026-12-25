"""Yerli server: 127.0.0.1-də kiçik HTTP server + JSON API + brauzer paneli.

Veb panel də, Telegram bot da (modemkit/telegram.py) EYNI `Manager`-dən
istifadə edir — ona görə botu sonra əlavə etmək asandır: bütün funksiyalar
artıq bu API-dədir.
"""
from __future__ import annotations
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse
from .device import Manager, ports
from . import autostart, connection, debuglog, drivers, modeswitch, extras, messaging, stk, voice
from .monitor import Monitor, sms_time
from .page import PAGE
from .store import Store, sms_id
from .telegram import CONFIG, Service

MGR = Manager()   # bütün proqram üçün bir modem
BOT = Service(MGR)
SHOW = None       # pəncərəni göstərən funksiya (window.py verir)
STORE = Store(CONFIG.parent / "phone.json")
TOAST = None      # Windows bildirişi (window.py verir)


def _notify(kind: str, text: str) -> None:
    BOT.notify(kind, text)
    try:                                  # telefon kimi: zəng gələndə pəncərə açılır
        if kind == "call" and SHOW:
            SHOW()
        elif TOAST:
            TOAST("Yeni mesaj: " + text[2:].split(" (")[0].strip() if kind == "sms" else text)
    except Exception:
        pass


def _on_call(state: dict) -> None:
    if STORE.track(state):
        voice.BRIDGE.stop()               # qarşı tərəf bitirsə də, mikrofon bağlanır


def _call(state: dict) -> dict:
    _on_call(state)
    return {**state, "seconds": STORE.seconds(), "audio": voice.BRIDGE.status()}


def _inbox(items: list[dict]) -> list[dict]:
    return [{**s, "id": sms_id(s), "ts": sms_time(s["time"])} for s in items]


MON = Monitor(MGR, _notify, CONFIG.parent / "seen.json", _on_call)
READS = {"/api/ports", "/api/link", "/api/status", "/api/sms", "/api/net", "/api/bot",
         "/api/radio", "/api/contacts", "/api/forward", "/api/settings", "/api/call", "/api/voice", "/api/phone", "/api/composition"}   # qalan hər şey yalnız POST

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, body: bytes, ctype: str, code: int = 200):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, code=200):
        self._send(json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8", code)

    def _ok(self, data):
        self._json({"ok": True, "data": data})

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def _route(self, path, body):
        if path == "/api/ports":
            return ports()
        if path == "/api/link":
            return {**MGR.link(), **MON.state(), "rev": STORE.rev, "live": STORE.live and STORE.live["dir"]}
        if path == "/api/connect":
            return MGR.connect(body.get("target", "auto"))
        if path == "/api/to-com":
            return MGR.to_com()
        if path == "/api/status":
            return MGR.run(lambda m: m.snapshot())
        if path == "/api/composition":
            return MGR.run(extras.composition)
        if path == "/api/sms":
            return _inbox(MGR.run(lambda m: m.read_sms()))
        if path == "/api/sms/send":
            number, parts = body.get("number", ""), messaging.split_text(body.get("text", "").strip())
            if not parts:
                raise ValueError("Mesaj boşdur")
            for part in parts:            # göndərilən hissə jurnala düşür, sonrakı alınmasa da
                MGR.run(lambda m: m.send_sms(number, part))
                STORE.add_sent(number, part)
            return "ok"
        if path == "/api/sms/delete":
            r = MGR.run(lambda m: m.delete_sms(body.get("messages")))
            return {**r, "messages": _inbox(r["messages"])}
        if path == "/api/ussd":
            return MGR.run(lambda m: {"text": m.ussd(body.get("code", "")),
                                      "more": getattr(getattr(m, "m", None), "ussd_more", False)})
        if path == "/api/ussd/cancel":
            return MGR.run(lambda m: messaging.ussd_cancel(m.m) if m.kind == "COM" else None) or "ok"
        if path == "/api/driver/switch":
            return modeswitch.elevate()
        if path == "/api/driver/install":
            return drivers.install()
        if path == "/api/debug":
            if "on" in body:
                debuglog.set_on(body["on"])
            return debuglog.status()
        if path == "/api/debug/save":
            return debuglog.save()
        if path == "/api/phone":
            return STORE.data()
        if path == "/api/phone/read":
            STORE.mark_read(body.get("ids"))
            return "ok"
        if path == "/api/phone/delete":
            return STORE.delete(body.get("calls"), body.get("sent"))
        if path == "/api/phone/ui":
            return STORE.set_ui(body)
        if path == "/api/at":
            return MGR.run(lambda m: m.at(body.get("cmd", "")))
        if path == "/api/unlock":
            return MGR.run(lambda m: m.unlock(body.get("code", "")))
        if path == "/api/apn":
            return MGR.run(lambda m: connection.set_apn(m, body.get("apn", "")) or "ok")
        if path == "/api/settings":
            return autostart.state()
        if path == "/api/settings/autostart":
            return autostart.set_on(bool(body.get("on")))
        if path == "/api/window/show":
            if not SHOW:
                raise RuntimeError("Pəncərə yoxdur")
            SHOW()
            return "ok"
        if path == "/api/radio":
            return MGR.run(extras.radio)
        if path == "/api/radio/mode":
            return MGR.run(lambda m: extras.set_mode(m, body.get("mode", "")))
        if path == "/api/traffic/clear":
            return MGR.run(extras.clear_traffic)
        if path == "/api/contacts":
            return MGR.run(extras.contacts)
        if path == "/api/contacts/add":
            return MGR.run(lambda m: extras.add_contact(m, body.get("name", ""), body.get("number", "")))
        if path == "/api/contacts/delete":
            return MGR.run(lambda m: extras.delete_contact(m, body.get("item")))
        if path == "/api/call":
            return _call(MGR.run(extras.call_state))
        if path == "/api/call/dial":
            s = MGR.run(lambda m: extras.dial(m, body.get("number", "")))
            voice.BRIDGE.start(getattr(MGR.modem, "port", ""))
            return _call(s)
        if path == "/api/call/answer":
            s = MGR.run(extras.answer_call)
            voice.BRIDGE.start(getattr(MGR.modem, "port", ""))
            return _call(s)
        if path in ("/api/call/hangup", "/api/call/reject"):
            STORE.ended()
            s = MGR.run(extras.hangup)
            voice.BRIDGE.stop()
            return _call(s)
        if path == "/api/call/dtmf":
            return MGR.run(lambda m: extras.dtmf(m, body.get("digit", "")))
        if path == "/api/call/mute":
            voice.BRIDGE.muted = bool(body.get("on"))
            return voice.BRIDGE.status()
        if path == "/api/voice":
            return voice.BRIDGE.status()
        if path == "/api/voice/port":
            return voice.BRIDGE.set_port(body.get("port", ""))
        if path == "/api/forward":
            return MGR.run(extras.forwarding)
        if path == "/api/forward/set":
            return MGR.run(lambda m: extras.set_forwarding(m, body.get("reason"), body.get("number", "")))
        if path == "/api/stk/open":
            return MGR.run(stk.open_menu)
        if path == "/api/stk/surface":
            return MGR.run(stk.surface)
        if path == "/api/stk/next":
            return MGR.run(stk.pending)
        if path == "/api/stk/answer":
            return MGR.run(lambda m: stk.answer(m, body.get("cmd"), body.get("idx"), body.get("action", ""), body.get("data", "")))
        if path == "/api/stk/close":
            return MGR.run(stk.close_menu)
        if path == "/api/stk/diag":
            return MGR.run(stk.diag)
        if path == "/api/bot/options":
            return BOT.set_options(body.get("notify"), body.get("mask"))
        if path == "/api/bot":
            return BOT.status()
        if path == "/api/bot/start":
            return BOT.start(body.get("token", ""), body.get("allowed", ""))
        if path == "/api/bot/remove":
            return BOT.remove()
        if path == "/api/net":
            ps = MGR.run(lambda m: connection.packet_status(m))
            return {**ps, "connections": connection.dialups()}
        if path == "/api/net/connect":
            return connection.connect(body.get("name", ""))
        if path == "/api/net/disconnect":
            return connection.disconnect(body.get("name", ""))
        return None

    def _trusted(self) -> bool:
        """Başqa saytlar brauzer vasitəsilə modemə əmr göndərə bilməsin."""
        host = self.headers.get("Host", "")
        origin = self.headers.get("Origin")
        port = self.server.server_address[1]
        return host in (f"127.0.0.1:{port}", f"localhost:{port}") and origin in (None, f"http://{host}")

    def _api(self, path, body):
        try:
            body = body()
            if debuglog.on and path not in ("/api/link", "/api/call", "/api/phone", "/api/snapshot") and not path.startswith("/api/debug"):
                extra = {k: body.get(k) for k in ("cmd", "idx", "action")} if path == "/api/stk/answer" else ""
                debuglog.add("UI", f"{path} {extra}".strip())
            data = self._route(path, body)
            self._json({"ok": False, "error": "tapılmadı"}, 404) if data is None else self._ok(data)
        except Exception as e:
            debuglog.add("!!", debuglog.mask_values(f"{path}: {e}"))
            self._json({"ok": False, "error": str(e)})

    def do_GET(self):
        path = urlparse(self.path).path
        if not self._trusted():
            return self._json({"ok": False, "error": "icazə yoxdur"}, 403)
        if path in ("/", "/index.html"):
            return self._send(PAGE.encode(), "text/html; charset=utf-8")
        if path not in READS:
            return self._json({"ok": False, "error": "tapılmadı"}, 404)
        self._api(path, dict)

    def do_POST(self):
        if not self._trusted() or not self.headers.get("Content-Type", "").startswith("application/json"):
            return self._json({"ok": False, "error": "icazə yoxdur"}, 403)
        self._api(urlparse(self.path).path, self._body)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = sys.platform != "win32"   # Windows-da iki nüsxə eyni portu paylaşmasın


def make_server(port: int = 8700) -> Server:
    return Server(("127.0.0.1", port), Handler)


def serve(port: int = 8700, open_browser: bool = True) -> None:
    import webbrowser
    if sys.stdout:
        sys.stdout.reconfigure(errors="replace")
    url = f"http://127.0.0.1:{port}/"
    try:
        srv = make_server(port)
    except OSError:
        print("Proqram artıq açıqdır, panel brauzerdə göstərilir.")
        webbrowser.open(url)
        return
    MGR.watch()
    MON.start()
    BOT.load()
    print(f"Modem paneli: {url}  (bağlamaq üçün bu pəncərəni qapadın)")
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass

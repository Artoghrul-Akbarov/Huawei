"""COM modem (device.py) və server (JSON API) sınağı — saxta cihazla."""
import json
import threading
import types
import urllib.error
import urllib.request
import pytest
from modemkit import engine, device, connection, server


class Fake:
    """AT^CARDLOCK= uğurlu olanda modem 'açıq' olur."""
    def __init__(self, *a, **k):
        self.buf, self.locked = b"", True
    in_waiting = property(lambda s: len(s.buf))
    def read(self, n=1):
        r, self.buf = self.buf[:n], self.buf[n:]; return r
    def reset_input_buffer(self): self.buf = b""
    def close(self): pass
    def write(self, b):
        c = b.decode().strip("\r")
        R = {"AT+CGMI": "huawei", "AT+CGMM": "E3531", "AT+CGMR": "21.318.35.00.00",
             "AT+CGSN": "123456789012345", "AT^HWVER": '^HWVER:"CH1E3531SM"',
             "AT+CSQ": "+CSQ: 20,99", "AT+CPIN?": "+CPIN: READY", "AT+CREG?": "+CREG: 0,1",
             "AT+COPS?": '+COPS: 0,0,"Azercell"', "AT+CGDCONT?": '+CGDCONT: 1,"IP","internet"',
             "AT+CGATT?": "+CGATT: 1", "AT+CGACT?": "+CGACT: 1,1"}
        if c == "AT^CARDLOCK?":
            out = f"^CARDLOCK: {'1' if self.locked else '2'},10,0\r\n\r\nOK"
        elif c.startswith('AT^CARDLOCK="'):
            self.locked = False; out = "OK"
        elif c.startswith("AT+CMGL"): out = "OK"
        elif c in R: out = R[c] + "\r\n\r\nOK"; self.buf += ("\r\n" + out + "\r\n").encode(); return
        elif c in ("AT", "ATE0", "AT^CURC=0", "AT+COPS=3,0", "AT+CMGF=1", 'AT+CSCS="UCS2"'): out = "OK"
        else: out = "ERROR"
        self.buf += ("\r\n" + out + "\r\n").encode()


def fake_ports(*a, **k):
    p = types.SimpleNamespace(device="COM18", description="FC - PC UI Interface (COM18)", vid=0x12D1)
    return [p]


@pytest.fixture
def patched(monkeypatch):
    monkeypatch.setattr(engine.serial, "Serial", Fake)
    monkeypatch.setattr(device.serial.tools.list_ports, "comports", fake_ports)
    monkeypatch.setattr(connection, "dialups", lambda: [])


def test_serial_modem(patched):
    m = device.SerialModem("COM18")
    snap = m.snapshot()
    assert snap["model"] == "E3531" and snap["imei"] == "123456789012345"
    assert snap["operator"] == "Azercell" and snap["locked"] is True
    assert snap["hardware"] == "CH1E3531SM"


def test_at_guard(patched):
    m = device.SerialModem("COM18")
    assert "OK" in m.at("ATI") or m.at("ATI")        # oxuma əmri keçir
    assert m.at("AT^CARDLOCK?")                        # oxuma keçir
    for bad in ("AT^NVWR=1", 'AT^CARDLOCK="12"', "AT+CLCK=x", "salam"):
        with pytest.raises(ValueError):
            m.at(bad)


def test_unlock(patched):
    m = device.SerialModem("COM18")
    with pytest.raises(ValueError):
        m.unlock("12")                                # qısa kod
    r = m.unlock("12345678")
    assert r["ok"] is True and "AÇIQ" in r["text"]


def test_manager_autodetect(patched):
    mgr = device.Manager()
    snap = mgr.connect("auto")
    assert snap["model"] == "E3531"
    assert mgr.run(lambda d: d.status())["sim"] == "SIM hazırdır"


def test_server_api(patched, monkeypatch):
    monkeypatch.setattr(server, "MGR", device.Manager())
    srv = server.make_server(0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    def call(path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(base + path, data=data,
                                     headers={"Content-Type": "application/json"})
        return json.load(urllib.request.urlopen(req, timeout=5))

    assert b"Modem Paneli" in urllib.request.urlopen(base + "/").read()
    assert call("/api/ports")["data"][0]["id"] == "COM18"
    assert call("/api/connect", {"target": "auto"})["data"]["model"] == "E3531"
    assert call("/api/status")["data"]["operator"] == "Azercell"
    assert call("/api/ussd", {"code": "*100#"})["ok"] is False   # fake USSD yoxdur -> xəta, amma API işləyir
    r = call("/api/at", {"cmd": "AT^NVWR=1"})
    assert r["ok"] is False and "bağlı" in r["error"]
    assert call("/api/unlock", {"code": "12345678"})["data"]["ok"] is True
    assert call("/api/net")["data"] == {"attached": True, "active": True, "apn": "internet", "connections": []}
    # kənar sayt, saxta Host, JSON olmayan sorğu və GET ilə əmr rədd olunur
    J = {"Content-Type": "application/json"}
    for path, body, h in [("/api/at", b"{}", {**J, "Origin": "http://evil.example"}),
                          ("/api/at", b"{}", {**J, "Host": "evil.example"}),
                          ("/api/at", b"{}", {"Content-Type": "text/plain"}),
                          ("/api/unlock", None, {})]:
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(urllib.request.Request(base + path, data=body, headers=h), timeout=5)
    srv.shutdown()


def test_bot(patched, monkeypatch, tmp_path):
    import time
    from modemkit import telegram
    monkeypatch.setattr(telegram, "CONFIG", tmp_path / "x" / "bot.json")
    tok, mgr = "123:" + "a" * 30, device.Manager()
    for bad in [("yox", "1"), (tok, ""), (tok, "@ad")]:
        with pytest.raises(ValueError):
            telegram.Service(mgr).start(*bad)
    bot, sent = telegram.Bot(tok, {"1"}, mgr), []
    def msg(i, chat, text, age=0):
        return {"update_id": i, "message": {"chat": {"id": chat}, "text": text, "date": time.time() - age}}
    def call(method, **p):
        if method == "sendMessage":
            return sent.append((p["chat_id"], p["text"])) or {}
        bot.stop.set()
        return {"result": [msg(1, 2, "/status"), msg(2, 1, "/status", 999), msg(3, 1, "/status"),
                           msg(4, 1, "/at AT^NVWR=1")]}
    monkeypatch.setattr(bot, "_call", call)
    bot.run()
    assert [c for c, _ in sent] == ["1", "1"]
    assert "E3531" in sent[0][1] and "bağlıdır" in sent[1][1]


def test_dialups(monkeypatch, tmp_path):
    d = tmp_path / "Microsoft/Network/Connections/Pbk"
    d.mkdir(parents=True)
    (d / "rasphone.pbk").write_text("[Modem Az]\nEncoding=1\n\n[VPN]\n", "utf-8")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.delenv("PROGRAMDATA", raising=False)
    assert connection.dialups() == ["Modem Az", "VPN"]
    with pytest.raises(RuntimeError):
        connection.connect("/disconnect")


def test_at_many(patched, monkeypatch):
    m = device.SerialModem("COM18")
    sent, real = [], m.m.send
    monkeypatch.setattr(m.m, "send", lambda c, t=3: sent.append(c) or real(c, t))
    want = ["AT+CPIN?", "AT^HWVER", "AT^CARDLOCK?"]
    for sep in (" ", "\n", "\r\n"):
        sent.clear()
        r = m.at(sep.join(want))
        assert sent == want and "> AT+CPIN?\n+CPIN: READY\nOK" in r
    sent.clear()
    for bad in ('AT+CPIN? AT^CARDLOCK="12345678"', "AT+CPIN?\nAT+CPIN=1234", "AT+CSQ\nsalam",
                "\n".join(["AT"] * 11), "", "AT+CPIN?;+CLCK=1"):
        with pytest.raises(ValueError):
            m.at(bad)
    assert sent == []                                  # biri bağlıdırsa, heç biri getmir
    assert device.split_commands('AT+X="a AT+Y" AT+Z') == ['AT+X="a AT+Y"', "AT+Z"]


@pytest.mark.parametrize("reply,text,hint", [
    ("+CME ERROR: 13", "SIM oxunmur (kod 13)", "kontakt"), ("+CME ERROR: 10", "SIM taxılmayıb (kod 10)", "taxın"),
    ("+CME ERROR: SIM not inserted", "SIM taxılmayıb", "taxın"), ("+CME ERROR: 14", "SIM hazırlanır (kod 14)", "gözlə"),
    ("ERROR", "SIM oxunmur", "adapter"), ("+CPIN: SIM PIN\n\nOK", "PIN kodu istəyir", "PIN"),
    ("+CPIN: SIM PUK\n\nOK", "PUK kodu istəyir", "operator"), ("+CPIN: PH-NET PIN\n\nOK", "Operator kilidi", "Unlock"),
    ("+CPIN: READY\n\nOK", "SIM hazırdır", ""), ("", "SIM vəziyyəti naməlum", "yenidən")])
def test_sim_reason(reply, text, hint):
    from modemkit import info
    r = info.sim_info(types.SimpleNamespace(send=lambda c: reply))
    assert r["text"] == text and (hint in r["hint"] if hint else r["hint"] == "")


def test_open_lock_text():
    from modemkit import info
    f = lambda v: info.lock_status(types.SimpleNamespace(value=lambda c: v))["text"]
    assert f("^CARDLOCK: 2,0,0") == "AÇIQ"
    assert "qalan cəhd: 7" in f("^CARDLOCK: 1,7,0")


class Box(Fake):
    """SMS yaddaşı olan modem. stuck: silinməyən yer."""
    def __init__(self, *a, **k):
        super().__init__()
        self.box, self.stuck = {i: f"mesaj {i}" for i in (0, 1, 4)}, None
    def write(self, b):
        from modemkit.messaging import enc
        c = b.decode().strip("\r")
        if c.startswith("AT+CMGL"):
            out = "".join(f'+CMGL: {i},"REC READ","{enc("Bank")}",,"26/12/23,10:0{i}:00+16"\r\n{enc(t)}\r\n'
                          for i, t in self.box.items()) + "\r\nOK"
        elif c.startswith("AT+CMGD="):
            i = int(c[8:])
            out = "ERROR" if i == self.stuck else "OK"
            if out == "OK": self.box.pop(i, None)
        else:
            return super().write(b)
        self.buf += ("\r\n" + out + "\r\n").encode()


def test_delete_sms(patched, monkeypatch):
    monkeypatch.setattr(engine.serial, "Serial", Box)
    m = device.SerialModem("COM18")
    box, shown = m.m.ser, m.read_sms()
    r = m.delete_sms([shown[1]])
    assert r["failed"] == 0 and [s["index"] for s in r["messages"]] == [0, 4] and list(box.box) == [0, 4]
    # siyahı köhnədir: 1-ci yerə yeni SMS gəlib. O silinməməlidir
    box.box[1], box.stuck = "yeni kod", 4
    r = m.delete_sms(shown)
    assert r["failed"] == 1 and box.box == {4: "mesaj 4", 1: "yeni kod"}
    for bad in (None, [], "x", [1]):
        with pytest.raises(ValueError):
            m.delete_sms(bad)


def test_delete_sms_hilink():
    h = device.HiLinkModem.__new__(device.HiLinkModem)
    box, calls = [{"index": "40001", "sender": "A", "time": "t", "text": "x"}], []
    h.read_sms = lambda: list(box)
    h.post = lambda p, b: calls.append((p, b)) or box.clear()
    assert h.delete_sms(list(box)) == {"failed": 0, "messages": []}
    assert calls == [("/api/sms/delete-sms", "<Index>40001</Index>")]


def test_window(patched, monkeypatch):
    import sys
    from modemkit import window
    log, web = [], types.ModuleType("webview")
    class Win:
        events = types.SimpleNamespace(closing=type("E", (list,), {"__iadd__": lambda s, f: s.append(f) or s})())
        hide = lambda s: log.append("gizli"); show = restore = lambda s: log.append("göstər")
        destroy = lambda s: log.append("bağla")
    web.create_window = lambda title, url, **k: log.append(urllib.request.urlopen(url).status) or Win()
    monkeypatch.setattr(window.App, "tray", lambda s: setattr(s, "icon", types.SimpleNamespace(
        notify=lambda *a: None, stop=lambda: None)))
    monkeypatch.setattr(server, "SHOW", None)
    web.start = lambda **k: log.append(k["gui"])
    monkeypatch.setitem(sys.modules, "webview", web)
    monkeypatch.setattr(window.BOT, "load", lambda: None)
    monkeypatch.setattr(window.MGR, "watch", lambda: None)
    monkeypatch.setattr(window.MON, "start", lambda: None)
    monkeypatch.setattr(window, "message", log.append)
    monkeypatch.setattr(window.webbrowser, "open", lambda u: log.append("brauzer"))
    monkeypatch.setattr(window, "has_webview2", lambda: True)
    assert window.run(0) == 0 and log == [200, "edgechromium"]
    app = window.App("http://127.0.0.1:%d/" % (lambda s: (threading.Thread(target=s.serve_forever, daemon=True).start(),
                                                          s.server_address[1])[1])(srv := server.make_server(0)))
    app.tray(); log.clear()
    monkeypatch.setattr(window.threading, "Timer", lambda t, f: types.SimpleNamespace(start=f))
    assert app.closing() is False and log == ["gizli"]             # X yalnız gizlədir
    server.SHOW = None
    assert not window.ask_existing(srv.server_address[1])
    server.SHOW = app.show
    assert window.ask_existing(srv.server_address[1]) and "göstər" in log
    monkeypatch.setattr(window, "shutting_down", lambda: True)
    assert app.closing() is True                                   # Windows sönərkən mane olmur
    monkeypatch.setattr(window, "shutting_down", lambda: False)
    app.quit(); assert app.closing() is True and log[-1] == "bağla"
    srv.shutdown()
    log.clear()
    monkeypatch.setattr(window, "has_webview2", lambda: False)
    assert window.run(0) == 0 and log[0] == "brauzer" and "WebView2" in log[1]
    log.clear()
    monkeypatch.setattr(window, "focus_existing", lambda: False)
    monkeypatch.setattr(window, "ask_existing", lambda p: False)
    monkeypatch.setattr(window, "make_server", lambda p: (_ for _ in ()).throw(OSError()))
    assert window.run(1) == 1 and "köhnə" in log[0]


def test_auto_connect(patched, monkeypatch):
    plugged, mgr = [], device.Manager()
    monkeypatch.setattr(device.serial.tools.list_ports, "comports", lambda: list(plugged))
    def no_hilink(*a, **k): raise RuntimeError("yox")
    monkeypatch.setattr(device, "HiLinkModem", type("H", (), {"__init__": no_hilink}))
    mgr.tick()
    assert mgr.link() == {"connected": False, "seq": 0, "snapshot": None, "note": ""}
    plugged += fake_ports()
    mgr.tick()                                         # modem taxıldı -> özü qoşulur
    assert mgr.link()["connected"] and mgr.link()["snapshot"]["model"] == "E3531"
    first = mgr.modem
    mgr.tick()
    assert mgr.modem is first and mgr.seq == 1         # qoşuludursa toxunmur
    plugged.clear()
    mgr.tick(); assert mgr.modem is first              # bir anlıq itmə sayılmır
    mgr.tick(); assert not mgr.link()["connected"] and mgr.seq == 2
    plugged += fake_ports()
    mgr.tick(); assert mgr.link()["connected"] and mgr.seq == 3
    # port başqa proqramdadırsa, səbəb göstərilir və axtarış davam edir
    mgr._drop()
    def busy(*a, **k): raise OSError("Access is denied")
    monkeypatch.setattr(engine.serial, "Serial", busy)
    mgr.tick(); assert "məşğuldur" in mgr.link()["note"]
    monkeypatch.setattr(engine.serial, "Serial", Fake)
    mgr.tick(); assert mgr.link()["connected"] and mgr.link()["note"] == ""


def test_failed_open_closes_port(patched, monkeypatch):
    closed = []
    class Bad(Fake):
        def close(self): closed.append(1)
    monkeypatch.setattr(engine.serial, "Serial", Bad)
    monkeypatch.setattr(device.SerialModem, "snapshot", lambda s: (_ for _ in ()).throw(OSError("yox")))
    with pytest.raises(OSError):
        device._open_serial("COM18")
    assert closed


def test_balance_code(patched, monkeypatch):
    from modemkit import info, telegram
    assert info.balance("AZERCELL GSM")["code"] == "*111*1*7#" and info.balance("Nar")["code"] == "*100#"
    mgr, sent = device.Manager(), []
    assert mgr.connect("auto")["balance"]["code"] == "*111*1*7#"
    monkeypatch.setattr(device.SerialModem, "ussd", lambda s, c: sent.append(c) or "ok")
    bot = telegram.Bot("123:" + "a" * 30, {"1"}, mgr)
    bot.handle("1", "/balans"); bot.handle("1", "/ussd *100*#")
    assert sent == ["*111*1*7#", "*100*#"]


def test_autostart(monkeypatch):
    import sys
    from modemkit import autostart
    reg = {}
    class Key:
        def __enter__(s): return s
        def __exit__(s, *a): pass
    def query(k, n):
        if n not in reg: raise FileNotFoundError()
        return (reg[n], 1)
    monkeypatch.setitem(sys.modules, "winreg", types.SimpleNamespace(
        HKEY_CURRENT_USER=1, REG_SZ=1, OpenKey=lambda *a: Key(), CreateKey=lambda *a: Key(), QueryValueEx=query,
        SetValueEx=lambda k, n, r, t, v: reg.__setitem__(n, v), DeleteValue=lambda k, n: reg.pop(n)))
    monkeypatch.setattr(autostart, "supported", lambda: True)
    autostart.refresh(); assert reg == {} and not autostart.state()["autostart"]     # seçilməyibsə, yazılmır
    assert autostart.set_on(True)["autostart"] and reg["HuaweiModem"].endswith('" --tray')
    reg["HuaweiModem"] = "köhnə.exe"; autostart.refresh(); assert reg["HuaweiModem"] == autostart.command()
    assert not autostart.set_on(False)["autostart"] and reg == {}
    autostart.set_on(False)


@pytest.mark.parametrize("name, current, sent", [
    ("USB Serial Device (COM10)", "0", ["AT^PORTSEL=1"]),      # Microsoft drayveri: modem portu
    ("FC - PC UI Interface (COM18)", "1", ["AT^PORTSEL=0"]),   # əsas kompüterə qayıdanda geri
    ("FC - PC UI Interface (COM18)", "0", []),
    ("USB Serial Device (COM10)", "", []),                     # modem əmri tanımır: toxunma
])
def test_reports_follow_the_port(monkeypatch, name, current, sent):
    out = []
    class M:
        def value(self, c): return f"^PORTSEL: {current}" if current else ""
        def ok(self, c): out.append(c); return True
    monkeypatch.setattr(device, "ports", lambda: [{"id": "COM1", "name": name, "huawei": True}])
    modem = device.SerialModem.__new__(device.SerialModem)
    modem.port, modem.m = "COM1", M()
    modem._route_reports()
    assert out == sent

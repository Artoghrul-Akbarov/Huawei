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

    assert b"MODEM" in urllib.request.urlopen(base + "/").read()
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

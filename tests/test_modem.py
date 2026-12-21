"""Saxta modemlə sınaq (real cihaz lazım deyil)."""
import pytest
from modemkit import engine, info, messaging as ms


class FakeSerial:
    def __init__(self, *a, **k):
        self.buf, self.sent = b"", []
    in_waiting = property(lambda s: len(s.buf))
    def read(self, n=1):
        r, self.buf = self.buf[:n], self.buf[n:]
        return r
    def reset_input_buffer(self): self.buf = b""
    def close(self): pass
    def write(self, b):
        c = b.decode().strip("\r")
        self.sent.append(c)
        R = {"AT+CGMI": "huawei", "AT+CGMM": "E3531", "AT+CGMR": "21.318.35.00.00",
             "AT+CGSN": "123456789012345", "AT+CSQ": "^RSSI: 20\r\n+CSQ: 20,99",
             "AT+CPIN?": "+CPIN: READY", "AT+CREG?": "+CREG: 0,1", "AT^CARDLOCK?": "^CARDLOCK: 1,10,0"}
        if c.endswith("\x1a"): out = "+CMGS: 5\r\n\r\nOK"
        elif c.startswith("AT+CMGS"): self.buf += b"\r\n> "; return
        elif c.startswith("AT+CMGL"):
            out = f'+CMGL: 0,"REC READ","{ms.enc("+99450")}",,"26/12/21,10:00:00+16"\r\n{ms.enc("Salam, ƏƏ 12")}\r\n\r\nOK'
        elif c.startswith("AT+CUSD"):
            out = f'OK\r\n\r\n+CUSD: 0,"{ms.enc("Balans: 5 azn")}",72'
        elif c in R: out = R[c] + "\r\n\r\nOK"
        elif c in ("AT", "AT+CMGF=1", 'AT+CSCS="UCS2"', 'AT+CSCS="GSM"', "AT+CSMP=17,167,0,8"): out = "OK"
        else: out = "ERROR"
        self.buf += ("\r\n" + out + "\r\n").encode()


@pytest.fixture
def m(monkeypatch):
    monkeypatch.setattr(engine.serial, "Serial", FakeSerial)
    return engine.ATModem("X")


def test_report(m):
    r = info.report(m)
    for s in ("huawei", "E3531", "123456789012345", "SIM hazırdır", "-73 dBm", "qalan cəhd: 10"):
        assert s in r


def test_rssi_not_in_value(m):
    # ^RSSI kimi kənar bildiriş +CSQ cavabını çaşdırmamalıdır
    assert m.value("AT+CSQ") == "+CSQ: 20,99"


def test_errors(m):
    assert m.value("AT+NOPE") == "" and not m.ok("AT+NOPE")


def test_sms(m):
    s = ms.read_sms(m)
    assert s[0]["sender"] == "+99450" and s[0]["text"] == "Salam, ƏƏ 12"
    ms.send_sms(m, "+994501234567", "Salam ə")
    assert m.ser.sent[-1] == ms.enc("Salam ə") + "\x1a"
    with pytest.raises(ValueError):
        ms.send_sms(m, '1"\r', "x")


def test_ussd(m):
    assert ms.ussd(m, "*100#") == "Balans: 5 azn"
    assert ms.unpack7(ms.pack7("*100#")) == "*100#"

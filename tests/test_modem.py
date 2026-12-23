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


ACK_TEXT = "Sorğunuz qeydə alındı"


def follow(monkeypatch, sms=None, cusd=None, full=False, first=ACK_TEXT):
    """Əvvəl təsdiq, sonra ikinci cavab (USSD və ya SMS)."""
    class F(FakeSerial):
        lists = 0
        def write(self, b):
            c = b.decode().strip("\r")
            if c.startswith("AT+CUSD"):
                self.buf += f'\r\nOK\r\n\r\n+CUSD: 0,"{ms.enc(first)}",72\r\n'.encode()
            elif c.startswith("AT+CMGL"):
                self.lists += 1
                super().write(b)
                if self.lists == 3 and sms:
                    new = f'+CMGL: 1,"REC UNREAD","{ms.enc("Operator")}",,"26/12/23,23:20:00+16"\r\n{ms.enc(sms)}\r\n'
                    self.buf = self.buf[:-6] + new.encode() + b"\r\nOK\r\n"
                if self.lists == 2 and cusd:
                    self.buf += f'\r\n+CUSD: 0,"{ms.enc(cusd)}",72\r\n'.encode()
            elif c == "AT+CPMS?":
                n = 20 if full else 3
                self.buf += (f'\r\n+CPMS: "SM",{n},20,"SM",{n},20,"SM",{n},20\r\n\r\nOK\r\n').encode()
            else:
                super().write(b)
    monkeypatch.setattr(engine.serial, "Serial", F)
    return ms.ussd(engine.ATModem("X"), "*100#", wait=1.2, step=0.1)


def test_ussd_follow_up(monkeypatch):
    r = follow(monkeypatch, sms="Balans 7.40 AZN")
    assert r == f"{ACK_TEXT}\n\nSMS · Operator:\nBalans 7.40 AZN"       # köhnə SMS göstərilmir
    assert follow(monkeypatch, cusd="Balans 3 AZN") == f"{ACK_TEXT}\n\nBalans 3 AZN"
    assert "Mesajlar bölməsində" in follow(monkeypatch)
    assert "yaddaşı doludur" in follow(monkeypatch, full=True)
    assert follow(monkeypatch, first="Balans: 5 AZN, 10 SMS") == "Balans: 5 AZN, 10 SMS"


def test_ack():
    for t in ("Sorgunuz qeyde alindi", "SORĞUNUZ QEYDƏ ALINDI", "Müraciətiniz qəbul olundu", "Ваш запрос принят"):
        assert ms.is_ack(t)
    for t in ("Balansiniz 5.20 AZN", "Sorğu: balans 4 AZN"):
        assert not ms.is_ack(t)


def test_ussd_charged_once(monkeypatch):
    """Mətnsiz və ya səssiz cavabda kod İKİNCİ dəfə göndərilmir (sorğu ödənişli ola bilər); menyu açıq qalır."""
    def run(reply):
        class F(FakeSerial):
            def write(self, b):
                if b.startswith(b"AT+CUSD=1"):
                    self.sent.append("USSD"); self.buf += reply
                else:
                    super().write(b)
        monkeypatch.setattr(engine.serial, "Serial", F)
        x = engine.ATModem("X")
        try:
            t = ms.ussd(x, "*111*1*7#", wait=.2, step=.1, first_wait=.2)
        except RuntimeError as e:
            t = str(e)
        return t, x.ser.sent.count("USSD"), x.ussd_more
    for silent in (b"\r\nOK\r\n\r\n+CUSD: 2\r\n", b"\r\nOK\r\n"):
        t, n, more = run(silent)
        assert n == 1 and "Mesajlar" in t and not more
    assert run(b"\r\nERROR\r\n")[:2] == ("Operatordan cavab gəlmədi", 2)
    assert "dəstəkləmir" in run(b"\r\n+CUSD: 4\r\n")[0]
    t, n, more = run(f'\r\n+CUSD: 1,"{ms.enc("1 Balans")}",72\r\n'.encode())
    assert (t, n, more) == ("1 Balans", 1, True)


def test_split_text():
    t = "salam " * 40
    p = ms.split_text(t.strip())
    assert all(len(ms.enc(x)) <= 280 for x in p) and " ".join(p) == t.strip()
    assert ms.split_text("ə") == ["ə"] and ms.split_text("") == [] and len(ms.split_text("a" * 71)) == 2

"""Şəbəkə, kontaktlar, zənglər, SIM menyusu, izləmə və konsol qoruması — saxta modemlə."""
import json
import types
import time
import pytest
from modemkit import device, engine, extras, guard, monitor, stk, telegram
from modemkit.messaging import enc
from test_device import Fake, fake_ports


def x80(s): return "80" + enc(s)
def gsm(s): return s.encode().hex().upper()


class Full(Fake):
    """Bütün əlavə əmrləri bilən modem."""
    def __init__(self, *a, **k):
        super().__init__()
        self.log, self.mode, self.ucs2 = [], "2", False
        self.book = {1: ("Əli", "+994501112233")}
        self.fwd, self.call, self.sms, self.cap = {}, None, [], 10
        self.stk, self.after = 0, []

    def write(self, b):
        c = b.decode().strip("\r")
        self.log.append(c)
        out, extra = "OK", ""
        if c.startswith("AT+CSCS="): self.ucs2 = "UCS2" in c
        elif c == "AT^SYSCFG?": out = f"^SYSCFG:{self.mode},0,3FFFFFFF,1,2\r\n\r\nOK"
        elif c.startswith("AT^SYSCFG="): self.mode = c[10:].split(",")[0]
        elif c == "AT^SYSINFOEX": out = '^SYSINFOEX:2,3,0,1,,3,"WCDMA",41,"HSPA+"\r\n\r\nOK'
        elif c == "AT^HCSQ?": out = '^HCSQ:"WCDMA",48,38,51\r\n\r\nOK'
        elif c == "AT+CREG?": out = '+CREG: 2,1,"0FA0","000005E7"\r\n\r\nOK'
        elif c == "AT^DSFLOWQRY": out = "^DSFLOWQRY:0000000A,0000000000000400,0000000000100000,00000E10,0000000000000800,0000000040000000\r\n\r\nOK"
        elif c == "AT^DSFLOWCLR": pass
        elif c.startswith("AT+CPBS"): out = "ERROR" if self.ucs2 else "OK"
        elif c == "AT+CPBR=?": out = "+CPBR: (1-250),40,14\r\n\r\nOK"
        elif c.startswith("AT+CPBR="):
            out = "".join(f'+CPBR: {i},"{enc(n)}",145,"{enc(t)}"\r\n' for i, (t, n) in self.book.items()) + "\r\nOK" \
                if self.book else "+CME ERROR: 22"
        elif c.startswith("AT+CPBW=,"):
            _, n, _, t = c[8:].split(",")
            self.book[max(self.book, default=0) + 1] = (bytes.fromhex(t.strip('"')).decode("utf-16-be"), n.strip('"'))
        elif c.startswith("AT+CPBW="): self.book.pop(int(c[8:]))
        elif c == "AT+CLCC": out = (f'+CLCC: 1,1,4,0,0,"{self.call}",145\r\n\r\n' if self.call else "") + "OK"
        elif c == "AT+CHUP": self.call = None
        elif c.startswith("AT+CCFC="):
            p = c[8:].split(",")
            if p[1] == "2":
                n = self.fwd.get(p[0]); out = (f'+CCFC: 1,1,"{n}",145' if n else "+CCFC: 0,7") + "\r\n\r\nOK"
            elif p[1] == "3": self.fwd[p[0]] = p[2].strip('"')
            else: self.fwd.pop(p[0], None)
        elif c == "AT+CPMS?": out = f'+CPMS: "SM",{len(self.sms)},{self.cap},"SM",{len(self.sms)},{self.cap},"SM",{len(self.sms)},{self.cap}\r\n\r\nOK'
        elif c.startswith("AT+CMGL"):
            out = "".join(f'+CMGL: {i},"REC READ","{enc("Bank")}",,"{t}"\r\n{enc(x)}\r\n' for i, (t, x) in enumerate(self.sms)) + "\r\nOK"
        elif c == "AT^STSF?": out = f"^STSF:{self.stk}\r\n\r\nOK"
        elif c.startswith("AT^STSF="): self.stk = int(c[8])
        elif c == "AT^STGI=0,0": out = f'^STGI:0,2,"{x80("Azercell")}"\r\n^STGI:128,2,"{x80("Xidmətlər")}",0\r\n^STGI:129,2,"{gsm("Info")}",0\r\n\r\nOK'
        elif c == "AT^STGI=6,1": out = f'^STGI:0,1,"{gsm("Menyu")}"\r\n^STGI:5,1,"{gsm("Balans")}",0\r\n\r\nOK'
        elif c == "AT^STGI=3,1": out = f'^STGI: "{gsm("Kod")}",4,2,0,1,2,4,0\r\n\r\nOK'
        elif c == "AT^STGI=3,2": out = f'^STGI: "{gsm("PIN1 daxil edin")}",4,2,0,1,4,8,0\r\n\r\nOK'
        elif c.startswith("AT^STGR="): extra = "\r\n" + self.after.pop(0) + "\r\n"
        else: return super().write(b)
        self.buf += ("\r\n" + out + "\r\n" + extra).encode()


@pytest.fixture
def mgr(monkeypatch):
    monkeypatch.setattr(engine.serial, "Serial", Full)
    monkeypatch.setattr(device.serial.tools.list_ports, "comports", fake_ports)
    x = device.Manager()
    x.connect("auto")
    return x


def test_radio(mgr):
    r = mgr.run(extras.radio)
    assert r["mode"] == "auto" and r["tech"] == "WCDMA · HSPA+" and r["cell"] == "LAC 4000 · Cell 1511"
    assert r["signal"] == [["RSSI", "-73 dBm"], ["RSCP", "-83 dBm"], ["Ec/Io", "-7 dB"]]
    assert r["traffic"]["down"] == 1 << 30 and r["traffic"]["time"] == 3600
    assert mgr.run(lambda m: extras.set_mode(m, "3g"))["mode"] == "3g"
    assert "AT^SYSCFG=14,0,40000000,2,4" in mgr.modem.m.ser.log
    with pytest.raises(ValueError):
        mgr.run(lambda m: extras.set_mode(m, "5g"))


def test_contacts(mgr):
    old = mgr.run(extras.contacts)
    assert old == [{"index": 1, "number": "+994501112233", "name": "Əli"}]
    assert extras.number("994501234567") == "994501234567"
    mgr.modem.m.ser.book[1] = ("Vəli", "+994")
    with pytest.raises(RuntimeError):                    # siyahı köhnədir: başqası silinməsin
        mgr.run(lambda m: extras.delete_contact(m, old[0]))
    for bad in (("", "+994501234567"), ("A", '1"'), ("A" * 21, "123")):
        with pytest.raises(ValueError):
            mgr.run(lambda m: extras.add_contact(m, *bad))
    mgr.modem.m.ser.book.clear()
    assert mgr.run(extras.contacts) == []


def test_forwarding(mgr):
    assert [x["active"] for x in mgr.run(extras.forwarding)] == [False] * 4
    r = mgr.run(lambda m: extras.set_forwarding(m, 1, "+994 50 111 22 33"))
    assert r["active"] and r["number"] == "+994501112233"
    assert not mgr.run(lambda m: extras.set_forwarding(m, 1, ""))["active"]
    with pytest.raises(ValueError):
        mgr.run(lambda m: extras.set_forwarding(m, 9, "123"))


def test_monitor(mgr, tmp_path):
    got, f, ser = [], tmp_path / "seen.json", mgr.modem.m.ser
    stamp = lambda d: time.strftime("%y/%m/%d,%H:%M:%S+16", time.gmtime(time.time() + 4 * 3600 + d))
    ser.sms = [(stamp(-900), "köhnə")]
    mon = monitor.Monitor(mgr, lambda k, t: got.append((k, t)), f)
    mon.tick(); assert got == []                         # köhnə SMS bildirilmir
    ser.sms.append((stamp(0), "yeni")); ser.buf += b'\r\n+CMTI: "SM",1\r\n'
    mon.tick(); assert len(got) == 1 and got[0][0] == "sms" and "yeni" in got[0][1]
    mon.tick(); assert len(got) == 1
    ser.call = "+994501112233"
    mon.tick(); mon.tick()
    assert got[1:] == [("call", "📞 Gələn zəng: +994501112233")] and mon.state()["call"]
    assert mgr.run(extras.reject) == "Zəng rədd edildi"
    mon.tick(); assert mon.state()["call"] is None
    ser.cap = 2; mon.next_sms = 0
    mon.tick(); mon.next_sms = 0; mon.tick()
    assert [k for k, _ in got] == ["sms", "call", "warn"]
    assert "yeni" not in f.read_text() and json.loads(f.read_text())["seen"]
    # proqram bağlı olarkən gələn SMS yenidən açılanda bildirilir, köhnələr yox
    ser.sms.append((stamp(60), "bağlı vaxtı gəldi")); got.clear(); ser.cap = 10
    monitor.Monitor(mgr, lambda k, t: got.append(t), f).tick()
    assert len(got) == 1 and "bağlı vaxtı" in got[0]


def test_stk(mgr):
    ser = mgr.modem.m.ser
    s = mgr.run(stk.open_menu)
    assert s["title"] == "Azercell" and s["items"] == [{"id": 128, "text": "Xidmətlər"}, {"id": 129, "text": "Info"}]
    ser.after = ["^STIN: 6,1,0", "^STIN: 3,1,0", "^STIN: 3,2,0", "^STIN: 99,0,0"]
    act = lambda *a: mgr.run(lambda m: stk.answer(m, *a))
    s = act(0, 0, "ok", 128); assert s["items"] == [{"id": 5, "text": "Balans"}]
    with pytest.raises(ValueError): act(6, 1, "ok", 77)
    s = act(6, 1, "ok", 5); assert s["kind"] == "input" and not s["secret"]
    with pytest.raises(ValueError): act(3, 1, "ok", "12345")
    s = act(3, 1, "ok", "12"); assert s["secret"] and ser.log.count('AT^STGR=3,1,1,"12"') == 1
    n = len(ser.log)
    with pytest.raises(RuntimeError): act(3, 2, "ok", "1234")
    assert len(ser.log) == n                             # PIN modemə getmir
    assert act(3, 2, "cancel")["kind"] == "end"
    with pytest.raises(RuntimeError): act(3, 2, "cancel")
    assert "söndürüldü" in mgr.run(stk.close_menu) and ser.stk == 0


def test_guard():
    for ok in ("AT", "ati", "AT+CPIN?", "AT^CARDLOCK?", "AT^SYSINFO", "AT+CPMS=?", 'AT+CPMS="ME"', "AT+CLAC",
               "AT^SYSCFG=14,0,40000000,2,4", "AT+CLCC", "AT^CVOICE?", "AT+CCFC=0,2"):
        assert guard.allowed(ok), ok
    for bad in ("AT^NVRESTORE", "AT^NVM?", "AT^SDLOAD", "AT^GODLOAD?", "AT^SIMLOCKDATAWRITE=1", "AT^SECUBOOT=1",
                "AT^FTXON=1", "AT^RESET", "AT+CFUN=0", "ATD123;", "AT+CPIN=1234", "AT^CARDLOCK=1", "AT+CMGF=1;^NVM=1",
                "AT+CPIN?;^RESET", "AT^PHYNUM=IMEI,1", "AT+CCFC=0,3,\"1\"", "AT+CMGD=1", "AT^DATALOCK=\"1\"", "ATZ", "AT&F",
                "AT^STGR=3,1,1,\"1\"", "AT+CSIM=1", "AT^CVOICE=0"):
        assert not guard.allowed(bad), bad


def test_notify(mgr, monkeypatch, tmp_path):
    monkeypatch.setattr(telegram, "CONFIG", tmp_path / "bot.json")
    monkeypatch.setattr(telegram.Bot, "_call", lambda s, m, **p: (_ for _ in ()).throw(OSError()))
    sv = telegram.Service(mgr)
    sv.notify("sms", "itir")                              # bot sönülüdür, xəta olmur
    assert sv.start("123:" + "a" * 30, "1")["mask"] is True
    sent = "✉️ Bank (26/12/23,10:00:00+16):\nTəsdiq kodu: 482913\nMəbləğ 7.40 AZN"
    sv.notify("sms", sent)
    assert sv.bot.outbox == [sent.replace("482913", "••••")]
    sv.set_options(True, False); sv.notify("sms", sent)
    assert sv.bot.outbox[-1] == sent
    sv.set_options(False, False); sv.notify("sms", sent)
    assert len(sv.bot.outbox) == 2
    sv._halt(); other = telegram.Service(mgr); other.load()   # seçimlər yadda qalır
    assert other.status()["notify"] is False and other.status()["on"]
    b = other.bot
    assert "WCDMA" in b.handle("1", "/sebeke") and "Yalnız 3G" in b.handle("1", "/rejim 3g")
    assert "Əli" in b.handle("1", "/kontaktlar")
    other.remove(); assert not telegram.CONFIG.exists()


def test_deliver_retries(mgr, monkeypatch):
    b, out = telegram.Bot("123:" + "a" * 30, {"1"}, mgr), []
    def send(chat, text):
        out.append(text)
        if len(out) == 1: raise OSError()
        b.stop.set()
    monkeypatch.setattr(b, "send", send)
    monkeypatch.setattr(b.stop, "wait", lambda t: None)
    b.push("a"); b.deliver()
    assert out == ["a", "a"] and b.outbox == []


class Phone(Full):
    """Zəng edə bilən saxta modem: ATD yığır, ATA cavab verir, CHUP bitirir."""
    def __init__(self, *a, **k):
        super().__init__()
        self.call = None   # (dir, state, number): dir 0=çıxan 1=gələn

    def write(self, b):
        c = b.decode().strip("\r")
        self.log.append(c)
        if c == "AT+CLCC":
            line = ""
            if self.call:
                d, stt, n = self.call
                line = f'+CLCC: 1,{d},{stt},0,0,"{n}",145\r\n'
            self.buf += ("\r\n" + line + "OK\r\n").encode()
        elif c.startswith("ATD"):
            self.call = (0, 2, c[3:].rstrip(";"))   # dialing
            self.buf += b"\r\nOK\r\n"
        elif c == "ATA":
            if self.call:
                self.call = (self.call[0], 0, self.call[2])    # active, dir qalır
            self.buf += b"\r\nOK\r\n"
        elif c == "AT+CHUP":
            self.call = None
            self.buf += b"\r\nOK\r\n"
        elif c == "AT^DDSETEX=2":
            self.buf += b"\r\nOK\r\n"
        else:
            super().write(b)


@pytest.fixture
def phone(monkeypatch):
    monkeypatch.setattr(engine.serial, "Serial", Phone)
    monkeypatch.setattr(device.serial.tools.list_ports, "comports", fake_ports)
    x = device.Manager()
    x.connect("auto")
    return x


def test_call_outgoing(phone):
    ser = phone.modem.m.ser
    assert phone.run(extras.call_state)["state"] == "idle"
    s = phone.run(lambda m: extras.dial(m, "+994 50 111 22 33"))
    assert s["state"] == "dialing" and s["number"] == "+994501112233" and s["dir"] == "out"
    assert 'ATD+994501112233;' in ser.log and "AT^DDSETEX=2" in ser.log
    ser.call = (0, 3, "+994501112233")                # qarşı tərəf zəng çalır
    assert phone.run(extras.call_state)["state"] == "ringing"
    ser.call = (0, 0, "+994501112233")                # qoşuldu
    assert phone.run(extras.call_state)["state"] == "active"
    assert phone.run(extras.hangup)["state"] == "idle" and ser.call is None
    for bad in ("12", "abc", ""):
        with pytest.raises(ValueError):
            phone.run(lambda m: extras.dial(m, bad))


def test_call_incoming(phone):
    ser = phone.modem.m.ser
    ser.call = (1, 4, "+994559998877")                # gələn zəng
    s = phone.run(extras.call_state)
    assert s["state"] == "incoming" and s["number"] == "+994559998877" and s["dir"] == "in"
    assert extras.incoming(phone.modem.m) == "+994559998877"
    s = phone.run(extras.answer_call)                 # cavab ver -> danışıq
    assert s["state"] == "active" and "ATA" in ser.log
    assert phone.run(extras.hangup)["state"] == "idle" and ser.call is None
    with pytest.raises(RuntimeError):
        phone.run(extras.answer_call)                 # cavab veriləcək zəng yoxdur
    ser.call = (1, 4, "+99455")                        # yeni gələn zəngi rədd et
    assert phone.run(extras.reject) == "Zəng rədd edildi" and ser.call is None


def test_call_busy(phone):
    real = phone.modem.m.send
    phone.modem.m.send = lambda c, t=3: "NO CARRIER" if c.startswith("ATD") else real(c, t)
    with pytest.raises(RuntimeError, match="kontur"):
        phone.run(lambda m: extras.dial(m, "+994501112233"))


def test_voice_bridge(monkeypatch):
    from modemkit import voice
    # səs portları: Huawei portları seçilir, AT portu çıxarılır
    ports = [types.SimpleNamespace(device="COM18", description="FC - PC UI (COM18)", vid=0x12D1),
             types.SimpleNamespace(device="COM19", description="FC - PC Voice (COM19)", vid=0x12D1),
             types.SimpleNamespace(device="COM3", description="Basqa cihaz", vid=0x1234)]
    monkeypatch.setattr(voice.serial.tools.list_ports, "comports", lambda: ports)
    assert [p["id"] for p in voice.voice_ports("COM18")] == ["COM19"]
    b = voice.Bridge()
    assert b.set_port("COM19")["port"] == "COM19"
    st = b.status()
    assert st["supported"] == voice.HAVE_AUDIO and st["active"] is False
    # səs kitabxanası yoxdursa, start təhlükəsiz dayanır
    monkeypatch.setattr(voice, "HAVE_AUDIO", False)
    b.port = ""
    b.start("COM18")
    assert b.active is False and "səs" in b.state.lower()


def test_store_calls(tmp_path):
    from modemkit.store import Store
    f = tmp_path / "p.json"
    s = Store(f)
    c = lambda st, d="in", n="+99450": {"state": st, "number": n if st != "idle" else "", "dir": d}
    assert not s.track(c("idle"))
    s.track(c("incoming")); assert s.track(c("idle"))                       # cavabsız -> buraxılmış
    s.track(c("incoming")); s.ended(); s.track(c("idle"))                   # rədd edilib
    s.track(c("incoming")); s.track(c("active")); s.live["answered"] -= 65; s.track(c("idle"))
    s.track(c("dialing", "out")); s.track(c("idle"))
    got = [(x["dir"], x["missed"], x["answered"]) for x in s.calls]
    assert got == [("in", True, False), ("in", False, False), ("in", False, True), ("out", False, False)]
    assert s.calls[2]["dur"] == 65
    s.add_sent("+99450", "salam"); s.mark_read(["a", "a", 5]); s.set_ui({"dark": 1, "wall": 9, "x": 1})
    t = Store(f)
    assert len(t.calls) == 4 and t.sent[0]["text"] == "salam" and t.read == ["a"]
    assert t.ui["dark"] is True and t.ui["wall"] == 0 and "x" not in t.ui
    t.delete(calls=[t.calls[0]["id"]], sent=[t.sent[0]["id"]])
    assert len(Store(f).calls) == 3 and Store(f).sent == []
    f.write_text("xarab"); assert Store(f).calls == []


def test_phone_api(phone, monkeypatch, tmp_path):
    from modemkit import server, voice
    from modemkit.store import Store
    shown, stopped = [], []
    monkeypatch.setattr(server, "MGR", phone); monkeypatch.setattr(server, "STORE", Store(tmp_path / "p.json"))
    monkeypatch.setattr(server, "SHOW", lambda: shown.append(1)); monkeypatch.setattr(server.BOT, "notify", lambda *a: None)
    monkeypatch.setattr(voice.BRIDGE, "stop", lambda: stopped.append(1))
    api = lambda p, **b: server.Handler._route(None, p, b)
    ser = phone.modem.m.ser
    assert api("/api/call/dial", number="1001")["state"] == "dialing"
    ser.call = (0, 0, "1001"); assert api("/api/call")["state"] == "active"
    assert api("/api/call/mute", on=True)["muted"] is True; voice.BRIDGE.muted = False
    ser.call = None                                                          # qarşı tərəf bitirdi
    assert api("/api/call")["state"] == "idle" and stopped                   # mikrofon bağlanır
    assert api("/api/phone")["calls"][0]["answered"]
    mon = monitor.Monitor(phone, server._notify, tmp_path / "s.json", server._on_call)
    ser.call = (1, 4, "+994559998877"); mon.tick(); assert shown             # zəng gələndə pəncərə açılır
    ser.call = None; mon.tick(); assert server.STORE.calls[-1]["missed"]
    with pytest.raises(ValueError):
        api("/api/call/dtmf", digit="12")

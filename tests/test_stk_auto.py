"""Avtomatik seçim: real jurnaldakı ardıcıllıq (STGR -> CME 14 -> ^STIN: 1)."""
from modemkit import stk
from modemkit.engine import ATModem


def hexa(s):
    return s.encode().hex().upper()


class Modem(ATModem):
    def __init__(self, title="Asan Imza"):
        self.sent, self.title = [], title
        self.stin, self.cusd, self.stk_log, self.sms_flag = [], [], [], False
        self.stk, self.stk_on = None, False
        self.login_seq, self.login_at, self.login_over = 0, -1e9, False
        self.auto_seq, self.auto_at = 0, -1e9
        self.kind, self.m = "COM", self

    def send(self, cmd, timeout=3.0):
        self.sent.append(cmd)
        if cmd == "AT^STSF?":
            return "^STSF:1,00,119\nOK"
        if cmd == "AT^STGI=0,0":
            return f'^STGI:0,2,"{hexa(self.title)}"\n^STGI:1,2,"{hexa("Kilidi acmaq")}",0,\n^STGI:2,2,"{hexa("Kodlarin deyisdirilmesi")}",0,\nOK'
        if cmd.startswith("AT^STGR"):
            self.capture("^STIN: 5, 0, 0\n^STIN: 1, 0, 0")
            return "+CME ERROR: 14"
        if cmd == "AT^STGI=1,0":
            return f'^STGI:"{hexa("Yoxlama kodu 1234")}",4,1\nOK'
        return "OK"

    def value(self, cmd):
        return self.send(cmd)[:-3]

    def ok(self, cmd):
        return self.send(cmd).endswith("OK")

    def read_until(self, pattern, timeout):
        return ""


def selections(m):
    return [c for c in m.sent if "STGR" in c]


def test_one_selection_per_login_even_when_signal_repeats(monkeypatch):
    monkeypatch.setattr(stk.time, "sleep", lambda s: None)
    m = Modem()
    m.capture("^STIN: 5, 0, 0")
    assert stk.surface(m)["kind"] == "text"
    m.capture("^STIN: 5, 0, 0")
    assert stk.surface(m)["kind"] == "end"
    assert selections(m) == ["AT^STGR=0,0,1,1"]
    m.auto_at = -1e9
    m.capture("^STIN: 99, 0, 0\n^STIN: 5, 0, 0")          # növbəti giriş
    stk.surface(m)
    assert len(selections(m)) == 2


def test_nothing_is_sent_without_signal_or_for_another_menu(monkeypatch):
    monkeypatch.setattr(stk.time, "sleep", lambda s: None)
    m = Modem()
    stk.surface(m)
    assert m.sent == []
    other = Modem("Azercell")
    other.capture("^STIN: 5, 0, 0")
    stk.surface(other)
    assert selections(other) == []


def test_pending_pin_request_is_shown_not_destroyed_by_a_menu_tap():
    """Jurnal 06:51:32: menyu ekranda ikən ^STIN: 3 gəldi, seçim onu öldürdü."""
    m = Modem()
    m.stk = {"cmd": 0, "idx": 0, "kind": "menu", "items": [{"id": 1, "text": "Kilidi acmaq"}]}
    m.capture("^STIN: 3, 0, 0")
    base = m.send
    m.send = lambda c, t=3.0: f'^STGI:"{hexa("PIN1")}",4,2,0,0,4,12,0\nOK' if c == "AT^STGI=3,0" else base(c, t)
    assert stk.answer(m, 0, 0, "ok", 1)["kind"] == "input"
    assert selections(m) == []


def test_finished_session_is_not_treated_as_waiting():
    assert stk.waiting(["^STIN: 3, 0, 0", "^STIN: 99, 0, 0"]) == []

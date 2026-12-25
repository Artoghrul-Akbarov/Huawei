import pytest

from modemkit import stk


class Modem:
    kind = "COM"

    def __init__(self, follow):
        self.m, self.sent, self.follow, self.stin = self, [], follow, []
        self.stk = {"cmd": 0, "idx": 0, "kind": "menu", "items": [{"id": 1, "text": "x"}]}

    def send(self, cmd, timeout=3):
        self.sent.append(cmd)
        if cmd.startswith("AT^STGR"):
            self.stin = list(self.follow)
            return "+CME ERROR: 14"
        return '^STGI:"00410042",4,1\nOK'

    def read_until(self, pattern, timeout):
        return ""

    def capture(self, text):
        pass


def test_busy_after_selection_shows_the_login_text_and_never_resends():
    m = Modem(["^STIN: 1, 0, 0"])
    assert stk.answer(m, 0, 0, "ok", 1)["kind"] == "text"
    assert [c for c in m.sent if "STGR" in c] == ["AT^STGR=0,0,1,1"]


def test_busy_with_nothing_after_is_an_error(monkeypatch):
    clock = iter(range(0, 1000, 10))
    monkeypatch.setattr(stk.time, "monotonic", lambda: next(clock))
    m = Modem([])
    with pytest.raises(RuntimeError):
        stk.answer(m, 0, 0, "ok", 1)
    assert len([c for c in m.sent if "STGR" in c]) == 1

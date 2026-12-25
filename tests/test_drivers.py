import ctypes

import pytest

from modemkit import device, drivers, modeswitch


@pytest.mark.parametrize("seen, ports, expected", [
    (True, [], True),
    (False, [], False),
    (True, [{"id": "COM3", "huawei": True}], False),
])
def test_missing_driver_is_reported(monkeypatch, seen, ports, expected):
    def no_hilink(*a, **k):
        raise RuntimeError("yox")

    def busy(port):
        raise OSError

    monkeypatch.setattr(drivers, "problem", lambda: drivers.INSTALL if seen else None)
    monkeypatch.setattr(device, "ports", lambda: ports)
    monkeypatch.setattr(device, "HiLinkModem", no_hilink)
    monkeypatch.setattr(device, "_open_serial", busy)
    with pytest.raises(RuntimeError) as e:
        device.open_modem()
    assert (str(e.value) == drivers.INSTALL) is expected


def test_background_search_keeps_the_driver_notice(monkeypatch):
    """Panel mesajı tick() vasitəsilə alır: port olmayanda mesaj silinməməlidir."""
    def no_hilink(*a, **k):
        raise RuntimeError("yox")

    monkeypatch.setattr(drivers, "problem", lambda: drivers.INSTALL)
    monkeypatch.setattr(device, "ports", lambda: [])
    monkeypatch.setattr(device, "HiLinkModem", no_hilink)
    mgr = device.Manager()
    for _ in range(7):
        mgr.tick()
        assert mgr.link()["driver"] and mgr.note == drivers.INSTALL
    monkeypatch.setattr(drivers, "problem", lambda: None)
    for _ in range(6):
        mgr.tick()
    assert mgr.note == "" and "driver" not in mgr.link()


DISK = "USBSTOR\\DISK&VEN_HUAWEI&PROD_TF_CARD_STORAGE&REV_2.31\\1"


@pytest.mark.parametrize("ids, protected, expected", [
    ([], True, None),
    (["USB\\VID_12D1&PID_15CA\\1", DISK], True, drivers.SWITCH),
    (["USB\\VID_12D1&PID_1506&MI_00\\1"], True, drivers.MANUAL),
    (["USB\\VID_12D1&PID_1506&MI_00\\1"], False, drivers.INSTALL),
    ([DISK, DISK[:-1] + "2"], True, drivers.MANUAL),
])
def test_problem(monkeypatch, ids, protected, expected):
    monkeypatch.setattr(drivers, "devices", lambda: ids)
    monkeypatch.setattr(drivers, "memory_integrity", lambda: protected)
    assert drivers.problem() == expected


def test_switch_command_and_layout(monkeypatch):
    r = modeswitch.request()
    assert bytes(r.Cdb).hex() == "11062000000101000100000000000000"
    assert (r.CdbLength, r.DataIn, r.SenseInfoLength, r.TimeOutValue, r.DataTransferLength) == (16, 2, 18, 5, 0)
    if ctypes.sizeof(ctypes.c_void_p) == 8:
        assert r.Length == r.SenseInfoOffset == 56 and type(r).Cdb.offset == 36
    monkeypatch.setattr(modeswitch, "disks", lambda: [])
    with pytest.raises(RuntimeError):          # disk tapılmayıbsa heç nə göndərilmir
        modeswitch.switch()

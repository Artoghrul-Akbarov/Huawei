import pytest

from modemkit import device, drivers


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

    monkeypatch.setattr(drivers, "usb_huawei", lambda: seen)
    monkeypatch.setattr(device, "ports", lambda: ports)
    monkeypatch.setattr(device, "HiLinkModem", no_hilink)
    monkeypatch.setattr(device, "_open_serial", busy)
    with pytest.raises(RuntimeError) as e:
        device.open_modem()
    assert (str(e.value) == drivers.NOTE) is expected


def test_background_search_keeps_the_driver_notice(monkeypatch):
    """Panel mesajı tick() vasitəsilə alır: port olmayanda mesaj silinməməlidir."""
    def no_hilink(*a, **k):
        raise RuntimeError("yox")

    monkeypatch.setattr(drivers, "usb_huawei", lambda: True)
    monkeypatch.setattr(device, "ports", lambda: [])
    monkeypatch.setattr(device, "HiLinkModem", no_hilink)
    mgr = device.Manager()
    for _ in range(7):
        mgr.tick()
        assert mgr.link()["driver"] and mgr.note == drivers.NOTE
    monkeypatch.setattr(drivers, "usb_huawei", lambda: False)
    for _ in range(6):
        mgr.tick()
    assert mgr.note == "" and "driver" not in mgr.link()

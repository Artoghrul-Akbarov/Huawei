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

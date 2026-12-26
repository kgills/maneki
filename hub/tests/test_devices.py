import pytest

from neko.devices import MAX_DEVICES, Device, DeviceError, Devices, check

TOKEN = "ab" * 32


def device(token=TOKEN, name="Phone"):
    return Device(token, "production", "me@example.com", name, "2026-12-26T00:00:00Z")


def test_register_refresh_forget(tmp_path):
    devices = Devices(tmp_path / "devices.json")
    assert devices.all() == []
    devices.register(device())
    devices.register(device("cd" * 32))
    devices.register(device(name="Renamed"))  # the same token again
    assert [(d.token, d.name) for d in devices.all()] == [
        ("cd" * 32, "Phone"),
        (TOKEN, "Renamed"),
    ]
    assert devices.forget(TOKEN)
    assert not devices.forget(TOKEN)
    assert [d.token for d in devices.all()] == ["cd" * 32]


def test_oldest_dropped_beyond_the_limit(tmp_path):
    devices = Devices(tmp_path / "devices.json")
    tokens = [f"{i:064x}" for i in range(MAX_DEVICES + 3)]
    for token in tokens:
        devices.register(device(token))
    assert [d.token for d in devices.all()] == tokens[3:]


def test_damaged_file_starts_again(tmp_path):
    path = tmp_path / "devices.json"
    path.write_text("{not json")
    devices = Devices(path)
    assert devices.all() == []
    devices.register(device())
    assert len(devices.all()) == 1
    path.write_text('[{"token": "x"}, 5]')
    assert devices.all() == []


def test_check():
    assert check(TOKEN.upper(), "sandbox", "  My phone  ") == (
        TOKEN,
        "sandbox",
        "My phone",
    )
    assert check(TOKEN, "production", None)[2] == ""
    assert len(check(TOKEN, "production", "x" * 500)[2]) == 60
    for bad in [("ab", "production", ""), (TOKEN, "dev", ""), (5, "production", "")]:
        with pytest.raises(DeviceError):
            check(*bad)

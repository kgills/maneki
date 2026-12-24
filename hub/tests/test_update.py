import struct
import subprocess
from types import SimpleNamespace

import pytest

from neko import update
from neko.update import (
    Oob,
    UpdateError,
    add_remote_oob_command,
    check_address,
    command_result,
    describe_images,
    image_info,
    listener_paused,
    parse_oob_line,
    report_packet_id,
    running_image,
    seconds_to_slot,
    wait_for_slot,
)

RAND = "00112233445566778899aabbccddeeff"
CONFIRM = "ffeeddccbbaa99887766554433221100"


def test_parse_oob_line():
    oob = parse_oob_line(f"oob E6:F2:F5:CF:46:18 random {RAND} {CONFIRM}\r\n")
    assert oob == Oob(
        "E6:F2:F5:CF:46:18", True, bytes.fromhex(RAND), bytes.fromhex(CONFIRM)
    )
    public = parse_oob_line(f"oob 98:FE:54:90:A0:9D public {RAND} {CONFIRM}")
    assert not public.random


@pytest.mark.parametrize(
    "line",
    [
        "error -1",
        "",
        f"oob E6:F2:F5:CF:46 random {RAND} {CONFIRM}",
        f"oob E6:F2:F5:CF:46:18 static {RAND} {CONFIRM}",
        f"oob E6:F2:F5:CF:46:18 random {RAND[:-2]} {CONFIRM}",
        f"oob E6:F2:F5:CF:46:18 random {RAND} {CONFIRM} extra",
    ],
)
def test_parse_oob_line_refuses(line):
    with pytest.raises(UpdateError):
        parse_oob_line(line)


def test_add_remote_oob_command():
    oob = Oob("E6:F2:F5:CF:46:18", True, bytes.fromhex(RAND), bytes.fromhex(CONFIRM))
    command = add_remote_oob_command(oob, 0)
    opcode, index, length = struct.unpack_from("<HHH", command)
    assert (opcode, index, length) == (0x0021, 0, 71)
    params = command[6:]
    assert params[:6] == bytes.fromhex("1846CFF5F2E6")  # address, low byte first
    assert params[6] == 2  # LE random
    assert params[7:39] == bytes(32)  # P-192 values: none for LE
    assert params[39:55] == bytes.fromhex(CONFIRM)  # P-256 hash
    assert params[55:71] == bytes.fromhex(RAND)  # P-256 randomizer


def test_add_remote_oob_command_public_and_index():
    oob = Oob("98:FE:54:90:A0:9D", False, bytes(16), bytes(16))
    command = add_remote_oob_command(oob, 1)
    assert struct.unpack_from("<H", command, 2)[0] == 1
    assert command[6 + 6] == 1  # LE public


def event(code, opcode, status):
    return struct.pack("<HHHHB", code, 0, 3, opcode, status)


def test_command_result():
    assert command_result(event(0x0001, 0x0021, 0), 0x0021) == 0
    assert command_result(event(0x0002, 0x0021, 0x0D), 0x0021) == 0x0D
    assert command_result(event(0x0001, 0x0005, 0), 0x0021) is None
    assert command_result(event(0x0006, 0x0021, 0), 0x0021) is None
    assert command_result(b"\x01\x00", 0x0021) is None


def make_image(body=b"\xaa" * 100, version=(1, 2, 3, 4), protected=b""):
    sha = bytes(range(32))
    header = struct.pack(
        "<IIHHII", 0x96F3B83D, 0, 0x200, len(protected), len(body), 0
    ) + struct.pack("<BBHI", *version)
    header = header.ljust(0x200, b"\0")
    tlvs = struct.pack("<HH", 0x10, 32) + sha + struct.pack("<HH", 0x22, 4) + b"sign"
    info = struct.pack("<HH", 0x6907, 4 + len(tlvs)) + tlvs
    return header + body + protected + info, sha


def test_image_info():
    data, sha = make_image()
    info = image_info(data)
    assert info.version == "1.2.3+4"
    assert info.size == len(data)
    assert info.sha256 == sha


def test_image_info_without_build_number():
    data, _ = make_image(version=(0, 1, 0, 0))
    assert image_info(data).version == "0.1.0"


def test_image_info_with_protected_tlvs():
    protected = struct.pack("<HH", 0x6908, 12) + struct.pack("<HH", 0x50, 4) + b"\0" * 4
    data, sha = make_image(protected=protected)
    assert image_info(data).sha256 == sha


def test_image_info_refuses():
    data, _ = make_image()
    with pytest.raises(UpdateError, match="not an MCUboot image"):
        image_info(b"\0" * 64)
    with pytest.raises(UpdateError, match="not signed"):
        image_info(data[: 0x200 + 100])
    with pytest.raises(UpdateError, match="cut short"):
        image_info(data[:-10])


def img(slot, hash_byte, **flags):
    return SimpleNamespace(
        slot=slot, version="0.1.0", hash=bytes([hash_byte]) * 32, **flags
    )


def test_describe_and_running_image():
    images = [img(0, 0xAB, active=True, confirmed=True), img(1, 0xCD, pending=True)]
    assert describe_images(images) == [
        "slot 0: 0.1.0 abababababababab active confirmed",
        "slot 1: 0.1.0 cdcdcdcdcdcdcdcd pending",
    ]
    assert running_image(images) is images[0]
    assert running_image([img(1, 1)]) is None


def test_seconds_to_slot():
    assert seconds_to_slot(3, 4, 60) == 60  # next report is the slot
    assert seconds_to_slot(1, 4, 60) == 180
    assert seconds_to_slot(4, 4, 60) == 240  # this slot is over
    assert seconds_to_slot(255, 4, 60) == 60  # wraps to 0, a slot
    assert seconds_to_slot(7, 1, 60) == 60  # lamp: every report


def test_report_packet_id():
    assert report_packet_id(b'{"packet_id": 12, "rssi": -70}') == 12
    assert report_packet_id(b'{"rssi": -70}') is None
    assert report_packet_id(b'{"packet_id": "12"}') is None
    assert report_packet_id(b"[1]") is None
    assert report_packet_id(b"not json") is None


def test_check_address():
    assert check_address("e6:f2:f5:cf:46:18") == "E6:F2:F5:CF:46:18"
    with pytest.raises(UpdateError):
        check_address("E6:F2:F5:CF:46")


class FakeWatcher:
    def __init__(self, heard_at, packet_id):
        self.report = (heard_at, packet_id)

    def next_report(self, timeout_s):
        return self.report


def test_wait_for_slot_sleeps_until_lead_before_slot():
    slept = []
    # Report 3 heard 5 s ago: the slot is 61.5 s after it, so 56.5 s away.
    wait_for_slot(
        FakeWatcher(100.0, 3), 4, lead_s=15, sleep=slept.append, clock=lambda: 105.0
    )
    assert slept == [pytest.approx(41.5)]


def test_wait_for_slot_does_not_sleep_when_close():
    slept = []
    wait_for_slot(
        FakeWatcher(100.0, 3), 4, lead_s=15, sleep=slept.append, clock=lambda: 150.0
    )
    assert slept == []


def test_listener_paused_stops_and_starts():
    calls = []
    with listener_paused("neko-listener", run=lambda cmd, check: calls.append(cmd)):
        calls.append("work")
    assert calls == [
        ["systemctl", "stop", "neko-listener"],
        "work",
        ["systemctl", "start", "neko-listener"],
    ]


def test_listener_paused_starts_after_an_error():
    calls = []
    with pytest.raises(RuntimeError):
        with listener_paused("neko-listener", run=lambda cmd, check: calls.append(cmd)):
            raise RuntimeError
    assert calls[-1] == ["systemctl", "start", "neko-listener"]


def test_listener_paused_reports_a_failed_start(caplog):
    def run(cmd, check):
        if cmd[1] == "start":
            raise subprocess.CalledProcessError(1, cmd)

    with listener_paused("neko-listener", run=run):
        pass
    assert "start it by hand" in caplog.text


def test_listener_paused_with_no_service():
    with listener_paused("", run=lambda *a, **k: pytest.fail("ran")):
        pass


def test_main_needs_root(monkeypatch, capsys):
    monkeypatch.setattr(update.os, "geteuid", lambda: 1000)
    assert update.main(["info", "E6:F2:F5:CF:46:18"]) == 1
    assert "sudo" in capsys.readouterr().err

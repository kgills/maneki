import struct

from neko.hci import parse_event

ADV = bytes.fromhex("0201061016d2fc40000102b1080c1711f2000100")
ADDRESS = bytes.fromhex("1846CFF5F2E6")  # little-endian, as on the air


def legacy_event(reports):
    """Build an LE Advertising Report event from (addr_type, rssi, data)."""
    body = bytes([0x02, len(reports)])
    for addr_type, rssi, data in reports:
        body += bytes([0x03, addr_type]) + ADDRESS + bytes([len(data)]) + data
        body += struct.pack("b", rssi)
    return bytes([0x04, 0x3E, len(body)]) + body


def extended_event(addr_type, rssi, data):
    body = bytes([0x0D, 1])
    body += struct.pack("<HB", 0x0010, addr_type) + ADDRESS
    body += bytes([1, 0, 0xFF, 0x7F]) + struct.pack("b", rssi)
    body += struct.pack("<H", 0) + bytes([0]) + bytes(6)
    body += bytes([len(data)]) + data
    return bytes([0x04, 0x3E, len(body)]) + body


def test_legacy_report():
    (adv,) = parse_event(legacy_event([(0x01, -33, ADV)]))
    assert adv.address == "E6:F2:F5:CF:46:18"
    assert adv.random_address
    assert adv.rssi == -33
    assert adv.data == ADV


def test_legacy_event_with_two_reports():
    advs = parse_event(legacy_event([(0x00, -50, ADV), (0x01, -60, b"")]))
    assert [(a.random_address, a.rssi, a.data) for a in advs] == [
        (False, -50, ADV),
        (True, -60, b""),
    ]


def test_extended_report():
    (adv,) = parse_event(extended_event(0x01, -71, ADV))
    assert adv.address == "E6:F2:F5:CF:46:18"
    assert adv.rssi == -71
    assert adv.data == ADV


def test_truncated_event_gives_nothing():
    event = legacy_event([(0x01, -33, ADV)])
    truncated = event[:-5]
    truncated = truncated[:2] + bytes([len(truncated) - 3]) + truncated[3:]
    assert parse_event(truncated) == []


def test_other_events_are_ignored():
    command_complete = bytes.fromhex("040E0401 0C2000")
    assert parse_event(command_complete) == []
    assert parse_event(b"") == []

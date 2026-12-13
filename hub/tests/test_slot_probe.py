import struct

from neko import slot_probe as sp

NODE = "E6:F2:F5:CF:46:18"
HANDLE = 0x0040


def le_event(subevent, body):
    return bytes([0x04, 0x3E, len(body) + 1, subevent]) + body


def connected(status=0, handle=HANDLE):
    return le_event(0x01, struct.pack("<BH", status, handle) + bytes(15))


def features(status=0, handle=HANDLE):
    return le_event(0x04, struct.pack("<BH", status, handle) + bytes(8))


def disconnected(handle=HANDLE, reason=0x16):
    return bytes([0x04, 0x05, 4]) + struct.pack("<BHB", 0, handle, reason)


class FakeSocket:
    """Replies to each command with the events scripted for its opcode."""

    def __init__(self, replies):
        self.replies = replies
        self.sent = []
        self.queue = []

    def settimeout(self, timeout):
        pass

    def send(self, packet):
        kind, opcode, length = struct.unpack_from("<BHB", packet)
        params = packet[4:]
        assert kind == 0x01 and length == len(params)
        self.sent.append((opcode, params))
        self.queue += self.replies.get(opcode, [])

    def recv(self, size):
        if not self.queue:
            raise TimeoutError
        return self.queue.pop(0)


CREATE, CANCEL, FEATURES, DISCONNECT = 0x200D, 0x200E, 0x2016, 0x0406


def attempt(replies):
    scanner = sp.SlotScanner()
    scanner._sock = FakeSocket(replies)
    return scanner.try_connect(NODE), scanner._sock.sent


def test_connect_reply_disconnect():
    result, sent = attempt(
        {
            CREATE: [b"\x04\x0f\x04\x00\x01\x0d\x20", connected()],
            FEATURES: [features()],
            DISCONNECT: [disconnected()],
        }
    )
    assert result["connected"] and result["replied"]
    assert result["disconnect_reason"] == "0x16"
    assert [opcode for opcode, _ in sent] == [CREATE, FEATURES, DISCONNECT]
    assert sent[2][1] == bytes.fromhex("400013")


def test_connection_without_reply_is_not_counted_as_working():
    result, sent = attempt({CREATE: [connected()], FEATURES: [features(status=0x3E)]})
    assert result["connected"] and not result["replied"]
    assert sent[-1][0] == DISCONNECT


def test_no_connection_is_cancelled():
    result, sent = attempt({CANCEL: [connected(status=0x02)]})
    assert not result["connected"] and result["status"] == "0x02"
    assert [opcode for opcode, _ in sent] == [CREATE, CANCEL]


def test_connection_made_while_cancelling_is_closed():
    result, sent = attempt(
        {CANCEL: [connected()], FEATURES: [features()], DISCONNECT: [disconnected()]}
    )
    assert result["connected"]
    assert sent[-1][0] == DISCONNECT


def test_create_connection_params():
    params = sp.create_connection_params(NODE)
    assert len(params) == 25
    assert params[5] == 1
    assert params[6:12] == bytes.fromhex("1846CFF5F2E6")


def test_connectable_report():
    def report(kind):
        return le_event(0x02, bytes([1, kind]) + bytes(9))

    assert sp.is_connectable_report(report(0x00))
    assert not sp.is_connectable_report(report(0x03))
    assert not sp.is_connectable_report(connected())
    assert not sp.is_connectable_report(b"")


def test_tally_counts_missed_slots():
    tally = sp.Tally()
    for packet_id in (3, 4, 9, 12):
        tally.report(packet_id, -90)
    summary = tally.summary()
    assert summary["reports_sent"] == 10
    assert summary["reports_heard"] == 4
    assert summary["slots_sent"] == 3  # 4, 8 and 12
    assert summary["slots_heard"] == 2


def test_tally_across_the_wrap():
    tally = sp.Tally()
    tally.report(254, -90)
    tally.report(1, -90)
    assert tally.summary()["reports_sent"] == 4
    assert tally.summary()["slots_sent"] == 1  # 0


def completed(count, handle=HANDLE):
    return bytes([0x04, 0x13, 5, 1]) + struct.pack("<HH", handle, count)


def test_completed_packets_counts_only_our_connection():
    two = bytes([0x04, 0x13, 9, 2]) + struct.pack("<HHHH", HANDLE, 3, 0x0041, 5)
    assert sp.parse_completed(two, HANDLE) == 3
    assert sp.parse_completed(completed(2), 0x0041) == 0
    assert sp.parse_completed(two[:8], HANDLE) == 0
    assert sp.parse_completed(connected(), HANDLE) == 0


def test_mtu_response():
    answer = sp.att_packet(HANDLE, b"\x03\xf7\x00")
    assert sp.parse_mtu_response(answer) == (HANDLE, 247)
    request = sp.att_packet(HANDLE, b"\x02\xf7\x00")
    assert sp.parse_mtu_response(request) is None


def test_full_write_fills_one_radio_packet():
    packet = sp.att_packet(HANDLE, bytes(sp.WANTED_MTU))
    assert len(packet) - 5 == 251
    assert struct.unpack_from("<BHHHH", packet) == (2, HANDLE, 251, 247, 4)


def test_connection_interval_is_in_units_of_1_25_ms():
    params = sp.create_connection_params(NODE, 15)
    assert struct.unpack_from("<HH", params, 13) == (12, 12)


class FakeNode:
    """Acknowledges data packets, then closes the connection."""

    def __init__(self, mtu, packets):
        self.mtu = mtu
        self.left = packets
        self.writes = []
        self.queue = []

    def settimeout(self, timeout):
        pass

    def send(self, packet):
        if packet[0] == 0x01:
            opcode = struct.unpack_from("<H", packet, 1)[0]
            if opcode == 0x2002:
                reply = struct.pack("<BHBHB", 1, opcode, 0, 251, 3)
                self.queue.append(bytes([0x04, 0x0E, len(reply)]) + reply)
            elif opcode == 0x2022:
                body = struct.pack("<HHHHH", HANDLE, 251, 2120, 251, 2120)
                self.queue.append(le_event(0x07, body))
        elif packet[9] == 0x02:
            answer = struct.pack("<BH", 0x03, self.mtu)
            self.queue.append(sp.att_packet(HANDLE, answer))
        else:
            self.writes.append(packet)
            if self.left:
                self.left -= 1
                self.queue.append(completed(1))
                if not self.left:
                    self.queue.append(disconnected(reason=0x13))

    def recv(self, size):
        if not self.queue:
            raise TimeoutError
        return self.queue.pop(0)


def test_transfer_counts_acknowledged_bytes_only():
    scanner = sp.SlotScanner()
    scanner._sock = node = FakeNode(mtu=247, packets=10)
    result = scanner.transfer(HANDLE, 5)
    assert result["radio_payload"] == 251 and result["mtu"] == 247
    assert result["buffers"] == 3
    assert result["bytes"] == 10 * 244
    assert len(node.writes) > 10  # some were still on their way
    assert result["lost"] == "0x13"


def test_transfer_keeps_to_the_nodes_mtu():
    scanner = sp.SlotScanner()
    scanner._sock = FakeNode(mtu=23, packets=10)
    assert scanner.transfer(HANDLE, 5)["bytes"] == 10 * 20


def test_l2cap_address_layout():
    raw = sp.l2cap_address(NODE)
    assert len(raw) == 14
    assert raw[4:10] == bytes.fromhex("1846CFF5F2E6")
    assert raw[12] == 2  # random LE address

"""Measure how often this Pi can connect to a Whisker in its connection slot.

Prototype for docs/downlink.md, step 3. It listens for one node and, each
time it hears a connectable report, connects, waits for an answer to one
request, and disconnects. It needs firmware built with slot.conf.

With --transfer it also sends data for that many seconds and reports the
rate. The data goes to an attribute that does not exist: the node's radio
acknowledges it and its Bluetooth stack drops it, so nothing is stored.

Nothing else may use the controller, so stop the listener first:
  sudo systemctl stop neko-listener
  sudo .venv/bin/python -m neko.slot_probe E6:F2:F5:CF:46:18 --duration 3600
  sudo systemctl start neko-listener
"""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import json
import os
import signal
import socket
import struct
import sys
import time
from dataclasses import dataclass, field

from .bthome import DecodeError, decode_advertisement
from .hci import (
    EVT_CMD_COMPLETE,
    EVT_CMD_STATUS,
    EVT_LE_META,
    HCI_COMMAND_PKT,
    HCI_EVENT_PKT,
    LE_ADVERTISING_REPORT,
    OCF_LE_SET_SCAN_ENABLE,
    OGF_LE,
    HciError,
    Scanner,
    parse_event,
)

EVT_DISCONNECTION_COMPLETE = 0x05
LE_CONNECTION_COMPLETE = 0x01
LE_READ_REMOTE_FEATURES_COMPLETE = 0x04
LE_ENHANCED_CONNECTION_COMPLETE = 0x0A

ADV_IND = 0x00

OGF_LINK_CONTROL = 0x01
OCF_DISCONNECT = 0x0006
OCF_LE_CREATE_CONNECTION = 0x000D
OCF_LE_CREATE_CONNECTION_CANCEL = 0x000E
OCF_LE_READ_REMOTE_FEATURES = 0x0016
OCF_LE_READ_BUFFER_SIZE = 0x0002
OCF_LE_SET_DATA_LENGTH = 0x0022

HCI_ACLDATA_PKT = 0x02
EVT_NUM_COMPLETED_PACKETS = 0x13
LE_DATA_LENGTH_CHANGE = 0x07

ATT_CID = 0x0004
ATT_MTU_REQUEST = 0x02
ATT_MTU_RESPONSE = 0x03
ATT_WRITE_COMMAND = 0x52
NO_SUCH_ATTRIBUTE = 0xFFFF
DEFAULT_MTU = 23
WANTED_MTU = 247  # fills one 251-byte radio packet
BDADDR_LE_RANDOM = 0x02

REMOTE_USER_TERMINATED = 0x13

# The burst lasts 1.5 s, so a later connection cannot come from this slot.
CONNECT_TIMEOUT_S = 2.0
REPLY_TIMEOUT_S = 2.0
SLOT_EVERY = 4


def is_connectable_report(packet: bytes) -> bool:
    """Whether an HCI event is a single connectable undirected report."""
    return (
        len(packet) > 5
        and packet[0] == HCI_EVENT_PKT
        and packet[1] == EVT_LE_META
        and packet[3] == LE_ADVERTISING_REPORT
        and packet[4] == 1
        and packet[5] == ADV_IND
    )


def parse_connection(packet: bytes) -> tuple[int, int] | None:
    """(status, handle) from a connection complete event, else None."""
    if len(packet) < 7 or packet[0] != HCI_EVENT_PKT or packet[1] != EVT_LE_META:
        return None
    if packet[3] not in (LE_CONNECTION_COMPLETE, LE_ENHANCED_CONNECTION_COMPLETE):
        return None
    status, handle = struct.unpack_from("<BH", packet, 4)
    return status, handle & 0x0FFF


def parse_features_reply(packet: bytes) -> tuple[int, int] | None:
    """(status, handle) from a remote features event, else None."""
    if len(packet) < 7 or packet[0] != HCI_EVENT_PKT or packet[1] != EVT_LE_META:
        return None
    if packet[3] != LE_READ_REMOTE_FEATURES_COMPLETE:
        return None
    status, handle = struct.unpack_from("<BH", packet, 4)
    return status, handle & 0x0FFF


def parse_disconnection(packet: bytes) -> tuple[int, int] | None:
    """(handle, reason) from a disconnection event, else None."""
    if (
        len(packet) < 7
        or packet[0] != HCI_EVENT_PKT
        or packet[1] != EVT_DISCONNECTION_COMPLETE
    ):
        return None
    _, handle, reason = struct.unpack_from("<BHB", packet, 3)
    return handle & 0x0FFF, reason


def parse_completed(packet: bytes, handle: int) -> int:
    """How many data packets this event says the node has acknowledged."""
    if (
        len(packet) < 4
        or packet[0] != HCI_EVENT_PKT
        or packet[1] != EVT_NUM_COMPLETED_PACKETS
        or len(packet) < 4 + 4 * packet[3]
    ):
        return 0
    pairs = struct.iter_unpack("<HH", packet[4 : 4 + 4 * packet[3]])
    return sum(count for h, count in pairs if h & 0x0FFF == handle)


def parse_data_length(packet: bytes) -> tuple[int, int] | None:
    """(handle, largest payload we may send) from a data length event."""
    if len(packet) < 8 or packet[0] != HCI_EVENT_PKT or packet[1] != EVT_LE_META:
        return None
    if packet[3] != LE_DATA_LENGTH_CHANGE:
        return None
    handle, tx_octets = struct.unpack_from("<HH", packet, 4)
    return handle & 0x0FFF, tx_octets


def parse_buffer_size(packet: bytes) -> tuple[int, int] | None:
    """(packet length, packet count) of the controller's LE buffers."""
    if len(packet) < 10 or packet[0] != HCI_EVENT_PKT or packet[1] != EVT_CMD_COMPLETE:
        return None
    opcode, status, length, count = struct.unpack_from("<HBHB", packet, 4)
    if opcode != (OGF_LE << 10) | OCF_LE_READ_BUFFER_SIZE or status != 0:
        return None
    return length, count


def parse_mtu_response(packet: bytes) -> tuple[int, int] | None:
    """(handle, MTU) from the node's answer to an MTU request."""
    if len(packet) < 12 or packet[0] != HCI_ACLDATA_PKT:
        return None
    handle, _, _, cid, opcode, mtu = struct.unpack_from("<HHHHBH", packet, 1)
    if cid != ATT_CID or opcode != ATT_MTU_RESPONSE:
        return None
    return handle & 0x0FFF, mtu


def att_packet(handle: int, att: bytes) -> bytes:
    """One attribute protocol message as an HCI data packet."""
    l2cap = struct.pack("<HH", len(att), ATT_CID) + att
    # Flags 0: first packet of a message, as a host sends it on LE.
    return struct.pack("<BHH", HCI_ACLDATA_PKT, handle, len(l2cap)) + l2cap


def l2cap_address(address: str) -> bytes:
    """A Linux `struct sockaddr_l2` for a random LE address."""
    peer = bytes.fromhex(address.replace(":", ""))[::-1]
    family = struct.pack("=H", 31)  # AF_BLUETOOTH
    return family + struct.pack("<H6sHBx", 0, peer, 0, BDADDR_LE_RANDOM)


@contextlib.contextmanager
def hold_connection(address: str):
    """Keep the kernel from closing a connection that this tool opened.

    The kernel ends a connection after 2 s if none of its own sockets uses
    it. A raw L2CAP socket counts as a user and sends nothing itself.
    Python before 3.14 cannot connect one to an LE address, hence ctypes.
    """
    with socket.socket(
        socket.AF_BLUETOOTH, socket.SOCK_RAW, socket.BTPROTO_L2CAP
    ) as sock:
        timeout = struct.pack("@ll", 1, 0)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDTIMEO, timeout)
        where = l2cap_address(address)
        libc = ctypes.CDLL(None, use_errno=True)
        if libc.connect(sock.fileno(), where, len(where)) != 0:
            code = ctypes.get_errno()
            raise HciError(f"cannot hold the connection: {os.strerror(code)}")
        yield


def create_connection_params(address: str, interval_ms: float | None = None) -> bytes:
    """Parameters that connect to one random address, listening all the time.

    Without an interval the controller picks one from 30 to 50 ms.
    """
    units = None if interval_ms is None else round(interval_ms / 1.25)
    peer = bytes.fromhex(address.replace(":", ""))[::-1]
    return struct.pack(
        "<HHBB6sBHHHHHH",
        0x0010,  # scan interval and window: 10 ms, continuous
        0x0010,
        0x00,  # use the peer address below
        0x01,  # it is a random address
        peer,
        0x00,  # our own address is public
        24 if units is None else units,  # connection interval, 1.25 ms units
        40 if units is None else units,
        0,  # no skipped events
        200,  # supervision timeout 2 s
        0,
        0,
    )


@dataclass
class Tally:
    """Counts slots, including those where no report was heard at all."""

    heard_reports: int = 0
    sent_reports: int = 0
    heard_slots: int = 0
    sent_slots: int = 0
    connected: int = 0
    replied: int = 0
    rssi: list[int] = field(default_factory=list)
    _last: int | None = None

    def report(self, packet_id: int, rssi: int) -> None:
        """Count a report, and any missed since the last one.

        A lower id is taken as the counter wrapping, so a node that restarts
        during the test makes the count too high.
        """
        first = packet_id if self._last is None else self._last + 1
        ids = [(first + i) % 256 for i in range((packet_id - first) % 256 + 1)]
        self._last = packet_id
        self.heard_reports += 1
        self.sent_reports += len(ids)
        self.sent_slots += sum(i % SLOT_EVERY == 0 for i in ids)
        self.heard_slots += packet_id % SLOT_EVERY == 0
        self.rssi.append(rssi)

    def summary(self) -> dict:
        ordered = sorted(self.rssi)
        return {
            "reports_sent": self.sent_reports,
            "reports_heard": self.heard_reports,
            "slots_sent": self.sent_slots,
            "slots_heard": self.heard_slots,
            "connected": self.connected,
            "replied": self.replied,
            "median_rssi": ordered[len(ordered) // 2] if ordered else None,
        }


class SlotScanner(Scanner):
    """Scanner that can also open and close a connection."""

    def __enter__(self) -> SlotScanner:
        super().__enter__()
        low = (
            (1 << EVT_CMD_COMPLETE)
            | (1 << EVT_CMD_STATUS)
            | (1 << EVT_DISCONNECTION_COMPLETE)
            | (1 << EVT_NUM_COMPLETED_PACKETS)
        )
        types = (1 << HCI_EVENT_PKT) | (1 << HCI_ACLDATA_PKT)
        high = 1 << (EVT_LE_META - 32)
        self._sock.setsockopt(
            socket.SOL_HCI,
            socket.HCI_FILTER,
            struct.pack("<IIIH2x", types, low, high, 0),
        )
        return self

    def receive(self, timeout: float) -> bytes | None:
        self._sock.settimeout(max(timeout, 0.001))
        try:
            return self._sock.recv(512)
        except TimeoutError:
            return None

    def _send(self, ogf: int, ocf: int, params: bytes) -> None:
        """Send a command without waiting, so that no event is thrown away."""
        header = struct.pack("<BHB", HCI_COMMAND_PKT, (ogf << 10) | ocf, len(params))
        self._sock.send(header + params)

    def _wait(self, parse, accept, timeout: float):
        """Return the first parsed event that `accept` agrees to, or None."""
        end = time.monotonic() + timeout
        while (left := end - time.monotonic()) > 0:
            packet = self.receive(left)
            if packet is None:
                break
            event = parse(packet)
            if event is not None and accept(event):
                return event
        return None

    def scan(self, on: bool) -> None:
        self._check(OCF_LE_SET_SCAN_ENABLE, b"\x01\x00" if on else b"\x00\x00")

    def transfer(self, handle: int, seconds: float) -> dict:
        """Send data for a while; report what the node acknowledged."""
        self._send(OGF_LE, OCF_LE_READ_BUFFER_SIZE, b"")
        buffers = self._wait(parse_buffer_size, lambda e: True, 1.0)
        # A count of 0 means LE shares the classic Bluetooth buffers.
        room = buffers[1] if buffers and buffers[1] else 4
        self._send(
            OGF_LE,
            OCF_LE_SET_DATA_LENGTH,
            struct.pack("<HHH", handle, 251, 2120),
        )
        # There is no event if the node only supports short packets.
        length = self._wait(parse_data_length, lambda e: e[0] == handle, 0.4)
        request = struct.pack("<BH", ATT_MTU_REQUEST, WANTED_MTU)
        self._sock.send(att_packet(handle, request))
        answer = self._wait(parse_mtu_response, lambda e: e[0] == handle, 1.0)
        mtu = min(WANTED_MTU, answer[1]) if answer else DEFAULT_MTU

        payload = mtu - 3
        header = struct.pack("<BH", ATT_WRITE_COMMAND, NO_SUCH_ATTRIBUTE)
        data = att_packet(handle, header + bytes(payload))
        sent = acked = 0
        start = last_ack = time.monotonic()
        lost = None
        while (now := time.monotonic()) - start < seconds:
            while sent - acked < room:
                self._sock.send(data)
                sent += 1
            packet = self.receive(min(0.5, start + seconds - now))
            if packet is None:
                continue
            ended = parse_disconnection(packet)
            if ended is not None and ended[0] == handle:
                lost = f"0x{ended[1]:02X}"
                break
            if done := parse_completed(packet, handle):
                acked = min(sent, acked + done)
                last_ack = time.monotonic()
        took = last_ack - start
        return {
            "radio_payload": length[1] if length else 27,
            "mtu": mtu,
            "buffers": room,
            "bytes": acked * payload,
            "seconds": round(took, 2),
            "kb_per_s": round(acked * payload / took / 1000, 2) if took else 0.0,
            "lost": lost,
        }

    def try_connect(
        self, address: str, seconds: float = 0, interval_ms: float | None = None
    ) -> dict:
        """Connect, wait for one answer, disconnect. Scanning must be off.

        With `seconds`, also send data for that long before disconnecting.
        """
        start = time.monotonic()

        def elapsed_ms() -> int:
            return round((time.monotonic() - start) * 1000)

        params = create_connection_params(address, interval_ms)
        self._send(OGF_LE, OCF_LE_CREATE_CONNECTION, params)
        event = self._wait(parse_connection, lambda e: True, CONNECT_TIMEOUT_S)
        if event is None:
            self._send(OGF_LE, OCF_LE_CREATE_CONNECTION_CANCEL, b"")
            # The cancelled attempt ends with one more event. It can also
            # report a connection made at the last moment.
            event = self._wait(parse_connection, lambda e: True, 1.0)
        if event is None or event[0] != 0:
            status = None if event is None else f"0x{event[0]:02X}"
            return {"connected": False, "status": status, "ms": elapsed_ms()}

        handle = event[1]
        result = {"connected": True, "connect_ms": elapsed_ms(), "replied": False}
        # The controller reports a connection before the node has answered
        # once. Only a reply shows that it works in both directions.
        self._send(OGF_LE, OCF_LE_READ_REMOTE_FEATURES, struct.pack("<H", handle))
        reply = self._wait(
            parse_features_reply, lambda e: e[1] == handle, REPLY_TIMEOUT_S
        )
        if reply is not None and reply[0] == 0:
            result["replied"] = True
            result["reply_ms"] = elapsed_ms()
            if seconds:
                with hold_connection(address):
                    result["transfer"] = self.transfer(handle, seconds)
                if result["transfer"]["lost"]:
                    result["disconnect_reason"] = result["transfer"]["lost"]
                    return result
        self._send(
            OGF_LINK_CONTROL,
            OCF_DISCONNECT,
            struct.pack("<HB", handle, REMOTE_USER_TERMINATED),
        )
        ended = self._wait(parse_disconnection, lambda e: e[0] == handle, 3.0)
        result["disconnect_reason"] = None if ended is None else f"0x{ended[1]:02X}"
        return result


def _log(**values) -> None:
    print(json.dumps({"time": time.strftime("%H:%M:%S"), **values}), flush=True)


def run(
    scanner: SlotScanner,
    address: str,
    duration: float,
    tally: Tally,
    transfer_s: float = 0,
    intervals: list[float] | None = None,
) -> None:
    last_heard: tuple[int, float] | None = None
    end = time.monotonic() + duration
    while (left := end - time.monotonic()) > 0:
        packet = scanner.receive(min(left, 5.0))
        if packet is None:
            continue
        for adv in parse_event(packet):
            if adv.address != address:
                continue
            try:
                report = decode_advertisement(adv.data)
            except DecodeError:
                continue
            if report is None or report.packet_id is None:
                continue
            now = time.monotonic()
            if last_heard and last_heard[0] == report.packet_id:
                if now - last_heard[1] < 30:
                    continue  # a repeat within the same burst
            last_heard = (report.packet_id, now)
            tally.report(report.packet_id, adv.rssi)
            values = {"packet_id": report.packet_id, "rssi": adv.rssi}
            if is_connectable_report(packet):
                scanner.scan(False)
                # Take turns, so that each interval sees the same conditions.
                interval = (
                    intervals[tally.connected % len(intervals)] if intervals else None
                )
                result = scanner.try_connect(address, transfer_s, interval)
                if interval is not None:
                    values["interval_ms"] = interval
                scanner.scan(True)
                tally.connected += result["connected"]
                tally.replied += result.get("replied", False)
                values.update(result)
            _log(**values)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("address", type=str.upper, help="the Whisker's address")
    parser.add_argument("--duration", type=float, default=3600, help="seconds")
    parser.add_argument(
        "--transfer",
        type=float,
        default=0,
        metavar="SECONDS",
        help="also send data for this long in each slot and report the rate",
    )
    parser.add_argument(
        "--intervals",
        type=float,
        nargs="+",
        metavar="MS",
        help="connection intervals to take turns with",
    )
    parser.add_argument("--device", type=int, default=0)
    args = parser.parse_args()

    signal.signal(signal.SIGTERM, signal.default_int_handler)
    tally = Tally()
    try:
        with SlotScanner(args.device) as scanner:
            run(
                scanner,
                args.address,
                args.duration,
                tally,
                args.transfer,
                args.intervals,
            )
    except HciError as e:
        print(f"slot_probe: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        pass
    finally:
        _log(summary=tally.summary())
    return 0


if __name__ == "__main__":
    sys.exit(main())

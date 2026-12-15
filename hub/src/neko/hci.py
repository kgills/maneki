"""Bluetooth LE scanning through a raw Linux HCI socket.

BlueZ's D-Bus discovery filters repeated advertisements, which would hide
all but the first report from each Whisker. Talking to the controller
directly lets the listener turn that filtering off. The cost: it needs
root or the CAP_NET_RAW capability (the systemd service uses the latter),
and nothing else may be scanning on the same controller while it runs.

Parsing is separate from the socket so it can be tested on any platform.
"""

from __future__ import annotations

import errno
import socket
import struct
import time
from collections.abc import Iterator
from dataclasses import dataclass

HCI_COMMAND_PKT = 0x01
HCI_EVENT_PKT = 0x04

EVT_CMD_COMPLETE = 0x0E
EVT_CMD_STATUS = 0x0F
EVT_LE_META = 0x3E

LE_ADVERTISING_REPORT = 0x02
LE_EXTENDED_ADVERTISING_REPORT = 0x0D

OGF_LE = 0x08
OCF_LE_SET_SCAN_PARAMETERS = 0x000B
OCF_LE_SET_SCAN_ENABLE = 0x000C

SCAN_TYPE_PASSIVE = 0x00
SCAN_TYPE_ACTIVE = 0x01

# Scan interval and window, in units of 0.625 ms. Equal values scan
# continuously.
SCAN_INTERVAL = 0x0010
SCAN_WINDOW = 0x0010


class HciError(RuntimeError):
    """The controller rejected a command or could not be opened."""


@dataclass(frozen=True)
class Advertisement:
    address: str  # most significant byte first, e.g. "E6:F2:F5:CF:46:18"
    random_address: bool
    rssi: int  # dBm
    data: bytes  # advertising data (AD structures)


def _hint(e: OSError) -> str:
    """A suggested fix for the usual socket errors."""
    if e.errno in (errno.EPERM, errno.EACCES):
        return " (raw Bluetooth access needs root: run with sudo)"
    if e.errno == errno.ENETDOWN:
        return " (Bluetooth is off: run 'bluetoothctl power on')"
    if e.errno == errno.ENODEV:
        return " (no such Bluetooth controller)"
    return ""


def _address(raw: bytes) -> str:
    return ":".join(f"{b:02X}" for b in reversed(raw))


def parse_event(packet: bytes) -> list[Advertisement]:
    """Return the advertisements in one HCI event packet.

    `packet` starts with the HCI packet type byte, as read from the socket.
    Anything that is not a well-formed advertising report gives [].
    """
    if len(packet) < 5 or packet[0] != HCI_EVENT_PKT or packet[1] != EVT_LE_META:
        return []
    subevent = packet[3]
    body = packet[4 : 3 + packet[2]]
    try:
        if subevent == LE_ADVERTISING_REPORT:
            return list(_legacy_reports(body))
        if subevent == LE_EXTENDED_ADVERTISING_REPORT:
            return list(_extended_reports(body))
    except (IndexError, struct.error):
        return []
    return []


def _legacy_reports(body: bytes) -> Iterator[Advertisement]:
    count = body[0]
    i = 1
    for _ in range(count):
        address_type = body[i + 1]
        address = body[i + 2 : i + 8]
        length = body[i + 8]
        data = body[i + 9 : i + 9 + length]
        if len(data) != length:
            raise IndexError("truncated report")
        (rssi,) = struct.unpack_from("b", body, i + 9 + length)
        i += 10 + length
        yield Advertisement(_address(address), bool(address_type & 1), rssi, data)


def _extended_reports(body: bytes) -> Iterator[Advertisement]:
    count = body[0]
    i = 1
    for _ in range(count):
        address_type = body[i + 2]
        address = body[i + 3 : i + 9]
        (rssi,) = struct.unpack_from("b", body, i + 13)
        length = body[i + 23]
        data = body[i + 24 : i + 24 + length]
        if len(data) != length:
            raise IndexError("truncated report")
        i += 24 + length
        yield Advertisement(_address(address), bool(address_type & 1), rssi, data)


class Scanner:
    """Scan on one controller, with duplicate filtering off.

    The scan is passive unless `active` is set. An active scan also sends a
    scan request to every scannable advertiser it hears, which a Whisker
    running the power control prototype uses to measure the path
    (`docs/downlink.md`).

    Use as a context manager; iterate to receive advertisements.
    """

    def __init__(self, device: int = 0, active: bool = False):
        self.device = device
        self.active = active
        self._sock: socket.socket | None = None

    def __enter__(self) -> Scanner:
        if not hasattr(socket, "AF_BLUETOOTH"):
            raise HciError("raw HCI sockets need Linux with Bluetooth support")
        sock = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_RAW, socket.BTPROTO_HCI)
        try:
            sock.bind((self.device,))
            # Receive only events: LE meta, command complete and status.
            type_mask = 1 << HCI_EVENT_PKT
            events_low = (1 << EVT_CMD_COMPLETE) | (1 << EVT_CMD_STATUS)
            events_high = 1 << (EVT_LE_META - 32)
            sock.setsockopt(
                socket.SOL_HCI,
                socket.HCI_FILTER,
                struct.pack("<IIIH2x", type_mask, events_low, events_high, 0),
            )
        except OSError as e:
            sock.close()
            raise HciError(f"cannot open hci{self.device}: {e}{_hint(e)}") from e
        self._sock = sock

        try:
            # Stop any scan left running; failure here is expected and ignored.
            self._command(OCF_LE_SET_SCAN_ENABLE, b"\x00\x00")
            self._check(
                OCF_LE_SET_SCAN_PARAMETERS,
                # type, interval, window, public own address, accept all
                struct.pack(
                    "<BHHBB",
                    SCAN_TYPE_ACTIVE if self.active else SCAN_TYPE_PASSIVE,
                    SCAN_INTERVAL,
                    SCAN_WINDOW,
                    0x00,
                    0x00,
                ),
            )
            # enable, duplicates not filtered
            self._check(OCF_LE_SET_SCAN_ENABLE, b"\x01\x00")
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, *exc) -> None:
        if self._sock is None:
            return
        try:
            self._command(OCF_LE_SET_SCAN_ENABLE, b"\x00\x00")
        except OSError:
            pass
        self._sock.close()
        self._sock = None

    def __iter__(self) -> Iterator[Advertisement]:
        assert self._sock is not None, "use Scanner as a context manager"
        self._sock.settimeout(None)
        while True:
            yield from parse_event(self._sock.recv(512))

    def _command(self, ocf: int, params: bytes, timeout: float = 2.0) -> int | None:
        """Send an LE command; return its status, or None if no reply came."""
        assert self._sock is not None
        opcode = (OGF_LE << 10) | ocf
        header = struct.pack("<BHB", HCI_COMMAND_PKT, opcode, len(params))
        try:
            self._sock.send(header + params)
        except OSError as e:
            raise HciError(f"hci{self.device}: {e}{_hint(e)}") from e
        deadline = time.monotonic() + timeout
        while (remaining := deadline - time.monotonic()) > 0:
            self._sock.settimeout(remaining)
            try:
                packet = self._sock.recv(512)
            except TimeoutError:
                break
            if len(packet) < 7 or packet[0] != HCI_EVENT_PKT:
                continue
            if packet[1] == EVT_CMD_COMPLETE:
                reply_opcode, status = struct.unpack_from("<HB", packet, 4)
            elif packet[1] == EVT_CMD_STATUS:
                status, _, reply_opcode = struct.unpack_from("<BBH", packet, 3)
            else:
                continue
            if reply_opcode == opcode:
                return status
        return None

    def _check(self, ocf: int, params: bytes) -> None:
        status = self._command(ocf, params)
        if status is None:
            raise HciError(f"hci{self.device}: no reply to command 0x{ocf:04X}")
        if status != 0:
            hint = " (is another program scanning?)" if status == 0x0C else ""
            raise HciError(
                f"hci{self.device}: command 0x{ocf:04X} failed with "
                f"status 0x{status:02X}{hint}"
            )

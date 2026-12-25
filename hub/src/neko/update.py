"""Pair with a Whisker, and update its firmware, in its connection slots.

docs/downlink.md describes the slots, pairing and updates. Run as root on
the Pi whose Bluetooth controller hears the node, usually the main Neko:

    sudo neko-update info E6:F2:F5:CF:46:18
    sudo neko-update send E6:F2:F5:CF:46:18 zephyr.signed.bin
    ... | sudo neko-update pair        (scripts/pair-whisker.sh)

The slots are timed from the reports the listener publishes over MQTT.
Nothing else may use the controller while the listener runs (README), so
it is stopped shortly before the slot and started again as soon as the
connection is over: other nodes' reports are missed for about a minute.

The Bluetooth libraries (smpclient, bleak) are imported only where they are
used, so that the rest can be tested on any computer.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import ctypes
import json
import logging
import os
import queue
import re
import select
import socket
import struct
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import paho.mqtt.client as paho

from . import __version__
from .mqtt import DEFAULT_PORT, DEFAULT_PREFIX, check_topic_level

log = logging.getLogger("neko.update")

# A report every 60 s plus a burst of 1.5 s (firmware/app/src/main.c).
REPORT_PERIOD_S = 61.5
# Every fourth report is a slot; in the lamp variant every report is.
DEFAULT_EVERY = 4
# Start connecting this long before the slot: BlueZ scans for the node
# first, and the period drifts a little.
LEAD_S = 15.0
CONNECT_TIMEOUT_S = 40.0
REPORT_WAIT_S = 300.0
DEFAULT_TRIES = 3
LISTENER_SERVICE = "neko-listener"

ADDRESS = re.compile(r"^[0-9A-F]{2}(:[0-9A-F]{2}){5}$")


class UpdateError(Exception):
    pass


def check_address(address: str) -> str:
    address = address.upper()
    if not ADDRESS.match(address):
        raise UpdateError(f"not a Bluetooth address: {address}")
    return address


# --- Out-of-band pairing data ----------------------------------------------


@dataclass(frozen=True)
class Oob:
    """A node's LE Secure Connections OOB data, as its "oob" command gives it."""

    address: str
    random: bool
    rand: bytes
    confirm: bytes


OOB_LINE = re.compile(
    r"^oob ([0-9A-F]{2}(?::[0-9A-F]{2}){5}) (public|random) "
    r"([0-9a-f]{32}) ([0-9a-f]{32})$"
)


def parse_oob_line(line: str) -> Oob:
    m = OOB_LINE.match(line.strip())
    if not m:
        raise UpdateError("not an oob line from a Whisker")
    address, kind, rand, confirm = m.groups()
    return Oob(address, kind == "random", bytes.fromhex(rand), bytes.fromhex(confirm))


# Bluetooth management socket (Linux, docs: BlueZ doc/mgmt-api.txt). btmgmt
# remote-oob does the same, but hangs when run from a script.
AF_BLUETOOTH = 31
BTPROTO_HCI = 1
HCI_CHANNEL_CONTROL = 3
HCI_DEV_NONE = 0xFFFF
MGMT_OP_ADD_REMOTE_OOB_DATA = 0x0021
MGMT_EV_CMD_COMPLETE = 0x0001
MGMT_EV_CMD_STATUS = 0x0002
BDADDR_LE_PUBLIC = 1
BDADDR_LE_RANDOM = 2


def add_remote_oob_command(oob: Oob, index: int) -> bytes:
    """Add Remote OOB Data for an LE node: P-192 values zero, P-256 given."""
    address = bytes.fromhex(oob.address.replace(":", ""))[::-1]
    kind = BDADDR_LE_RANDOM if oob.random else BDADDR_LE_PUBLIC
    params = address + bytes([kind]) + bytes(32) + oob.confirm + oob.rand
    header = struct.pack("<HHH", MGMT_OP_ADD_REMOTE_OOB_DATA, index, len(params))
    return header + params


def command_result(event: bytes, opcode: int) -> int | None:
    """The status in a management event answering opcode, else None."""
    if len(event) < 9:
        return None
    code, _index, _length = struct.unpack_from("<HHH", event)
    if code not in (MGMT_EV_CMD_COMPLETE, MGMT_EV_CMD_STATUS):
        return None
    answered, status = struct.unpack_from("<HB", event, 6)
    return status if answered == opcode else None


def load_remote_oob(oob: Oob, index: int, timeout_s: float = 5.0) -> None:
    """Give the kernel the node's OOB data, for the next pairing with it."""
    # Python's socket module cannot bind to the control channel, nor wrap
    # the socket once bound, so the C library does both.
    libc = ctypes.CDLL(None, use_errno=True)
    fd = libc.socket(AF_BLUETOOTH, socket.SOCK_RAW | socket.SOCK_CLOEXEC, BTPROTO_HCI)
    if fd < 0:
        raise OSError(ctypes.get_errno(), "Bluetooth management socket")
    try:
        address = struct.pack("<HHH", AF_BLUETOOTH, HCI_DEV_NONE, HCI_CHANNEL_CONTROL)
        buf = ctypes.create_string_buffer(address, len(address))
        if libc.bind(fd, buf, len(address)) < 0:
            raise OSError(ctypes.get_errno(), "Bluetooth management socket")
        os.write(fd, add_remote_oob_command(oob, index))
        deadline = time.monotonic() + timeout_s
        while True:
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([fd], [], [], left)[0]:
                raise UpdateError("no answer from the kernel to Add Remote OOB Data")
            status = command_result(os.read(fd, 512), MGMT_OP_ADD_REMOTE_OOB_DATA)
            if status is not None:
                break
    finally:
        os.close(fd)
    if status:
        raise UpdateError(f"Add Remote OOB Data failed: status 0x{status:02x}")


# --- Firmware images ---------------------------------------------------------

IMAGE_MAGIC = 0x96F3B83D
TLV_INFO_MAGIC = 0x6907
TLV_PROT_INFO_MAGIC = 0x6908
TLV_SHA256 = 0x10


@dataclass(frozen=True)
class ImageInfo:
    version: str
    size: int
    sha256: bytes


def image_info(data: bytes) -> ImageInfo:
    """Check that data is a signed MCUboot image; its version and hash.

    The signature itself is checked by MCUboot on the node, against the key
    it was built with (docs/releasing.md).
    """
    if len(data) < 32 or struct.unpack_from("<I", data)[0] != IMAGE_MAGIC:
        raise UpdateError("not an MCUboot image (use zephyr.signed.bin)")
    header_size, protected_size, body_size = struct.unpack_from("<HHI", data, 8)
    major, minor, revision, build = struct.unpack_from("<BBHI", data, 20)
    offset = header_size + body_size
    if protected_size:
        if _u16(data, offset) != TLV_PROT_INFO_MAGIC:
            raise UpdateError("image damaged: protected TLV area missing")
        offset += protected_size
    if _u16(data, offset) != TLV_INFO_MAGIC:
        raise UpdateError("image not signed: no TLV area after the code")
    end = offset + _u16(data, offset + 2)
    if end > len(data):
        raise UpdateError("image cut short")
    offset += 4
    while offset + 4 <= end:
        kind, length = struct.unpack_from("<HH", data, offset)
        if kind == TLV_SHA256 and length == 32:
            version = f"{major}.{minor}.{revision}" + (f"+{build}" if build else "")
            sha256 = data[offset + 4 : offset + 36]
            return ImageInfo(version, len(data), sha256)
        offset += 4 + length
    raise UpdateError("image has no SHA-256")


def _u16(data: bytes, offset: int) -> int | None:
    if offset + 2 > len(data):
        return None
    return struct.unpack_from("<H", data, offset)[0]


def describe_images(images) -> list[str]:
    """One line per image, from MCUmgr's image list."""
    lines = []
    for img in images:
        flags = [
            flag
            for flag in ("active", "confirmed", "pending", "permanent")
            if getattr(img, flag, False)
        ]
        line = f"slot {img.slot}: {img.version} {bytes(img.hash).hex()[:16]}"
        lines.append(" ".join([line, *flags]))
    return lines


def running_image(images):
    return next((img for img in images if getattr(img, "active", False)), None)


def version_key(version: str) -> tuple[int, ...]:
    """(major, minor, patch) of "1.2.3" or "1.2.3+4"; build numbers ignored."""
    try:
        return tuple(int(part) for part in version.split("+")[0].split("."))
    except ValueError:
        raise UpdateError(f"not a version: {version}") from None


def check_not_older(running: str, new: str) -> None:
    if version_key(new) < version_key(running):
        raise UpdateError(
            f"the node runs {running}, newer than {new}: "
            "refused (--allow-downgrade to send it anyway)"
        )


# --- Slot timing --------------------------------------------------------------


def seconds_to_slot(packet_id: int, every: int, period_s: float = REPORT_PERIOD_S):
    """From the start of report packet_id to the start of the next slot.

    A report whose packet id divides by every is a slot. If the report
    heard is one, it is over by the time anyone could connect, so the next.
    """
    return (every - packet_id % every) * period_s


def report_packet_id(payload: bytes) -> int | None:
    try:
        record = json.loads(payload)
    except ValueError:
        return None
    packet_id = record.get("packet_id") if isinstance(record, dict) else None
    return packet_id if isinstance(packet_id, int) else None


class ReportWatcher:
    """The node's reports as the listener publishes them, with their time."""

    def __init__(
        self,
        address: str,
        host: str,
        port: int = DEFAULT_PORT,
        prefix: str = DEFAULT_PREFIX,
        client: paho.Client | None = None,
    ):
        prefix = check_topic_level(prefix, "topic prefix")
        self.topic = (
            f"{prefix}/listener/+/whisker/{check_topic_level(address, 'address')}"
        )
        self.host = host
        self.port = port
        self._reports: queue.SimpleQueue = queue.SimpleQueue()
        self._client = client or paho.Client(paho.CallbackAPIVersion.VERSION2)
        self._client.on_connect = self._on_connect
        self._client.on_message = self._on_message

    def __enter__(self) -> ReportWatcher:
        self._client.connect_async(self.host, self.port, 60)
        self._client.loop_start()
        return self

    def __exit__(self, *exc) -> None:
        self._client.disconnect()
        self._client.loop_stop()

    def next_report(self, timeout_s: float) -> tuple[float, int]:
        """(time.monotonic() when received, packet id) of the next report."""
        try:
            return self._reports.get(timeout=timeout_s)
        except queue.Empty:
            raise UpdateError(
                f"no report from the node in {timeout_s:.0f} s: is the listener "
                "running, and the node in range?"
            ) from None

    def forget(self) -> None:
        """Drop reports received so far, such as those before a restart."""
        while not self._reports.empty():
            self._reports.get_nowait()

    def _on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        if not reason_code.is_failure:
            client.subscribe(self.topic, qos=1)

    def _on_message(self, client, userdata, message) -> None:
        packet_id = report_packet_id(message.payload)
        if packet_id is not None:
            self._reports.put((time.monotonic(), packet_id))


def wait_for_slot(
    watcher,
    every: int,
    lead_s: float = LEAD_S,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """Return lead_s before the node's next slot."""
    heard_at, packet_id = watcher.next_report(REPORT_WAIT_S)
    to_slot = seconds_to_slot(packet_id, every) - (clock() - heard_at)
    log.info("report %d heard; next slot in about %.0f s", packet_id, to_slot)
    if to_slot > lead_s:
        sleep(to_slot - lead_s)


@contextlib.contextmanager
def listener_paused(
    service: str, run: Callable[..., object] = subprocess.run
) -> Iterator[None]:
    """Stop the listener for the connection, then start it again."""
    if not service:
        yield
        return
    run(["systemctl", "stop", service], check=True)
    try:
        yield
    finally:
        try:
            run(["systemctl", "start", service], check=True)
        except subprocess.CalledProcessError:
            log.error("could not start %s again: start it by hand", service)


# --- Bluetooth (needs smpclient and bleak, Linux and root) ------------------


async def _connect(address: str):
    from smpclient import SMPClient
    from smpclient.transport.ble import SMPBLETransport

    client = SMPClient(SMPBLETransport(), address, timeout_s=10)
    await client.connect(CONNECT_TIMEOUT_S)
    return client


async def _disconnect(client) -> None:
    with contextlib.suppress(Exception):
        await client.disconnect()


async def _images(client):
    from smpclient.generics import success
    from smpclient.requests.image_management import ImageStatesRead

    response = await client.request(ImageStatesRead())
    if not success(response):
        raise UpdateError(f"image list refused: {response}")
    return response.images


async def read_images(address: str):
    client = await _connect(address)
    try:
        return await _images(client)
    finally:
        await _disconnect(client)


async def upload(
    address: str, data: bytes, image: ImageInfo, allow_downgrade: bool = False
):
    """Send the image, mark it for a test run and restart the node.

    Returns the images before the upload. If the node already runs this
    image, nothing is sent; nor, unless allowed, if it runs a newer version.
    """
    from smpclient.generics import success
    from smpclient.requests.image_management import ImageStatesWrite
    from smpclient.requests.os_management import ResetWrite

    client = await _connect(address)
    try:
        before = await _images(client)
        running = running_image(before)
        if running is not None and bytes(running.hash) == image.sha256:
            return before
        if running is not None and not allow_downgrade:
            check_not_older(str(running.version), image.version)
        started = time.monotonic()
        reported = 0
        async for offset in client.upload(data, subsequent_timeout_s=10):
            if offset - reported >= 32768 or offset == len(data):
                log.info("sent %d of %d bytes", offset, len(data))
                reported = offset
        seconds = time.monotonic() - started
        log.info("sent in %.1f s (%.1f KB/s)", seconds, len(data) / seconds / 1000)
        response = await client.request(
            ImageStatesWrite(hash=image.sha256, confirm=False)
        )
        if not success(response):
            raise UpdateError(f"the node refused to test the image: {response}")
        response = await client.request(ResetWrite())
        if not success(response):
            raise UpdateError(f"the node refused to restart: {response}")
        return before
    finally:
        await _disconnect(client)


def run_bluetoothctl(*args: str, run: Callable[..., object] = subprocess.run):
    run(["bluetoothctl", *args], check=False, capture_output=True)


async def pair(address: str) -> None:
    from bleak import BleakClient

    client = BleakClient(address, timeout=CONNECT_TIMEOUT_S)
    await client.connect()
    try:
        await client.pair()
    finally:
        with contextlib.suppress(Exception):
            await client.disconnect()


# --- Commands -----------------------------------------------------------------


@dataclass(frozen=True)
class Slots:
    """How to reach a node in its slots."""

    every: int = DEFAULT_EVERY
    listener: str = LISTENER_SERVICE
    tries: int = DEFAULT_TRIES


def in_slots(watcher, slots: Slots, action: Callable[[], object]):
    """Run action in the node's next slot, retrying in later ones."""
    tries = slots.tries
    for attempt in range(1, tries + 1):
        wait_for_slot(watcher, slots.every)
        try:
            with listener_paused(slots.listener):
                return action()
        except UpdateError:
            raise
        except Exception as e:  # Bluetooth errors come in many types.
            log.warning(
                "try %d of %d failed: %s: %s", attempt, tries, type(e).__name__, e
            )
    raise UpdateError(f"no connection in {tries} slots")


def command_info(args, watcher) -> int:
    images = in_slots(
        watcher, slots_from(args), lambda: asyncio.run(read_images(args.address))
    )
    for line in describe_images(images):
        print(line)
    return 0


ALREADY = "already"
SENT = "sent"
UPDATED = "updated"


def send_image(
    watcher,
    address: str,
    data: bytes,
    slots: Slots,
    check: bool = True,
    allow_downgrade: bool = False,
    images_read: Callable[[str], object] | None = None,
    sender: Callable[..., object] | None = None,
) -> str:
    """Send a signed image to a node and, unless check is False, check it runs.

    Returns ALREADY if the node ran it, SENT if not checked, else UPDATED.
    Raises UpdateError if the node refuses it or does not end up running it.
    """
    image = image_info(data)
    log.info(
        "%s: image %s, %d bytes, sha256 %s",
        address,
        image.version,
        image.size,
        image.sha256.hex()[:16],
    )
    read = images_read or (lambda a: asyncio.run(read_images(a)))
    send = sender or (lambda *a: asyncio.run(upload(*a)))
    before = in_slots(
        watcher, slots, lambda: send(address, data, image, allow_downgrade)
    )
    running = running_image(before)
    if running is not None and bytes(running.hash) == image.sha256:
        log.info("%s already runs this image (%s)", address, image.version)
        return ALREADY
    if not check:
        return SENT
    # The node restarts, so its packet ids start again.
    watcher.forget()
    after = in_slots(watcher, slots, lambda: read(address))
    for line in describe_images(after):
        log.info("%s %s", address, line)
    running = running_image(after)
    if running is None or bytes(running.hash) != image.sha256:
        raise UpdateError(f"{address}: the update did not take: old image runs")
    if not getattr(running, "confirmed", False):
        raise UpdateError(f"{address}: the new image runs but is not confirmed")
    return UPDATED


def command_send(args, watcher) -> int:
    result = send_image(
        watcher,
        args.address,
        args.image.read_bytes(),
        slots_from(args),
        check=not args.no_check,
        allow_downgrade=args.allow_downgrade,
    )
    messages = {
        ALREADY: "the node already runs this image",
        SENT: "sent; the node restarts to try it",
        UPDATED: "updated",
    }
    print(messages[result])
    return 0


def slots_from(args) -> Slots:
    return Slots(args.every, args.listener, args.tries)


def command_pair(args, watcher_for: Callable[[str], object]) -> int:
    oob = parse_oob_line(sys.stdin.readline())
    log.info("out-of-band data for %s", oob.address)
    # A stale bond on this side would be used instead of pairing.
    run_bluetoothctl("remove", oob.address)
    load_remote_oob(oob, args.hci)
    with watcher_for(oob.address) as watcher:
        wait_for_slot(watcher, args.every)
        with listener_paused(args.listener):
            # Unless pairable, BlueZ asks for "No bonding" and keeps nothing.
            run_bluetoothctl("pairable", "on")
            try:
                asyncio.run(pair(oob.address))
            finally:
                run_bluetoothctl("pairable", "off")
    print(f"paired with {oob.address}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="neko-update",
        description="Pair with a Whisker, and update its firmware, in its slots.",
    )
    parser.add_argument("--mqtt-host", default="localhost")
    parser.add_argument("--mqtt-port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--topic-prefix", default=DEFAULT_PREFIX)
    parser.add_argument(
        "--every",
        type=int,
        choices=(1, 2, 4),
        default=DEFAULT_EVERY,
        help="every how many reports a slot comes: 4, or 1 for the lamp",
    )
    parser.add_argument(
        "--listener",
        default=LISTENER_SERVICE,
        help="service to stop during a connection ('' for none)",
    )
    parser.add_argument("--hci", type=int, default=0, help="controller index (hciN)")
    parser.add_argument(
        "--tries", type=int, default=DEFAULT_TRIES, help="slots to try in"
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    info = commands.add_parser("info", help="list the node's firmware images")
    info.add_argument("address")
    send = commands.add_parser("send", help="send a signed image and check it runs")
    send.add_argument("address")
    send.add_argument("image", type=Path, help="zephyr.signed.bin")
    send.add_argument(
        "--no-check",
        action="store_true",
        help="do not wait for the next slot to check the new image",
    )
    send.add_argument(
        "--allow-downgrade",
        action="store_true",
        help="send it even if the node runs a newer version",
    )
    commands.add_parser(
        "pair", help="pair, with the node's oob line on stdin (scripts/pair-whisker.sh)"
    )
    rollout = commands.add_parser(
        "rollout", help="send a firmware release to the listed nodes"
    )
    rollout.add_argument("tag", nargs="?", help="fw-vX.Y.Z (default: the newest)")
    rollout.add_argument(
        "--nodes", default="/etc/neko/nodes.toml", help="the node list"
    )
    rollout.add_argument(
        "--repo", default="kgills/maneki", help="GitHub repository of the releases"
    )
    rollout.add_argument(
        "--dry-run", action="store_true", help="show what would happen, send nothing"
    )
    rollout.add_argument(
        "--allow-downgrade",
        action="store_true",
        help="send it even to nodes running a newer version",
    )
    rollout.add_argument(
        "--request",
        type=Path,
        help="take the tag from this request file (neko-api), then remove it",
    )
    rollout.add_argument(
        "--status-file", type=Path, help="write the rollout's progress here, as JSON"
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if args.tries < 1:
        parser.error("--tries must be at least 1")
    dry_run = args.command == "rollout" and args.dry_run
    if os.geteuid() != 0 and not dry_run:
        print(
            "run with sudo: it stops the listener and loads pairing data",
            file=sys.stderr,
        )
        return 1

    def watcher_for(address: str) -> ReportWatcher:
        return ReportWatcher(address, args.mqtt_host, args.mqtt_port, args.topic_prefix)

    try:
        if args.command == "pair":
            return command_pair(args, watcher_for)
        if args.command == "rollout":
            from .rollout import command_rollout

            return command_rollout(args, watcher_for)
        args.address = check_address(args.address)
        with watcher_for(args.address) as watcher:
            if args.command == "info":
                return command_info(args, watcher)
            return command_send(args, watcher)
    except (UpdateError, OSError, ValueError) as e:
        log.error("%s", e)
        return 1


if __name__ == "__main__":
    sys.exit(main())

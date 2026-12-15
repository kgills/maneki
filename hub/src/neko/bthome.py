"""Decode BTHome v2 advertisements, as sent by Whisker.

The format is specified in docs/protocol.md. This module has no I/O and
runs on any platform.
"""

from __future__ import annotations

from dataclasses import dataclass, field

SERVICE_UUID = 0xFCD2

# AD structure types used here.
AD_TYPE_SERVICE_DATA_16 = 0x16


@dataclass(frozen=True)
class ObjectSpec:
    """One BTHome object: its output key, size in bytes, sign and scale."""

    key: str
    size: int
    signed: bool = False
    scale: float = 1


# Objects listed in docs/protocol.md, by object id. Keys carry the unit.
OBJECTS: dict[int, ObjectSpec] = {
    0x00: ObjectSpec("packet_id", 1),
    0x01: ObjectSpec("battery_pct", 1),
    0x02: ObjectSpec("temperature_c", 2, signed=True, scale=0.01),
    0x03: ObjectSpec("humidity_pct", 2, scale=0.01),
    0x0C: ObjectSpec("voltage_v", 2, scale=0.001),
    0x11: ObjectSpec("opening", 1),
    0x15: ObjectSpec("battery_low", 1),
    0x20: ObjectSpec("moisture", 1),
    0x22: ObjectSpec("moving", 1),
}

OBJECT_FIRMWARE = 0xF2  # 3 bytes: patch, minor, major

# A signed count, sent only by the power control prototype. The first one in
# a report is the node's transmit power, the second the signal strength of
# the listener's scan request as the node heard it.
OBJECT_COUNT_INT8 = 0x59
COUNT_INT8_KEYS = ("tx_power_dbm", "heard_rssi_dbm")


class DecodeError(ValueError):
    """The service data is not a BTHome v2 payload this module can read."""


@dataclass
class Report:
    """The decoded content of one BTHome advertisement."""

    values: dict[str, int | float | str] = field(default_factory=dict)
    trigger_based: bool = False
    # First object id not understood. BTHome objects have no length field,
    # so parsing stops there and later objects are not seen.
    unknown_object: int | None = None

    @property
    def packet_id(self) -> int | None:
        value = self.values.get("packet_id")
        return value if isinstance(value, int) else None


def iter_ad_structures(adv_data: bytes):
    """Yield (ad_type, value) for each AD structure; stop at malformed data."""
    i = 0
    while i < len(adv_data):
        length = adv_data[i]
        if length == 0 or i + 1 + length > len(adv_data):
            return
        yield adv_data[i + 1], adv_data[i + 2 : i + 1 + length]
        i += 1 + length


def find_service_data(adv_data: bytes) -> bytes | None:
    """Return the BTHome service data (after the UUID), or None if absent."""
    uuid = SERVICE_UUID.to_bytes(2, "little")
    for ad_type, value in iter_ad_structures(adv_data):
        if ad_type == AD_TYPE_SERVICE_DATA_16 and value[:2] == uuid:
            return value[2:]
    return None


def decode_service_data(data: bytes) -> Report:
    """Decode BTHome service data: the device information byte and objects."""
    if not data:
        raise DecodeError("empty service data")

    info = data[0]
    version = (info >> 5) & 0x07
    if version != 2:
        raise DecodeError(f"BTHome version {version}, expected 2")
    if info & 0x01:
        raise DecodeError("encrypted payload")

    report = Report(trigger_based=bool(info & 0x04))
    i = 1
    counts = 0
    while i < len(data):
        object_id = data[i]
        i += 1

        if object_id == OBJECT_FIRMWARE:
            if i + 3 > len(data):
                raise DecodeError("truncated firmware version")
            patch, minor, major = data[i : i + 3]
            report.values["firmware"] = f"{major}.{minor}.{patch}"
            i += 3
            continue

        if object_id == OBJECT_COUNT_INT8:
            if i + 1 > len(data):
                raise DecodeError("truncated object 0x59")
            if counts >= len(COUNT_INT8_KEYS):
                report.unknown_object = object_id
                break
            report.values[COUNT_INT8_KEYS[counts]] = int.from_bytes(
                data[i : i + 1], "little", signed=True
            )
            counts += 1
            i += 1
            continue

        spec = OBJECTS.get(object_id)
        if spec is None:
            report.unknown_object = object_id
            break
        if i + spec.size > len(data):
            raise DecodeError(f"truncated object 0x{object_id:02X}")

        raw = int.from_bytes(data[i : i + spec.size], "little", signed=spec.signed)
        i += spec.size
        if spec.scale == 1:
            report.values[spec.key] = raw
        else:
            report.values[spec.key] = round(raw * spec.scale, 3)

    return report


def decode_advertisement(adv_data: bytes) -> Report | None:
    """Decode a whole advertisement. None if it carries no BTHome data."""
    service_data = find_service_data(adv_data)
    if service_data is None:
        return None
    return decode_service_data(service_data)

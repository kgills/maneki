#!/usr/bin/env python3
"""Make the drag-and-drop file: MCUboot and the signed application in one UF2.

Usage: make_uf2.py BUILD_FOLDER [-o OUTPUT]

Refuses to write a file that would touch anything outside MCUboot's partition
and slot 0, or that would not start. Needs only Python's standard library.
"""

import argparse
import struct
import sys
from pathlib import Path

# Keep in step with firmware/app/partitions.dtsi.
MCUBOOT = range(0x26000, 0x33000)
SLOT0 = range(0x33000, 0x8F000)
PAGE = 0x1000

# The UF2 bootloader (Adafruit 0.6.0) ignores anything from here up.
UF2_LIMIT = 0xAD000

RAM = range(0x20000000, 0x20040000)
IMAGE_MAGIC = 0x96F3B83D

UF2_MAGIC_START = (0x0A324655, 0x9E5D5157)
UF2_MAGIC_END = 0x0AB16F30
UF2_FLAG_FAMILY = 0x2000
UF2_FAMILY_NRF52840 = 0xADA52840
BLOCK = 256


class ImageError(Exception):
    """The images cannot be flashed safely."""


def parse_hex(text):
    """Return the bytes of an Intel HEX file as {address: value}."""
    data = {}
    base = 0
    for number, line in enumerate(text.split(), 1):
        if not line.startswith(":"):
            raise ImageError(f"line {number}: not Intel HEX")
        record = bytes.fromhex(line[1:])
        if sum(record) & 0xFF or len(record) != record[0] + 5:
            raise ImageError(f"line {number}: bad checksum or length")
        offset, kind = struct.unpack(">HB", record[1:4])
        payload = record[4:-1]
        if kind == 0:
            for index, value in enumerate(payload):
                data[base + offset + index] = value
        elif kind == 1:
            return data
        elif kind == 2:
            base = int.from_bytes(payload, "big") << 4
        elif kind == 4:
            base = int.from_bytes(payload, "big") << 16
        elif kind not in (3, 5):
            raise ImageError(f"line {number}: unknown record type {kind}")
    raise ImageError("no end record: the file is incomplete")


def word(data, address):
    """Return the 32-bit word at address."""
    return int.from_bytes(bytes(data.get(address + i, 0xFF) for i in range(4)), "little")


def check_inside(name, data, region):
    """Check that every byte lies inside region."""
    if not data:
        raise ImageError(f"{name}: empty")
    if min(data) < region.start or max(data) >= region.stop:
        raise ImageError(
            f"{name}: covers {min(data):#x} to {max(data):#x}, "
            f"outside {region.start:#x} to {region.stop - 1:#x}"
        )


def check_vectors(name, data, start, region):
    """Check that start holds a plausible stack pointer and reset address."""
    stack, reset = word(data, start), word(data, start + 4)
    if not RAM.start < stack <= RAM.stop or not reset & 1 or reset - 1 not in region:
        raise ImageError(f"{name}: no valid start address at {start:#x}")


def combine(mcuboot, app):
    """Check both images and return the flash contents to write."""
    trailer = range(SLOT0.stop - PAGE, SLOT0.stop)

    check_inside("MCUboot", mcuboot, MCUBOOT)
    check_vectors("MCUboot", mcuboot, MCUBOOT.start, MCUBOOT)
    check_inside("application", app, range(SLOT0.start, trailer.start))
    if word(app, SLOT0.start) != IMAGE_MAGIC:
        raise ImageError("application: no MCUboot header; is this the signed image?")
    header_size = word(app, SLOT0.start + 8) & 0xFFFF
    check_vectors("application", app, SLOT0.start + header_size, SLOT0)

    # MCUboot keeps its update state at the end of the slot. Blank it, or a
    # state left from an earlier update could undo the image just flashed.
    return {**mcuboot, **app, **dict.fromkeys(trailer, 0xFF)}


def to_uf2(data):
    """Return data as a UF2 file."""
    starts = sorted({address - address % BLOCK for address in data})
    if starts[-1] + BLOCK > UF2_LIMIT:
        raise ImageError(f"the UF2 bootloader cannot write above {UF2_LIMIT:#x}")
    blocks = []
    for number, start in enumerate(starts):
        header = struct.pack(
            "<8I",
            *UF2_MAGIC_START,
            UF2_FLAG_FAMILY,
            start,
            BLOCK,
            number,
            len(starts),
            UF2_FAMILY_NRF52840,
        )
        payload = bytes(data.get(start + i, 0xFF) for i in range(BLOCK))
        blocks.append(header + payload.ljust(476, b"\0") + struct.pack("<I", UF2_MAGIC_END))
    return b"".join(blocks)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("build", type=Path, help="west build folder")
    parser.add_argument("-o", "--output", type=Path, help="default: BUILD/whisker.uf2")
    args = parser.parse_args()
    output = args.output or args.build / "whisker.uf2"

    try:
        mcuboot = parse_hex((args.build / "mcuboot/zephyr/zephyr.hex").read_text())
        app = parse_hex((args.build / "app/zephyr/zephyr.signed.hex").read_text())
        image = to_uf2(combine(mcuboot, app))
    except (ImageError, OSError, ValueError) as error:
        sys.exit(f"make_uf2: {error}")

    output.write_bytes(image)
    print(f"MCUboot      {len(mcuboot):7d} of {len(MCUBOOT)} bytes")
    print(f"application  {len(app):7d} of {len(SLOT0) - PAGE} bytes")
    print(f"wrote {output}")


if __name__ == "__main__":
    main()

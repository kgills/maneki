#!/usr/bin/env python3
"""Gather a firmware release's files from CI's build folders.

Usage:
  release_files.py tag                      print the release tag, fw-vX.Y.Z
  release_files.py notes                    print the release notes
  release_files.py gather OUT NAME=BUILD... write the release files to OUT

For each variant NAME built in BUILD, gather writes whisker-fw-vX.Y.Z-NAME.uf2
(to flash over USB), .bin (the signed image, to send over Bluetooth) and
.elf (for debugging), and adds the variant to manifest.json, which is what
Neko reads to update nodes (docs/releasing.md), and SOURCE_COMMIT. The
notes are the version's section of firmware/CHANGELOG.md, headed
"## fw-vX.Y.Z (date)".

Refuses a build whose image version is not the one in firmware/app/VERSION,
and notes for a version with no changelog section. Needs only Python's
standard library. Run from the repository's top folder.
"""

import argparse
import json
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

VERSION_FILE = Path("firmware/app/VERSION")
CHANGELOG = Path("firmware/CHANGELOG.md")

IMAGE_MAGIC = 0x96F3B83D
TLV_INFO_MAGIC = 0x6907
TLV_PROT_INFO_MAGIC = 0x6908
TLV_SHA256 = 0x10

VARIANT_NAME = re.compile(r"^[a-z][a-z0-9-]*$")


class ReleaseError(Exception):
    """The release cannot be made from these files."""


def read_version(text):
    """The release version from the contents of firmware/app/VERSION."""
    fields = {}
    for line in text.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            fields[key.strip()] = value.strip()
    try:
        major, minor, patch = (
            int(fields[k]) for k in ("VERSION_MAJOR", "VERSION_MINOR", "PATCHLEVEL")
        )
    except (KeyError, ValueError) as e:
        raise ReleaseError(f"VERSION: no valid {e}") from None
    if fields.get("VERSION_TWEAK", "0") not in ("", "0"):
        raise ReleaseError("VERSION: a release has VERSION_TWEAK = 0")
    extra = fields.get("EXTRAVERSION", "")
    if extra and not re.fullmatch(r"[a-z0-9]+(\.[0-9]+)?", extra):
        raise ReleaseError(f"VERSION: EXTRAVERSION {extra!r} cannot go in a tag")
    version = f"{major}.{minor}.{patch}"
    return version + (f"-{extra}" if extra else "")


def tag_for(version):
    return f"fw-v{version}"


def release_notes(changelog, tag):
    """The changelog section headed "## <tag>", without its heading."""
    lines = changelog.splitlines()
    heading = re.compile(rf"^## {re.escape(tag)}(\s|$)")
    for i, line in enumerate(lines):
        if heading.match(line):
            body = []
            for line in lines[i + 1 :]:
                if line.startswith("## "):
                    break
                body.append(line)
            notes = "\n".join(body).strip()
            if not notes:
                raise ReleaseError(f"CHANGELOG: the section for {tag} is empty")
            return notes + "\n"
    raise ReleaseError(f'CHANGELOG: no section "## {tag} (date)"')


def image_info(data):
    """Version (major.minor.patch) and SHA-256 of a signed MCUboot image.

    The SHA-256 is the image's own, from its TLV area: what MCUmgr reports
    for the image on a node.
    """
    if len(data) < 32 or struct.unpack_from("<I", data)[0] != IMAGE_MAGIC:
        raise ReleaseError("not an MCUboot image")
    header_size, protected_size, body_size = struct.unpack_from("<HHI", data, 8)
    major, minor, revision = struct.unpack_from("<BBH", data, 20)
    offset = header_size + body_size
    if protected_size:
        if _u16(data, offset) != TLV_PROT_INFO_MAGIC:
            raise ReleaseError("image damaged: protected TLV area missing")
        offset += protected_size
    if _u16(data, offset) != TLV_INFO_MAGIC:
        raise ReleaseError("image not signed: no TLV area")
    end = offset + _u16(data, offset + 2)
    if end > len(data):
        raise ReleaseError("image cut short")
    offset += 4
    while offset + 4 <= end:
        kind, length = struct.unpack_from("<HH", data, offset)
        if kind == TLV_SHA256 and length == 32:
            return f"{major}.{minor}.{revision}", data[offset + 4 : offset + 36].hex()
        offset += 4 + length
    raise ReleaseError("image has no SHA-256")


def _u16(data, offset):
    if offset + 2 > len(data):
        return None
    return struct.unpack_from("<H", data, offset)[0]


def read_config(text):
    """CONFIG_ symbols set in a Zephyr .config, as strings."""
    config = {}
    for line in text.splitlines():
        m = re.match(r"^(CONFIG_\w+)=(.*)$", line)
        if m:
            config[m.group(1)] = m.group(2).strip('"')
    return config


def slot_every(config):
    """Every how many reports the node has a connection slot, or None."""
    if config.get("CONFIG_WHISKER_CONNECT_SLOT") != "y":
        return None
    if config.get("CONFIG_WHISKER_CONNECT_EVERY"):
        return int(config["CONFIG_WHISKER_CONNECT_EVERY"])
    return 4


def gather_variant(name, build, out, version):
    """Copy one variant's files into out; its manifest entry."""
    if not VARIANT_NAME.match(name):
        raise ReleaseError(f"variant name {name!r}: lower case letters and digits")
    zephyr = build / "app" / "zephyr"
    sources = {
        "uf2": build / "whisker.uf2",
        "bin": zephyr / "zephyr.signed.bin",
        "elf": zephyr / "zephyr.elf",
    }
    for path in [*sources.values(), zephyr / ".config"]:
        if not path.is_file():
            raise ReleaseError(f"{name}: {path} missing")
    image = sources["bin"].read_bytes()
    image_version, image_sha256 = image_info(image)
    if image_version != version.split("-")[0]:
        raise ReleaseError(
            f"{name}: image version {image_version}, VERSION says {version}"
        )
    every = slot_every(read_config((zephyr / ".config").read_text()))
    entry = {"image_sha256": image_sha256, "image_size": len(image)}
    entry["slot_every"] = every
    for kind, source in sources.items():
        target = f"whisker-{tag_for(version)}-{name}.{kind}"
        shutil.copyfile(source, out / target)
        entry[kind] = target
    return entry


def gather(out, builds, version, commit):
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise ReleaseError(f"{out} is not empty")
    variants = {}
    for name, build in builds:
        if name in variants:
            raise ReleaseError(f"variant {name} given twice")
        variants[name] = gather_variant(name, build, out, version)
    manifest = {
        "tag": tag_for(version),
        "version": version,
        "commit": commit,
        "variants": variants,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    (out / "SOURCE_COMMIT").write_text(commit + "\n")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("tag", help="print the release tag")
    commands.add_parser("notes", help="print the release notes")
    gather_parser = commands.add_parser("gather", help="write the release files")
    gather_parser.add_argument("out", type=Path)
    gather_parser.add_argument("builds", nargs="+", metavar="NAME=BUILD")
    args = parser.parse_args()
    try:
        version = read_version(VERSION_FILE.read_text())
        if args.command == "tag":
            print(tag_for(version))
            return 0
        if args.command == "notes":
            print(release_notes(CHANGELOG.read_text(), tag_for(version)), end="")
            return 0
        builds = []
        for item in args.builds:
            name, sep, build = item.partition("=")
            if not sep:
                raise ReleaseError(f"{item}: give NAME=BUILD")
            builds.append((name, Path(build)))
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True
        ).stdout.strip()
        manifest = gather(args.out, builds, version, commit)
    except (ReleaseError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    for name, entry in manifest["variants"].items():
        every = entry["slot_every"]
        slot = f"slot every {every} reports" if every else "no slot"
        print(f"{name}: {entry['bin']}, image {entry['image_sha256'][:16]}, {slot}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Run with: python3 -m unittest discover firmware/scripts/tests"""

import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

import release_files as r

REPO = Path(__file__).parents[3]
VERSION = """VERSION_MAJOR = 1
VERSION_MINOR = 2
PATCHLEVEL = 3
VERSION_TWEAK = 0
EXTRAVERSION =
"""
SHA = bytes(range(32))


def make_image(version=(1, 2, 3), protected=b"", body=b"\xaa" * 64):
    header = struct.pack(
        "<IIHHII", r.IMAGE_MAGIC, 0, 0x200, len(protected), len(body), 0
    ) + struct.pack("<BBHI", *version, 0)
    tlvs = struct.pack("<HH", 0x10, 32) + SHA + struct.pack("<HH", 0x22, 4) + b"sign"
    info = struct.pack("<HH", r.TLV_INFO_MAGIC, 4 + len(tlvs)) + tlvs
    return header.ljust(0x200, b"\0") + body + protected + info


def make_build(root, name, config, image=None):
    build = root / name
    zephyr = build / "app" / "zephyr"
    zephyr.mkdir(parents=True)
    (build / "whisker.uf2").write_bytes(b"uf2")
    (zephyr / "zephyr.signed.bin").write_bytes(image or make_image())
    (zephyr / "zephyr.elf").write_bytes(b"elf")
    (zephyr / ".config").write_text(config)
    return build


class Version(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(r.read_version(VERSION), "1.2.3")
        self.assertEqual(r.tag_for("1.2.3"), "fw-v1.2.3")

    def test_extra(self):
        text = VERSION.replace("EXTRAVERSION =", "EXTRAVERSION = rc1")
        self.assertEqual(r.read_version(text), "1.2.3-rc1")

    def test_refuses(self):
        for text in (
            VERSION.replace("VERSION_TWEAK = 0", "VERSION_TWEAK = 3"),
            VERSION.replace("PATCHLEVEL = 3", "PATCHLEVEL = x"),
            VERSION.replace("PATCHLEVEL = 3\n", ""),
            VERSION.replace("EXTRAVERSION =", "EXTRAVERSION = a b"),
        ):
            with self.subTest(text=text), self.assertRaises(r.ReleaseError):
                r.read_version(text)

    def test_repository_version_reads(self):
        r.read_version((REPO / "firmware/app/VERSION").read_text())


class Notes(unittest.TestCase):
    CHANGELOG = """# Firmware changelog

## Unreleased

- Next thing.

## fw-v1.2.3 (2027-01-05)

- Pairing.
- Updates.

## fw-v1.2.2 (2027-01-01)

- Old.
"""

    def test_section(self):
        notes = r.release_notes(self.CHANGELOG, "fw-v1.2.3")
        self.assertEqual(notes, "- Pairing.\n- Updates.\n")

    def test_not_a_prefix_match(self):
        with self.assertRaises(r.ReleaseError):
            r.release_notes(self.CHANGELOG, "fw-v1.2")

    def test_missing_or_empty(self):
        with self.assertRaisesRegex(r.ReleaseError, "no section"):
            r.release_notes(self.CHANGELOG, "fw-v9.9.9")
        with self.assertRaisesRegex(r.ReleaseError, "empty"):
            r.release_notes("## fw-v1.0.0\n\n## fw-v0.9.0\n- x\n", "fw-v1.0.0")


class Image(unittest.TestCase):
    def test_info(self):
        self.assertEqual(r.image_info(make_image()), ("1.2.3", SHA.hex()))

    def test_protected_tlvs(self):
        protected = struct.pack("<HH", r.TLV_PROT_INFO_MAGIC, 8) + b"\0" * 4
        self.assertEqual(r.image_info(make_image(protected=protected))[1], SHA.hex())

    def test_refuses(self):
        image = make_image()
        for data, message in (
            (b"\0" * 64, "not an MCUboot image"),
            (image[: 0x200 + 64], "not signed"),
            (image[:-8], "cut short"),
        ):
            with self.subTest(message), self.assertRaisesRegex(r.ReleaseError, message):
                r.image_info(data)


class Config(unittest.TestCase):
    def test_slot_every(self):
        self.assertIsNone(r.slot_every(r.read_config("CONFIG_FOO=y\n")))
        slot = "CONFIG_WHISKER_CONNECT_SLOT=y\nCONFIG_WHISKER_CONNECT_EVERY=1\n"
        self.assertEqual(r.slot_every(r.read_config(slot)), 1)
        self.assertEqual(r.slot_every({"CONFIG_WHISKER_CONNECT_SLOT": "y"}), 4)


class Gather(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.out = self.root / "out"

    def tearDown(self):
        self.tmp.cleanup()

    def test_gather(self):
        plain = make_build(self.root, "plain", "CONFIG_BT=y\n")
        lamp = make_build(
            self.root,
            "light",
            "CONFIG_WHISKER_CONNECT_SLOT=y\nCONFIG_WHISKER_CONNECT_EVERY=1\n",
        )
        r.gather(self.out, [("plain", plain), ("lamp", lamp)], "1.2.3", "abc")
        files = sorted(p.name for p in self.out.iterdir())
        self.assertEqual(
            files,
            [
                "SOURCE_COMMIT",
                "manifest.json",
                "whisker-fw-v1.2.3-lamp.bin",
                "whisker-fw-v1.2.3-lamp.elf",
                "whisker-fw-v1.2.3-lamp.uf2",
                "whisker-fw-v1.2.3-plain.bin",
                "whisker-fw-v1.2.3-plain.elf",
                "whisker-fw-v1.2.3-plain.uf2",
            ],
        )
        manifest = json.loads((self.out / "manifest.json").read_text())
        self.assertEqual(manifest["tag"], "fw-v1.2.3")
        self.assertEqual(manifest["commit"], "abc")
        lamp_entry = manifest["variants"]["lamp"]
        self.assertEqual(lamp_entry["slot_every"], 1)
        self.assertEqual(lamp_entry["image_sha256"], SHA.hex())
        self.assertEqual(lamp_entry["bin"], "whisker-fw-v1.2.3-lamp.bin")
        self.assertIsNone(manifest["variants"]["plain"]["slot_every"])

    def test_prerelease_version_matches_image(self):
        build = make_build(self.root, "b", "")
        r.gather(self.out, [("plain", build)], "1.2.3-rc1", "abc")
        self.assertTrue((self.out / "whisker-fw-v1.2.3-rc1-plain.bin").is_file())

    def test_refuses_wrong_version(self):
        build = make_build(self.root, "b", "", make_image(version=(1, 2, 4)))
        with self.assertRaisesRegex(r.ReleaseError, "image version 1.2.4"):
            r.gather(self.out, [("whisker", build)], "1.2.3", "abc")

    def test_refuses_missing_file(self):
        build = make_build(self.root, "b", "")
        (build / "whisker.uf2").unlink()
        with self.assertRaisesRegex(r.ReleaseError, "missing"):
            r.gather(self.out, [("whisker", build)], "1.2.3", "abc")

    def test_refuses_bad_or_repeated_name(self):
        build = make_build(self.root, "b", "")
        with self.assertRaisesRegex(r.ReleaseError, "variant name"):
            r.gather(self.out, [("Whisker", build)], "1.2.3", "abc")
        with self.assertRaisesRegex(r.ReleaseError, "twice"):
            r.gather(
                self.root / "o2", [("a", build), ("a", build)], "1.2.3", "c"
            )

    def test_refuses_non_empty_out(self):
        self.out.mkdir()
        (self.out / "old").write_text("")
        with self.assertRaisesRegex(r.ReleaseError, "not empty"):
            r.gather(self.out, [], "1.2.3", "abc")


if __name__ == "__main__":
    unittest.main()

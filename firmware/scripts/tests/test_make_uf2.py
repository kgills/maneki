"""Run with: python3 -m unittest discover firmware/scripts/tests"""

import re
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

import make_uf2 as m

PARTITIONS = Path(__file__).parents[2] / "app/partitions.dtsi"


def image(start, *words):
    return dict(enumerate(struct.pack(f"<{len(words)}I", *words), start))


def mcuboot(start=m.MCUBOOT.start, reset=0x26101):
    return image(start, 0x20001000, reset)


def app(magic=m.IMAGE_MAGIC, reset=0x33301):
    header = image(m.SLOT0.start, magic, 0, 0x200)
    return {**header, **image(m.SLOT0.start + 0x200, 0x20002000, reset)}


class ParseHex(unittest.TestCase):
    def test_extended_address(self):
        text = ":020000040003F7\n:0430000001020304C2\n:00000001FF\n"
        self.assertEqual(m.parse_hex(text), image(0x33000, 0x04030201))

    def test_rejects_damage(self):
        for text in (":0430000001020304C3\n:00000001FF", ":0430000001020304C2", "hello"):
            with self.subTest(text), self.assertRaises(m.ImageError):
                m.parse_hex(text)


class Combine(unittest.TestCase):
    def test_blanks_update_state(self):
        data = m.combine(mcuboot(), app())
        page = range(0x8E000, 0x8F000)
        self.assertTrue(all(data[address] == 0xFF for address in page))
        self.assertEqual(max(data), 0x8EFFF)

    def test_rejects_mcuboot_over_uf2_bootloader(self):
        with self.assertRaisesRegex(m.ImageError, "outside"):
            m.combine(mcuboot(start=0xF4000, reset=0xF4101), app())

    def test_rejects_mcuboot_running_into_slot0(self):
        with self.assertRaisesRegex(m.ImageError, "outside"):
            m.combine({**mcuboot(), 0x33000: 0}, app())

    def test_rejects_app_over_update_state(self):
        with self.assertRaisesRegex(m.ImageError, "outside"):
            m.combine(mcuboot(), {**app(), 0x8E000: 0})

    def test_rejects_unsigned_app(self):
        with self.assertRaisesRegex(m.ImageError, "signed"):
            m.combine(mcuboot(), app(magic=0xFFFFFFFF))

    def test_rejects_bad_start_addresses(self):
        with self.assertRaisesRegex(m.ImageError, "start address"):
            m.combine(mcuboot(reset=0x33301), app())
        with self.assertRaisesRegex(m.ImageError, "start address"):
            m.combine(mcuboot(), app(reset=0x26101))


class Uf2(unittest.TestCase):
    def test_blocks(self):
        uf2 = m.to_uf2(m.combine(mcuboot(), app()))
        self.assertEqual(len(uf2) % 512, 0)
        count = len(uf2) // 512
        for number in range(count):
            block = uf2[number * 512 : (number + 1) * 512]
            fields = struct.unpack("<8I", block[:32])
            self.assertEqual(fields[:2], m.UF2_MAGIC_START)
            self.assertEqual(fields[4:], (256, number, count, 0xADA52840))
            self.assertEqual(struct.unpack("<I", block[-4:])[0], m.UF2_MAGIC_END)

    def test_rejects_addresses_the_bootloader_ignores(self):
        with self.assertRaisesRegex(m.ImageError, "cannot write"):
            m.to_uf2({0xAD000: 0})


class Layout(unittest.TestCase):
    """The script's addresses must match the devicetree."""

    def setUp(self):
        found = re.findall(
            r"(\w+): partition@(\w+) \{[^}]*reg = <(\w+) (\w+)>", PARTITIONS.read_text()
        )
        self.parts = {}
        for name, unit, start, size in found:
            self.assertEqual(int(unit, 16), int(start, 16), name)
            self.parts[name] = range(int(start, 16), int(start, 16) + int(size, 16))

    def test_matches_script(self):
        self.assertEqual(self.parts["boot_partition"], m.MCUBOOT)
        self.assertEqual(self.parts["slot0_partition"], m.SLOT0)

    def test_no_gaps_or_overlaps(self):
        parts = sorted(self.parts.values(), key=lambda part: part.start)
        self.assertEqual((parts[0].start, parts[-1].stop), (0, 0x100000))
        for before, after in zip(parts, parts[1:]):
            self.assertEqual(before.stop, after.start)

    def test_slot1_is_one_page_larger(self):
        slot0, slot1 = self.parts["slot0_partition"], self.parts["slot1_partition"]
        self.assertEqual(len(slot1), len(slot0) + m.PAGE)


if __name__ == "__main__":
    unittest.main()

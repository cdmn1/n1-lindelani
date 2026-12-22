#!/usr/bin/env python3
"""Synthetic tests for the Windows NAOMI image packager; contains no ROM data."""
import importlib.util
import struct
import sys
import tempfile
import types
import unittest
from pathlib import Path


class FakeRegion:
    REGION_JAPAN = 0
    REGION_USA = 1
    REGION_EXPORT = 2
    REGION_KOREA = 3
    REGION_AUSTRALIA = 4


class FakeSection:
    def __init__(self, offset, length, load_address):
        self.offset = offset
        self.length = length
        self.load_address = load_address


class FakeExecutable:
    def __init__(self, sections, entrypoint):
        self.sections = sections
        self.entrypoint = entrypoint


class FakeRom:
    @classmethod
    def default(cls):
        return cls()

    def __init__(self):
        self.data = b"H" * 1280


fake_naomi = types.ModuleType("naomi")
fake_naomi.NaomiExecutable = FakeExecutable
fake_naomi.NaomiRom = FakeRom
fake_naomi.NaomiRomRegionEnum = FakeRegion
fake_naomi.NaomiRomSection = FakeSection
sys.modules["naomi"] = fake_naomi

SCRIPT = Path(__file__).resolve().parents[1] / "package-image.py"
spec = importlib.util.spec_from_file_location("package_image", SCRIPT)
package_image = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package_image)


class PackageImageTests(unittest.TestCase):
    def test_romfs_header_entries_and_file_payload(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "alpha.bin").write_bytes(b"abc")
            (root / "beta.bin").write_bytes(b"abc")
            (root / "nested").mkdir()
            (root / "nested" / "inside.dat").write_bytes(b"12345")

            image = package_image.build_romfs(root)
            self.assertEqual(image[:6], b"ROMFS\0")
            major, minor, signature, root_entries = struct.unpack_from("<BBII", image, 6)
            self.assertEqual((major, minor), (1, 0))
            self.assertEqual(signature, 0x11291985)
            self.assertEqual(root_entries, 5)  # . .. alpha beta nested
            self.assertIn(b"inside.dat", image)
            self.assertIn(b"12345", image)

    def test_image_places_executable_then_aligned_romfs(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            core = root / "core.bin"
            roms = root / "roms"
            output = root / "lindelani.bin"
            core_bytes = b"CORE-EXECUTABLE!"
            core.write_bytes(core_bytes)
            roms.mkdir()
            (roms / "rom.dat").write_bytes(b"synthetic-rom-data")

            package_image.validate_romset = lambda directory: None
            package_image.build_image(core, roms, output)

            result = output.read_bytes()
            self.assertEqual(result[:1280], b"H" * 1280)
            self.assertEqual(result[1280:1280 + len(core_bytes)], core_bytes)
            romfs_offset = (1280 + len(core_bytes) + 3) & ~3
            self.assertEqual(result[romfs_offset:romfs_offset + 6], b"ROMFS\0")
            self.assertEqual(output.stat().st_size, len(result))

    def test_rejects_empty_executable(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            core = root / "empty.bin"
            core.write_bytes(b"")
            roms = root / "roms"
            roms.mkdir()
            with self.assertRaisesRegex(ValueError, "Missing or empty"):
                package_image.build_image(core, roms, root / "out.bin")


if __name__ == "__main__":
    unittest.main()

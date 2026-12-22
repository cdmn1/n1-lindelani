#!/usr/bin/env python3
"""Validate the locally supplied Moonwalker/System 18 ROM set before ROMFS packaging."""
import os
import sys
import zlib

EXPECTED = {
    "epr-13235.a6": 0x40000,
    "epr-13234.a5": 0x40000,
    "317-0159.key": 0x2000,
    "mpr-13216.b1": 0x40000,
    "mpr-13217.b2": 0x40000,
    "mpr-13218.b3": 0x40000,
    "mpr-13231.a11": 0x40000,
    "mpr-13230.a10": 0x40000,
    "mpr-13229.a9": 0x40000,
    "epr-13228.a8": 0x40000,
    "mpr-13224.b11": 0x40000,
    "mpr-13223.b10": 0x40000,
    "mpr-13222.b9": 0x40000,
    "epr-13221.b8": 0x40000,
    "315-5437.ic4": 0x1000,
    "epr-13225.a4": 0x20000,
    "mpr-13219.b4": 0x40000,
    "mpr-13220.b5": 0x40000,
    "mpr-13249.b6": 0x40000,
}

# CRC32 values from MoonDancer's pinned tools/mwalk.py / MAME ROM manifest.
EXPECTED_CRC32 = {
    "epr-13235.a6": 0x6983E129,
    "epr-13234.a5": 0xC9FD20F2,
    "317-0159.key": 0x507838F0,
    "mpr-13216.b1": 0x862D2C03,
    "mpr-13217.b2": 0x7D1AC3EC,
    "mpr-13218.b3": 0x56D3393C,
    "mpr-13231.a11": 0xA5E96346,
    "mpr-13230.a10": 0x9550091F,
    "mpr-13229.a9": 0xF40DC45D,
    "epr-13228.a8": 0xDE3786BE,
    "mpr-13224.b11": 0xC59F107B,
    "mpr-13223.b10": 0x364F60FF,
    "mpr-13222.b9": 0x523DF3ED,
    "epr-13221.b8": 0x9AE7546A,
    "315-5437.ic4": 0x4BF63BC1,
    "epr-13225.a4": 0x56C2E82B,
    "mpr-13219.b4": 0x19E2061F,
    "mpr-13220.b5": 0x58D4D9CE,
    "mpr-13249.b6": 0x623EDC5D,
}


def main():
    if len(sys.argv) != 2:
        print("usage: check-romset.py ROM_DIRECTORY", file=sys.stderr)
        return 2

    directory = sys.argv[1]
    errors = []
    for name, expected_size in EXPECTED.items():
        path = os.path.join(directory, name)
        try:
            with open(path, "rb") as source:
                data = source.read()
        except OSError:
            errors.append(f"missing or unreadable: {name}")
            continue

        if len(data) != expected_size:
            errors.append(
                f"wrong size: {name}: {len(data)} bytes "
                f"(expected {expected_size})"
            )
            continue

        actual_crc = zlib.crc32(data) & 0xFFFFFFFF
        expected_crc = EXPECTED_CRC32[name]
        if actual_crc != expected_crc:
            errors.append(
                f"CRC32 mismatch: {name}: {actual_crc:08x} "
                f"(expected {expected_crc:08x})"
            )

    if errors:
        print("Moonwalker ROM set validation failed:", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        return 1

    print(f"Validated {len(EXPECTED)} Moonwalker ROM/key files (size and CRC32) in {directory}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

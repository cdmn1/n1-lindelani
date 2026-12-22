#!/usr/bin/env python3
"""Validate the locally supplied Moonwalker/System 18 ROM set before ROMFS packaging."""
import os
import sys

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


def main():
    if len(sys.argv) != 2:
        print("usage: check-romset.py ROM_DIRECTORY", file=sys.stderr)
        return 2

    directory = sys.argv[1]
    errors = []
    for name, expected_size in EXPECTED.items():
        path = os.path.join(directory, name)
        try:
            actual_size = os.path.getsize(path)
        except OSError:
            errors.append(f"missing: {name}")
            continue
        if actual_size != expected_size:
            errors.append(
                f"wrong size: {name}: {actual_size} bytes "
                f"(expected {expected_size})"
            )

    if errors:
        print("Moonwalker ROM set validation failed:", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        return 1

    print(f"Validated {len(EXPECTED)} required ROM/key files in {directory}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

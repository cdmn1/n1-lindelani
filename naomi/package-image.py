#!/usr/bin/env python3
"""Build a NAOMI ROM image on Windows from a prebuilt core and local ROM set.

The core executable is produced by the pinned SH-4 build. ROM files are validated
and packaged locally; no ROM or ROM-derived source is uploaded anywhere.
"""

import argparse
import datetime
import hashlib
import os
from pathlib import Path
import struct
import sys
from typing import Dict, Optional, Tuple

from naomi import NaomiExecutable, NaomiRom, NaomiRomRegionEnum, NaomiRomSection

ROMFS_MAGIC = b"ROMFS\0"
ROMFS_VERSION = (1, 0)
ROMFS_SIGNATURE = 0x11291985
ROMFS_TYPE_DIR = 1
ROMFS_TYPE_FILE = 2
HEADER_ENTRY_SIZE = 256


def _romfs_directory(directory: Path, parent: Optional[int], parent_entries: Optional[int]) -> Tuple[int, bytes]:
    names = sorted(os.listdir(directory))
    header_length = (len(names) + 2) * HEADER_ENTRY_SIZE
    deduplicated: Dict[str, Tuple[int, int, str]] = {}
    entries = {
        ".": (0, ROMFS_TYPE_DIR, len(names) + 2),
        "..": (parent if parent is not None else 0, ROMFS_TYPE_DIR,
              parent_entries if parent_entries is not None else len(names) + 2),
    }
    data = bytearray()
    for name in names:
        path = directory / name
        if path.is_symlink():
            raise ValueError(f"ROMFS does not support symbolic links: {path}")
        if path.is_file():
            payload = path.read_bytes()
            digest = hashlib.md5(payload).hexdigest()
            original = deduplicated.get(digest)
            if original is not None and original[0] == len(payload):
                entries[name] = (header_length + original[1], ROMFS_TYPE_FILE, len(payload))
                continue
            original_offset = len(data)
            entries[name] = (header_length + original_offset, ROMFS_TYPE_FILE, len(payload))
            deduplicated[digest] = (len(payload), original_offset, name)
            data.extend(payload)
            data.extend(b"\0" * ((-len(data)) % 4))
        elif path.is_dir():
            child_count, child_data = _romfs_directory(
                path, -(header_length + len(data)), len(names) + 2
            )
            entries[name] = (header_length + len(data), ROMFS_TYPE_DIR, child_count)
            data.extend(child_data)
        else:
            raise ValueError(f"Unsupported ROMFS filesystem entry: {path}")

    header = bytearray()
    for name, (offset, kind, size) in entries.items():
        encoded = name.encode("utf-8")
        if len(encoded) > HEADER_ENTRY_SIZE - 12:
            raise ValueError(f"ROMFS filename is too long: {name}")
        header.extend(struct.pack("<iII", offset, size, kind))
        header.extend(encoded)
        header.extend(b"\0" * (HEADER_ENTRY_SIZE - 12 - len(encoded)))
    if len(header) != header_length:
        raise AssertionError("ROMFS directory header size mismatch")
    return len(entries), bytes(header + data)


def build_romfs(directory: Path) -> bytes:
    count, contents = _romfs_directory(directory, None, None)
    return ROMFS_MAGIC + struct.pack("<BBII", *ROMFS_VERSION, ROMFS_SIGNATURE, count) + contents


def validate_romset(directory: Path) -> None:
    validator = Path(__file__).with_name("check-romset.py")
    import subprocess
    subprocess.run([sys.executable, str(validator), str(directory)], check=True)


def build_image(core_path: Path, rom_directory: Path, output_path: Path, validate: bool = True) -> None:
    if not core_path.is_file() or core_path.stat().st_size == 0:
        raise ValueError(f"Missing or empty NAOMI core executable: {core_path}")
    if not rom_directory.is_dir():
        raise ValueError(f"ROM directory does not exist: {rom_directory}")

    if validate:
        validate_romset(rom_directory)
    romfs = build_romfs(rom_directory)
    core = core_path.read_bytes()

    header = NaomiRom.default()
    header.publisher = "cdmn1"
    title = "MoonDancer - NAOMI 1"
    header.names = {
        NaomiRomRegionEnum.REGION_JAPAN: title,
        NaomiRomRegionEnum.REGION_USA: title,
        NaomiRomRegionEnum.REGION_EXPORT: title,
        NaomiRomRegionEnum.REGION_KOREA: title,
        NaomiRomRegionEnum.REGION_AUSTRALIA: title,
    }
    header.sequencetexts = ["CREDIT TO START", "CREDIT TO CONTINUE"]
    header.regions = [
        NaomiRomRegionEnum.REGION_JAPAN,
        NaomiRomRegionEnum.REGION_USA,
        NaomiRomRegionEnum.REGION_EXPORT,
        NaomiRomRegionEnum.REGION_KOREA,
        NaomiRomRegionEnum.REGION_AUSTRALIA,
    ]
    header.date = datetime.date.today()
    header.serial = b"B999"

    load_address = 0x0C021000
    executable_offset = len(header.data)
    sections = [NaomiRomSection(
        offset=executable_offset, length=len(core), load_address=load_address
    )]
    header.main_executable = NaomiExecutable(sections=sections, entrypoint=load_address)
    header.test_executable = NaomiExecutable(sections=sections, entrypoint=load_address)

    image = bytearray(header.data)
    image.extend(core)
    while len(image) % 4:
        image.append(0)
    image.extend(romfs)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(image)
    print(f"Created {output_path} ({len(image):,} bytes)")
    print(f"Core: {len(core):,} bytes; local ROMFS: {len(romfs):,} bytes")
    print(f"SHA-256: {hashlib.sha256(image).hexdigest()}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core", type=Path, default=Path("build/naomi.bin"),
                        help="ROM-independent NAOMI executable from the SH-4 build")
    parser.add_argument("--rom-dir", type=Path, default=Path("roms/moonwalker"),
                        help="directory containing the 19 locally validated ROM/key files")
    parser.add_argument("--output", type=Path, default=Path("lindelani.bin"),
                        help="final NetDIMM image to create")
    args = parser.parse_args()
    try:
        build_image(args.core, args.rom_dir, args.output)
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

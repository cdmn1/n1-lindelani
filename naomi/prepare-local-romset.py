#!/usr/bin/env python3
"""Safely extract and validate the user's local mwalk.zip ROM archive."""
import sys
import zipfile
from pathlib import Path
import runpy
import zlib


def main():
    if len(sys.argv) != 3:
        raise SystemExit("usage: prepare-local-romset.py MWALK_ZIP DESTINATION")
    archive_path = Path(sys.argv[1])
    destination = Path(sys.argv[2])
    checker = runpy.run_path(str(Path(__file__).with_name("check-romset.py")))
    expected = checker["EXPECTED"]
    expected_crc = checker["EXPECTED_CRC32"]

    if not archive_path.is_file():
        raise SystemExit(f"ROM archive not found: {archive_path}")
    if destination.exists():
        raise SystemExit(f"Refusing to overwrite existing ROM directory: {destination}")

    found = {}
    payloads = {}
    try:
        with zipfile.ZipFile(archive_path) as archive:
            for info in archive.infolist():
                if info.is_dir():
                    continue
                name = Path(info.filename.replace("\\", "/")).name
                if name not in expected:
                    continue
                if name in found:
                    raise SystemExit(f"Duplicate ROM filename in archive: {name}")
                if info.file_size != expected[name]:
                    raise SystemExit(
                        f"Unexpected size for {name}: {info.file_size} "
                        f"(expected {expected[name]})"
                    )
                with archive.open(info) as source:
                    data = source.read()
                if len(data) != expected[name]:
                    raise SystemExit(f"Truncated ZIP entry: {name}")
                crc = zlib.crc32(data) & 0xFFFFFFFF
                if crc != expected_crc[name]:
                    raise SystemExit(
                        f"CRC32 mismatch for {name}: {crc:08x} "
                        f"(expected {expected_crc[name]:08x})"
                    )
                found[name] = info
                payloads[name] = data
    except zipfile.BadZipFile as exc:
        raise SystemExit(f"Not a valid ZIP archive: {exc}")

    missing = sorted(set(expected) - set(found))
    if missing:
        raise SystemExit("Archive is missing required ROM/key files: " + ", ".join(missing))

    destination.mkdir(parents=True)
    try:
        for name, data in payloads.items():
            (destination / name).write_bytes(data)
    except Exception:
        import shutil
        shutil.rmtree(destination, ignore_errors=True)
        raise

    print(f"Validated and extracted all {len(expected)} ROM/key files to {destination}")


if __name__ == "__main__":
    main()

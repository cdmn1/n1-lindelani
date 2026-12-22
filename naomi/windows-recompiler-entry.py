"""Standalone Windows trace + ROM-local 68000 recompiler.

All ROM reads and ROM-derived C generation happen on the user's own PC.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import zipfile
import zlib

EXPECTED = {
    "epr-13235.a6": (0x40000, 0x6983E129),
    "epr-13234.a5": (0x40000, 0xC9FD20F2),
    "317-0159.key": (0x2000, 0x507838F0),
    "mpr-13216.b1": (0x40000, 0x862D2C03),
    "mpr-13217.b2": (0x40000, 0x7D1AC3EC),
    "mpr-13218.b3": (0x40000, 0x56D3393C),
    "mpr-13231.a11": (0x40000, 0xA5E96346),
    "mpr-13230.a10": (0x40000, 0x9550091F),
    "mpr-13229.a9": (0x40000, 0xF40DC45D),
    "epr-13228.a8": (0x40000, 0xDE3786BE),
    "mpr-13224.b11": (0x40000, 0xC59F107B),
    "mpr-13223.b10": (0x40000, 0x364F60FF),
    "mpr-13222.b9": (0x40000, 0x523DF3ED),
    "epr-13221.b8": (0x40000, 0x9AE7546A),
    "315-5437.ic4": (0x1000, 0x4BF63BC1),
    "epr-13225.a4": (0x20000, 0x56C2E82B),
    "mpr-13219.b4": (0x40000, 0x19E2061F),
    "mpr-13220.b5": (0x40000, 0x58D4D9CE),
    "mpr-13249.b6": (0x40000, 0x623EDC5D),
}


def extract_and_validate(archive_path: Path, destination: Path) -> None:
    if not archive_path.is_file():
        raise ValueError(f"ROM archive not found: {archive_path}")
    payloads = {}
    with zipfile.ZipFile(archive_path) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            name = Path(info.filename.replace("\\", "/")).name
            if name not in EXPECTED:
                continue
            if name in payloads:
                raise ValueError(f"Duplicate ROM filename in archive: {name}")
            size, crc_expected = EXPECTED[name]
            if info.file_size != size:
                raise ValueError(f"Unexpected size for {name}: {info.file_size} (expected {size})")
            with archive.open(info) as source:
                data = source.read()
            if len(data) != size:
                raise ValueError(f"Truncated ZIP entry: {name}")
            crc = zlib.crc32(data) & 0xFFFFFFFF
            if crc != crc_expected:
                raise ValueError(f"CRC32 mismatch for {name}: {crc:08x} (expected {crc_expected:08x})")
            payloads[name] = data
    missing = sorted(set(EXPECTED) - set(payloads))
    if missing:
        raise ValueError("Archive is missing required ROM/key files: " + ", ".join(missing))

    if destination.exists():
        for name, (size, crc_expected) in EXPECTED.items():
            path = destination / name
            if not path.is_file() or path.stat().st_size != size:
                raise ValueError(f"Existing ROM directory is incomplete or invalid: {path}")
            crc = zlib.crc32(path.read_bytes()) & 0xFFFFFFFF
            if crc != crc_expected:
                raise ValueError(f"Existing ROM file has wrong CRC32: {name}")
        print(f"Using already validated ROM directory: {destination}")
        return

    destination.mkdir(parents=True)
    try:
        for name, data in payloads.items():
            (destination / name).write_bytes(data)
    except Exception:
        shutil.rmtree(destination, ignore_errors=True)
        raise
    print(f"Validated and extracted all {len(payloads)} ROM/key files.")


def create_recompiler_zip(rom_dir: Path, source_dir: Path) -> Path:
    archive_path = source_dir / "mwalk.zip"
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_STORED) as archive:
        for name in EXPECTED:
            archive.write(rom_dir / name, arcname=name)
    return archive_path


def run(args: argparse.Namespace) -> None:
    source_dir = args.source_dir.resolve()
    rom_dir = args.rom_dir.resolve()
    headless = args.headless.resolve()
    if not (source_dir / "src").is_dir() or not (source_dir / "tools" / "gen_recomp.py").is_file():
        raise ValueError(f"MoonDancer source package is incomplete: {source_dir}")
    if not headless.is_file():
        raise ValueError(f"Headless interpreter executable not found: {headless}")

    extract_and_validate(args.rom_zip.resolve(), rom_dir)
    create_recompiler_zip(rom_dir, source_dir)

    build_dir = source_dir / "build"
    build_dir.mkdir(exist_ok=True)
    trace = build_dir / "trace.txt"
    if trace.exists():
        trace.unlink()

    env = os.environ.copy()
    env["MW_NO_RECOMP"] = "1"
    command = [
        str(headless), "--rom-dir", str(rom_dir),
        "--frames", str(args.frames), "--demo",
        "--record", "build/trace.txt",
    ]
    print("Recording executed 68000 PCs with the Windows headless interpreter...")
    subprocess.run(command, cwd=source_dir, env=env, check=True)
    if not trace.is_file() or trace.stat().st_size == 0:
        raise ValueError("No 68000 execution trace was recorded.")

    import gen_recomp
    gen_recomp.ROOT = source_dir
    sys.argv = ["gen_recomp.py", "build/trace.txt"]
    print("Generating ROM-derived static 68000 translations locally...")
    gen_recomp.main()

    generated = source_dir / "src" / "generated_game.c"
    if not generated.is_file() or generated.stat().st_size == 0:
        raise ValueError("The recompiler did not produce generated_game.c.")
    source = generated.read_text(encoding="utf-8")
    counts = {}
    for name in ("mw_block_count", "mw_bb_block_count"):
        match = re.search(rf"const unsigned {name} = (\d+);", source)
        if not match:
            raise ValueError(f"Generated source is missing {name}.")
        counts[name] = int(match.group(1))
    if not counts["mw_block_count"] or not counts["mw_bb_block_count"]:
        raise ValueError("Generated source contains no translated instructions/basic blocks.")
    print(f"SUCCESS: {counts['mw_block_count']} instructions and {counts['mw_bb_block_count']} basic blocks.")
    print(f"Generated locally: {generated}")
    print("Keep this ROM-derived file private; do not commit or upload it.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom-zip", type=Path, required=True)
    parser.add_argument("--rom-dir", type=Path, required=True)
    parser.add_argument("--source-dir", type=Path, required=True)
    parser.add_argument("--headless", type=Path, required=True)
    parser.add_argument("--frames", type=int, default=3000)
    args = parser.parse_args()
    if args.frames < 1:
        parser.error("--frames must be positive")
    try:
        run(args)
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

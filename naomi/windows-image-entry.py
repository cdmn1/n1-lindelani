"""Standalone Windows packager for the user's local NAOMI ROM archive."""
import argparse
from pathlib import Path
import runpy
import sys
import tempfile

import naomi
from naomi import NaomiRom


BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom-zip", type=Path)
    parser.add_argument("--rom-dir", type=Path)
    parser.add_argument("--core", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()

    prepare = BUNDLE_DIR / "prepare-local-romset.py"
    checker = BUNDLE_DIR / "check-romset.py"
    package = BUNDLE_DIR / "package-image.py"
    if not prepare.is_file() or not checker.is_file() or not package.is_file():
        raise SystemExit("Packager bundle is incomplete; download a fresh release build.")

    module = runpy.run_path(str(package), run_name="windows_packager")

    def build(core: Path, rom_dir: Path, output: Path, validate=True) -> None:
        if validate:
            def validate_romset(directory: Path) -> None:
                checker_module = runpy.run_path(str(checker))
                previous = sys.argv
                try:
                    sys.argv = [str(checker), str(directory)]
                    checker_module["main"]()
                finally:
                    sys.argv = previous
            module["validate_romset"] = validate_romset
        else:
            module["validate_romset"] = lambda directory: None
        module["build_image"](core.resolve(), rom_dir.resolve(), output.resolve())

    if args.self_test:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            core = root / "core.bin"
            rom_dir = root / "roms"
            output = root / "test.bin"
            core.write_bytes(b"synthetic executable")
            rom_dir.mkdir()
            (rom_dir / "probe.dat").write_bytes(b"synthetic ROMFS payload")
            build(core, rom_dir, output, validate=False)
            image = output.read_bytes()
            header_size = len(NaomiRom.default().data)
            parsed = NaomiRom(image[:header_size])
            if not parsed.valid or parsed.main_executable.entrypoint != 0x0C021000:
                raise SystemExit("Synthetic NAOMI header self-test failed.")
            romfs_offset = (header_size + core.stat().st_size + 3) & ~3
            if image[romfs_offset:romfs_offset + 6] != b"ROMFS\0":
                raise SystemExit("Synthetic ROMFS self-test failed.")
        print("Standalone Windows packager self-test passed.")
        return 0

    if not all((args.rom_zip, args.rom_dir, args.core, args.output)):
        parser.error("--rom-zip, --rom-dir, --core and --output are required unless --self-test is used.")

    if args.rom_dir.exists():
        checker_module = runpy.run_path(str(checker))
        sys.argv = [str(checker), str(args.rom_dir.resolve())]
        checker_module["main"]()
    else:
        prepare_module = runpy.run_path(str(prepare))
        sys.argv = [str(prepare), str(args.rom_zip.resolve()), str(args.rom_dir.resolve())]
        prepare_module["main"]()

    build(args.core, args.rom_dir, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

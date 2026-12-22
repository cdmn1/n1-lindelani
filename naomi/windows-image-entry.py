"""Standalone Windows packager for the user's local NAOMI ROM archive."""
import argparse
from pathlib import Path
import runpy
import sys

import naomi

BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom-zip", type=Path, required=True)
    parser.add_argument("--rom-dir", type=Path, required=True)
    parser.add_argument("--core", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    prepare = BUNDLE_DIR / "prepare-local-romset.py"
    checker = BUNDLE_DIR / "check-romset.py"
    package = BUNDLE_DIR / "package-image.py"
    if not prepare.is_file() or not checker.is_file() or not package.is_file():
        raise SystemExit("Packager bundle is incomplete; download a fresh release build.")

    if args.rom_dir.exists():
        checker_module = runpy.run_path(str(checker))
        sys.argv = [str(checker), str(args.rom_dir.resolve())]
        checker_module["main"]()
    else:
        prepare_module = runpy.run_path(str(prepare))
        sys.argv = [str(prepare), str(args.rom_zip.resolve()), str(args.rom_dir.resolve())]
        prepare_module["main"]()

    module = runpy.run_path(str(package), run_name="windows_packager")

    def validate_romset(directory: Path) -> None:
        checker_module = runpy.run_path(str(checker))
        previous = sys.argv
        try:
            sys.argv = [str(checker), str(directory)]
            checker_module["main"]()
        finally:
            sys.argv = previous

    module["validate_romset"] = validate_romset
    module["build_image"](args.core.resolve(), args.rom_dir.resolve(), args.output.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

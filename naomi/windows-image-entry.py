"""Standalone Windows packager for the user's local NAOMI ROM archive."""
import argparse
from pathlib import Path
import runpy
import sys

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
        sys.argv = [str(checker), str(args.rom_dir.resolve())]
        runpy.run_path(str(checker), run_name="__main__")
    else:
        sys.argv = [str(prepare), str(args.rom_zip.resolve()), str(args.rom_dir.resolve())]
        runpy.run_path(str(prepare), run_name="__main__")

    module = runpy.run_path(str(package), run_name="windows_packager")

    def validate_romset(directory: Path) -> None:
        previous = sys.argv
        try:
            sys.argv = [str(checker), str(directory)]
            runpy.run_path(str(checker), run_name="__main__")
        finally:
            sys.argv = previous

    module["validate_romset"] = validate_romset
    module["build_image"](args.core.resolve(), args.rom_dir.resolve(), args.output.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

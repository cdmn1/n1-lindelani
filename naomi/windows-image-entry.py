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
    package = BUNDLE_DIR / "package-image.py"
    if not prepare.is_file() or not package.is_file():
        raise SystemExit("Packager bundle is incomplete; download a fresh release build.")

    sys.argv = [str(prepare), str(args.rom_zip.resolve()), str(args.rom_dir.resolve())]
    runpy.run_path(str(prepare), run_name="__main__")

    sys.argv = [
        str(package),
        "--core", str(args.core.resolve()),
        "--rom-dir", str(args.rom_dir.resolve()),
        "--output", str(args.output.resolve()),
    ]
    runpy.run_path(str(package), run_name="__main__")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

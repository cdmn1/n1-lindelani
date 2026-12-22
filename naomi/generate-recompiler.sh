#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
DEST="$SCRIPT_DIR/deps/moondancer"
ROM_DIR=${1:-${ROM_DIR:-"$SCRIPT_DIR/roms/moonwalker"}}
FRAMES=${MW_TRACE_FRAMES:-3000}

case "$ROM_DIR" in
    /*) ;;
    *) ROM_DIR=$(CDPATH= cd -- "$ROM_DIR" && pwd) ;;
esac

if [ ! -f "$DEST/tools/gen_recomp.py" ] || [ ! -f "$DEST/CMakeLists.txt" ]; then
    echo "MoonDancer sources are missing; run sh fetch-moondancer.sh first." >&2
    exit 1
fi

python3 - <<'PY'
import sys
if sys.version_info < (3, 10):
    raise SystemExit("The pinned MoonDancer recompiler requires Python 3.10 or newer.")
PY
command -v cmake >/dev/null 2>&1 || {
    echo "CMake is required to build MoonDancer's headless trace host." >&2
    exit 1
}

python3 "$SCRIPT_DIR/check-romset.py" "$ROM_DIR"

DECODER="$DEST/tools/arcade-decomp"
DECODER_REV="ec413d6eb04bc419f1677ee132358dc65efe0785"
decoder_actual=$(git -C "$DECODER" rev-parse HEAD)
if [ "$decoder_actual" != "$DECODER_REV" ]; then
    echo "Unexpected arcade-decomp revision: $decoder_actual" >&2
    exit 1
fi

# gen_recomp.py intentionally reads the ROM set from the dependency root.
# Build this temporary ZIP from only the 19 validated files.
python3 - "$ROM_DIR" "$DEST/mwalk.zip" "$SCRIPT_DIR/check-romset.py" <<'PY'
import runpy
import sys
import zipfile
from pathlib import Path

rom_dir = Path(sys.argv[1])
output = Path(sys.argv[2])
checker = runpy.run_path(sys.argv[3])
names = checker["EXPECTED"]
with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_STORED) as archive:
    for name in names:
        archive.write(rom_dir / name, arcname=name)
PY

mkdir -p "$DEST/build"
cmake -S "$DEST" -B "$DEST/build-host" \
    -DMW_BUILD_SDL=OFF -DCMAKE_BUILD_TYPE=Release
cmake --build "$DEST/build-host" --target mwalk_headless --parallel 2

echo "Running the headless interpreter to record executed 68000 PCs..."
(
    cd "$DEST"
    MW_NO_RECOMP=1 ./build-host/mwalk_headless \
        --rom-dir "$ROM_DIR" --frames "$FRAMES" --demo \
        --record build/trace.txt
)

if [ ! -s "$DEST/build/trace.txt" ]; then
    echo "No 68000 execution trace was recorded; refusing to generate an empty translation." >&2
    exit 1
fi

echo "Generating ROM-derived static 68000 translations..."
(
    cd "$DEST"
    python3 tools/gen_recomp.py build/trace.txt
)

GENERATED="$DEST/src/generated_game.c"
if [ ! -s "$GENERATED" ]; then
    echo "The recompiler did not produce src/generated_game.c." >&2
    exit 1
fi

echo "Generated local ROM-derived code: $GENERATED"
echo "Now build the NAOMI image with: cd naomi && make CORE=1 ROM_DIR=\"$ROM_DIR\""
echo "Keep deps/ and all generated ROM-derived code out of version control."

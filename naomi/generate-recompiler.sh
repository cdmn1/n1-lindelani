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

EXPECTED_MOONDANCER_REV="edcb1d4a3da8756f5899f7050578bfe8d191c82d"
actual_moondancer_rev=$(git -C "$DEST" rev-parse HEAD 2>/dev/null || true)
if [ "$actual_moondancer_rev" != "$EXPECTED_MOONDANCER_REV" ]; then
    echo "Unexpected MoonDancer source revision: ${actual_moondancer_rev:-not a Git checkout}" >&2
    echo "Expected pinned revision: $EXPECTED_MOONDANCER_REV" >&2
    exit 1
fi

PATCHSET_MARKER="$DEST/.lindelani-patchset"
[ -f "$PATCHSET_MARKER" ] || {
    echo "MoonDancer checkout is missing the current Lindelani patch-set marker." >&2
    echo "Recreate the dependency checkout with sh fetch-moondancer.sh." >&2
    exit 1
}
patchset_rev=$(cat "$PATCHSET_MARKER")
[ "$patchset_rev" = "19" ] || {
    echo "MoonDancer checkout has patch-set revision $patchset_rev; expected 19." >&2
    echo "Recreate the dependency checkout with sh fetch-moondancer.sh." >&2
    exit 1
}

# Verify every patch in the same order used by fetch-moondancer.sh.
# Most patches are applied with git apply; the two large video loader patches
# are applied with patch(1), so use the matching reverse-check mechanism.
for patch in \
    moondancer-video-loader.patch \
    moondancer-rom-loader.patch \
    moondancer-program-rom-streaming.patch \
    moondancer-tile-rom-streaming.patch \
    moondancer-sprite-helper.patch \
    moondancer-audio-allocation.patch \
    moondancer-fd1094-cache.patch
do
    patch_path="$SCRIPT_DIR/../patches/$patch"
    if ! git -C "$DEST" apply --reverse --check "$patch_path" >/dev/null 2>&1; then
        echo "Required MoonDancer patch is missing or does not match: $patch" >&2
        echo "Recreate the dependency checkout with sh fetch-moondancer.sh." >&2
        exit 1
    fi
done
for patch in \
    moondancer-sprite-rom-streaming.patch \
    moondancer-video-cleanup-loader.patch
do
    patch_path="$SCRIPT_DIR/../patches/$patch"
    if ! (cd "$DEST" && patch --dry-run --fuzz=0 -R -p1 < "$patch_path") >/dev/null 2>&1; then
        echo "Required MoonDancer patch is missing or does not match: $patch" >&2
        echo "Recreate the dependency checkout with sh fetch-moondancer.sh." >&2
        exit 1
    fi
done
grep -Fq 'sound: invalid ROM size' "$DEST/src/sound.cpp" || {
    echo "Sound ROM size validation is missing." >&2
    exit 1
}
grep -Fq 'mcu: invalid ROM size' "$DEST/src/mcu.c" || {
    echo "MCU ROM size validation is missing." >&2
    exit 1
}
if grep -q '^static int load_file(' "$DEST/src/video.c"; then
    echo "The obsolete allocating video ROM loader is still present." >&2
    exit 1
fi
sprite_guard_count=$(grep -c 'if (!sprite_rom)' "$DEST/src/video.c" || true)
[ "$sprite_guard_count" = "1" ] || {
    echo "Expected exactly one sprite allocation guard, found $sprite_guard_count." >&2
    exit 1
}

[ -s "$DEST/src/generated_game_empty.c" ] || {
    echo "The local fixed generated-game fallback is missing from the dependency checkout." >&2
    echo "Recreate the dependency checkout with sh fetch-moondancer.sh." >&2
    exit 1
}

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
GENERATED="$DEST/src/generated_game.c"
PREVIOUS="$DEST/build/generated_game.previous.c"
HAD_PREVIOUS=0
SUCCESS=0

if [ -e "$PREVIOUS" ]; then
    echo "A previous recompiler backup exists: $PREVIOUS" >&2
    echo "Inspect or restore it before running the generator again." >&2
    exit 1
fi

# Always build the host interpreter against the small fallback, not an old
# generated translation unit that could take a long time to compile.
if [ -f "$GENERATED" ]; then
    mv "$GENERATED" "$PREVIOUS"
    HAD_PREVIOUS=1
fi

restore_previous()
{
    status=$?
    if [ "$SUCCESS" -ne 1 ]; then
        rm -f "$GENERATED"
        if [ "$HAD_PREVIOUS" -eq 1 ]; then
            mv "$PREVIOUS" "$GENERATED"
        fi
    fi
    rm -f "$PREVIOUS"
    return "$status"
}
trap restore_previous EXIT

cmake -S "$DEST" -B "$DEST/build-host" \
    -DMW_BUILD_SDL=OFF -DCMAKE_BUILD_TYPE=Release
cmake --build "$DEST/build-host" --target mwalk_headless --parallel 2

echo "Running the headless interpreter to record executed 68000 PCs..."
# Never allow a failed trace run to fall back to a previous run's trace.
rm -f "$DEST/build/trace.txt"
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

if [ ! -s "$GENERATED" ]; then
    echo "The recompiler did not produce src/generated_game.c." >&2
    exit 1
fi

python3 - "$GENERATED" <<'PY'
import re
import sys
from pathlib import Path

source = Path(sys.argv[1]).read_text(encoding="utf-8")
counts = {}
for name in ("mw_block_count", "mw_bb_block_count"):
    match = re.search(rf"const unsigned {name} = (\d+);", source)
    if not match:
        raise SystemExit(f"Generated source is missing {name}.")
    counts[name] = int(match.group(1))

if counts["mw_block_count"] == 0 or counts["mw_bb_block_count"] == 0:
    raise SystemExit(
        "Generated source contains no translated instruction/basic blocks; "
        "refusing to select an empty recompiler."
    )
print(
    f"Verified {counts['mw_block_count']} translated instructions and "
    f"{counts['mw_bb_block_count']} basic blocks."
)
PY

SUCCESS=1
rm -f "$PREVIOUS"
trap - EXIT

echo "Generated local ROM-derived code: $GENERATED"
echo "Now build the NAOMI image with: cd naomi && make CORE=1 ROM_DIR=\"$ROM_DIR\""
echo "Keep deps/ and all generated ROM-derived code out of version control."

#!/bin/sh
# Verify that a pinned MoonDancer checkout contains the complete local patchset.
# No ROMs, generated translations, or NAOMI toolchain are required.
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
DEST=${1:-"$SCRIPT_DIR/deps/moondancer"}
PATCH_DIR="$SCRIPT_DIR/../patches"

[ -d "$DEST/.git" ] || {
    echo "MoonDancer dependency is not a Git checkout: $DEST" >&2
    exit 1
}
[ -f "$DEST/.lindelani-patchset" ] &&
[ "$(cat "$DEST/.lindelani-patchset")" = "19" ] || {
    echo "MoonDancer dependency does not have patch-set revision 19." >&2
    exit 1
}

# The patchset marker is written only after fetch-moondancer.sh has applied
# every patch successfully. A few later video edits overlap earlier hunks, so
# only reverse-check patches whose final contexts remain independently stable.
for patch in \
    moondancer-program-rom-streaming.patch \
    moondancer-fd1094-cache.patch
do
    patch_path="$PATCH_DIR/$patch"
    if ! git -C "$DEST" apply --reverse --check "$patch_path" >/dev/null 2>&1; then
        echo "Required MoonDancer patch is missing or does not match: $patch" >&2
        echo "Recreate the dependency checkout with sh fetch-moondancer.sh." >&2
        exit 1
    fi
done
patch_path="$PATCH_DIR/moondancer-video-cleanup-loader.patch"
if ! (cd "$DEST" && patch --dry-run --fuzz=0 -R -p1 < "$patch_path") >/dev/null 2>&1; then
    echo "Final MoonDancer video cleanup patch is missing or does not match." >&2
    echo "Recreate the dependency checkout with sh fetch-moondancer.sh." >&2
    exit 1
fi

# Confirm the streaming implementations survive the complete patch sequence.
grep -Fq 'load_file_into' "$DEST/src/video.c" || {
    echo "Streaming tile ROM loader is missing." >&2
    exit 1
}
grep -Fq 'load_sprite_pair' "$DEST/src/video.c" || {
    echo "Streaming sprite ROM loader is missing." >&2
    exit 1
}
grep -Fq 'read_interleaved_pair' "$DEST/src/rom_loader.c" || {
    echo "Streaming program ROM loader is missing." >&2
    exit 1
}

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
    echo "The local fixed generated-game fallback is missing." >&2
    exit 1
}

echo "Verified patchset marker, stable final patches, streaming loaders, device ROM validation, sprite guard and local fallback."

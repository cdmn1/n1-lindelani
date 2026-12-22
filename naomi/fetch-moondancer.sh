#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
DEST="$SCRIPT_DIR/deps/moondancer"
REPO="https://github.com/sergiomanzur/MoonDancer.git"
REV="edcb1d4a3da8756f5899f7050578bfe8d191c82d"
PATCHSET_REV=16

if [ -e "$DEST" ]; then
    echo "Refusing to overwrite existing dependency checkout: $DEST" >&2
    echo "Inspect it or move it aside, then run this script again." >&2
    exit 1
fi

mkdir -p "$(dirname "$DEST")"
CLEANUP_ON_ERROR=1
cleanup_partial_checkout()
{
    status=$?
    if [ "$status" -ne 0 ] && [ "$CLEANUP_ON_ERROR" -eq 1 ]; then
        rm -rf "$DEST"
    fi
    return "$status"
}
trap cleanup_partial_checkout EXIT

git clone --filter=blob:none --no-checkout "$REPO" "$DEST"
git -C "$DEST" sparse-checkout init --no-cone
git -C "$DEST" sparse-checkout set --no-cone \
    '/src/' \
    '/third_party/emu8051/' \
    '/third_party/ymfm/' \
    '/third_party/musashi/' \
    '/third_party/z80.c' \
    '/CMakeLists.txt' \
    '/tools/mwalk.py' \
    '/tools/gen_recomp.py'
git -C "$DEST" checkout --detach "$REV"

actual=$(git -C "$DEST" rev-parse HEAD)
if [ "$actual" != "$REV" ]; then
    echo "MoonDancer revision mismatch: expected $REV, got $actual" >&2
    exit 1
fi

PATCH="$SCRIPT_DIR/../patches/moondancer-video-loader.patch"
git -C "$DEST" apply --verbose --check "$PATCH"
git -C "$DEST" apply "$PATCH"

ROM_PATCH="$SCRIPT_DIR/../patches/moondancer-rom-loader.patch"
git -C "$DEST" apply --verbose --check "$ROM_PATCH"
git -C "$DEST" apply "$ROM_PATCH"

PROGRAM_PATCH="$SCRIPT_DIR/../patches/moondancer-program-rom-streaming.patch"
git -C "$DEST" apply --verbose --check "$PROGRAM_PATCH"
git -C "$DEST" apply "$PROGRAM_PATCH"

TILE_PATCH="$SCRIPT_DIR/../patches/moondancer-tile-rom-streaming.patch"
git -C "$DEST" apply --verbose --check "$TILE_PATCH"
git -C "$DEST" apply "$TILE_PATCH"
echo "== Video source after tile streaming patch (around sprite allocation) =="
nl -ba "$DEST/src/video.c" | sed -n "108,132p"

SPRITE_HELPER_PATCH="$SCRIPT_DIR/../patches/moondancer-sprite-helper.patch"
git -C "$DEST" apply --verbose --check "$SPRITE_HELPER_PATCH"
git -C "$DEST" apply "$SPRITE_HELPER_PATCH"
echo "== Video source after sprite helper patch (around allocation) =="
nl -ba "$DEST/src/video.c" | sed -n "168,188p"

SPRITE_PATCH="$SCRIPT_DIR/../patches/moondancer-sprite-rom-streaming.patch"
(cd "$DEST" && patch --dry-run --fuzz=0 -p1 < "$SPRITE_PATCH")
(cd "$DEST" && patch --fuzz=0 -p1 < "$SPRITE_PATCH")
echo "== Video source after sprite streaming patch (load_file) =="
nl -ba "$DEST/src/video.c" | sed -n "18,56p"

VIDEO_CLEANUP_LOADER_PATCH="$SCRIPT_DIR/../patches/moondancer-video-cleanup-loader.patch"
(cd "$DEST" && patch --dry-run --fuzz=0 -p1 < "$VIDEO_CLEANUP_LOADER_PATCH")
(cd "$DEST" && patch --fuzz=0 -p1 < "$VIDEO_CLEANUP_LOADER_PATCH")

echo "== Video source after load_file cleanup =="
nl -ba "$DEST/src/video.c" | sed -n "138,156p"

VIDEO_CLEANUP_GUARD_PATCH="$SCRIPT_DIR/../patches/moondancer-video-cleanup-guard.patch"
(cd "$DEST" && patch --dry-run --fuzz=0 -p1 < "$VIDEO_CLEANUP_GUARD_PATCH")
(cd "$DEST" && patch --fuzz=0 -p1 < "$VIDEO_CLEANUP_GUARD_PATCH")

AUDIO_ALLOC_PATCH="$SCRIPT_DIR/../patches/moondancer-audio-allocation.patch"
git -C "$DEST" apply --verbose --check "$AUDIO_ALLOC_PATCH"
git -C "$DEST" apply "$AUDIO_ALLOC_PATCH"

DEVICE_PATCH="$SCRIPT_DIR/../patches/moondancer-device-rom-validation.patch"
git -C "$DEST" apply --verbose --check "$DEVICE_PATCH"
git -C "$DEST" apply "$DEVICE_PATCH"

FD1094_PATCH="$SCRIPT_DIR/../patches/moondancer-fd1094-cache.patch"
git -C "$DEST" apply --verbose --check "$FD1094_PATCH"
git -C "$DEST" apply "$FD1094_PATCH"

# The trace-guided recompiler uses this pinned 68000 decoder submodule.
DECODER="$DEST/tools/arcade-decomp"
DECODER_REV="ec413d6eb04bc419f1677ee132358dc65efe0785"
if [ -d "$DECODER/.git" ]; then
    echo "Decoder checkout already exists: $DECODER" >&2
    exit 1
fi
if [ -e "$DECODER" ]; then
    rmdir "$DECODER" || {
        echo "Decoder path exists and is not empty: $DECODER" >&2
        exit 1
    }
fi
git clone --filter=blob:none --no-checkout \
    https://github.com/cheviman/arcade-decomp.git "$DECODER"
git -C "$DECODER" checkout --detach "$DECODER_REV"
decoder_actual=$(git -C "$DECODER" rev-parse HEAD)
if [ "$decoder_actual" != "$DECODER_REV" ]; then
    echo "arcade-decomp revision mismatch: expected $DECODER_REV, got $decoder_actual" >&2
    exit 1
fi

# MoonDancer's upstream empty fallback omits mw_bb_blocks. Keep the upstream
# checkout untouched in Git, but supply our local fixed fallback for its host
# CMake build until generated ROM-derived code exists.
cp "$SCRIPT_DIR/generated_game_empty.c" "$DEST/src/generated_game_empty.c"
printf '%s\n' "$PATCHSET_REV" > "$DEST/.lindelani-patchset"

CLEANUP_ON_ERROR=0
trap - EXIT

echo "MoonDancer core source ready at $DEST ($actual, video/ROM/program-ROM/tile/sprite-streaming/video cleanup/audio/device-ROM/FD1094 bounded-cache patches and decoder $decoder_actual)"

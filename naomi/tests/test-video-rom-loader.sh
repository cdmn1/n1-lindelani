#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
DEPS="$ROOT/deps/moondancer"
OUT=$(mktemp)
trap 'rm -f "$OUT"' EXIT HUP INT TERM

[ -f "$DEPS/src/video.c" ] || {
    echo "MoonDancer dependency is missing; run sh naomi/fetch-moondancer.sh first." >&2
    exit 1
}
[ -f "$DEPS/.lindelani-patchset" ] &&
[ "$(cat "$DEPS/.lindelani-patchset")" = "8" ] || {
    echo "MoonDancer dependency does not have patch-set revision 8; recreate it with sh naomi/fetch-moondancer.sh." >&2
    exit 1
}
for patch in \
    moondancer-video-loader.patch \
    moondancer-tile-rom-streaming.patch \
    moondancer-sprite-rom-streaming.patch \
    moondancer-video-cleanup.patch
do
    git -C "$DEPS" apply --reverse --check "$ROOT/../patches/$patch" >/dev/null 2>&1 || {
        echo "Required video loader patch is missing: $patch" >&2
        exit 1
    }
done

cc -std=c11 -O2 -Wall -Wextra -Wno-unused-parameter \
    -ffunction-sections -fdata-sections \
    -I"$DEPS/src" \
    "$ROOT/tests/test_video_rom_loader.c" \
    -Wl,--gc-sections \
    -o "$OUT"

"$OUT"

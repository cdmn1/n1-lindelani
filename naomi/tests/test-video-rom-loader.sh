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
[ "$(cat "$DEPS/.lindelani-patchset")" = "10" ] || {
    echo "MoonDancer dependency does not have patch-set revision 10; recreate it with sh naomi/fetch-moondancer.sh." >&2
    exit 1
}
# The final cleanup patch is reverse-checkable on the completed source;
# earlier video patches are covered by the patch-set marker and by compiling
# and calling their static streaming helpers in the test translation unit.
git -C "$DEPS" apply --reverse --check \
    "$ROOT/../patches/moondancer-video-cleanup.patch" >/dev/null 2>&1 || {
    echo "The final video loader cleanup patch is missing." >&2
    exit 1
}

cc -std=c11 -O2 -Wall -Wextra -Wno-unused-parameter \
    -ffunction-sections -fdata-sections \
    -I"$DEPS/src" \
    "$ROOT/tests/test_video_rom_loader.c" \
    -Wl,--gc-sections \
    -o "$OUT"

"$OUT"

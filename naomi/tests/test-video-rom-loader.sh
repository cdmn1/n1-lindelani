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
[ "$(cat "$DEPS/.lindelani-patchset")" = "18" ] || {
    echo "MoonDancer dependency does not have patch-set revision 18; recreate it with sh naomi/fetch-moondancer.sh." >&2
    exit 1
}
# Verify the final video loader has replaced the allocating loader and
# retained exactly one sprite allocation guard.
if grep -q '^static int load_file(' "$DEPS/src/video.c"; then
    echo "The obsolete allocating video ROM loader is still present." >&2
    exit 1
fi
sprite_guard_count=$(grep -c 'if (!sprite_rom)' "$DEPS/src/video.c" || true)
[ "$sprite_guard_count" = "1" ] || {
    echo "Expected exactly one sprite allocation guard, found $sprite_guard_count." >&2
    exit 1
}

cc -std=c11 -O2 -Wall -Wextra -Wno-unused-parameter \
    -ffunction-sections -fdata-sections \
    -I"$DEPS/src" \
    "$ROOT/tests/test_video_rom_loader.c" \
    -Wl,--gc-sections \
    -o "$OUT"

"$OUT"

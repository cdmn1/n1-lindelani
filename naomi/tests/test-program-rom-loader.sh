#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
DEPS="$ROOT/deps/moondancer"
PATCH="$ROOT/../patches/moondancer-program-rom-streaming.patch"
OUT=$(mktemp)
trap 'rm -f "$OUT"' EXIT HUP INT TERM

[ -f "$DEPS/src/rom_loader.c" ] || {
    echo "MoonDancer dependency is missing; run sh naomi/fetch-moondancer.sh first." >&2
    exit 1
}
[ -f "$DEPS/.lindelani-patchset" ] &&
[ "$(cat "$DEPS/.lindelani-patchset")" = "18" ] || {
    echo "MoonDancer dependency does not have patch-set revision 18; recreate it with sh naomi/fetch-moondancer.sh." >&2
    exit 1
}
git -C "$DEPS" apply --reverse --check "$PATCH" >/dev/null 2>&1 || {
    echo "The program-ROM streaming patch is not applied to the dependency checkout." >&2
    exit 1
}

cc -std=c11 -O2 -Wall -Wextra -Werror \
    -I"$DEPS/src" \
    "$DEPS/src/rom_loader.c" \
    "$ROOT/tests/test_program_rom_loader.c" \
    -o "$OUT"

"$OUT"

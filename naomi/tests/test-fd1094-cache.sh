#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
DEPS="$ROOT/naomi/deps/moondancer"
PATCH="$ROOT/patches/moondancer-fd1094-cache.patch"
[ -f "$DEPS/src/fd1094.c" ] || {
    echo "MoonDancer dependency is missing; run sh naomi/fetch-moondancer.sh first." >&2
    exit 1
}
[ -f "$DEPS/.lindelani-patchset" ] &&
[ "$(cat "$DEPS/.lindelani-patchset")" = "17" ] || {
    echo "MoonDancer dependency does not have patch-set revision 17; recreate it with sh naomi/fetch-moondancer.sh." >&2
    exit 1
}
git -C "$DEPS" apply --reverse --check "$PATCH" >/dev/null 2>&1 || {
    echo "The FD1094 cache patch is not applied to the dependency checkout." >&2
    exit 1
}
OUT=$(mktemp)
trap 'rm -f "$OUT"' EXIT HUP INT TERM
cc -std=c11 -O2 -Wall -Wextra -Wno-unused-parameter \
    -I"$ROOT/naomi/tests/stubs" -I"$ROOT/naomi/deps/moondancer/src" \
    "$ROOT/naomi/deps/moondancer/src/fd1094.c" \
    "$ROOT/naomi/tests/test_fd1094_cache.c" -o "$OUT"
"$OUT"

#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
OUT=$(mktemp)
trap 'rm -f "$OUT"' EXIT HUP INT TERM
cc -std=c11 -O2 -Wall -Wextra -Wno-unused-parameter \
    -I"$ROOT/naomi/tests/stubs" -I"$ROOT/naomi/deps/moondancer/src" \
    "$ROOT/naomi/deps/moondancer/src/fd1094.c" \
    "$ROOT/naomi/tests/test_fd1094_cache.c" -o "$OUT"
"$OUT"

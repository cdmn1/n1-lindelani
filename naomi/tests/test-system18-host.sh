#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
OUT=$(mktemp)
trap 'rm -f "$OUT"' EXIT HUP INT TERM

cc -std=c11 -O2 -Wall -Wextra -Werror \
    -I"$ROOT/tests/stubs/system18" \
    -I"$ROOT" \
    "$ROOT/system18_host.c" \
    "$ROOT/tests/test_system18_host.c" \
    -o "$OUT"

"$OUT"

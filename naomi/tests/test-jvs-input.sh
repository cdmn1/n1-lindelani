#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
OUT=$(mktemp)
trap 'rm -f "$OUT"' EXIT HUP INT TERM
cc -std=c11 -Wall -Wextra -Werror \
    -I"$ROOT/naomi/tests/stubs" -I"$ROOT/naomi" \
    "$ROOT/naomi/jvs_input.c" "$ROOT/naomi/tests/test_jvs_input.c" \
    -o "$OUT"
"$OUT"

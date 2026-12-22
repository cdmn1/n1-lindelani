#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
OUT=$(mktemp)
trap 'rm -f "$OUT"' EXIT HUP INT TERM

cc -std=c11 -O2 -Wall -Wextra -Werror \
    -I"$ROOT/naomi/tests/stubs" \
    "$ROOT/naomi/audio_bridge.c" \
    "$ROOT/naomi/tests/test_audio_bridge.c" \
    -o "$OUT"

"$OUT"

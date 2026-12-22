#!/bin/sh
# Reproducible local full-game build. Run after sourcing libnaomi's env.sh.
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ROM_DIR=${1:-"$SCRIPT_DIR/roms/moonwalker"}
ROM_DIR=$(CDPATH= cd -- "$ROM_DIR" && pwd)

fail() {
    printf 'ERROR: %s\n' "$*" >&2
    exit 1
}

command -v sh-elf-gcc >/dev/null 2>&1 || fail "sh-elf-gcc is not on PATH; source /opt/toolchains/naomi/env.sh first"
command -v sh-elf-g++ >/dev/null 2>&1 || fail "sh-elf-g++ is not on PATH; source /opt/toolchains/naomi/env.sh first"
[ -n "${NAOMI_BASE:-}" ] || fail "NAOMI_BASE is not set; source libnaomi's env.sh first"
[ -f "$NAOMI_BASE/tools/Makefile.base" ] || fail "NAOMI_BASE does not point to an installed libnaomi tree"

printf '%s\n' "== Validate local Moonwalker ROM set =="
python3 "$SCRIPT_DIR/check-romset.py" "$ROM_DIR" || fail "ROM set validation failed"

if [ ! -d "$SCRIPT_DIR/deps/moondancer/.git" ]; then
    printf '%s\n' "== Fetch pinned MoonDancer sources =="
    (cd "$SCRIPT_DIR" && sh fetch-moondancer.sh)
fi

printf '%s\n' "== Generate local trace-guided 68000 translations =="
(cd "$SCRIPT_DIR" && sh generate-recompiler.sh "$ROM_DIR")

printf '%s\n' "== Clean previous build products =="
make -C "$SCRIPT_DIR" clean

printf '%s\n' "== Cross-compile and package NAOMI 1 image =="
make -C "$SCRIPT_DIR" -j2 CORE=1 ROM_DIR="$ROM_DIR"

OUTPUT="$SCRIPT_DIR/lindelani.bin"
[ -s "$OUTPUT" ] || fail "Build completed without producing a non-empty lindelani.bin"

printf '\n%s\n' "== Build result =="
ls -lh "$OUTPUT"
if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$OUTPUT"
fi
printf '%s\n' "This confirms a successful local cross-build only; test in Flycast and then on real NAOMI 1 hardware."

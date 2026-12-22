#!/bin/sh
# Reproducible local full-game build. Run after sourcing libnaomi's env.sh.
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ROM_DIR=${1:-"$SCRIPT_DIR/roms/moonwalker"}
if [ ! -d "$ROM_DIR" ]; then
    if [ "$#" -eq 0 ]; then
        printf '%s\\n' "== Fetch and validate reference-mwalk release asset =="
        sh "$SCRIPT_DIR/fetch-reference-mwalk.sh"
    else
        printf "ERROR: ROM directory does not exist: %s\\n" "$ROM_DIR" >&2
        exit 1
    fi
fi
[ -d "$ROM_DIR" ] || {
    printf "ERROR: ROM directory does not exist: %s\\n" "$ROM_DIR" >&2
    exit 1
}
ROM_DIR=$(CDPATH= cd -- "$ROM_DIR" && pwd)

fail() {
    printf 'ERROR: %s\n' "$*" >&2
    exit 1
}

command -v cmake >/dev/null 2>&1 || fail "cmake is required for the pinned headless trace host"
command -v make >/dev/null 2>&1 || fail "make is required for the cross-build"
command -v cc >/dev/null 2>&1 || fail "a host C compiler is required for the trace host"
command -v c++ >/dev/null 2>&1 || fail "a host C++ compiler is required for the trace host"
command -v git >/dev/null 2>&1 || fail "git is required to verify/fetch pinned source dependencies"
command -v python3 >/dev/null 2>&1 || fail "python3 is required for ROM validation and build tools"
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' || fail "Python 3.10 or newer is required"
cmake_version=$(cmake --version | sed -n '1s/[^0-9]*\([0-9][0-9.]*\).*/\1/p')
[ -n "$cmake_version" ] || fail "could not determine the installed CMake version"
cmake_major=$(printf "%s" "$cmake_version" | cut -d. -f1)
cmake_minor=$(printf "%s" "$cmake_version" | cut -s -d. -f2)
[ "$cmake_major" -gt 3 ] || { [ "$cmake_major" -eq 3 ] && [ "${cmake_minor:-0}" -ge 20 ]; } || fail "CMake 3.20 or newer is required (found $cmake_version)"
[ -n "${NAOMI_BASE:-}" ] || fail "NAOMI_BASE is not set; source libnaomi's env.sh first"
[ -f "$NAOMI_BASE/tools/Makefile.base" ] || fail "NAOMI_BASE does not point to an installed libnaomi tree"
[ -f "$NAOMI_BASE/tools/Makefile.shared" ] || fail "Installed libnaomi Makefile.shared is missing"
[ -f "$NAOMI_BASE/tools/makerom.py" ] || fail "Installed libnaomi makerom.py is missing"
[ -f "$NAOMI_BASE/tools/romfsgen.py" ] || fail "Installed libnaomi romfsgen.py is missing"
[ -f "$NAOMI_BASE/tools/naomi.ld" ] || fail "Installed libnaomi naomi.ld is missing"
[ -f "$NAOMI_BASE/tools/aica.ld" ] || fail "Installed libnaomi aica.ld is missing"
[ -x "$NAOMI_BASE/tools/pyenv/bin/python3" ] || fail "Installed libnaomi Python environment is missing"
[ -n "${NAOMI_SH_BASE:-}" ] || fail "NAOMI_SH_BASE is not set; source libnaomi's env.sh first"
[ -x "$NAOMI_SH_BASE/bin/sh-elf-gcc" ] || fail "SH-4 compiler is missing: $NAOMI_SH_BASE/bin/sh-elf-gcc"
[ -x "$NAOMI_SH_BASE/bin/sh-elf-g++" ] || fail "SH-4 C++ compiler is missing: $NAOMI_SH_BASE/bin/sh-elf-g++"
[ -x "$NAOMI_SH_BASE/bin/sh-elf-nm" ] || fail "SH-4 nm utility is missing: $NAOMI_SH_BASE/bin/sh-elf-nm"
LIBNAOMI_ARCHIVE="$NAOMI_SH_BASE/lib/libnaomi.a"
[ -s "$LIBNAOMI_ARCHIVE" ] || fail "Installed libnaomi archive is missing: $LIBNAOMI_ARCHIVE"
"$NAOMI_SH_BASE/bin/sh-elf-nm" "$LIBNAOMI_ARCHIVE" | grep 'naomi_audio_ringbuffer_safety_patch_marker' >/dev/null || fail "Installed libnaomi archive does not contain the audio ringbuffer safety patch. Re-run naomi/prepare-libnaomi.sh, then rebuild and reinstall libnaomi."

printf '%s\n' "== Validate local Moonwalker ROM set =="
python3 "$SCRIPT_DIR/check-romset.py" "$ROM_DIR" || fail "ROM set validation failed"

if [ ! -d "$SCRIPT_DIR/deps/moondancer/.git" ]; then
    printf '%s\n' "== Fetch pinned MoonDancer sources =="
    (cd "$SCRIPT_DIR" && sh fetch-moondancer.sh)
fi

PATCHSET_MARKER="$SCRIPT_DIR/deps/moondancer/.lindelani-patchset"
[ -f "$PATCHSET_MARKER" ] || fail "MoonDancer checkout is missing the current Lindelani patch-set marker; move naomi/deps/moondancer aside and rerun this helper"
patchset_rev=$(cat "$PATCHSET_MARKER")
[ "$patchset_rev" = "19" ] || fail "MoonDancer checkout has patch-set revision $patchset_rev; expected 19. Move naomi/deps/moondancer aside and rerun this helper"

printf '%s\n' "== Validate NAOMI core source manifest =="
python3 "$SCRIPT_DIR/check-core-manifest.py" || fail "NAOMI core source manifest validation failed"

printf '%s\n' "== Generate local trace-guided 68000 translations =="
(cd "$SCRIPT_DIR" && sh generate-recompiler.sh "$ROM_DIR")

printf '%s\n' "== Clean previous build products =="
make -C "$SCRIPT_DIR" clean

printf '%s\n' "== Cross-compile and package NAOMI 1 image =="
make -C "$SCRIPT_DIR" -j1 CORE=1 ROM_DIR="$ROM_DIR"

OUTPUT="$SCRIPT_DIR/lindelani.bin"
[ -s "$OUTPUT" ] || fail "Build completed without producing a non-empty lindelani.bin"
MAP="$SCRIPT_DIR/build/naomi.map"
[ -s "$MAP" ] || fail "CORE link did not produce the expected build/naomi.map linker map"

printf '\n%s\n' "== Build result =="
ls -lh "$OUTPUT" "$MAP"
if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$OUTPUT"
fi
printf '%s\n' "This confirms a successful local cross-build only; test in Flycast and then on real NAOMI 1 hardware."

#!/bin/sh
# Run the complete host-side regression suite. No ROMs or SH-4 toolchain needed.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
DEPS="$ROOT/naomi/deps/moondancer"

echo "== Shell syntax checks =="
sh -n "$ROOT/naomi/build-full.sh"
sh -n "$ROOT/naomi/generate-recompiler.sh"
sh -n "$ROOT/naomi/check-moondancer-patches.sh"
python3 -c 'import ast,sys; [ast.parse(open(p, encoding="utf-8").read()) for p in sys.argv[1:]]' "$ROOT/naomi/prepare-local-romset.py" "$ROOT/naomi/package-image.py" "$ROOT/naomi/tests/test-package-image.py" "$ROOT/naomi/windows-recompiler-entry.py" "$ROOT/naomi/windows-image-entry.py" "$ROOT/naomi/package-windows-sources.py"

if [ ! -f "$DEPS/.lindelani-patchset" ] ||
   [ "$(cat "$DEPS/.lindelani-patchset")" != "19" ]; then
    echo "Pinned MoonDancer dependency (patch-set revision 19) is required." >&2
    echo "Run: sh naomi/fetch-moondancer.sh" >&2
    exit 2
fi

echo
echo "== Verify complete pinned MoonDancer patchset =="
sh "$ROOT/naomi/check-moondancer-patches.sh" "$DEPS"

run_test()
{
    echo
    echo "== $1 =="
    sh "$ROOT/naomi/tests/$2"
}

run_test "JVS input mapping" test-jvs-input.sh
run_test "Framebuffer conversion and presentation" test-framebuffer.sh
run_test "FD1094 bounded cache" test-fd1094-cache.sh
run_test "AICA audio bridge" test-audio-bridge.sh
run_test "System 18 host lifecycle" test-system18-host.sh
run_test "Program ROM streaming loader" test-program-rom-loader.sh
run_test "Tile and sprite ROM loaders" test-video-rom-loader.sh
python3 "$ROOT/naomi/tests/test-local-romset.py"
python3 "$ROOT/naomi/tests/test-package-image.py"

echo
echo "All seven NAOMI host-side C regression tests and both local packaging tests passed."
echo "These tests do not replace the SH-4 cross-build or hardware validation."

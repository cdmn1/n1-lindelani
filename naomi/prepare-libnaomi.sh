#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
LIBNAOMI_DIR=${1:-}

if [ -z "$LIBNAOMI_DIR" ] || ! git -C "$LIBNAOMI_DIR" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    echo "usage: sh prepare-libnaomi.sh /path/to/libnaomi-checkout" >&2
    exit 2
fi

EXPECTED_REV="50ab64dce9643e3f09eb46a62297b6510a1ae630"
actual=$(git -C "$LIBNAOMI_DIR" rev-parse HEAD)
if [ "$actual" != "$EXPECTED_REV" ]; then
    echo "Unexpected libnaomi revision: $actual" >&2
    echo "Expected pinned revision: $EXPECTED_REV" >&2
    exit 1
fi

AUDIO_SOURCE="$LIBNAOMI_DIR/libnaomi/audio.c"

# Apply the small safety fix with exact source replacements rather than a
# This script is also a watched workflow input so Windows toolchain changes are rebuilt.
# Keep the pinned Windows toolchain workflow input in sync with libnaomi.
# line-number-sensitive unified diff. This is stable across harmless upstream
# whitespace/line-offset changes while still refusing unknown source layouts.
python - "$AUDIO_SOURCE" <<'PY'
from pathlib import Path
import sys

p = Path(sys.argv[1])
s = p.read_text()
marker = """/* Build marker: the game build checks the installed archive for this symbol. */
int naomi_audio_ringbuffer_safety_patch_marker(void)
{
    return 1;
}
"""
stereo_old = """    if (leftavailable < actual_samples) { actual_samples = leftavailable; }
    if (rightavailable < actual_samples) { actual_samples = rightavailable; }"""
stereo_new = """    if (leftavailable <= 0 || rightavailable <= 0) { actual_samples = 0; }
    else
    {
        if ((unsigned int)leftavailable < actual_samples) { actual_samples = (unsigned int)leftavailable; }
        if ((unsigned int)rightavailable < actual_samples) { actual_samples = (unsigned int)rightavailable; }
    }"""
mono_old = """    if (available < actual_samples) { actual_samples = available; }"""
mono_new = """    if (available <= 0) { actual_samples = 0; }
    else if ((unsigned int)available < actual_samples) { actual_samples = (unsigned int)available; }"""

if "naomi_audio_ringbuffer_safety_patch_marker" not in s:
    if stereo_old in s:
        s = s.replace(stereo_old, stereo_new, 1)
    elif stereo_new not in s:
        raise SystemExit("Could not locate the expected stereo ringbuffer availability code.")
    if mono_old in s:
        s = s.replace(mono_old, mono_new, 1)
    elif mono_new not in s:
        raise SystemExit("Could not locate the expected mono ringbuffer availability code.")
    anchor = '#include "irqinternal.h"'
    if anchor not in s:
        raise SystemExit("Could not locate audio.c include anchor for patch marker.")
    s = s.replace(anchor, anchor + "\n\n" + marker.rstrip(), 1)
    p.write_text(s)
else:
    if stereo_new not in s or mono_new not in s:
        raise SystemExit("Audio patch marker exists but expected safety changes are missing.")
print("Applied/verified stereo and mono audio ringbuffer safety changes.")
PY

if ! grep -q 'naomi_audio_ringbuffer_safety_patch_marker' "$AUDIO_SOURCE"; then
    echo "The patched audio ringbuffer marker is missing from libnaomi/audio.c." >&2
    exit 1
fi

echo "Verified source marker for the audio ringbuffer safety patch."
echo "Now rebuild and install libnaomi from that checkout:"
echo "  make -C \"$LIBNAOMI_DIR\""
echo "  make -C \"$LIBNAOMI_DIR\" install"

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

PATCH="$SCRIPT_DIR/../patches/libnaomi-audio-ringbuffer-availability.patch"
MARKER_PATCH="$SCRIPT_DIR/../patches/libnaomi-audio-ringbuffer-marker.patch"
AUDIO_SOURCE="$LIBNAOMI_DIR/libnaomi/audio.c"

if git -C "$LIBNAOMI_DIR" apply --reverse --check "$PATCH" >/dev/null 2>&1; then
    echo "libnaomi audio ringbuffer safety patch is already applied."
elif grep -Fq 'if (leftavailable <= 0 || rightavailable <= 0)' "$AUDIO_SOURCE" &&
     grep -Fq 'if (available <= 0) { actual_samples = 0; }' "$AUDIO_SOURCE" &&
     ! grep -q 'naomi_audio_ringbuffer_safety_patch_marker' "$AUDIO_SOURCE"; then
    # Migrate checkouts that already have the original safety fix but predate
    # the archive-verification marker.
    git -C "$LIBNAOMI_DIR" apply --check "$MARKER_PATCH" || {
        echo "Could not add the audio patch verification marker cleanly." >&2
        exit 1
    }
    git -C "$LIBNAOMI_DIR" apply "$MARKER_PATCH"
    echo "Added the archive-verification marker to the existing audio safety patch."
elif git -C "$LIBNAOMI_DIR" apply --check "$PATCH"; then
    git -C "$LIBNAOMI_DIR" apply "$PATCH"
    echo "Applied libnaomi audio ringbuffer safety patch."
else
    echo "Could not apply the expected audio ringbuffer patch cleanly." >&2
    echo "Check the libnaomi checkout for local changes." >&2
    exit 1
fi

if ! grep -q 'naomi_audio_ringbuffer_safety_patch_marker' "$AUDIO_SOURCE"; then
    echo "The patched audio ringbuffer marker is missing from libnaomi/audio.c." >&2
    exit 1
fi

echo "Verified source marker for the audio ringbuffer safety patch."
echo "Now rebuild and install libnaomi from that checkout:"
echo "  make -C \"$LIBNAOMI_DIR\""
echo "  make -C \"$LIBNAOMI_DIR\" install"

#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
DEST="$SCRIPT_DIR/deps/moondancer"
REPO="https://github.com/sergiomanzur/MoonDancer.git"
REV="edcb1d4a3da8756f5899f7050578bfe8d191c82d"

if [ -e "$DEST" ]; then
    echo "Refusing to overwrite existing dependency checkout: $DEST" >&2
    echo "Inspect it or move it aside, then run this script again." >&2
    exit 1
fi

mkdir -p "$(dirname "$DEST")"
git clone --filter=blob:none --no-checkout "$REPO" "$DEST"
git -C "$DEST" sparse-checkout init --no-cone
git -C "$DEST" sparse-checkout set --no-cone \
    '/src/' \
    '/third_party/emu8051/' \
    '/third_party/ymfm/' \
    '/third_party/musashi/' \
    '/third_party/z80.c'
git -C "$DEST" checkout --detach "$REV"

actual=$(git -C "$DEST" rev-parse HEAD)
if [ "$actual" != "$REV" ]; then
    echo "MoonDancer revision mismatch: expected $REV, got $actual" >&2
    exit 1
fi

PATCH="$SCRIPT_DIR/../patches/moondancer-video-loader.patch"
git -C "$DEST" apply --check "$PATCH"
git -C "$DEST" apply "$PATCH"

echo "MoonDancer core source ready at $DEST ($actual, local video-loader patch applied)"

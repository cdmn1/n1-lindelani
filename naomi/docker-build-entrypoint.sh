#!/bin/bash
set -euo pipefail

PROJECT=/work
LIBNAOMI=/opt/toolchains/libnaomi
TOOLCHAIN=/opt/toolchains/naomi
LIBNAOMI_COMMIT=50ab64dce9643e3f09eb46a62297b6510a1ae630

if [[ ! -s "$PROJECT/naomi/mwalk.zip" ]]; then
    echo "Missing local ROM archive: naomi/mwalk.zip" >&2
    echo "Place your own mwalk.zip in the repository's naomi folder." >&2
    exit 2
fi

mkdir -p "$TOOLCHAIN"

if [[ ! -d "$LIBNAOMI/.git" ]]; then
    rm -rf "$LIBNAOMI"
    git clone --no-checkout https://github.com/Softdrink117/libnaomi.git "$LIBNAOMI"
fi
git -C "$LIBNAOMI" fetch --depth 1 origin "$LIBNAOMI_COMMIT"
git -C "$LIBNAOMI" checkout --detach "$LIBNAOMI_COMMIT"
test "$(git -C "$LIBNAOMI" rev-parse HEAD)" = "$LIBNAOMI_COMMIT"

if [[ ! -x "$TOOLCHAIN/sh-elf/bin/sh-elf-gcc" || ! -x "$TOOLCHAIN/arm-eabi/bin/arm-eabi-gcc" ]]; then
    echo "== First run: building the pinned SH-4 and AICA toolchains =="
    cp -a "$LIBNAOMI/setup/." "$TOOLCHAIN/"
    cd "$TOOLCHAIN"
    sh download.sh
    sh unpack.sh
    make makejobs=-j2
fi

source "$TOOLCHAIN/env.sh"

echo "== Apply audio safety patch and install pinned libnaomi =="
sh "$PROJECT/naomi/prepare-libnaomi.sh" "$LIBNAOMI"
rm -rf "$TOOLCHAIN/tools/pyenv"
make -C "$LIBNAOMI" -j1 pyenv
make -C "$LIBNAOMI" -j1 install

echo "== Build MoonDancer for NAOMI 1 =="
cd "$PROJECT/naomi"
sh build-full.sh "$PROJECT/naomi/mwalk.zip"

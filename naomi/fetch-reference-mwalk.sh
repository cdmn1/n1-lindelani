#!/bin/sh
# Fetch the pinned Moonwalker reference ROM archive from the project's GitHub Release.
# Extract only the 19 files accepted by check-romset.py; never commit this directory.
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ROM_ROOT="$SCRIPT_DIR/roms"
DEST="$ROM_ROOT/moonwalker"
URL="https://github.com/user-attachments/files/36719699/mwalk.zip"

fail() {
    printf 'ERROR: %s\n' "$*" >&2
    exit 1
}

command -v curl >/dev/null 2>&1 || fail "curl is required to fetch the reference release asset"
command -v python3 >/dev/null 2>&1 || fail "python3 is required to inspect the reference archive"

if [ -d "$DEST" ]; then
    if python3 "$SCRIPT_DIR/check-romset.py" "$DEST"; then
        printf 'Using already validated reference ROM set: %s\n' "$DEST"
        exit 0
    fi
    fail "The existing ROM directory is incomplete or invalid; inspect it before replacing it: $DEST"
fi

mkdir -p "$ROM_ROOT"
WORK=$(mktemp -d "$ROM_ROOT/.reference-mwalk.XXXXXX")
cleanup() {
    rm -rf "$WORK"
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM

printf '%s\n' "Downloading reference-mwalk release asset..."
curl --fail --location --silent --show-error "$URL" -o "$WORK/mwalk.zip"
[ -s "$WORK/mwalk.zip" ] || fail "The reference-mwalk download is empty"

python3 - "$WORK/mwalk.zip" "$WORK/extracted" "$SCRIPT_DIR/check-romset.py" <<'PY'
import runpy
import sys
import zipfile
from pathlib import Path

archive_path = Path(sys.argv[1])
destination = Path(sys.argv[2])
checker_path = Path(sys.argv[3])
expected = runpy.run_path(str(checker_path))["EXPECTED"]
destination.mkdir(parents=True, exist_ok=True)
found = {}

try:
    with zipfile.ZipFile(archive_path) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            name = Path(info.filename.replace("\\", "/")).name
            if name not in expected:
                continue
            if name in found:
                raise SystemExit(f"Duplicate ROM filename in release archive: {name}")
            if info.file_size != expected[name]:
                raise SystemExit(
                    f"Unexpected size in release archive for {name}: "
                    f"{info.file_size} (expected {expected[name]})"
                )
            found[name] = info
        missing = sorted(set(expected) - set(found))
        if missing:
            raise SystemExit("Release archive is missing required files: " + ", ".join(missing))
        for name, info in found.items():
            with archive.open(info) as source, (destination / name).open("wb") as target:
                while True:
                    chunk = source.read(1024 * 1024)
                    if not chunk:
                        break
                    target.write(chunk)
except zipfile.BadZipFile as exc:
    raise SystemExit(f"Release asset is not a valid ZIP archive: {exc}")

print(f"Extracted the {len(found)} expected ROM/key files into {destination}")
PY

python3 "$SCRIPT_DIR/check-romset.py" "$WORK/extracted" || fail "Downloaded release asset failed ROM/key validation"
mv "$WORK/extracted" "$DEST"
printf 'Validated reference ROM set ready at: %s\n' "$DEST"

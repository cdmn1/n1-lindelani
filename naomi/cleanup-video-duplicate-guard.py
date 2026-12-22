#!/usr/bin/env python3
"""Remove the duplicate sprite allocation guard left by the two-stage loader patches."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: cleanup-video-duplicate-guard.py path/to/video.c")

path = Path(sys.argv[1])
source = path.read_text()
duplicate = """    if (!sprite_rom) {
        sprite_rom_words = 0;
        return -1;
    }
    if (!sprite_rom) {
        sprite_rom_words = 0;
        return -1;
    }
"""
single = """    if (!sprite_rom) {
        sprite_rom_words = 0;
        return -1;
    }
"""
count = source.count(duplicate)
if count != 1:
    raise SystemExit(
        f"expected exactly one adjacent duplicate sprite guard in {path}, found {count}"
    )
path.write_text(source.replace(duplicate, single, 1))

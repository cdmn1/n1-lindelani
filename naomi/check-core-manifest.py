#!/usr/bin/env python3
"""Check the NAOMI CORE_SRCS manifest before attempting an SH-4 build."""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent
MAKEFILE = ROOT / "Makefile"
MOONDANCER = ROOT / "deps" / "moondancer"


def fail(message: str) -> None:
    raise SystemExit(f"CORE source manifest check failed: {message}")


text = MAKEFILE.read_text(encoding="utf-8")
match = re.search(
    r"(?ms)^CORE_SRCS\s*:=\s*\\\n(.*?)(?=^SRCS\s*\+=)",
    text,
)
if not match:
    fail("could not locate the CORE_SRCS block in naomi/Makefile")

block = match.group(1)
entries = []
for raw in block.splitlines():
    line = raw.split("#", 1)[0].strip().rstrip("\\").strip()
    if not line:
        continue
    entries.extend(line.split())

if not entries:
    fail("CORE_SRCS is empty")

resolved = []
for entry in entries:
    if entry == "$(GAME_RECOMP_SOURCE)":
        entry = (
            "deps/moondancer/src/generated_game.c"
            if (MOONDANCER / "src" / "generated_game.c").is_file()
            else "generated_game_empty.c"
        )
    entry = entry.replace("$(MOONDANCER_DIR)", "deps/moondancer")
    path = (ROOT / entry).resolve()
    if not path.is_file():
        fail(f"listed source does not exist: {entry}")
    resolved.append((entry, path))

seen = {}
for entry, path in resolved:
    if path in seen:
        fail(f"duplicate source entry: {entry} (already listed as {seen[path]})")
    seen[path] = entry

desktop_names = {
    "main_sdl.c", "main_launcher.c", "ui.cpp", "launcher_music.c",
    "host_android.h", "touch_controls.c",
}
for entry, _ in resolved:
    if Path(entry).name in desktop_names or "SDL" in entry or "imgui" in entry.lower():
        fail(f"desktop-only source leaked into the NAOMI core: {entry}")

if sum(1 for entry, _ in resolved if entry.endswith("/src/display.c")) != 1:
    fail("MoonDancer src/display.c must appear exactly once")

if not any(entry.endswith("/src/sound.cpp") for entry, _ in resolved):
    fail("MoonDancer src/sound.cpp is missing")

print(f"Validated {len(resolved)} unique NAOMI core source files.")

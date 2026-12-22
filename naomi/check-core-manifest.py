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

required_suffixes = (
    "/src/s18.c",
    "/src/display.c",
    "/src/fd1094.c",
    "/src/m68k_glue.c",
    "/src/rom_loader.c",
    "/src/video.c",
    "/src/recomp.c",
    "/src/sound.cpp",
    "/src/mcu.c",
    "/third_party/emu8051/core.c",
    "/third_party/emu8051/opcodes.c",
    "/third_party/emu8051/disasm.c",
    "/third_party/z80.c",
    "/third_party/ymfm/ymfm_opn.cpp",
    "/third_party/ymfm/ymfm_adpcm.cpp",
    "/third_party/ymfm/ymfm_ssg.cpp",
    "/third_party/musashi/m68kcpu.c",
    "/third_party/musashi/m68kops.c",
    "/third_party/musashi/softfloat/softfloat.c",
)
for suffix in required_suffixes:
    matches = [entry for entry, _ in resolved if entry.endswith(suffix)]
    if len(matches) != 1:
        fail(f"required MoonDancer source must appear exactly once: {suffix}")

if not any(entry == "system18_host.c" for entry, _ in resolved):
    fail("NAOMI System 18 host adapter is missing")

if not re.search(
    r"(?m)^SRCS\s*\+=\s*\$\(CORE_SRCS\)\s+audio_bridge\.c\s+jvs_input\.c\s*$",
    text,
):
    fail("audio_bridge.c and jvs_input.c must both be linked into the NAOMI image")

print(f"Validated {len(resolved)} unique NAOMI core source files and both NAOMI bridges.")

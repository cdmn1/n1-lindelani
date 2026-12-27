#!/usr/bin/env python3
"""Create a ROM-free archive of the exact patched MoonDancer source tree."""
import argparse
from pathlib import Path
import runpy
import subprocess
import zipfile

EXCLUDED_DIRS = {".git", "__pycache__", "build", "build-host", ".pytest_cache"}
EXCLUDED_FILES = {"mwalk.zip", "trace.txt", "generated_game.c"}
SOURCE_SUFFIXES = {".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".hh", ".s", ".S", ".asm", ".inc", ".ipp", ".inl", ".tpp", ".py", ".cmake", ".txt", ".md", ".json", ".def"}
SOURCE_NAMES = {"Makefile", "CMakeLists.txt", "LICENSE", "COPYING", "README", "softfloat-macros", "softfloat-specialize"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    source = args.source.resolve()
    output = args.output.resolve()
    expected_revision = "edcb1d4a3da8756f5899f7050578bfe8d191c82d"
    actual_revision = subprocess.check_output(
        ["git", "-C", str(source), "rev-parse", "HEAD"], text=True
    ).strip()
    if actual_revision != expected_revision:
        raise SystemExit(f"Unexpected MoonDancer revision: {actual_revision}")
    if not (source / ".lindelani-patchset").is_file():
        raise SystemExit("Source checkout is missing the Lindelani patchset marker.")
    patchset = (source / ".lindelani-patchset").read_text().strip()
    if patchset != "19":
        raise SystemExit("Unexpected Lindelani patchset revision.")
    checker = runpy.run_path(str(Path(__file__).with_name("check-romset.py")))
    rom_names = set(checker["EXPECTED"])
    output.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in sorted(source.rglob("*")):
            relative = path.relative_to(source)
            if any(part in EXCLUDED_DIRS for part in relative.parts):
                continue
            if path.is_dir() or path.is_symlink():
                continue
            if path.name in EXCLUDED_FILES or path.name in rom_names or path.suffix.lower() == ".key":
                continue
            if path.suffix not in SOURCE_SUFFIXES and path.name not in SOURCE_NAMES and not path.name.startswith(("LICENSE.", "COPYING")):
                continue
            archive.write(path, Path("moondancer") / relative)
            count += 1
        archive.writestr("moondancer/.lindelani-upstream-revision",
                         "edcb1d4a3da8756f5899f7050578bfe8d191c82d\n")
        archive.writestr("moondancer/.lindelani-patchset", "19\n")
    with zipfile.ZipFile(output, "r") as verification:
        assert verification.read("moondancer/.lindelani-upstream-revision").decode().strip() == expected_revision
        assert verification.read("moondancer/.lindelani-patchset").decode().strip() == "19"
        framebuffer_entry = "moondancer/naomi/framebuffer.c"
        assert framebuffer_entry in verification.namelist(), "NAOMI framebuffer source is missing from source bundle."
        framebuffer_data = verification.read(framebuffer_entry)
        assert len(framebuffer_data) >= 4000 and b"int naomi_present_argb8888(" in framebuffer_data, "NAOMI framebuffer source is empty or truncated."
        assert "moondancer/third_party/ymfm/ymfm_fm.ipp" in verification.namelist(), "YMFM implementation header is missing from source bundle."
        assert "moondancer/third_party/musashi/softfloat/softfloat-macros" in verification.namelist(), "Musashi SoftFloat macros are missing from source bundle."
        assert "moondancer/third_party/musashi/softfloat/softfloat-specialize" in verification.namelist(), "Musashi SoftFloat specialization is missing from source bundle."
    if count < 30:
        raise SystemExit(f"Refusing suspiciously small source archive ({count} files).")
    print(f"Packaged {count} ROM-free source files into {output}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Build a ROM-local translated MoonDancer NAOMI image with the bundled Windows toolchain.

The generated_game.c file and all ROM data remain on the user's PC.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import urllib.request

RELEASE_ASSET = (
    "https://github.com/cdmn1/n1-lindelani/releases/download/"
    "naomi-windows-tools/naomi-windows-toolchain.tar.gz"
)


def download_toolchain(destination: Path, *, repair: bool = False) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    archive = destination.parent / "naomi-windows-toolchain.tar.gz"
    if not archive.is_file():
        print("Downloading the Windows SH-4 build environment (one-time setup)...")
        request = urllib.request.Request(
            RELEASE_ASSET,
            headers={"User-Agent": "n1-lindelani-windows-builder"},
        )
        with urllib.request.urlopen(request, timeout=60) as response, archive.open("wb") as output:
            total = int(response.headers.get("Content-Length", "0"))
            received = 0
            while True:
                block = response.read(1024 * 1024)
                if not block:
                    break
                output.write(block)
                received += len(block)
                if total:
                    print(f"  {received * 100 // total}% ({received // (1024 * 1024)} MiB)", end="\\r")
        print()

    print("Extracting the Windows build environment with the bundled MSYS2 tar...")
    msys_tar = destination / "usr" / "bin" / "tar.exe"
    shell = destination / "msys2_shell.cmd"
    if msys_tar.is_file() and shell.is_file():
        # Run tar inside MSYS2 so its PATH includes gzip and its POSIX path
        # handling does not mistake a Windows drive letter for a remote host.
        archive_arg = archive.resolve().as_posix()
        destination_arg = destination.resolve().as_posix()
        drive = destination.resolve().drive.rstrip(":").lower()
        archive_msys = f"/{drive}" + archive_arg[len(destination.resolve().drive):]
        destination_msys = f"/{drive}" + destination_arg[len(destination.resolve().drive):]
        command = f"tar -xzf {archive_msys} -C {destination_msys}"
        cmd = f'cmd.exe /d /c ""{shell}" -defterm -no-start -ucrt64 -here -c "{command}"'
        subprocess.run(cmd, cwd=destination.parent.parent, check=True)
    else:
        # Bootstrap only: on a clean install the MSYS2 runtime is not extracted
        # yet, so use the host tar for the first pass.
        system_tar = shutil.which("tar")
        if not system_tar:
            raise RuntimeError("No tar executable is available to bootstrap the toolchain.")
        subprocess.run([system_tar, "-xzf", str(archive), "-C", str(destination)], check=True)

    required = [
        destination / "opt" / "toolchains" / "naomi" / "tools" / "date.py",
        destination / "opt" / "toolchains" / "naomi" / "sh-elf" / "sh-elf" / "include" / "string.h",
        destination / "opt" / "toolchains" / "naomi" / "sh-elf" / "bin" / "sh-elf-gcc.exe",
    ]
    missing = [str(path.relative_to(destination)) for path in required if not path.is_file()]
    if missing:
        raise RuntimeError(
            "Toolchain archive extraction is still incomplete; missing: " + ", ".join(missing)
        )
    archive.unlink(missing_ok=True)


def run_msys2(shell: Path, cwd: Path, command: str) -> None:
    if not shell.is_file():
        raise FileNotFoundError(f"MSYS2 launcher is missing: {shell}")
    # Calling the .cmd through cmd.exe preserves MSYS2's relocatable root detection.
    # Pass one raw command line to cmd.exe. Supplying the /c command as a
    # separate subprocess argument makes Python escape the embedded quotes
    # (\\") and cmd.exe then treats those backslashes as literal characters.
    cmd = f'cmd.exe /d /c ""{shell}" -defterm -no-start -ucrt64 -here -c "{command}"'
    subprocess.run(cmd, cwd=cwd, check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom-zip", type=Path, default=Path("mwalk.zip"))
    parser.add_argument("--rom-dir", type=Path, default=Path("roms/moonwalker"))
    parser.add_argument("--source-dir", type=Path, default=Path("deps/moondancer"))
    parser.add_argument("--output", type=Path, default=Path("lindelani.bin"))
    parser.add_argument("--toolchain-dir", type=Path, default=Path("toolchain/msys64"))
    args = parser.parse_args()

    root = Path(__file__).resolve().parent
    rom_zip = (root / args.rom_zip).resolve()
    rom_dir = (root / args.rom_dir).resolve()
    source_dir = (root / args.source_dir).resolve()
    output = (root / args.output).resolve()
    toolchain_dir = (root / args.toolchain_dir).resolve()
    generated = source_dir / "src" / "generated_game.c"
    if not rom_zip.is_file():
        raise SystemExit(f"Local ROM archive not found: {rom_zip}")
    if not generated.is_file() or generated.stat().st_size == 0:
        raise SystemExit(
            "ROM-derived translations are missing. Run generate-recompiler.bat first; "
            "it generates generated_game.c locally from your mwalk.zip."
        )
    marker = source_dir / ".lindelani-patchset"
    if not marker.is_file() or marker.read_text(encoding="utf-8").strip() != "19":
        raise SystemExit("MoonDancer source bundle is missing or has an unexpected patch-set revision.")

    shell = toolchain_dir / "msys2_shell.cmd"
    if not shell.is_file():
        download_toolchain(toolchain_dir)
    if not shell.is_file():
        raise SystemExit("The Windows toolchain archive did not contain msys2_shell.cmd.")

    # Detect files commonly lost when Windows' built-in tar extracts MSYS2
    # symlinks. Re-extract the full archive using the bundled MSYS2 tar.
    critical_files = [
        toolchain_dir / "opt" / "toolchains" / "naomi" / "tools" / "date.py",
        toolchain_dir / "opt" / "toolchains" / "naomi" / "sh-elf" / "sh-elf" / "include" / "string.h",
    ]
    if any(not path.is_file() for path in critical_files):
        print("The extracted toolchain is missing required files; repairing it with MSYS2 tar...")
        download_toolchain(toolchain_dir, repair=True)

    # Windows tar implementations can omit regular files from this large
    # MSYS2 archive even when the compiler binaries extract correctly. Verify
    # and restore the small, public libnaomi build support files from the exact
    # audited upstream revision instead of allowing make to fail one file at a time.
    tools_dir = toolchain_dir / "opt" / "toolchains" / "naomi" / "tools"
    tools_dir.mkdir(parents=True, exist_ok=True)
    upstream_files = {
        "Makefile.base": "Makefile.external.base",
        "Makefile.shared": "Makefile.shared",
        "naomi.ld": "naomi.ld",
        "aica.ld": "aica.ld",
    }
    for installed_name, upstream_name in upstream_files.items():
        target = tools_dir / installed_name
        if not target.is_file() or target.stat().st_size == 0:
            print(f"Restoring missing libnaomi {installed_name} from the pinned upstream revision...")
            url = (
                "https://raw.githubusercontent.com/Softdrink117/libnaomi/"
                "50ab64dce9643e3f09eb46a62297b6510a1ae630/"
                + upstream_name
            )
            request = urllib.request.Request(
                url,
                headers={"User-Agent": "n1-lindelani-windows-builder"},
            )
            with urllib.request.urlopen(request, timeout=30) as response:
                data = response.read()
            if not data:
                raise RuntimeError(f"Pinned upstream file was empty: {upstream_name}")
            target.write_bytes(data)

    # The bundled archive's Python virtualenv may contain absolute paths from
    # the hosted Windows runner and is not relocatable. Prefer UCRT64 Python,
    # but this archive also includes a working MSYS Python under usr/bin.
    python_candidates = [
        (toolchain_dir / "ucrt64" / "bin" / "python.exe", "/ucrt64/bin/python.exe"),
        (toolchain_dir / "ucrt64" / "bin" / "python3.exe", "/ucrt64/bin/python3.exe"),
        (toolchain_dir / "usr" / "bin" / "python.exe", "/usr/bin/python.exe"),
        (toolchain_dir / "usr" / "bin" / "python3.exe", "/usr/bin/python3.exe"),
    ]
    python_exe = None
    python_msys_path = None
    for candidate, msys_path in python_candidates:
        if candidate.is_file():
            python_exe = candidate
            python_msys_path = msys_path
            break
    if python_exe is None or python_msys_path is None:
        raise SystemExit(
            "No bundled MSYS2 Python interpreter was found in ucrt64/bin or usr/bin."
        )

    # MSYS2 expects /tmp to exist when the shell starts. Create its backing
    # directory from Windows before launching the shell (not from inside it).
    (toolchain_dir / "tmp").mkdir(parents=True, exist_ok=True)

    pyenv_bin = tools_dir / "pyenv" / "bin"
    pyenv_bin.mkdir(parents=True, exist_ok=True)
    python_wrapper = pyenv_bin / "python3"
    python_wrapper.write_text(
        "#!/usr/bin/env bash\n"
        f'exec {python_msys_path} "$@"\n',
        encoding="utf-8",
        newline="\n",
    )
    python_wrapper.chmod(0o755)

    print(f"Preparing libnaomi Python dependencies with {python_msys_path}...")
    run_msys2(
        shell,
        root,
        "mkdir -p /tmp && "
        "export TMPDIR=/tmp TMP=/tmp TEMP=/tmp && "
        f"{python_msys_path} -m pip install --disable-pip-version-check --break-system-packages wheel naomiutils netdimmutils",
    )

    # Add ROM-independent runtime counters to the local Musashi/recompiler glue.
    # This deliberately patches only the source file in the user's private checkout;
    # generated_game.c and all ROM-derived material remain untouched.
    glue = source_dir / "src" / "m68k_glue.c"
    glue_text = glue.read_text(encoding="utf-8")
    # Ensure this is the pinned MoonDancer CPU glue, not a truncated or wrong file.
    required_definitions = (
        "void mw_m68k_init(", "void mw_m68k_reset(",
        "void mw_m68k_run(", "int64_t mw68k_time(",
        "uint32_t mw68k_current_pc(",
    )
    if not all(symbol in glue_text for symbol in required_definitions):
        print("Local m68k_glue.c is incomplete; restoring the pinned public MoonDancer source...")
        url = (
            "https://raw.githubusercontent.com/sergiomanzur/MoonDancer/"
            "edcb1d4a3da8756f5899f7050578bfe8d191c82d/src/m68k_glue.c"
        )
        request = urllib.request.Request(url, headers={"User-Agent": "n1-lindelani-windows-builder"})
        with urllib.request.urlopen(request, timeout=30) as response:
            restored = response.read().decode("utf-8")
        if not all(symbol in restored for symbol in required_definitions):
            raise RuntimeError("Pinned upstream m68k_glue.c failed its required-symbol check.")
        glue.write_text(restored, encoding="utf-8", newline="\n")
        glue_text = restored
        print("Restored pinned m68k_glue.c; local generated_game.c was not changed.")
    if "LINDELANI_RUNTIME_PROFILE_V1" not in glue_text:
        replacements = [
            (
                "static int64_t g_cpu_time;\n",
                """static int64_t g_cpu_time;

/* LINDELANI_RUNTIME_PROFILE_V1: coarse CPU-path counters, no ROM data. */
static uint64_t g_profile_compiled_calls;
static uint64_t g_profile_fallback_calls;
static uint64_t g_profile_compiled_cycles;
static uint64_t g_profile_fallback_cycles;
static uint64_t g_profile_report_cycles;
static uint32_t g_profile_last_miss_pc;
static void profile_report(void)
{
    if (g_profile_report_cycles < 10000000ull)
        return;
    g_profile_report_cycles = 0;
    uint64_t total = g_profile_compiled_cycles + g_profile_fallback_cycles;
    unsigned pct = total ? (unsigned)((g_profile_compiled_cycles * 100ull) / total) : 0;
    fprintf(stderr,
            "LINDELANI PERF: compiled=%llu cycles (%u%%), interpreter=%llu cycles, "
            "compiled_calls=%llu fallback_calls=%llu last_miss=%06X blocks=%u\\n",
            (unsigned long long)g_profile_compiled_cycles, pct,
            (unsigned long long)g_profile_fallback_cycles,
            (unsigned long long)g_profile_compiled_calls,
            (unsigned long long)g_profile_fallback_calls,
            g_profile_last_miss_pc, (unsigned)mw_block_count);
    fflush(stderr);
}
"""
            ),
            (
                '        g_use_recomp = (!no && mw_block_count > 0) ? 1 : 0;\n',
                '''        g_use_recomp = (!no && mw_block_count > 0) ? 1 : 0;
        fprintf(stderr, "LINDELANI PERF: recompiler=%s blocks=%u\\n",
                g_use_recomp ? "enabled" : "disabled", (unsigned)mw_block_count);
'''
            ),
            (
                '        run_musashi(cycles, m);\n        return;\n',
                '''        g_profile_fallback_cycles += (uint64_t)cycles;
        g_profile_report_cycles += (uint64_t)cycles;
        run_musashi(cycles, m);
        profile_report();
        return;
'''
            ),
            (
                '        int ok = mw68k_run_compiled(m, &g_rec, chunk);\n',
                '''        g_profile_compiled_calls++;
        int ok = mw68k_run_compiled(m, &g_rec, chunk);
'''
            ),
            (
                '        g_cpu_time += spent;\n',
                '''        g_cpu_time += spent;
        g_profile_compiled_cycles += (uint64_t)spent;
        g_profile_report_cycles += (uint64_t)spent;
'''
            ),
            (
                '        if (!ok) {\n            /* Untraced code:',
                '''        if (!ok) {
            g_profile_fallback_calls++;
            g_profile_last_miss_pc = g_rec.pc & 0x00FFFFFFu;
            g_profile_fallback_cycles += (uint64_t)(remaining > 0 ? remaining : 1);
            /* Untraced code:'''
            ),
            (
                '    mw68k_to_musashi(&g_rec);\n}\n',
                '''    mw68k_to_musashi(&g_rec);
    profile_report();
}
'''
            ),
        ]
        missing_anchors = [before[:90] for before, after in replacements if before not in glue_text]
        if missing_anchors:
            # Profiling is diagnostic only; source-layout drift must not
            # prevent the user's actual ROM-local image from being built.
            print("WARNING: profiler anchors did not match this m68k_glue.c; continuing without runtime profiling.")
            for anchor in missing_anchors:
                print("  unmatched anchor: " + repr(anchor))
        else:
            for before, after in replacements:
                glue_text = glue_text.replace(before, after, 1)
            glue.write_text(glue_text, encoding="utf-8", newline="\\n")
            print("Installed runtime recompiler/interpreter profiling in the private local source checkout.")
    else:
        print("Runtime profiling is already installed in the local source checkout.")

    print("Compiling the ROM-derived translations into the native NAOMI executable...")
    run_msys2(
        shell,
        root,
        "mkdir -p /tmp && "
        "export TMPDIR=/tmp TMP=/tmp TEMP=/tmp && "
        "source /opt/toolchains/naomi/env.sh && "
        # libnaomi's generated linker dependency file can contain Windows
        # drive-letter paths (C:/...), which GNU make parses as extra rules.
        # It is only an optimization for relinking on library changes; omit
        # it for this relocatable Windows/MSYS2 build and preserve all objects.
        "rm -f build/naomi.d && "
        "make -j1 CORE=1 core-link; status=$?; "
        "rm -f build/naomi.d; exit $status",
    )
    core = root / "build" / "naomi.bin"
    if not core.is_file() or core.stat().st_size == 0:
        raise SystemExit("The native optimized NAOMI executable was not produced.")

    packager = root / "naomi_packager.exe"
    if not packager.is_file():
        raise SystemExit("naomi_packager.exe is missing; download the latest Windows tools release.")
    print("Packaging the optimized core with your local ROM set...")
    subprocess.run(
        [
            str(packager),
            "--rom-zip", str(rom_zip),
            "--rom-dir", str(rom_dir),
            "--core", str(core),
            "--output", str(output),
        ],
        cwd=root,
        check=True,
    )
    print()
    print(f"SUCCESS: optimized NAOMI image created: {output}")
    print("The ROM archive, generated translations and final image stayed on this PC.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except subprocess.CalledProcessError as error:
        print(f"ERROR: build command failed with exit code {error.returncode}", file=sys.stderr)
        raise SystemExit(error.returncode)
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1)

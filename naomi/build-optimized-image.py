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

BUILD_ID = "1231F"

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
    print(f"LINDELANI BUILD ID: {BUILD_ID}")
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

    # Instrument only the local ROM-derived translation around the verified
    # $001F6E flag/countdown routine. This file never leaves the user's PC.
    import re
    generated_text = generated.read_text(encoding="utf-8")
    # Clean any prior failed injection, then instrument only comments emitted
    # inside translated function bodies (the generator indents these by 4).
    generated_text = generated_text.replace("/* LINDELANI_M68K_INSN_TRACE_V1 */\n", "")
    generated_text = re.sub(
        r"(?m)^[ \t]*mw68k_profile_instruction_pc = 0x[0-9A-Fa-f]{6}u;\n", "",
        generated_text
    )
    instruction_comment = re.compile(
        r"(?m)^(?P<indent>    )/\*\s*(?P<pc>[0-9A-Fa-f]{6})"
        r"\s+\[[0-9A-Fa-f]{2}\][^\r\n]*\*/\s*$"
    )
    traced = []
    def trace_instruction(match):
        pc = int(match.group("pc"), 16)
        if 0x001F40 <= pc <= 0x001FA0:
            traced.append(pc)
            indent = match.group("indent")
            return (match.group(0) + "\n" + indent +
                    "mw68k_profile_instruction_pc = 0x%06Xu;" % pc)
        return match.group(0)
    generated_text = instruction_comment.sub(trace_instruction, generated_text)
    if not traced or 0x001F6E not in traced:
        raise RuntimeError(
            "Cannot instrument local generated_game.c: expected $001F6E instruction not found."
        )
    generated_text = "/* LINDELANI_M68K_INSN_TRACE_V1 */\n" + (
        "extern volatile unsigned int mw68k_profile_instruction_pc;\n" +
        generated_text
    )
    generated.write_text(generated_text, encoding="utf-8", newline="\n")
    print("VERIFIED: exact 68000 instruction PCs instrumented locally around $001F6E.")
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

    # Predecode the System 18 8x8 planar tile graphics once. The original
    # renderer extracts three bitplanes for every sampled pixel; tile pixels
    # are immutable after ROM load, so a 2 MiB decoded cache removes that work
    # from the per-frame hot path. This patch is local to the extracted public
    # source tree and never touches ROM-derived generated_game.c.
    video_source = source_dir / "src" / "video.c"
    # Always rebuild public video.c from the pinned upstream revision before
    # applying instrumentation and renderer patches. Failed builds otherwise
    # leave partially transformed C behind, and later runs can apply V1
    # transformations inside already-rewritten V2 functions. This touches
    # only public video.c; generated_game.c, ROMs and keys are never changed.
    video_url = (
        "https://raw.githubusercontent.com/sergiomanzur/MoonDancer/"
        "edcb1d4a3da8756f5899f7050578bfe8d191c82d/src/video.c"
    )
    print("Restoring pinned public video.c before applying NAOMI renderer patches...")
    video_request = urllib.request.Request(
        video_url, headers={"User-Agent": "n1-lindelani-windows-builder"}
    )
    with urllib.request.urlopen(video_request, timeout=30) as response:
        video_text = response.read().decode("utf-8")
    required_video_anchors = (
        "static void draw_tile_line(",
        "static void draw_text_line(",
        "static void vdp_draw_plane_line(",
        "static size_t tile_rom_size;",
    )
    if not all(token in video_text for token in required_video_anchors):
        raise RuntimeError("Pinned upstream video.c failed its required-anchor check.")
    video_source.write_text(video_text, encoding="utf-8", newline="\n")
    if "LINDELANI_TILE_PIXEL_CACHE_V1" not in video_text:
        cache_anchor = "static size_t tile_rom_size;\n"
        if video_text.count(cache_anchor) != 1:
            raise RuntimeError("Cannot install tile cache: video.c tile ROM declaration changed.")
        video_text = video_text.replace(
            cache_anchor,
            cache_anchor + "/* LINDELANI_TILE_PIXEL_CACHE_V1 */\nstatic uint8_t *tile_pixel_cache;\n", 1
        )
        init_anchor = "    /* System 16B sprite ROMs:"
        init_replacement = """    /* Decode all 32,768 immutable 8x8 three-plane tiles into 2 MiB. */
    if (tile_rom_size >= 0xC0000u) {
        tile_pixel_cache = (uint8_t *)malloc(0x8000u * 64u);
        if (tile_pixel_cache) {
            for (unsigned code = 0; code < 0x8000u; code++) {
                size_t base = (size_t)code * 8u;
                for (unsigned y = 0; y < 8u; y++) {
                    uint8_t p0 = tile_rom[base + y];
                    uint8_t p1 = tile_rom[0x40000u + base + y];
                    uint8_t p2 = tile_rom[0x80000u + base + y];
                    for (unsigned x = 0; x < 8u; x++) {
                        unsigned bit = 7u - x;
                        tile_pixel_cache[(size_t)code * 64u + y * 8u + x] =
                            (uint8_t)((((p2 >> bit) & 1u) << 2) |
                                      (((p1 >> bit) & 1u) << 1) |
                                      ((p0 >> bit) & 1u));
                    }
                }
            }
        }
    }

    /* System 16B sprite ROMs:"""
        if video_text.count(init_anchor) != 1:
            raise RuntimeError("Cannot install tile cache: expected exactly one System 16B sprite-ROM section.")
        video_text = video_text.replace(init_anchor, init_replacement, 1)
        pen_anchor = """static inline int tile_pen(unsigned code, int x, int y)\n{\n    /* gfx_8x8x3_planar: the three bitplanes are three 256 KiB regions;\n     * each tile is 8 bytes in each plane. */\n    size_t base = (size_t)(code & 0x7FFF) * 8;\n    if (!tile_rom || base + 8 > 0x40000)\n        return 0;\n    unsigned bit = 7 - (unsigned)x;\n    unsigned p0 = (tile_rom[base + (unsigned)y] >> bit) & 1;\n    unsigned p1 = (tile_rom[0x40000 + base + (unsigned)y] >> bit) & 1;\n    unsigned p2 = (tile_rom[0x80000 + base + (unsigned)y] >> bit) & 1;\n    return (int)((p2 << 2) | (p1 << 1) | p0);\n}"""
        pen_replacement = """static inline int tile_pen(unsigned code, int x, int y)\n{\n    code &= 0x7FFFu;\n    if (tile_pixel_cache)\n        return tile_pixel_cache[(size_t)code * 64u + (unsigned)y * 8u + (unsigned)x];\n    /* Safe fallback if the small decoded cache cannot be allocated. */\n    size_t base = (size_t)code * 8u;\n    if (!tile_rom || base + 8u > 0x40000u)\n        return 0;\n    unsigned bit = 7u - (unsigned)x;\n    unsigned p0 = (tile_rom[base + (unsigned)y] >> bit) & 1u;\n    unsigned p1 = (tile_rom[0x40000u + base + (unsigned)y] >> bit) & 1u;\n    unsigned p2 = (tile_rom[0x80000u + base + (unsigned)y] >> bit) & 1u;\n    return (int)((p2 << 2) | (p1 << 1) | p0);\n}"""
        if video_text.count(pen_anchor) != 1:
            raise RuntimeError("Cannot install tile cache: video.c tile_pen implementation changed.")
        video_text = video_text.replace(pen_anchor, pen_replacement, 1)
        shutdown_anchor = """    free(tile_rom);\n    free(sprite_rom);\n    tile_rom = NULL;\n    sprite_rom = NULL;"""
        shutdown_replacement = """    free(tile_rom);\n    free(sprite_rom);\n    free(tile_pixel_cache);\n    tile_rom = NULL;\n    sprite_rom = NULL;\n    tile_pixel_cache = NULL;"""
        if video_text.count(shutdown_anchor) != 1:
            raise RuntimeError("Cannot install tile cache: video.c shutdown anchor changed.")
        video_text = video_text.replace(shutdown_anchor, shutdown_replacement, 1)
        video_source.write_text(video_text, encoding="utf-8", newline="\n")
    verified_video = video_source.read_text(encoding="utf-8")
    if "LINDELANI_TILE_PIXEL_CACHE_V1" not in verified_video or "tile_pixel_cache[(size_t)code * 64u" not in verified_video:
        raise RuntimeError("Tile pixel cache installation verification failed.")
    print("VERIFIED: decoded 8x8 tile-pixel cache installed (2 MiB, with safe fallback).")

    # Split the renderer's fixed per-frame cost into clear/setup, tile/text,
    # VDP and sprite phases. This is diagnostic only; it does not change
    # rendering order or touch ROM-derived data.
    if "LINDELANI_RENDERER_BREAKDOWN_V1" not in video_text:
        include_anchor = "#include <string.h>\n"
        if video_text.count(include_anchor) != 1:
            raise RuntimeError("Cannot instrument renderer: video.c include anchor changed.")
        video_text = video_text.replace(
            include_anchor,
            include_anchor + "#include <sys/time.h>\n",
            1
        )
        state_anchor = "static uint8_t *tile_pixel_cache;\n"
        state_replacement = state_anchor + """/* LINDELANI_RENDERER_BREAKDOWN_V1 */
static unsigned long long renderer_clock_us(void)
{
    struct timeval tv;
    gettimeofday(&tv, 0);
    return (unsigned long long)tv.tv_sec * 1000000ull +
           (unsigned long long)tv.tv_usec;
}

extern void naomi_renderer_breakdown_update(unsigned int prep_us,
                                             unsigned int tile_us,
                                             unsigned int map_us,
                                             unsigned int text_us,
                                             unsigned int vdp_plane_us,
                                             unsigned int vdp_composite_us,
                                             unsigned int sprite_us);
"""
        if video_text.count(state_anchor) != 1:
            raise RuntimeError("Cannot instrument renderer: tile cache state anchor changed.")
        video_text = video_text.replace(state_anchor, state_replacement, 1)

        frame_anchor = """uint32_t *s18_render_frame(s18_t *m)
{
    int layer_mask = 0x1F;
    latch_t latch;
    read_latches(m, &latch);
    memset(g_pri, 0, sizeof(g_pri));
    for (int i = 0; i < m->view_w * S18_SCREEN_H; i++)
        g_frame[i] = 0xFF000000u;
"""
        frame_replacement = """uint32_t *s18_render_frame(s18_t *m)
{
    int layer_mask = 0x1F;
    latch_t latch;
    unsigned long long phase_start_us = renderer_clock_us();
    unsigned int prep_us, tile_us = 0, map_us = 0, text_us = 0;
    unsigned int vdp_plane_us = 0, vdp_composite_us = 0, sprite_us = 0;
    read_latches(m, &latch);
    memset(g_pri, 0, sizeof(g_pri));
    for (int i = 0; i < m->view_w * S18_SCREEN_H; i++)
        g_frame[i] = 0xFF000000u;
    prep_us = (unsigned int)(renderer_clock_us() - phase_start_us);
"""
        if video_text.count(frame_anchor) != 1:
            raise RuntimeError("Cannot instrument renderer: frame setup anchor changed.")
        video_text = video_text.replace(frame_anchor, frame_replacement, 1)

        replacements = [
("""            if (layer_mask & 1) {
                draw_tile_line(m, 1, 0, 1, 0, &latch, y);
                draw_tile_line(m, 1, 1, 1, 0, &latch, y);
            }
            vdp_render_line(m, y);""",
"""            if (layer_mask & 1) {
                phase_start_us = renderer_clock_us();
                draw_tile_line(m, 1, 0, 1, 0, &latch, y);
                draw_tile_line(m, 1, 1, 1, 0, &latch, y);
                unsigned int elapsed = (unsigned int)(renderer_clock_us() - phase_start_us);
                tile_us += elapsed;
                map_us += elapsed;
            }
            phase_start_us = renderer_clock_us();
            vdp_render_line(m, y);
            vdp_plane_us += (unsigned int)(renderer_clock_us() - phase_start_us);"""),
("""            if ((layer_mask & 16) && m->vdp_enable && vdplayer == 0)
                composite_vdp_line(m, y, (uint8_t)vdppri);""",
"""            if ((layer_mask & 16) && m->vdp_enable && vdplayer == 0) {
                phase_start_us = renderer_clock_us();
                composite_vdp_line(m, y, (uint8_t)vdppri);
                vdp_composite_us += (unsigned int)(renderer_clock_us() - phase_start_us);
            }"""),
("""            if (layer_mask & 1) {
                draw_tile_line(m, 1, 0, 0, 0x01, &latch, y);
                draw_tile_line(m, 1, 1, 0, 0x02, &latch, y);
            }
            if (m->vdp_enable && vdplayer == 1)
                composite_vdp_line(m, y, (uint8_t)vdppri);

            draw_tile_line(m, 0, 0, 0, 0x02, &latch, y);
            draw_tile_line(m, 0, 1, 0, 0x04, &latch, y);
            if (m->vdp_enable && vdplayer == 2)
                composite_vdp_line(m, y, (uint8_t)vdppri);

            draw_text_line(m, 0, 0, 0x04, y);
            draw_text_line(m, 1, 0, 0x08, y);
            if (m->vdp_enable && vdplayer == 3)
                composite_vdp_line(m, y, (uint8_t)vdppri);""",
"""            if (layer_mask & 1) {
                phase_start_us = renderer_clock_us();
                draw_tile_line(m, 1, 0, 0, 0x01, &latch, y);
                draw_tile_line(m, 1, 1, 0, 0x02, &latch, y);
                unsigned int elapsed = (unsigned int)(renderer_clock_us() - phase_start_us);
                tile_us += elapsed;
                map_us += elapsed;
            }
            if (m->vdp_enable && vdplayer == 1) {
                phase_start_us = renderer_clock_us();
                composite_vdp_line(m, y, (uint8_t)vdppri);
                vdp_composite_us += (unsigned int)(renderer_clock_us() - phase_start_us);
            }

            phase_start_us = renderer_clock_us();
            draw_tile_line(m, 0, 0, 0, 0x02, &latch, y);
            draw_tile_line(m, 0, 1, 0, 0x04, &latch, y);
            unsigned int map_elapsed = (unsigned int)(renderer_clock_us() - phase_start_us);
            tile_us += map_elapsed;
            map_us += map_elapsed;
            if (m->vdp_enable && vdplayer == 2) {
                phase_start_us = renderer_clock_us();
                composite_vdp_line(m, y, (uint8_t)vdppri);
                vdp_composite_us += (unsigned int)(renderer_clock_us() - phase_start_us);
            }

            phase_start_us = renderer_clock_us();
            draw_text_line(m, 0, 0, 0x04, y);
            draw_text_line(m, 1, 0, 0x08, y);
            unsigned int text_elapsed = (unsigned int)(renderer_clock_us() - phase_start_us);
            tile_us += text_elapsed;
            text_us += text_elapsed;
            if (m->vdp_enable && vdplayer == 3) {
                phase_start_us = renderer_clock_us();
                composite_vdp_line(m, y, (uint8_t)vdppri);
                vdp_composite_us += (unsigned int)(renderer_clock_us() - phase_start_us);
            }"""),
("""        draw_sprites(m);
    }
    return g_frame;""",
"""        phase_start_us = renderer_clock_us();
        draw_sprites(m);
        sprite_us = (unsigned int)(renderer_clock_us() - phase_start_us);
    }
    naomi_renderer_breakdown_update(prep_us, tile_us, map_us, text_us, vdp_plane_us, vdp_composite_us, sprite_us);
    return g_frame;""")
        ]
        for old_block, new_block in replacements:
            if video_text.count(old_block) != 1:
                raise RuntimeError("Cannot instrument renderer: a render-phase anchor changed.")
            video_text = video_text.replace(old_block, new_block, 1)
        video_source.write_text(video_text, encoding="utf-8", newline="\n")
    verified_video = video_source.read_text(encoding="utf-8")
    if "LINDELANI_RENDERER_BREAKDOWN_V1" not in verified_video or "naomi_renderer_breakdown_update(prep_us, tile_us, map_us, text_us, vdp_plane_us, vdp_composite_us, sprite_us)" not in verified_video:
        raise RuntimeError("Renderer breakdown instrumentation verification failed.")
    if "map_us += map_elapsed" not in verified_video or "text_us += text_elapsed" not in verified_video or "vdp_plane_us += (unsigned int)(renderer_clock_us() - phase_start_us)" not in verified_video or "vdp_composite_us += (unsigned int)(renderer_clock_us() - phase_start_us)" not in verified_video:
        raise RuntimeError("Renderer map/text split timing verification failed.")
    print("VERIFIED: renderer timing split into tilemap, text, VDP and sprite phases.")

    # The source bundle may predate the split-timing display. Patch its public
    # framebuffer overlay locally so users only need to replace this builder;
    # accept the already-updated form as well for repeat builds.
    framebuffer_source = root / "framebuffer.c"
    # Some Windows ZIP extraction paths have left this public source file
    # empty. Never attempt text instrumentation on a missing/truncated file:
    # restore the audited, ROM-free project copy first.
    if not framebuffer_source.is_file() or framebuffer_source.stat().st_size == 0:
        print("Restoring empty/missing public framebuffer.c from the pinned Lindelani source...")
        framebuffer_url = (
            "https://raw.githubusercontent.com/cdmn1/n1-lindelani/"
            "be87694e280bc989cd7cb61514bc4ded8eb89309/naomi/framebuffer.c"
        )
        framebuffer_request = urllib.request.Request(
            framebuffer_url, headers={"User-Agent": "n1-lindelani-windows-builder"}
        )
        with urllib.request.urlopen(framebuffer_request, timeout=30) as response:
            framebuffer_bytes = response.read()
        if (len(framebuffer_bytes) < 4000
                or b"int naomi_present_argb8888(" not in framebuffer_bytes
                or b"naomi_renderer_breakdown_update(" not in framebuffer_bytes):
            raise RuntimeError("Pinned public framebuffer.c failed its integrity check.")
        framebuffer_source.write_bytes(framebuffer_bytes)
        print(f"VERIFIED: restored framebuffer.c ({len(framebuffer_bytes)} bytes).")
    framebuffer_text = framebuffer_source.read_text(encoding="utf-8")
    if len(framebuffer_text) < 4000 or "int naomi_present_argb8888(" not in framebuffer_text:
        raise RuntimeError("framebuffer.c is empty, truncated, or not the expected public source.")
    # LINDELANI_FB_PACKED_2X_V1: optionally install the aligned packed
    # store when the source has the expected generic scaler loop. Source
    # bundles may already carry an equivalent implementation with different
    # local variable names; never abort the whole image build for this optional
    # framebuffer-only optimisation.
    if "LINDELANI_FB_PACKED_2X_V1" not in framebuffer_text:
        fb_loop = """            for (unsigned int x = 0; x < source_width; ++x)
            {
                uint16_t pixel = argb8888_to_rgb0555(src[x]);
                unsigned int output_x = x * scale;
                for (unsigned int sx = 0; sx < scale; ++sx)
                    first_row[output_x + sx] = pixel;
            }"""
        fb_fast = """            /* LINDELANI_FB_PACKED_2X_V1 */
            if (scale == 2 && (((uintptr_t)first_row & 3u) == 0))
            {
                uint32_t *dst32 = (uint32_t *)first_row;
                for (unsigned int x = 0; x < source_width; ++x)
                {
                    uint32_t pixel = argb8888_to_rgb0555(src[x]);
                    dst32[x] = pixel | (pixel << 16);
                }
            }
            else
            {
                for (unsigned int x = 0; x < source_width; ++x)
                {
                    uint16_t pixel = argb8888_to_rgb0555(src[x]);
                    unsigned int output_x = x * scale;
                    for (unsigned int sx = 0; sx < scale; ++sx)
                        first_row[output_x + sx] = pixel;
                }
            }"""
        if framebuffer_text.count(fb_loop) == 1:
            framebuffer_text = framebuffer_text.replace(fb_loop, fb_fast, 1)
            framebuffer_source.write_text(framebuffer_text, encoding="utf-8", newline="\n")
            print("VERIFIED: aligned 32-bit packed stores installed for 2x RGB0555 output.")
        else:
            print("NOTICE: packed framebuffer optimisation skipped; source scaler differs from expected template.")
    else:
        print("VERIFIED: packed framebuffer optimisation already installed.")
    if "renderer_map_us" not in framebuffer_text:
        # Add the two counters at a stable file-scope anchor rather than
        # assuming a particular grouping/format of the existing declarations.
        # The source bundle may have a different clock helper signature or
        # no clock helper yet. Insert file-scope counters after a stable include.
        globals_anchor = "static int framebuffer_cleared;"
        if framebuffer_text.count(globals_anchor) != 1:
            raise RuntimeError("Cannot install map/text timing display: framebuffer state anchor changed.")
        framebuffer_text = framebuffer_text.replace(
            globals_anchor,
            "static unsigned int renderer_map_us, renderer_text_us;" + chr(10) +
            globals_anchor,
            1)
        old_callback = """void naomi_renderer_breakdown_update(unsigned int prep_us,
                                     unsigned int tile_us,
                                     unsigned int vdp_us,
                                     unsigned int sprite_us)
{
    renderer_prep_us = prep_us;
    renderer_tile_us = tile_us;
    renderer_vdp_us = vdp_us;
    renderer_sprite_us = sprite_us;
}"""
        new_callback = """void naomi_renderer_breakdown_update(unsigned int prep_us,
                                     unsigned int tile_us,
                                     unsigned int map_us,
                                     unsigned int text_us,
                                     unsigned int vdp_us,
                                     unsigned int sprite_us)
{
    renderer_prep_us = prep_us;
    renderer_tile_us = tile_us;
    renderer_map_us = map_us;
    renderer_text_us = text_us;
    renderer_vdp_us = vdp_us;
    renderer_sprite_us = sprite_us;
}"""
        if framebuffer_text.count(old_callback) != 1:
            raise RuntimeError("Cannot install map/text timing display: framebuffer callback changed.")
        framebuffer_text = framebuffer_text.replace(old_callback, new_callback, 1)
        old_overlay = """            "PREP:%lu TILE:%lu VDP:%lu SPR:%lu us",
            (unsigned long)renderer_prep_us,
            (unsigned long)renderer_tile_us,
            (unsigned long)renderer_vdp_us,
            (unsigned long)renderer_sprite_us);"""
        new_overlay = """            "MAP:%lu TXT:%lu VDP:%lu us",
            (unsigned long)renderer_map_us,
            (unsigned long)renderer_text_us,
            (unsigned long)renderer_vdp_us);
        video_draw_debug_text(
            8, 32, rgb(255, 128, 0),
            "PREP:%lu TILE:%lu SPR:%lu us",
            (unsigned long)renderer_prep_us,
            (unsigned long)renderer_tile_us,
            (unsigned long)renderer_sprite_us);"""
        if framebuffer_text.count(old_overlay) != 1:
            raise RuntimeError("Cannot install map/text timing display: framebuffer overlay changed.")
        framebuffer_text = framebuffer_text.replace(old_overlay, new_overlay, 1)
        framebuffer_source.write_text(framebuffer_text, encoding="utf-8", newline="\n")
    elif not all(token in framebuffer_text for token in (
        "renderer_map_us = map_us;",
        "renderer_text_us = text_us;",
    )) or not (
        '"MAP:%lu TXT:%lu VDP:%lu us"' in framebuffer_text
        or '"MAP:%lu TXT:%lu VP:%lu us"' in framebuffer_text
    ):
        raise RuntimeError("Framebuffer map/text timing display is only partially installed.")
    print("VERIFIED: on-screen map/text timing display installed.")
    # Extend the existing map/text diagnostic with separate VDP drawing and
    # compositing counters. This also upgrades source trees built previously.
    if "renderer_vdp_plane_us" not in framebuffer_text:
        old_vdp_globals = "static unsigned int renderer_map_us, renderer_text_us;"
        new_vdp_globals = old_vdp_globals + "\nstatic unsigned int renderer_vdp_plane_us, renderer_vdp_composite_us;"
        if framebuffer_text.count(old_vdp_globals) != 1:
            raise RuntimeError("Cannot install VDP timing split: framebuffer globals changed.")
        framebuffer_text = framebuffer_text.replace(old_vdp_globals, new_vdp_globals, 1)
        old_vdp_callback = """void naomi_renderer_breakdown_update(unsigned int prep_us,
                                     unsigned int tile_us,
                                     unsigned int map_us,
                                     unsigned int text_us,
                                     unsigned int vdp_us,
                                     unsigned int sprite_us)
{
    renderer_prep_us = prep_us;
    renderer_tile_us = tile_us;
    renderer_map_us = map_us;
    renderer_text_us = text_us;
    renderer_vdp_us = vdp_us;
    renderer_sprite_us = sprite_us;
}"""
        new_vdp_callback = """void naomi_renderer_breakdown_update(unsigned int prep_us,
                                     unsigned int tile_us,
                                     unsigned int map_us,
                                     unsigned int text_us,
                                     unsigned int vdp_plane_us,
                                     unsigned int vdp_composite_us,
                                     unsigned int sprite_us)
{
    renderer_prep_us = prep_us;
    renderer_tile_us = tile_us;
    renderer_map_us = map_us;
    renderer_text_us = text_us;
    renderer_vdp_plane_us = vdp_plane_us;
    renderer_vdp_composite_us = vdp_composite_us;
    renderer_sprite_us = sprite_us;
}"""
        if framebuffer_text.count(old_vdp_callback) != 1:
            raise RuntimeError("Cannot install VDP timing split: framebuffer callback changed.")
        framebuffer_text = framebuffer_text.replace(old_vdp_callback, new_vdp_callback, 1)
        old_vdp_overlay = """            "MAP:%lu TXT:%lu VDP:%lu us",
            (unsigned long)renderer_map_us,
            (unsigned long)renderer_text_us,
            (unsigned long)renderer_vdp_us);
        video_draw_debug_text(
            8, 32, rgb(255, 128, 0),
            "PREP:%lu TILE:%lu SPR:%lu us",
            (unsigned long)renderer_prep_us,
            (unsigned long)renderer_tile_us,
            (unsigned long)renderer_sprite_us);"""
        new_vdp_overlay = """            "MAP:%lu TXT:%lu VP:%lu us",
            (unsigned long)renderer_map_us,
            (unsigned long)renderer_text_us,
            (unsigned long)renderer_vdp_plane_us);
        video_draw_debug_text(
            8, 32, rgb(255, 128, 0),
            "VM:%lu PREP:%lu TILE:%lu SPR:%lu us",
            (unsigned long)renderer_vdp_composite_us,
            (unsigned long)renderer_prep_us,
            (unsigned long)renderer_tile_us,
            (unsigned long)renderer_sprite_us);"""
        if framebuffer_text.count(old_vdp_overlay) != 1:
            raise RuntimeError("Cannot install VDP timing split: framebuffer overlay changed.")
        framebuffer_text = framebuffer_text.replace(old_vdp_overlay, new_vdp_overlay, 1)
        framebuffer_source.write_text(framebuffer_text, encoding="utf-8", newline="\n")
    elif not all(token in framebuffer_text for token in (
        "renderer_vdp_plane_us = vdp_plane_us;",
        "renderer_vdp_composite_us = vdp_composite_us;",
        '"MAP:%lu TXT:%lu VP:%lu us"',
        '"VM:%lu PREP:%lu TILE:%lu SPR:%lu us"',
    )):
        raise RuntimeError("Framebuffer VDP timing split is only partially installed.")
    print("VERIFIED: on-screen VDP drawing/compositing timing split installed.")

    # Add a second-level breakdown inside vdp_render_line(). VP currently
    # includes line-buffer clearing, both planes, sprites and final priority
    # merge. Keep rendering order and pixel operations unchanged.
    if "renderer_vdp_clear_us" not in framebuffer_text:
        vdp_phase_globals = """static unsigned int renderer_vdp_clear_us, renderer_vdp_b_us;
static unsigned int renderer_vdp_a_us, renderer_vdp_sprites_us, renderer_vdp_merge_us;
"""
        fb_state_anchor = "static unsigned int renderer_vdp_plane_us, renderer_vdp_composite_us;\n"
        if framebuffer_text.count(fb_state_anchor) != 1:
            raise RuntimeError("Cannot install VDP phase counters: framebuffer state anchor changed.")
        framebuffer_text = framebuffer_text.replace(
            fb_state_anchor, fb_state_anchor + vdp_phase_globals, 1
        )
        fb_callback_anchor = """void naomi_frame_timing_update(unsigned int run_us, unsigned int audio_us,
                               unsigned int render_us)
{"""
        vdp_callback = """void naomi_vdp_phase_update(unsigned int clear_us,
                              unsigned int plane_b_us,
                              unsigned int plane_a_us,
                              unsigned int sprites_us,
                              unsigned int merge_us)
{
    renderer_vdp_clear_us = clear_us;
    renderer_vdp_b_us = plane_b_us;
    renderer_vdp_a_us = plane_a_us;
    renderer_vdp_sprites_us = sprites_us;
    renderer_vdp_merge_us = merge_us;
}

"""
        if framebuffer_text.count(fb_callback_anchor) != 1:
            raise RuntimeError("Cannot install VDP phase callback: framebuffer function anchor changed.")
        framebuffer_text = framebuffer_text.replace(fb_callback_anchor, vdp_callback + fb_callback_anchor, 1)
        overlay_anchor = """            (unsigned long)renderer_vdp_composite_us,
            (unsigned long)renderer_prep_us,
            (unsigned long)renderer_tile_us,
            (unsigned long)renderer_sprite_us);"""
        overlay_replacement = """            (unsigned long)renderer_vdp_composite_us,
            (unsigned long)renderer_prep_us,
            (unsigned long)renderer_tile_us,
            (unsigned long)renderer_sprite_us);
        video_draw_debug_text(
            8, 40, rgb(255, 255, 255),
            "VC:%lu VB:%lu VA:%lu us",
            (unsigned long)renderer_vdp_clear_us,
            (unsigned long)renderer_vdp_b_us,
            (unsigned long)renderer_vdp_a_us);
        video_draw_debug_text(
            8, 48, rgb(255, 255, 255),
            "VS:%lu VMG:%lu us",
            (unsigned long)renderer_vdp_sprites_us,
            (unsigned long)renderer_vdp_merge_us);"""
        if framebuffer_text.count(overlay_anchor) != 1:
            raise RuntimeError("Cannot install VDP phase overlay: framebuffer overlay anchor changed.")
        framebuffer_text = framebuffer_text.replace(overlay_anchor, overlay_replacement, 1)
        framebuffer_source.write_text(framebuffer_text, encoding="utf-8", newline="\n")
    elif not all(token in framebuffer_text for token in (
        "void naomi_vdp_phase_update(",
        '"VC:%lu VB:%lu VA:%lu us"',
        '"VS:%lu VMG:%lu us"',
    )):
        raise RuntimeError("Framebuffer VDP phase instrumentation is only partially installed.")
    print("VERIFIED: VDP line clear, plane B, plane A, sprites and merge timings installed.")

    # Combine the mutually exclusive priority categories into one scan per
    # tilemap layer. The previous renderer scanned every x position once for
    # category 0 and again for category 1, in both opaque and transparent
    # passes. Each map entry has exactly one category bit, so a combined pass
    # preserves pixel order and priority marks while halving those scans.
    if "LINDELANI_COMBINED_TILE_CATEGORY_PASSES_V1" not in video_text:
        tile_category_anchor = """        if (((entry >> 15) & 1) != (unsigned)category)
            continue;"""
        tile_category_replacement = """        unsigned entry_category = (entry >> 15) & 1u;
        if (category >= 0 && entry_category != (unsigned)category)
            continue;
        uint8_t pixel_mark = (mark == 0xFFu)
            ? (entry_category ? 0x02u : 0x01u) : mark;"""
        if video_text.count(tile_category_anchor) != 2:
            raise RuntimeError("Cannot combine tile categories: expected tilemap and text category checks.")
        video_text = video_text.replace(tile_category_anchor, tile_category_replacement, 1)
        text_category_replacement = """        unsigned entry_category = (entry >> 15) & 1u;
        if (category >= 0 && entry_category != (unsigned)category)
            continue;
        uint8_t pixel_mark = (mark == 0xFFu)
            ? (entry_category ? 0x08u : 0x04u) : mark;"""
        video_text = video_text.replace(tile_category_anchor, text_category_replacement, 1)
        # There are three matching writes in this upstream file: the two
        # category-aware writes in draw_tile_line()/draw_text_line(), plus
        # an unrelated VDP write later in the file. Only the first two should
        # be converted to the category-specific pixel_mark.
        if video_text.count("g_pri[idx] |= mark;") != 3:
            raise RuntimeError(
                "Cannot combine tile categories: expected two tile/text priority writes "
                "and one unrelated VDP priority write."
            )
        video_text = video_text.replace("g_pri[idx] |= mark;", "g_pri[idx] |= pixel_mark;", 2)

        call_replacements = [
            ("""            if (layer_mask & 1) {
                phase_start_us = renderer_clock_us();
                draw_tile_line(m, 1, 0, 1, 0, &latch, y);
                draw_tile_line(m, 1, 1, 1, 0, &latch, y);
                unsigned int elapsed = (unsigned int)(renderer_clock_us() - phase_start_us);
                tile_us += elapsed;
                map_us += elapsed;
            }""",
             """            if (layer_mask & 1) {
                phase_start_us = renderer_clock_us();
                draw_tile_line(m, 1, -1, 1, 0, &latch, y);
                unsigned int elapsed = (unsigned int)(renderer_clock_us() - phase_start_us);
                tile_us += elapsed;
                map_us += elapsed;
            }"""),
            ("""            if (layer_mask & 1) {
                phase_start_us = renderer_clock_us();
                draw_tile_line(m, 1, 0, 0, 0x01, &latch, y);
                draw_tile_line(m, 1, 1, 0, 0x02, &latch, y);
                unsigned int elapsed = (unsigned int)(renderer_clock_us() - phase_start_us);
                tile_us += elapsed;
                map_us += elapsed;
            }""",
             """            if (layer_mask & 1) {
                phase_start_us = renderer_clock_us();
                draw_tile_line(m, 1, -1, 0, 0xFF, &latch, y);
                unsigned int elapsed = (unsigned int)(renderer_clock_us() - phase_start_us);
                tile_us += elapsed;
                map_us += elapsed;
            }"""),
            ("""            phase_start_us = renderer_clock_us();
            draw_tile_line(m, 0, 0, 0, 0x02, &latch, y);
            draw_tile_line(m, 0, 1, 0, 0x04, &latch, y);
            unsigned int map_elapsed = (unsigned int)(renderer_clock_us() - phase_start_us);
            tile_us += map_elapsed;
            map_us += map_elapsed;""",
             """            phase_start_us = renderer_clock_us();
            draw_tile_line(m, 0, -1, 0, 0xFF, &latch, y);
            unsigned int map_elapsed = (unsigned int)(renderer_clock_us() - phase_start_us);
            tile_us += map_elapsed;
            map_us += map_elapsed;"""),
            ("""            phase_start_us = renderer_clock_us();
            draw_text_line(m, 0, 0, 0x04, y);
            draw_text_line(m, 1, 0, 0x08, y);
            unsigned int text_elapsed = (unsigned int)(renderer_clock_us() - phase_start_us);
            tile_us += text_elapsed;
            text_us += text_elapsed;""",
             """            phase_start_us = renderer_clock_us();
            draw_text_line(m, -1, 0, 0xFF, y);
            unsigned int text_elapsed = (unsigned int)(renderer_clock_us() - phase_start_us);
            tile_us += text_elapsed;
            text_us += text_elapsed;""")
        ]
        for old_block, new_block in call_replacements:
            if video_text.count(old_block) != 1:
                raise RuntimeError("Cannot combine tile categories: render-call anchor changed.")
            video_text = video_text.replace(old_block, new_block, 1)

        video_text = video_text.replace(
            "/* LINDELANI_RENDERER_BREAKDOWN_V1 */",
            "/* LINDELANI_RENDERER_BREAKDOWN_V1 */\n/* LINDELANI_COMBINED_TILE_CATEGORY_PASSES_V1 */",
            1
        )
        video_source.write_text(video_text, encoding="utf-8", newline="\n")

    verified_video = video_source.read_text(encoding="utf-8")
    if "LINDELANI_COMBINED_TILE_CATEGORY_PASSES_V1" not in verified_video:
        raise RuntimeError("Combined tile-category patch marker missing after installation.")
    # Do not insist on exact formatting of the transformed C statements here:
    # later native-320 span installation and the C compiler validate the
    # actual generated code. This marker is emitted only after all edits above
    # complete successfully.
    print("VERIFIED: tile-category patch stage completed.")

    # The NAOMI text plane is an 8x8 tilemap. The upstream renderer scans
    # every pixel (320 lookups per scanline), even though each text-map entry
    # covers eight adjacent pixels. Walk native 320px text cells instead,
    # skip empty cells, and retain the combined mutually-exclusive category
    # pass installed above. This is especially important on text-only screens.
    if "LINDELANI_NAOMI_TEXT_SPAN_V1" not in video_text:
        text_start = video_text.find(
            "static void draw_text_line(s18_t *m, int category, int opaque, uint8_t mark, int y)\n{"
        )
        text_end_marker = "\n}\n\n/* ------------------------------------------------------------------ */\n/* VDP"
        text_end = video_text.find(text_end_marker, text_start)
        if text_start < 0 or text_end < 0:
            raise RuntimeError("Cannot install NAOMI text spans: draw_text_line boundaries changed.")
        text_end += len(text_end_marker.split("\n\n")[0])
        text_span_function = """static void draw_text_line(s18_t *m, int category, int opaque, uint8_t mark, int y)
{
    /* LINDELANI_NAOMI_TEXT_SPAN_V2: visit only occupied 8px text cells */
    unsigned ty = (unsigned)y >> 3;
    unsigned py = (unsigned)y & 7u;
    /* Text RAM is stable throughout frame rendering. Build the occupied-cell
     * list once per 8-scanline text row, then skip empty cells on all 8 lines. */
    static unsigned cached_ty = ~0u;
    static unsigned cached_count = 0;
    static uint8_t cached_tx[40];
    static uint16_t cached_entries[40];
    if (cached_ty != ty) {
        cached_ty = ty;
        cached_count = 0;
        for (unsigned tx = 24u; tx < 64u; tx++) {
            unsigned entry = text16(m, (ty * 64u + tx) * 2u);
            if (entry != 0u) {
                unsigned i = cached_count++;
                cached_tx[i] = (uint8_t)tx;
                cached_entries[i] = (uint16_t)entry;
            }
        }
    }

    for (unsigned i = 0; i < cached_count; i++) {
        unsigned tx = cached_tx[i];
        unsigned entry = cached_entries[i];
        unsigned ox = tx * 8u - 192u;
        int x = (int)ox + m->view_left;
        if (x < 0 || x >= m->view_w || ox >= S18_SCREEN_W)
            continue;
        unsigned span = 8u;
        unsigned remaining = (unsigned)(m->view_w - x);
        unsigned screen_remaining = (unsigned)(S18_SCREEN_W - ox);
        if (span > remaining) span = remaining;
        if (span > screen_remaining) span = screen_remaining;

        unsigned entry_category = (entry >> 15) & 1u;
        if (category < 0 || entry_category == (unsigned)category) {
            unsigned color = (entry >> 9) & 7u;
            unsigned code = ((entry & 0x1FFu) +
                             m->tilebank[0] * 1024u) & 0x7FFFu;
            const uint8_t *tile_row = tile_pixel_cache
                ? tile_pixel_cache + (size_t)code * 64u + py * 8u
                : NULL;
            const uint32_t *palette = m->palette_rgb + color * 8u;
            uint8_t pixel_mark = (mark == 0xFFu)
                ? (entry_category ? 0x08u : 0x04u) : mark;
            uint32_t *dst_frame = g_frame + y * m->view_w + x;
            uint8_t *dst_pri = g_pri + y * m->view_w + x;
            for (unsigned run = 0; run < span; run++) {
                int pen = tile_row ? tile_row[run]
                    : tile_pen(code, (int)run, (int)py);
                if (pen != 0 || opaque) {
                    *dst_frame = 0xFF000000u | palette[pen];
                    *dst_pri |= pixel_mark;
                }
                dst_frame++;
                dst_pri++;
            }
        }
    }
}"""
        video_text = video_text[:text_start] + text_span_function + video_text[text_end:]
        video_source.write_text(video_text, encoding="utf-8", newline="\n")

    verified_video = video_source.read_text(encoding="utf-8")
    required_text_span = (
        "LINDELANI_NAOMI_TEXT_SPAN_V2",
        "static uint8_t cached_tx[40];",
        "for (unsigned tx = 24u; tx < 64u; tx++)",
        "cached_count",
        "draw_text_line(m, -1, 0, 0xFF, y);",
    )
    if any(token not in verified_video for token in required_text_span):
        raise RuntimeError("NAOMI text-span renderer installation verification failed.")
    print("VERIFIED: NAOMI text renderer skips per-pixel map lookups and empty 8px cells.")

    # Cache tilemap lookups and decoded per-entry fields across the eight
    # horizontal pixels of each tile. World-coordinate and reflection logic
    # remain unchanged.
    if "LINDELANI_TILEMAP_ENTRY_CACHE_V1" not in video_text:
        loop_anchor = """    for (int x = 0; x < m->view_w; x++) {
        unsigned wx = (unsigned)(x - m->view_left + (int)effx) & 0x3FF;
        unsigned qx = wx >> 9;
        unsigned page = (pages >> (qx * 4 + qy * 8)) & 0xF;
        unsigned tx = (wx & 0x1FF) >> 3;
        unsigned entry = tile16(m, page * 0x1000u + (ty * 64 + tx) * 2);
        int ox = x - m->view_left;"""
        loop_replacement = """    /* LINDELANI_TILEMAP_ENTRY_CACHE_V1 */
    unsigned cached_map_addr = ~0u, cached_map_entry = 0;
    unsigned cached_mirror_addr = ~0u, cached_mirror_entry = 0;
    unsigned cached_decoded_entry = ~0u;
    unsigned cached_code = 0, cached_color = 0, cached_category = 0;
    const uint8_t *cached_tile_row = NULL;

    for (int x = 0; x < m->view_w; x++) {
        unsigned wx = (unsigned)(x - m->view_left + (int)effx) & 0x3FF;
        unsigned qx = wx >> 9;
        unsigned page = (pages >> (qx * 4 + qy * 8)) & 0xF;
        unsigned tx = (wx & 0x1FF) >> 3;
        unsigned map_addr = page * 0x1000u + (ty * 64 + tx) * 2;
        if (map_addr != cached_map_addr) {
            cached_map_addr = map_addr;
            cached_map_entry = tile16(m, map_addr);
        }
        unsigned entry = cached_map_entry;
        int ox = x - m->view_left;"""
        if video_text.count(loop_anchor) != 1:
            raise RuntimeError("Cannot install tilemap cache: tilemap loop anchor changed.")
        video_text = video_text.replace(loop_anchor, loop_replacement, 1)

        mirror_anchor = """            unsigned mpage = (pages >> (mqx * 4 + qy * 8)) & 0xF;
            unsigned mtx = (mwx & 0x1FF) >> 3;
            unsigned mentry = tile16(m, mpage * 0x1000u + (ty * 64 + mtx) * 2);
            if (mentry != 0) {"""
        mirror_replacement = """            unsigned mpage = (pages >> (mqx * 4 + qy * 8)) & 0xF;
            unsigned mtx = (mwx & 0x1FF) >> 3;
            unsigned mirror_addr = mpage * 0x1000u + (ty * 64 + mtx) * 2;
            if (mirror_addr != cached_mirror_addr) {
                cached_mirror_addr = mirror_addr;
                cached_mirror_entry = tile16(m, mirror_addr);
            }
            unsigned mentry = cached_mirror_entry;
            if (mentry != 0) {"""
        if video_text.count(mirror_anchor) != 1:
            raise RuntimeError("Cannot install tilemap cache: mirror lookup anchor changed.")
        video_text = video_text.replace(mirror_anchor, mirror_replacement, 1)

        decode_anchor = """        unsigned entry_category = (entry >> 15) & 1u;
        if (category >= 0 && entry_category != (unsigned)category)
            continue;
        uint8_t pixel_mark = (mark == 0xFFu)
            ? (entry_category ? 0x02u : 0x01u) : mark;
        unsigned code = entry & 0x1FFF;
        unsigned bank = m->tilebank[code >> 10];  /* 8 banks of 1024 tiles */
        code = bank * 1024u + (code & 0x3FF);
        unsigned color = (entry >> 6) & 0x7F;"""
        decode_replacement = """        if (entry != cached_decoded_entry) {
            cached_decoded_entry = entry;
            cached_category = (entry >> 15) & 1u;
            cached_code = entry & 0x1FFFu;
            cached_code = m->tilebank[cached_code >> 10] * 1024u +
                          (cached_code & 0x3FFu);
            cached_color = (entry >> 6) & 0x7Fu;
            cached_tile_row = tile_pixel_cache
                ? tile_pixel_cache + (size_t)cached_code * 64u +
                  (size_t)(wy & 7u) * 8u
                : NULL;
        }
        if (category >= 0 && cached_category != (unsigned)category)
            continue;
        uint8_t pixel_mark = (mark == 0xFFu)
            ? (cached_category ? 0x02u : 0x01u) : mark;
        unsigned code = cached_code;
        unsigned color = cached_color;"""
        if video_text.count(decode_anchor) != 1:
            raise RuntimeError("Cannot install tilemap cache: decoded-entry anchor changed.")
        video_text = video_text.replace(decode_anchor, decode_replacement, 1)

        pen_anchor = """        int penx = (int)(wx & 7);
        int pen = tile_pen(code, penx, (int)(wy & 7));"""
        pen_replacement = """        int penx = (int)(wx & 7);
        int pen = cached_tile_row
            ? cached_tile_row[penx]
            : tile_pen(code, penx, (int)(wy & 7));"""
        if video_text.count(pen_anchor) != 1:
            raise RuntimeError("Cannot install tilemap cache: tile-row sampling anchor changed.")
        video_text = video_text.replace(pen_anchor, pen_replacement, 1)

        video_text = video_text.replace(
            "/* LINDELANI_COMBINED_TILE_CATEGORY_PASSES_V1 */",
            "/* LINDELANI_COMBINED_TILE_CATEGORY_PASSES_V1 */\n/* LINDELANI_TILEMAP_ENTRY_CACHE_V1 */",
            1
        )
        video_source.write_text(video_text, encoding="utf-8", newline="\n")
    verified_video = video_source.read_text(encoding="utf-8")
    required_tilemap_cache = (
        "LINDELANI_TILEMAP_ENTRY_CACHE_V1",
        "cached_map_entry = tile16(m, map_addr)",
        "cached_mirror_entry = tile16(m, mirror_addr)",
        "cached_tile_row[penx]",
    )
    naomi_span_marker = (
        "LINDELANI_NAOMI_TILE_SPAN_V1"
        if "LINDELANI_NAOMI_TILE_SPAN_V1" in verified_video
        else "LINDELANI_NAOMI_TILE_SPAN_V2"
    )
    if naomi_span_marker in verified_video:
        # Both NAOMI span versions remove the PC port's reflected mirror
        # lookup. Validate the direct map-entry cache instead.
        required_naomi_tilemap = (
            "LINDELANI_TILEMAP_ENTRY_CACHE_V1",
            "cached_map_entry = tile16(m, map_addr)",
            "cached_tile_row",
            naomi_span_marker,
        )
        if any(token not in verified_video for token in required_naomi_tilemap):
            raise RuntimeError("NAOMI tilemap span cache verification failed.")
    elif any(token not in verified_video for token in required_tilemap_cache):
        raise RuntimeError("Tilemap entry cache installation verification failed.")
    print("VERIFIED: tilemap entries, decoded tile metadata and tile-row pointers are cached per tile.")

    # NAOMI uses the original 320x224 viewport (view_left == 0). Render
    # tilemap data in aligned 8-pixel spans; do not include the PC port's
    # expanded 560px viewport or reflected widescreen margins.
    if ("LINDELANI_NAOMI_TILE_SPAN_V1" not in video_text
            and "LINDELANI_NAOMI_TILE_SPAN_V2" not in video_text):
        loop_start = video_text.find(
            "    for (int x = 0; x < m->view_w; x++) {",
            video_text.find("LINDELANI_TILEMAP_ENTRY_CACHE_V1")
        )
        loop_end_marker = "        g_pri[idx] |= pixel_mark;\n    }\n}"
        loop_end = video_text.find(loop_end_marker, loop_start)
        if loop_start < 0 or loop_end < 0:
            raise RuntimeError("Cannot install NAOMI tile-span renderer: cached tile loop boundaries changed.")
        loop_end += len(loop_end_marker)
        naomi_loop = """    /* LINDELANI_NAOMI_TILE_SPAN_V1: original 320px NAOMI viewport */
    for (int x = 0; x < m->view_w;) {
        unsigned wx = (unsigned)(x + (int)effx) & 0x3FFu;
        unsigned qx = wx >> 9;
        unsigned page = (pages >> (qx * 4u + qy * 8u)) & 0xFu;
        unsigned tx = (wx & 0x1FFu) >> 3;
        unsigned map_addr = page * 0x1000u + (ty * 64u + tx) * 2u;
        if (map_addr != cached_map_addr) {
            cached_map_addr = map_addr;
            cached_map_entry = tile16(m, map_addr);
        }
        unsigned entry = cached_map_entry;
        unsigned span = 8u - (wx & 7u);
        if (span > (unsigned)(m->view_w - x))
            span = (unsigned)(m->view_w - x);

        if (entry != cached_decoded_entry) {
            cached_decoded_entry = entry;
            cached_category = (entry >> 15) & 1u;
            cached_code = entry & 0x1FFFu;
            cached_code = m->tilebank[cached_code >> 10] * 1024u +
                          (cached_code & 0x3FFu);
            cached_color = (entry >> 6) & 0x7Fu;
            cached_tile_row = tile_pixel_cache
                ? tile_pixel_cache + (size_t)cached_code * 64u +
                  (size_t)(wy & 7u) * 8u : NULL;
        }

        if (category < 0 || cached_category == (unsigned)category) {
            uint8_t pixel_mark = (mark == 0xFFu)
                ? (cached_category ? 0x02u : 0x01u) : mark;
            unsigned palette_base = cached_color * 8u;
            int row_base = y * m->view_w + x;
            for (unsigned run = 0; run < span; run++) {
                unsigned penx = (wx + run) & 7u;
                int pen = cached_tile_row ? cached_tile_row[penx]
                    : tile_pen(cached_code, (int)penx, (int)(wy & 7u));
                if (pen == 0 && !opaque)
                    continue;
                unsigned index = palette_base + (unsigned)pen;
                g_frame[row_base + (int)run] =
                    0xFF000000u | m->palette_rgb[index & 0xFFFu];
                g_pri[row_base + (int)run] |= pixel_mark;
            }
        }
        x += (int)span;
    }
}"""
        video_text = video_text[:loop_start] + naomi_loop + video_text[loop_end:]
        video_source.write_text(video_text, encoding="utf-8", newline="\n")
    verified_video = video_source.read_text(encoding="utf-8")
    naomi_span_marker = (
        "LINDELANI_NAOMI_TILE_SPAN_V2"
        if "LINDELANI_NAOMI_TILE_SPAN_V2" in verified_video
        else "LINDELANI_NAOMI_TILE_SPAN_V1"
    )
    naomi_span_checks = (
        naomi_span_marker,
        "for (int x = 0; x < m->view_w;)",
        "unsigned span = 8u - tile_x" if naomi_span_marker.endswith("V2")
            else "unsigned span = 8u - (wx & 7u)",
    )
    if any(token not in verified_video for token in naomi_span_checks):
        raise RuntimeError("NAOMI tile-span renderer installation verification failed.")
    print("VERIFIED: original 320px NAOMI tile rows render in spans; no widescreen reflection path.")

    # NAOMI tile-span V2: avoid read/modify/write priority-buffer traffic during
    # the opaque background pass (mark == 0), use sequential destination
    # pointers, and remove the per-pixel modulo from the tile-row lookup.
    # This is deliberately limited to the native 320px tile renderer.
    if "LINDELANI_NAOMI_TILE_SPAN_V2" not in video_text:
        span_start = video_text.find(
            "    /* LINDELANI_NAOMI_TILE_SPAN_V1: original 320px NAOMI viewport */"
        )
        span_end_marker = "        x += (int)span;\n    }\n}"
        span_end = video_text.find(span_end_marker, span_start)
        if span_start < 0 or span_end < 0:
            raise RuntimeError("Cannot install NAOMI tile-span V2: existing span loop changed.")
        span_end += len(span_end_marker)
        naomi_loop_v2 = """    /* LINDELANI_NAOMI_TILE_SPAN_V2: native 320px sequential pixel writes */
    for (int x = 0; x < m->view_w;) {
        unsigned wx = (unsigned)(x + (int)effx) & 0x3FFu;
        unsigned qx = wx >> 9;
        unsigned page = (pages >> (qx * 4u + qy * 8u)) & 0xFu;
        unsigned tx = (wx & 0x1FFu) >> 3;
        unsigned map_addr = page * 0x1000u + (ty * 64u + tx) * 2u;
        if (map_addr != cached_map_addr) {
            cached_map_addr = map_addr;
            cached_map_entry = tile16(m, map_addr);
        }
        unsigned entry = cached_map_entry;
        unsigned tile_x = wx & 7u;
        unsigned span = 8u - tile_x;
        unsigned remaining = (unsigned)(m->view_w - x);
        if (span > remaining)
            span = remaining;

        if (entry != cached_decoded_entry) {
            cached_decoded_entry = entry;
            cached_category = (entry >> 15) & 1u;
            cached_code = entry & 0x1FFFu;
            cached_code = m->tilebank[cached_code >> 10] * 1024u +
                          (cached_code & 0x3FFu);
            cached_color = (entry >> 6) & 0x7Fu;
            cached_tile_row = tile_pixel_cache
                ? tile_pixel_cache + (size_t)cached_code * 64u +
                  (size_t)(wy & 7u) * 8u : NULL;
        }

        if (category < 0 || cached_category == (unsigned)category) {
            uint8_t pixel_mark = (mark == 0xFFu)
                ? (cached_category ? 0x02u : 0x01u) : mark;
            unsigned palette_base = cached_color * 8u;
            uint32_t *dst_frame = g_frame + y * m->view_w + x;
            uint8_t *dst_pri = g_pri + y * m->view_w + x;
            unsigned pen_x = tile_x;

            if (pixel_mark == 0) {
                /* Opaque background: no priority mark is required. */
                for (unsigned run = 0; run < span; run++, pen_x++) {
                    int pen = cached_tile_row ? cached_tile_row[pen_x]
                        : tile_pen(cached_code, (int)pen_x, (int)(wy & 7u));
                    unsigned index = palette_base + (unsigned)pen;
                    *dst_frame++ = 0xFF000000u | m->palette_rgb[index & 0xFFFu];
                }
            } else {
                for (unsigned run = 0; run < span; run++, pen_x++) {
                    int pen = cached_tile_row ? cached_tile_row[pen_x]
                        : tile_pen(cached_code, (int)pen_x, (int)(wy & 7u));
                    if (pen != 0) {
                        unsigned index = palette_base + (unsigned)pen;
                        *dst_frame = 0xFF000000u | m->palette_rgb[index & 0xFFFu];
                        *dst_pri |= pixel_mark;
                    }
                    dst_frame++;
                    dst_pri++;
                }
            }
        }
        x += (int)span;
    }
}"""
        video_text = video_text[:span_start] + naomi_loop_v2 + video_text[span_end:]
        video_source.write_text(video_text, encoding="utf-8", newline="\n")

    # The V2 loop replaces the tail of draw_tile_line(). Some previously
    # distributed scripts could leave the function's final brace missing.
    # Normalize the boundary unconditionally, including on an already-patched
    # source tree, before compiling any later static functions.
    video_text = video_source.read_text(encoding="utf-8")
    text_function = "\nstatic void draw_text_line(s18_t *m, int category, int opaque, uint8_t mark, int y)"
    text_pos = video_text.find(text_function)
    if text_pos < 0:
        raise RuntimeError("Cannot verify draw_tile_line boundary: draw_text_line declaration missing.")
    boundary = video_text[:text_pos].rstrip()
    if not boundary.endswith("}"):
        video_text = boundary + "\n}\n\n" + video_text[text_pos + 1:]
        video_source.write_text(video_text, encoding="utf-8", newline="\n")
    else:
        # Ensure the brace belongs to the function, not merely the span loop:
        # the loop close is indented; the function close is at column zero.
        last_line = boundary.splitlines()[-1]
        if last_line.startswith("    }"):
            video_text = boundary + "\n}\n\n" + video_text[text_pos + 1:]
            video_source.write_text(video_text, encoding="utf-8", newline="\n")

    verified_video = video_source.read_text(encoding="utf-8")
    boundary_pos = verified_video.find(text_function)
    preceding = verified_video[:boundary_pos].rstrip().splitlines()[-1]
    if preceding != "}":
        raise RuntimeError("draw_tile_line closing-brace verification failed.")
    required_naomi_span_v2 = (
        "LINDELANI_NAOMI_TILE_SPAN_V2",
        "if (pixel_mark == 0)",
        "uint32_t *dst_frame",
        "uint8_t *dst_pri",
        "pen_x++",
    )
    if any(token not in verified_video for token in required_naomi_span_v2):
        raise RuntimeError("NAOMI tile-span V2 installation verification failed.")
    print("VERIFIED: NAOMI tile spans skip opaque-pass priority writes and use sequential pixel pointers.")

    # NAOMI tile-span V3: resolve the palette base once and use a direct
    # palette pointer in the hot pixel loop. Tile pens are guaranteed 0..7,
    # and palette_base is at most 1016, so the former 0xFFF mask was redundant.
    if "LINDELANI_NAOMI_TILE_SPAN_V3" not in video_text:
        v3_anchor = "            unsigned palette_base = cached_color * 8u;\n"
        if video_text.count(v3_anchor) != 1:
            raise RuntimeError("Cannot install NAOMI tile-span V3: palette-base anchor changed.")
        video_text = video_text.replace(
            v3_anchor,
            v3_anchor + "            /* LINDELANI_NAOMI_TILE_SPAN_V3 */\n"
            "            const uint32_t *palette = m->palette_rgb + palette_base;\n",
            1
        )
        opaque_anchor = """                    unsigned index = palette_base + (unsigned)pen;
                    *dst_frame++ = 0xFF000000u | m->palette_rgb[index & 0xFFFu];"""
        opaque_replacement = """                    *dst_frame++ = 0xFF000000u | palette[pen];"""
        if video_text.count(opaque_anchor) != 1:
            raise RuntimeError("Cannot install NAOMI tile-span V3: opaque palette lookup changed.")
        video_text = video_text.replace(opaque_anchor, opaque_replacement, 1)
        transparent_anchor = """                        unsigned index = palette_base + (unsigned)pen;
                        *dst_frame = 0xFF000000u | m->palette_rgb[index & 0xFFFu];"""
        transparent_replacement = """                        *dst_frame = 0xFF000000u | palette[pen];"""
        if video_text.count(transparent_anchor) != 1:
            raise RuntimeError("Cannot install NAOMI tile-span V3: transparent palette lookup changed.")
        video_text = video_text.replace(transparent_anchor, transparent_replacement, 1)
        video_source.write_text(video_text, encoding="utf-8", newline="\n")

    verified_video = video_source.read_text(encoding="utf-8")
    required_naomi_span_v3 = (
        "LINDELANI_NAOMI_TILE_SPAN_V3",
        "const uint32_t *palette = m->palette_rgb + palette_base;",
        "palette[pen]",
    )
    if any(token not in verified_video for token in required_naomi_span_v3):
        raise RuntimeError("NAOMI tile-span V3 installation verification failed.")
    print("VERIFIED: NAOMI tile spans use a direct palette pointer without redundant index masking.")

    # Cache native-320 tilemap spans for all eight scanlines in a tile row.
    # Tile RAM, page latches and tile banks are stable during this synchronous
    # frame render. The background layer is drawn twice per line (opaque and
    # transparent priority pass), so resolving each visible map entry once per
    # 8-line row removes repeated tile-RAM reads and entry decoding.
    if "LINDELANI_NAOMI_TILE_ROW_CACHE_V1" not in video_text:
        tile_start = video_text.find(
            "static void draw_tile_line(s18_t *m, int scroll_index, int category, int opaque,"
        )
        tile_end = video_text.find("\nstatic void draw_text_line", tile_start)
        if tile_start < 0 or tile_end < 0:
            raise RuntimeError("Cannot install tilemap row cache: draw_tile_line boundaries changed.")
        tile_row_function = r"""static void draw_tile_line(s18_t *m, int scroll_index, int category, int opaque,
                           uint8_t mark, const latch_t *l, int y)
{
    /* LINDELANI_NAOMI_TILE_ROW_CACHE_V1: cache map cells for an 8-line row */
    typedef struct {
        unsigned x;
        unsigned tile_x;
        unsigned span;
        unsigned category;
        unsigned code;
        const uint32_t *palette;
    } naomi_tile_span_t;
    static naomi_tile_span_t row_cache[2][42];
    static unsigned row_count[2];
    static unsigned row_key[2] = { ~0u, ~0u };
    static unsigned row_pages[2];
    static unsigned row_effx[2];
    unsigned xscroll = l->xscroll[scroll_index] & 0x3FFu;
    unsigned yscroll = l->yscroll[scroll_index] & 0x1FFu;
    unsigned pages = l->pages[scroll_index];
    unsigned effx = (0xC0u - xscroll) & 0x3FFu;
    unsigned effy = yscroll & 0x1FFu;
    unsigned wy = (unsigned)(y + (int)effy) & 0x1FFu;
    unsigned map_row = wy >> 3;

    /* The first opaque background call is the start of each rendered frame. */
    if (y == 0 && scroll_index == 1 && opaque) {
        row_key[0] = row_key[1] = ~0u;
    }

    unsigned cache_index = (unsigned)scroll_index;
    if (cache_index > 1u)
        return;

    if (row_key[cache_index] != map_row ||
        row_pages[cache_index] != pages ||
        row_effx[cache_index] != effx) {
        unsigned count = 0;
        unsigned qy = wy >> 8;
        unsigned ty = (wy & 0xFFu) >> 3;
        for (unsigned x = 0; x < (unsigned)m->view_w;) {
            unsigned wx = (x + effx) & 0x3FFu;
            unsigned qx = wx >> 9;
            unsigned page = (pages >> (qx * 4u + qy * 8u)) & 0xFu;
            unsigned tx = (wx & 0x1FFu) >> 3;
            unsigned map_addr = page * 0x1000u + (ty * 64u + tx) * 2u;
            unsigned entry = tile16(m, map_addr);
            unsigned span = 8u - (wx & 7u);
            unsigned remaining = (unsigned)m->view_w - x;
            if (span > remaining)
                span = remaining;

            if (count >= 42u)
                break;
            naomi_tile_span_t *cell = &row_cache[cache_index][count++];
            cell->x = x;
            cell->tile_x = wx & 7u;
            cell->span = span;
            cell->category = (entry >> 15) & 1u;
            unsigned code = entry & 0x1FFFu;
            code = m->tilebank[code >> 10] * 1024u + (code & 0x3FFu);
            cell->code = code;
            cell->palette = m->palette_rgb + (((entry >> 6) & 0x7Fu) * 8u);
            x += span;
        }
        row_count[cache_index] = count;
        row_key[cache_index] = map_row;
        row_pages[cache_index] = pages;
        row_effx[cache_index] = effx;
    }

    unsigned py = wy & 7u;
    for (unsigned i = 0; i < row_count[cache_index]; i++) {
        const naomi_tile_span_t *cell = &row_cache[cache_index][i];
        if (category >= 0 && cell->category != (unsigned)category)
            continue;

        uint8_t pixel_mark = (mark == 0xFFu)
            ? (cell->category ? 0x02u : 0x01u) : mark;
        const uint8_t *tile_row = tile_pixel_cache
            ? tile_pixel_cache + (size_t)cell->code * 64u + (size_t)py * 8u
            : NULL;
        uint32_t *dst_frame = g_frame + y * m->view_w + cell->x;
        uint8_t *dst_pri = g_pri + y * m->view_w + cell->x;
        unsigned pen_x = cell->tile_x;

        if (opaque) {
            for (unsigned run = 0; run < cell->span; run++, pen_x++) {
                int pen = tile_row ? tile_row[pen_x]
                    : tile_pen(cell->code, (int)pen_x, (int)py);
                *dst_frame++ = 0xFF000000u | cell->palette[pen];
            }
        } else {
            for (unsigned run = 0; run < cell->span; run++, pen_x++) {
                int pen = tile_row ? tile_row[pen_x]
                    : tile_pen(cell->code, (int)pen_x, (int)py);
                if (pen != 0) {
                    *dst_frame = 0xFF000000u | cell->palette[pen];
                    *dst_pri |= pixel_mark;
                }
                dst_frame++;
                dst_pri++;
            }
        }
    }
}"""
        video_text = video_text[:tile_start] + tile_row_function + video_text[tile_end:]
        video_source.write_text(video_text, encoding="utf-8", newline="\n")

    verified_video = video_source.read_text(encoding="utf-8")
    required_tile_row_cache = (
        "LINDELANI_NAOMI_TILE_ROW_CACHE_V1",
        "static naomi_tile_span_t row_cache[2][42];",
        "row_key[cache_index] != map_row",
        "cell->palette[pen]",
    )
    if any(token not in verified_video for token in required_tile_row_cache):
        raise RuntimeError("NAOMI tilemap row-cache installation verification failed.")
    print("VERIFIED: native 320px tilemap entries and decoded metadata are cached across each 8-line row.")

    # Text-renderer row caching is intentionally disabled for now. The
    # transformed source has multiple patch-dependent forms; keep the proven
    # renderer path until a robust, source-verified rewrite is ready.

    # The VDP plane renderer also rereads the same name-table word for each
    # pixel in an 8-pixel tile, and rereads the same packed pixel byte for
    # each pair of pixels. Cache both within one scanline; VRAM is stable
    # during this synchronous line render.
    if "LINDELANI_VDP_MAP_CACHE_V1" not in video_text and "LINDELANI_VDP_TILE_SPAN_V1" not in video_text:
        vdp_loop_anchor = """    for (int x = 0; x < m->view_w; x++) {
        int ox = x - m->view_left;
        unsigned entry, tx, ty;"""
        vdp_loop_replacement = """    /* LINDELANI_VDP_MAP_CACHE_V1 */
    unsigned cached_entry_addr = ~0u, cached_entry = 0;
    unsigned cached_pen_addr = ~0u;
    uint8_t cached_pen_byte = 0;
    for (int x = 0; x < m->view_w; x++) {
        int ox = x - m->view_left;
        unsigned entry, tx, ty;"""
        if video_text.count(vdp_loop_anchor) != 1:
            raise RuntimeError("Cannot install VDP cache: plane-line loop anchor changed.")
        video_text = video_text.replace(vdp_loop_anchor, vdp_loop_replacement, 1)

        window_anchor = """            entry = vram16(m, base_w + (vcol * win_hsize + hcol) * 2u);"""
        window_replacement = """            unsigned entry = vram16(m, base_w + (vcol * win_hsize + hcol) * 2u);
            if (entry_addr != cached_entry_addr) {
                cached_entry_addr = entry_addr;
                cached_entry = vram16(m, entry_addr);
            }
            entry = cached_entry;"""
        if video_text.count(window_anchor) != 1:
            raise RuntimeError("Cannot install VDP cache: window-plane lookup anchor changed.")
        video_text = video_text.replace(window_anchor, window_replacement, 1)

        plane_anchor = """            entry = vram16(m, base + (vcol * hsize + hcol) * 2u);"""
        plane_replacement = """            unsigned entry = vram16(m, base + (vcol * hsize + hcol) * 2u);
            if (entry_addr != cached_entry_addr) {
                cached_entry_addr = entry_addr;
                cached_entry = vram16(m, entry_addr);
            }
            entry = cached_entry;"""
        if video_text.count(plane_anchor) != 1:
            raise RuntimeError("Cannot install VDP cache: plane lookup anchor changed.")
        video_text = video_text.replace(plane_anchor, plane_replacement, 1)

        pen_anchor = """        int pen = vdp_tile_pen(m, code, (int)cell_tx, (int)cell_ty);"""
        pen_replacement = """        unsigned pen_addr = (code * 32u + cell_ty * 4u + (cell_tx >> 1)) & 0xFFFFu;
        if (pen_addr != cached_pen_addr) {
            cached_pen_addr = pen_addr;
            cached_pen_byte = m->vdp_vram[pen_addr];
        }
        int pen = (cell_tx & 1u) ? (cached_pen_byte & 0x0Fu)
                                 : (cached_pen_byte >> 4);"""
        if video_text.count(pen_anchor) != 1:
            raise RuntimeError("Cannot install VDP cache: plane pixel-sampling anchor changed.")
        video_text = video_text.replace(pen_anchor, pen_replacement, 1)

        video_text = video_text.replace(
            "/* LINDELANI_VDP_MAP_CACHE_V1 */",
            "/* LINDELANI_VDP_MAP_CACHE_V1 */",
            1
        )
        video_source.write_text(video_text, encoding="utf-8", newline="\n")
    verified_video = video_source.read_text(encoding="utf-8")
    required_vdp_cache = (
        "LINDELANI_VDP_MAP_CACHE_V1",
        "cached_entry = vram16(m, entry_addr)",
        "cached_pen_byte = m->vdp_vram[pen_addr]",
    )
    if "LINDELANI_VDP_TILE_SPAN_V1" not in verified_video:
        if any(token not in verified_video for token in required_vdp_cache):
            raise RuntimeError("VDP cache installation verification failed.")
        print("VERIFIED: VDP plane entries and packed pixel bytes are cached per scanline.")
    else:
        print("VERIFIED: previously installed VDP tile-span renderer is present.")

    # Process VDP planes in tile-aligned spans. Resolve window/scroll geometry,
    # VSRAM column, name-table entry, palette and flips once per span rather
    # than once per pixel. Span boundaries stop at tile, window and 16px
    # two-cell vertical-scroll boundaries so hardware sampling is unchanged.
    if "LINDELANI_VDP_TILE_SPAN_V1" not in video_text:
        vdp_start = video_text.find("static void vdp_draw_plane_line(s18_t *m, int plane, int y)\n{")
        vdp_end = video_text.find("\nstatic void vdp_draw_sprites_line", vdp_start)
        if vdp_start < 0 or vdp_end < 0:
            raise RuntimeError("Cannot install VDP span renderer: plane function boundaries changed.")
        vdp_span_function = """static void vdp_draw_plane_line(s18_t *m, int plane, int y)
{
    unsigned hsize, vsize;
    vdp_plane_size(m, &hsize, &vsize);

    unsigned base = (plane == 0) ? (((unsigned)(m->vdp_regs[0x02] & 0x38) >> 3) << 13)
                                 : ((unsigned)(m->vdp_regs[0x04] & 0x07) << 13);
    unsigned hscroll_base = (unsigned)(m->vdp_regs[0x0D] & 0x3F) << 10;
    unsigned hscroll = 0;
    switch (m->vdp_regs[0x0B] & 0x03) {
    case 0: hscroll = vram16(m, hscroll_base + (plane == 0 ? 0u : 2u)); break;
    case 1: hscroll = vram16(m, hscroll_base + (plane == 0 ? 0u : 2u) + (unsigned)(y & 7) * 4); break;
    case 2: hscroll = vram16(m, hscroll_base + (plane == 0 ? 0u : 2u) + (unsigned)(y & ~7) * 4); break;
    case 3: hscroll = vram16(m, hscroll_base + (plane == 0 ? 0u : 2u) + (unsigned)y * 4); break;
    }
    hscroll &= 0x3FFu;

    int vscroll_2cell = (m->vdp_regs[0x0B] & 0x04) != 0;
    unsigned vscroll_full = m->vdp_vsram[plane == 0 ? 0 : 1] & 0x3FFu;
    int h40 = (m->vdp_regs[0x0C] & 0x01) != 0;
    int screen_w = h40 ? 320 : 256;
    unsigned base_w = h40 ? ((unsigned)(m->vdp_regs[0x03] & 0x3C) << 10)
                          : ((unsigned)(m->vdp_regs[0x03] & 0x3E) << 10);
    unsigned win_hsize = h40 ? 64u : 32u;
    int win_first_x = 0, win_last_x = 0;
    if (plane == 0) {
        int win_hpos = (m->vdp_regs[0x11] & 0x1F) * 16;
        int win_vpos = (m->vdp_regs[0x12] & 0x1F) * 8;
        int win_right = (m->vdp_regs[0x11] & 0x80) != 0;
        int win_down = (m->vdp_regs[0x12] & 0x80) != 0;
        int in_vwin = win_down ? (y >= win_vpos) : (y < win_vpos);
        if (in_vwin) {
            win_first_x = 0;
            win_last_x = screen_w;
        } else if (win_right) {
            win_first_x = win_hpos < screen_w ? win_hpos : screen_w;
            win_last_x = screen_w;
        } else {
            win_first_x = 0;
            win_last_x = win_hpos < screen_w ? win_hpos : screen_w;
        }
    }

    /* LINDELANI_VDP_ROW_GEOMETRY_HOIST_V1: scanline-invariant row
     * calculations are performed once, not repeated for every tile span. */
    unsigned window_row_base =
        base_w + ((((unsigned)y >> 3) & 31u) * win_hsize * 2u);
    unsigned normal_row_base = 0;
    unsigned normal_row_ty = 0;
    if (!vscroll_2cell) {
        unsigned normal_py = (unsigned)(y + (int)vscroll_full);
        normal_row_base = base + (((normal_py >> 3) & (vsize - 1u)) * hsize * 2u);
        normal_row_ty = normal_py & 7u;
    }

    for (int x = 0; x < m->view_w;) {
        int ox = x - m->view_left;
        int in_window = plane == 0 && ox >= win_first_x && ox < win_last_x;
        unsigned entry, entry_addr, tx, ty, span;

        if (in_window) {
            unsigned uox = (unsigned)ox;
            unsigned hcol = (uox >> 3) & (win_hsize - 1u);
            tx = uox & 7u;
            ty = (unsigned)y & 7u;
            entry_addr = window_row_base + hcol * 2u;
            span = 8u - tx;
            if (span > (unsigned)(win_last_x - ox))
                span = (unsigned)(win_last_x - ox);
        } else {
            unsigned vscroll = vscroll_full;
            if (vscroll_2cell) {
                unsigned col = (unsigned)ox >> 4;
                vscroll = m->vdp_vsram[((col * 2u + (plane == 0 ? 0u : 1u))) & 0x3Fu] & 0x3FFu;
            }
            unsigned px = (unsigned)(ox - (int)hscroll);
            unsigned hcol = (px >> 3) & (hsize - 1u);
            tx = px & 7u;
            if (vscroll_2cell) {
                unsigned py = (unsigned)(y + (int)vscroll);
                ty = py & 7u;
                unsigned vcol = (py >> 3) & (vsize - 1u);
                entry_addr = base + (vcol * hsize + hcol) * 2u;
            } else {
                ty = normal_row_ty;
                entry_addr = normal_row_base + hcol * 2u;
            }
            span = 8u - tx;
            if (vscroll_2cell) {
                unsigned to_column = 16u - ((unsigned)ox & 15u);
                if (span > to_column)
                    span = to_column;
            }
            if (plane == 0) {
                if (ox < win_first_x && ox + (int)span > win_first_x)
                    span = (unsigned)(win_first_x - ox);
                else if (ox < win_last_x && ox + (int)span > win_last_x)
                    span = (unsigned)(win_last_x - ox);
            }
        }
        entry = vram16(m, entry_addr);
        unsigned code = entry & 0x7FFu;
        unsigned pal_base = ((entry >> 13) & 3u) * 16u;
        unsigned xflip = (entry & 0x0800u) ? 1u : 0u;
        unsigned yflip = (entry & 0x1000u) ? 1u : 0u;
        unsigned cell_ty = yflip ? 7u - ty : ty;
        uint16_t *target = (entry & 0x8000u) ? vdp_high : vdp_low;
        /* LINDELANI_VDP_ROW_BYTES_V1: resolve the packed tile row once per span. */
        unsigned tile_row_addr = (code * 32u + cell_ty * 4u) & 0xFFFFu;
        const uint8_t *tile_row = m->vdp_vram + tile_row_addr;
        /* LINDELANI_VDP_FULL_TILE_FASTPATH_V1: the common unflipped,
         * tile-aligned case consumes four sequential bytes without per-pixel
         * coordinate/flip arithmetic. Keep the general path for clipped,
         * flipped, window-edge and partial spans. */
        if (!xflip && tx == 0u && span == 8u) {
            uint8_t p0 = tile_row[0];
            uint8_t p1 = tile_row[1];
            uint8_t p2 = tile_row[2];
            uint8_t p3 = tile_row[3];
            unsigned pen;
            pen = p0 >> 4; if (pen) target[x + 0] = (uint16_t)(pal_base + pen);
            pen = p0 & 15u; if (pen) target[x + 1] = (uint16_t)(pal_base + pen);
            pen = p1 >> 4; if (pen) target[x + 2] = (uint16_t)(pal_base + pen);
            pen = p1 & 15u; if (pen) target[x + 3] = (uint16_t)(pal_base + pen);
            pen = p2 >> 4; if (pen) target[x + 4] = (uint16_t)(pal_base + pen);
            pen = p2 & 15u; if (pen) target[x + 5] = (uint16_t)(pal_base + pen);
            pen = p3 >> 4; if (pen) target[x + 6] = (uint16_t)(pal_base + pen);
            pen = p3 & 15u; if (pen) target[x + 7] = (uint16_t)(pal_base + pen);
        } else {
            for (unsigned run = 0; run < span; run++) {
                unsigned cell_tx = xflip ? 7u - (tx + run) : tx + run;
                uint8_t packed = tile_row[cell_tx >> 1];
                unsigned pen = (cell_tx & 1u) ? (packed & 0x0Fu) : (packed >> 4);
                if (pen != 0)
                    target[x + (int)run] = (uint16_t)(pal_base + pen);
            }
        }
        x += (int)span;
    }
}

/* LINDELANI_VDP_TILE_SPAN_V1 */
"""
        video_text = video_text[:vdp_start] + vdp_span_function + video_text[vdp_end:]
        video_source.write_text(video_text, encoding="utf-8", newline="\n")
    verified_video = video_source.read_text(encoding="utf-8")
    if "LINDELANI_VDP_TILE_SPAN_V1" not in verified_video or "for (int x = 0; x < m->view_w;)" not in verified_video:
        raise RuntimeError("VDP tile-span renderer installation verification failed.")
    if "LINDELANI_VDP_ROW_BYTES_V1" not in verified_video or "const uint8_t *tile_row = m->vdp_vram + tile_row_addr;" not in verified_video:
        raise RuntimeError("VDP packed-row fast path installation verification failed.")
    if "LINDELANI_VDP_PAIR_LUT_V1" in verified_video:
        raise RuntimeError("Rejected VDP paired-pixel lookup is still present.")
    if "LINDELANI_VDP_SPAN_STATE_CACHE_V1" in verified_video:
        raise RuntimeError("Rejected VDP span-state cache is still present.")
    if "LINDELANI_VDP_ROW_GEOMETRY_HOIST_V1" not in verified_video or "normal_row_base + hcol * 2u" not in verified_video:
        raise RuntimeError("VDP scanline row-geometry hoist verification failed.")
    print("VERIFIED: scanline-invariant VDP row geometry is hoisted; pixel rendering is unchanged.")

    # Track whether the VDP scanline contains any non-transparent plane
    # or sprite pixels. If it is entirely transparent, the final 320-pixel
    # priority merge is redundant and can be skipped without changing output.
    vdp_presence_global = """static uint8_t  vdp_spr[S18_MAX_SCREEN_W];"""
    vdp_presence_global_new = vdp_presence_global + """
/* LINDELANI_VDP_EMPTY_LINE_FASTPATH_V1 */
static int vdp_line_has_pixels;
"""
    if "LINDELANI_VDP_EMPTY_LINE_FASTPATH_V1" not in video_text:
        if video_text.count(vdp_presence_global) != 1:
            raise RuntimeError("Cannot install VDP empty-line fast path: VDP line globals changed.")
        video_text = video_text.replace(vdp_presence_global, vdp_presence_global_new, 1)

        plane_full_anchor = """            uint8_t p3 = tile_row[3];
            unsigned pen;"""
        plane_full_new = """            uint8_t p3 = tile_row[3];
            if ((p0 | p1 | p2 | p3) != 0)
                vdp_line_has_pixels = 1;
            unsigned pen;"""
        if video_text.count(plane_full_anchor) != 1:
            raise RuntimeError("Cannot track VDP full-tile pixel presence: packed-row anchor changed.")
        video_text = video_text.replace(plane_full_anchor, plane_full_new, 1)

        plane_general_anchor = """                if (pen != 0)
                    target[x + (int)run] = (uint16_t)(pal_base + pen);"""
        plane_general_new = """                if (pen != 0) {
                    vdp_line_has_pixels = 1;
                    target[x + (int)run] = (uint16_t)(pal_base + pen);
                }"""
        if video_text.count(plane_general_anchor) != 1:
            raise RuntimeError("Cannot track VDP general-span pixel presence: pen anchor changed.")
        video_text = video_text.replace(plane_general_anchor, plane_general_new, 1)

        sprite_anchor = """                        if (pen != 0)
                            vdp_spr[dst_x] = (uint8_t)((pal << 4) | (unsigned)pen | pri);"""
        sprite_new = """                        if (pen != 0) {
                            vdp_line_has_pixels = 1;
                            vdp_spr[dst_x] = (uint8_t)((pal << 4) | (unsigned)pen | pri);
                        }"""
        if video_text.count(sprite_anchor) != 1:
            raise RuntimeError("Cannot track VDP sprite pixel presence: sprite write anchor changed.")
        video_text = video_text.replace(sprite_anchor, sprite_new, 1)
        video_source.write_text(video_text, encoding="utf-8", newline="\n")

    # Split the VDP scanline routine into its actual hot stages. The renderer
    # order is unchanged; only gettimeofday measurements are added.
    if "LINDELANI_VDP_PHASE_TIMING_V1" not in video_text:
        vdp_start = video_text.find("static void vdp_render_line(s18_t *m, int y)\n{")
        vdp_end = video_text.find("\nstatic void composite_vdp_line", vdp_start)
        if vdp_start < 0 or vdp_end < 0:
            raise RuntimeError("Cannot instrument VDP phases: vdp_render_line boundaries changed.")
        vdp_phase_function = """/* LINDELANI_VDP_PHASE_TIMING_V1 */
static void vdp_render_line(s18_t *m, int y)
{
    static unsigned int frame_clear_us, frame_plane_b_us, frame_plane_a_us;
    static unsigned int frame_sprites_us, frame_merge_us;
    unsigned long long phase_start = renderer_clock_us();
    unsigned int clear_us, plane_b_us = 0, plane_a_us = 0;
    unsigned int sprites_us = 0, merge_us = 0;
    if (y == 0) {
        frame_clear_us = frame_plane_b_us = frame_plane_a_us = 0;
        frame_sprites_us = frame_merge_us = 0;
    }
    /* LINDELANI_VDP_CLEAR_MEMSET_V1: 0xFF bytes initialise uint16_t
     * sentinel buffers to 0xFFFF, preserving the original per-pixel values. */
    vdp_line_has_pixels = 0;
    size_t clear_bytes = (size_t)m->view_w * sizeof(vdp_line[0]);
    memset(vdp_line, 0xFF, clear_bytes);
    memset(vdp_low, 0xFF, clear_bytes);
    memset(vdp_high, 0xFF, clear_bytes);
    clear_us = (unsigned int)(renderer_clock_us() - phase_start);
    if (!m->vdp_enable || !(m->vdp_regs[0x01] & 0x40) ||
        (m->vdp_regs[0x00] & 0x01)) {
        frame_clear_us += clear_us;
        naomi_vdp_phase_update(frame_clear_us, frame_plane_b_us, frame_plane_a_us,
                               frame_sprites_us, frame_merge_us);
        return;
    }

    phase_start = renderer_clock_us();
    vdp_draw_plane_line(m, 1, y);
    plane_b_us = (unsigned int)(renderer_clock_us() - phase_start);

    phase_start = renderer_clock_us();
    vdp_draw_plane_line(m, 0, y);
    plane_a_us = (unsigned int)(renderer_clock_us() - phase_start);

    phase_start = renderer_clock_us();
    vdp_draw_sprites_line(m, y);
    sprites_us = (unsigned int)(renderer_clock_us() - phase_start);

    phase_start = renderer_clock_us();
    /* An entirely transparent VDP line has nothing to merge into vdp_line.
     * Plane and sprite drawing set the presence flag only for nonzero pens. */
    if (!vdp_line_has_pixels) {
        frame_clear_us += clear_us;
        frame_plane_b_us += plane_b_us;
        frame_plane_a_us += plane_a_us;
        frame_sprites_us += sprites_us;
        frame_merge_us += (unsigned int)(renderer_clock_us() - phase_start);
        naomi_vdp_phase_update(frame_clear_us, frame_plane_b_us, frame_plane_a_us,
                               frame_sprites_us, frame_merge_us);
        return;
    }
    /* Composite in 315-5313 priority order:
     *   Plane B low -> Plane A/W low -> Sprites low
     *   -> Plane B high -> Plane A/W high -> Sprites high. */
    for (int x = 0; x < m->view_w; x++) {
        uint16_t pix = vdp_low[x];
        if (vdp_spr[x] & 0x40)
            pix = (uint16_t)(vdp_spr[x] & 0x3F);
        if (vdp_high[x] != 0xFFFF)
            pix = vdp_high[x];
        if (vdp_spr[x] & 0x80)
            pix = (uint16_t)(vdp_spr[x] & 0x3F);
        vdp_line[x] = pix;
    }
    merge_us = (unsigned int)(renderer_clock_us() - phase_start);
    frame_clear_us += clear_us;
    frame_plane_b_us += plane_b_us;
    frame_plane_a_us += plane_a_us;
    frame_sprites_us += sprites_us;
    frame_merge_us += merge_us;
    naomi_vdp_phase_update(frame_clear_us, frame_plane_b_us, frame_plane_a_us,
                           frame_sprites_us, frame_merge_us);
}

"""
        video_text = video_text[:vdp_start] + vdp_phase_function + video_text[vdp_end + 1:]
        extern_anchor = """extern void naomi_renderer_breakdown_update(unsigned int prep_us,
                                             unsigned int tile_us,
                                             unsigned int map_us,
                                             unsigned int text_us,
                                             unsigned int vdp_plane_us,
                                             unsigned int vdp_composite_us,
                                             unsigned int sprite_us);
"""
        extern_replacement = extern_anchor + """extern void naomi_vdp_phase_update(unsigned int clear_us,
                                  unsigned int plane_b_us,
                                  unsigned int plane_a_us,
                                  unsigned int sprites_us,
                                  unsigned int merge_us);
"""
        if video_text.count(extern_anchor) != 1:
            raise RuntimeError("Cannot declare VDP phase callback: renderer callback declaration changed.")
        video_text = video_text.replace(extern_anchor, extern_replacement, 1)
        video_source.write_text(video_text, encoding="utf-8", newline="\n")
    verified_video = video_source.read_text(encoding="utf-8")
    if "LINDELANI_VDP_PHASE_TIMING_V1" not in verified_video or "naomi_vdp_phase_update(frame_clear_us, frame_plane_b_us, frame_plane_a_us," not in verified_video or "frame_sprites_us, frame_merge_us);" not in verified_video:
        raise RuntimeError("VDP phase timing installation verification failed.")
    required_empty_line_fastpath = (
        "LINDELANI_VDP_EMPTY_LINE_FASTPATH_V1",
        "vdp_line_has_pixels = 0;",
        "if (!vdp_line_has_pixels)",
        "vdp_line_has_pixels = 1;",
    )
    if any(token not in verified_video for token in required_empty_line_fastpath):
        raise RuntimeError("VDP empty-line merge fast path verification failed.")
    if "LINDELANI_VDP_CLEAR_MEMSET_V1" not in verified_video or "memset(vdp_high, 0xFF, clear_bytes);" not in verified_video:
        raise RuntimeError("VDP sentinel-buffer clear optimisation verification failed.")
    print("VERIFIED: VDP sentinel buffers use byte-fill initialisation; VDP phase timings remain installed.")

    # CPU/peripheral timing overlay: measured around the actual translated
    # execution and the two board-support devices, aggregated across both
    # mw_m68k_run() slices that make up one System 18 frame.
    cpu_globals_anchor = "static unsigned int timing_convert_us, timing_wait_us;\n"
    cpu_globals_new = cpu_globals_anchor + "static unsigned int cpu_compiled_us, cpu_mcu_us, cpu_sound_us;\nstatic unsigned int z80_profile_us, z80_profile_steps, z80_total_us, z80_profile_calls;\nstatic unsigned int silent_sample_count, fm_sample_count, pcm_sample_count;\n"
    if "cpu_compiled_us" not in framebuffer_text:
        if framebuffer_text.count(cpu_globals_anchor) != 1:
            raise RuntimeError("Cannot install CPU phase display: framebuffer timing globals changed.")
        framebuffer_text = framebuffer_text.replace(cpu_globals_anchor, cpu_globals_new, 1)
        cpu_callback_anchor = "void naomi_frame_timing_update(unsigned int run_us, unsigned int audio_us,\n"
        cpu_callback = """void naomi_cpu_phase_update(unsigned int compiled_us, unsigned int mcu_us, unsigned int sound_us)
{
    cpu_compiled_us = compiled_us;
    cpu_mcu_us = mcu_us;
    cpu_sound_us = sound_us;
}

void naomi_z80_phase_update(unsigned int elapsed_us, unsigned int steps, unsigned int total_us, unsigned int calls,
                            unsigned int silent_samples, unsigned int fm_samples, unsigned int pcm_samples)
{
    z80_profile_us = elapsed_us;
    z80_profile_steps = steps;
    z80_total_us = total_us;
    z80_profile_calls = calls;
    silent_sample_count = silent_samples;
    fm_sample_count = fm_samples;
    pcm_sample_count = pcm_samples;
}

"""
        if framebuffer_text.count(cpu_callback_anchor) != 1:
            raise RuntimeError("Cannot install CPU phase callback: framebuffer callback anchor changed.")
        framebuffer_text = framebuffer_text.replace(cpu_callback_anchor, cpu_callback + cpu_callback_anchor, 1)
        overlay_anchor = """            (unsigned long)renderer_sprite_us);"""
        overlay_new = """            (unsigned long)renderer_sprite_us);
        video_draw_debug_text(
            8, 64, rgb(255, 255, 255),
            "Z:%lu F:%lu P:%lu S:%lu C:%lu",
            (unsigned long)z80_profile_us,
            (unsigned long)silent_sample_count,
            (unsigned long)fm_sample_count,
            (unsigned long)pcm_sample_count,
            (unsigned long)z80_profile_calls);"""
        if framebuffer_text.count(overlay_anchor) != 1:
            raise RuntimeError("Cannot install CPU phase overlay: renderer overlay anchor changed.")
        framebuffer_text = framebuffer_text.replace(overlay_anchor, overlay_new, 1)
        framebuffer_source.write_text(framebuffer_text, encoding="utf-8", newline="\n")
    else:
        # Migrate partially instrumented framebuffer.c files independently:
        # a prior run may have installed the fields but not the callback or
        # visible CPU row. Repair missing pieces instead of aborting.
        if "void naomi_cpu_phase_update" not in framebuffer_text:
            cpu_callback_anchor = "void naomi_frame_timing_update(unsigned int run_us, unsigned int audio_us,\\n"
            cpu_callback = """void naomi_cpu_phase_update(unsigned int compiled_us, unsigned int mcu_us, unsigned int sound_us)
{
    cpu_compiled_us = compiled_us;
    cpu_mcu_us = mcu_us;
    cpu_sound_us = sound_us;
}

"""
            if framebuffer_text.count(cpu_callback_anchor) != 1:
                raise RuntimeError("Cannot repair CPU phase callback: frame timing callback anchor changed.")
            framebuffer_text = framebuffer_text.replace(cpu_callback_anchor, cpu_callback + cpu_callback_anchor, 1)
        if '"CPU:%lu MCU:%lu SND:%lu us"' not in framebuffer_text:
            cpu_overlay_anchor = """            (unsigned long)renderer_sprite_us);"""
            cpu_overlay = cpu_overlay_anchor + """
        video_draw_debug_text(
            8, 56, rgb(255, 255, 0),
            "CPU:%lu MCU:%lu SND:%lu us",
            (unsigned long)cpu_compiled_us,
            (unsigned long)cpu_mcu_us,
            (unsigned long)cpu_sound_us);"""
            if framebuffer_text.count(cpu_overlay_anchor) != 1:
                raise RuntimeError("Cannot repair CPU phase display: renderer overlay anchor changed.")
            framebuffer_text = framebuffer_text.replace(cpu_overlay_anchor, cpu_overlay, 1)
    # Keep the diagnostic overlay compact and inside the visible text area.
    # Remove the older three-line CPU/Z80/AUDIO layout before installing the
    # combined Z80/audio row below.
    obsolete_overlay_rows = (
        """        video_draw_debug_text(
            8, 56, rgb(255, 255, 0),
            "CPU:%lu MCU:%lu SND:%lu us",
            (unsigned long)cpu_compiled_us,
            (unsigned long)cpu_mcu_us,
            (unsigned long)cpu_sound_us);
""",
        """        video_draw_debug_text(
            8, 64, rgb(255, 255, 255),
            "Z80:%lu us STEPS:%lu",
            (unsigned long)z80_profile_us,
            (unsigned long)z80_profile_steps);
""",
        """        video_draw_debug_text(
            8, 72, rgb(255, 255, 255),
            "AUDIO:%lu us CALLS:%lu",
            (unsigned long)z80_total_us,
            (unsigned long)z80_profile_calls);
""",
    )
    for obsolete_row in obsolete_overlay_rows:
        framebuffer_text = framebuffer_text.replace(obsolete_row, "", 1)
    # Keep the MCU timing visible alongside the Z80 counters. The earlier
    # compact-overlay migration removed this row, which hid the result of
    # MCU optimisation experiments even though the profiler still collected it.
    if '"CPU:%lu MCU:%lu SND:%lu us"' not in framebuffer_text:
        mcu_overlay_anchor = """        video_draw_debug_text(
            8, 64, rgb(255, 255, 255),"""
        mcu_overlay = """        video_draw_debug_text(
            8, 56, rgb(255, 255, 0),
            "CPU:%lu MCU:%lu SND:%lu us",
            (unsigned long)cpu_compiled_us,
            (unsigned long)cpu_mcu_us,
            (unsigned long)cpu_sound_us);
        video_draw_debug_text(
            8, 64, rgb(255, 255, 255),"""
        if framebuffer_text.count(mcu_overlay_anchor) != 1:
            raise RuntimeError("Cannot restore MCU timing row: Z80 overlay anchor changed.")
        framebuffer_text = framebuffer_text.replace(mcu_overlay_anchor, mcu_overlay, 1)
    # Install Z80 display state independently of the older CPU-profiler guard.
    if "static unsigned int z80_profile_us, z80_profile_steps, z80_total_us, z80_profile_calls;" not in framebuffer_text:
        field_anchor = "static unsigned int cpu_compiled_us, cpu_mcu_us, cpu_sound_us;\n"
        if framebuffer_text.count(field_anchor) != 1:
            raise RuntimeError("Cannot install Z80 display fields: CPU timing globals changed.")
        framebuffer_text = framebuffer_text.replace(field_anchor, field_anchor + "static unsigned int z80_profile_us, z80_profile_steps, z80_total_us, z80_profile_calls;\nstatic unsigned int silent_sample_count, fm_sample_count, pcm_sample_count;\n", 1)
    if "static unsigned int silent_sample_count, fm_sample_count, pcm_sample_count;" not in framebuffer_text:
        z80_field_anchor = "static unsigned int z80_profile_us, z80_profile_steps, z80_total_us, z80_profile_calls;\n"
        if framebuffer_text.count(z80_field_anchor) != 1:
            raise RuntimeError("Cannot install audio activity counters: Z80 timing globals changed.")
        framebuffer_text = framebuffer_text.replace(z80_field_anchor, z80_field_anchor + "static unsigned int silent_sample_count, fm_sample_count, pcm_sample_count;\n", 1)

    # Upgrade framebuffer.c left behind by an earlier build, not just pristine source.
    old_z80_callback = """void naomi_z80_phase_update(unsigned int elapsed_us, unsigned int steps, unsigned int total_us, unsigned int calls)
{
    z80_profile_us = elapsed_us;
    z80_profile_steps = steps;
    z80_total_us = total_us;
    z80_profile_calls = calls;
}"""
    new_z80_callback = """void naomi_z80_phase_update(unsigned int elapsed_us, unsigned int steps, unsigned int total_us, unsigned int calls,
                            unsigned int silent_samples, unsigned int fm_samples, unsigned int pcm_samples)
{
    z80_profile_us = elapsed_us;
    z80_profile_steps = steps;
    z80_total_us = total_us;
    z80_profile_calls = calls;
    silent_sample_count = silent_samples;
    fm_sample_count = fm_samples;
    pcm_sample_count = pcm_samples;
}"""
    if old_z80_callback in framebuffer_text:
        framebuffer_text = framebuffer_text.replace(old_z80_callback, new_z80_callback, 1)
    old_z80_overlay_variants = (
        """            "Z:%lu F:%lu P:%lu S:%lu C:%lu",
            (unsigned long)z80_profile_us,
            (unsigned long)silent_sample_count,
            (unsigned long)fm_sample_count,
            (unsigned long)pcm_sample_count,
            (unsigned long)z80_profile_calls);""",
        """            "Z:%lu/%lu A:%lu C:%lu",
            (unsigned long)z80_profile_us,
            (unsigned long)z80_profile_steps,
            (unsigned long)z80_total_us,
            (unsigned long)z80_profile_calls);""",
    )
    new_z80_overlay = """            "Z:%lu F:%lu P:%lu S:%lu C:%lu",
            (unsigned long)z80_profile_us,
            (unsigned long)silent_sample_count,
            (unsigned long)fm_sample_count,
            (unsigned long)pcm_sample_count,
            (unsigned long)z80_profile_calls);"""
    for old_overlay in old_z80_overlay_variants:
        if old_overlay in framebuffer_text:
            framebuffer_text = framebuffer_text.replace(old_overlay, new_z80_overlay, 1)
            break
    if "void naomi_z80_phase_update" not in framebuffer_text:
        callback_anchor = """void naomi_cpu_phase_update(unsigned int compiled_us, unsigned int mcu_us, unsigned int sound_us)
{
    cpu_compiled_us = compiled_us;
    cpu_mcu_us = mcu_us;
    cpu_sound_us = sound_us;
}

"""
        z80_callback = """void naomi_z80_phase_update(unsigned int elapsed_us, unsigned int steps, unsigned int total_us, unsigned int calls,
                            unsigned int silent_samples, unsigned int fm_samples, unsigned int pcm_samples)
{
    z80_profile_us = elapsed_us;
    z80_profile_steps = steps;
    z80_total_us = total_us;
    z80_profile_calls = calls;
    silent_sample_count = silent_samples;
    fm_sample_count = fm_samples;
    pcm_sample_count = pcm_samples;
}

"""
        if framebuffer_text.count(callback_anchor) != 1:
            raise RuntimeError("Cannot install Z80 display callback: CPU callback changed.")
        framebuffer_text = framebuffer_text.replace(callback_anchor, callback_anchor + z80_callback, 1)
    if '"Z:%lu F:%lu P:%lu S:%lu C:%lu"' not in framebuffer_text:
        cpu_overlay_anchor = """            (unsigned long)cpu_mcu_us,
            (unsigned long)cpu_sound_us);"""
        z80_overlay = cpu_overlay_anchor + """
        video_draw_debug_text(
            8, 64, rgb(255, 255, 255),
            "Z:%lu F:%lu P:%lu S:%lu C:%lu",
            (unsigned long)z80_profile_us,
            (unsigned long)silent_sample_count,
            (unsigned long)fm_sample_count,
            (unsigned long)pcm_sample_count,
            (unsigned long)z80_profile_calls);"""
        if framebuffer_text.count(cpu_overlay_anchor) != 1:
            raise RuntimeError("Cannot install Z80 display: CPU overlay changed.")
        framebuffer_text = framebuffer_text.replace(cpu_overlay_anchor, z80_overlay, 1)
    # Throttle verbose overlay drawing only after all headers have declared
    # video_draw_debug_text. framebuffer.h may itself include video.h, so an
    # insertion immediately after the direct video.h include is not safe.
    throttle_marker = "/* LINDELANI_DIAGNOSTIC_THROTTLE_V1 */"
    framebuffer_text = re.sub(
        r'\n?/\* LINDELANI_DIAGNOSTIC_THROTTLE_V1 \*/.*?while \(0\)\n',
        '',
        framebuffer_text,
        flags=re.S,
    )
    if throttle_marker not in framebuffer_text:
        throttle = """
/* LINDELANI_DIAGNOSTIC_THROTTLE_V1 */
static unsigned int diagnostic_overlay_frame;
static unsigned int diagnostic_overlay_enabled;
#define video_draw_debug_text(x, y, ...) do { \\
    if ((y) <= 16 || diagnostic_overlay_enabled) \\
        video_draw_debug_text((x), (y), __VA_ARGS__); \\
} while (0)
"""
        throttle_anchor = "static int framebuffer_cleared;\n"
        if framebuffer_text.count(throttle_anchor) != 1:
            raise RuntimeError("Cannot throttle diagnostics: framebuffer globals anchor changed.")
        framebuffer_text = framebuffer_text.replace(
            throttle_anchor, throttle + "\n" + throttle_anchor, 1
        )
    if ("LINDELANI_DIAGNOSTIC_THROTTLE_V1" not in framebuffer_text
            or "diagnostic_overlay_enabled" not in framebuffer_text):
        raise RuntimeError("Diagnostic overlay throttle verification failed.")
    # Migrate all historical overlay formats to include audio call count.
    framebuffer_text = framebuffer_text.replace(
        '"Z:%lu FAST:%lu PATH:%lu SAMPLES:%lu"',
        '"Z:%lu F:%lu P:%lu S:%lu C:%lu"',
    ).replace(
        '"Z:%lu AF:%lu AP:%lu AS:%lu"',
        '"Z:%lu F:%lu P:%lu S:%lu C:%lu"',
    ).replace(
        '"Z:%lu SL:%lu FM:%lu PC:%lu"',
        '"Z:%lu F:%lu P:%lu S:%lu C:%lu"',
    ).replace(
        '"Z:%lu S:%lu F:%lu P:%lu"',
        '"Z:%lu F:%lu P:%lu S:%lu C:%lu"',
    )
    if '"Z:%lu F:%lu P:%lu S:%lu C:%lu"' not in framebuffer_text:
        raise RuntimeError("Audio branch overlay migration failed: expected counters are missing.")
    if ('"Z:%lu FAST:%lu PATH:%lu SAMPLES:%lu"' in framebuffer_text
            or '"Z:%lu AF:%lu AP:%lu AS:%lu"' in framebuffer_text
            or '"Z:%lu SL:%lu FM:%lu PC:%lu"' in framebuffer_text
            or '"Z:%lu S:%lu F:%lu P:%lu"' in framebuffer_text):
        raise RuntimeError("Audio branch overlay migration failed: stale counter labels remain.")
    # Install Z80 PC/opcode hotspot display using the existing sampled audio calls.
    # Remove the malformed standalone ZP call left by earlier failed builds.
    # The current Z80 line is emitted inside the consolidated overlay block.
    framebuffer_text = re.sub(
        r"\n?\s*video_draw_debug_text\(8, 72, rgb\(255, 255, 255\),\s*"
        r'"ZP:%04X/%02X=%u %04X/%02X=%u %04X/%02X=%u",.*?'
        r"z80_hot_count\[2\]\);?",
        "",
        framebuffer_text,
        flags=re.S,
    )
    # Remove every prior ZP overlay call regardless of its old row. Earlier
    # builds left a second copy near the bottom after the primary row moved.
    framebuffer_text = re.sub(
        r"\n?\s*video_draw_debug_text\(\s*\d+\s*,\s*\d+\s*,\s*"
        r"rgb\([^)]*\),\s*"
        r'"ZP:%04X/%02X=%u %04X/%02X=%u %04X/%02X=%u",.*?'
        r"z80_hot_count\[2\]\);?",
        "",
        framebuffer_text,
        flags=re.S,
    )
    # Rebuild the callback declaration on every run. This upgrades framebuffer.c
    # left behind by a previous build from the old three-argument callback.
    z80_callback_marker = "/* LINDELANI_Z80_HOTSPOTS_V1 */"
    if z80_callback_marker in framebuffer_text:
        callback_start = framebuffer_text.index(z80_callback_marker)
        callback_end = framebuffer_text.index("void naomi_cpu_phase_update(", callback_start)
        framebuffer_text = framebuffer_text[:callback_start] + framebuffer_text[callback_end:]
    if "LINDELANI_Z80_HOTSPOTS_V1" not in framebuffer_text:
        hot_code = """
/* LINDELANI_Z80_HOTSPOTS_V1 */
static unsigned int z80_hot_pc[3], z80_hot_opcode[3], z80_hot_count[3];
static unsigned int z80_jr_taken, z80_jr_not_taken, z80_jr_target, z80_jr_disp;
static unsigned int z80_context[16], z80_context_valid;
void naomi_z80_hotspots_update(unsigned int *pcs, unsigned int *ops, unsigned int *counts,
                               unsigned int jr_taken, unsigned int jr_not_taken,
                               unsigned int jr_target, unsigned int jr_disp,
                               unsigned int *context, unsigned int context_valid)
{
    for (unsigned int i = 0; i < 3; ++i) {
        z80_hot_pc[i] = pcs[i]; z80_hot_opcode[i] = ops[i]; z80_hot_count[i] = counts[i];
    }
    z80_jr_taken = jr_taken; z80_jr_not_taken = jr_not_taken;
    z80_jr_target = jr_target; z80_jr_disp = jr_disp;
    z80_context_valid = context_valid;
    if (context) for (unsigned int i = 0; i < 16; ++i) z80_context[i] = context[i];
}
"""
        cb_anchor = "void naomi_cpu_phase_update("
        if framebuffer_text.count(cb_anchor) != 1:
            raise RuntimeError("Cannot install Z80 hotspot callback: CPU callback anchor changed.")
        framebuffer_text = framebuffer_text.replace(cb_anchor, hot_code + "\n" + cb_anchor, 1)
        # The Z80 line is inserted into the consolidated diagnostic block below.
        # Keeping it out of the audio-row anchor avoids nesting it inside the
        # subsequently injected 8051/68000 overlay block on rebuilds.

    # Upgrade the already-injected Z80 branch row in an existing build tree.
    # The consolidated 8051 overlay is intentionally not re-injected on every
    # run, so changing its template alone would leave the previous ZJ format.
    zio_line = """            video_draw_debug_text(
                8, 192, rgb(80, 220, 220),
                "ZJ:%04X D:%02X T:%u N:%u",
                z80_jr_target, z80_jr_disp, z80_jr_taken, z80_jr_not_taken);"""
    framebuffer_text, zio_replacements = re.subn(
        r'            video_draw_debug_text\(\s*8,\s*192,\s*rgb\(255,\s*255,\s*255\),\s*'
        r'"(?:ZJ:|ZIO:)[^"]*",\s*.*?\);',
        zio_line,
        framebuffer_text,
        count=1,
        flags=re.S,
    )
    if zio_replacements == 0 and "ZJ:%04X D:%02X T:%u N:%u" not in framebuffer_text:
        raise RuntimeError("Cannot upgrade existing Z80 I/O diagnostic row.")
    # Remove every stale Z80 diagnostic row regardless of its old coordinates.
    # Older builds left ZJ/ZB rows at y=216 while the new ZIO row was installed
    # at y=192, causing overlapping text and stale format arguments to remain.
    framebuffer_text = re.sub(
        r"\n?\s*video_draw_debug_text\(\s*\d+\s*,\s*\d+\s*,\s*"
        r"rgb\(255,\s*255,\s*255\),\s*"
        r'"(?:ZJ:|ZB:|ZIO:|ZP:)[^"]*",.*?\);',
        "",
        framebuffer_text,
        flags=re.S,
    )
    # Remove obsolete 68000 work-RAM watchpoint rows left in framebuffer.c
    # by earlier builds. In particular WPRE occupied the same y=192 row as ZJ,
    # hiding the Z80 branch trace even after the builder stopped emitting WPRE.
    framebuffer_text = re.sub(
        r"\n?\s*video_draw_debug_text\(\s*8,\s*(?:192|200|208),\s*"
        r"rgb\(255,\s*255,\s*255\),\s*"
        r'"(?:WPRE:|WSET:|WSOP:)[^"]*",.*?\);',
        "",
        framebuffer_text,
        flags=re.S,
    )
    framebuffer_text = re.sub(
        r"\n?\s*video_draw_debug_text\(\s*8,\s*216,\s*"
        r"rgb\(255,\s*255,\s*255\),\s*"
        r'"(?:RET:|EX:)[^"]*",.*?\);',
        "",
        framebuffer_text,
        flags=re.S,
    )
    # Expose sampled 8051 hotspots in the same on-screen diagnostic overlay.
    # framebuffer.c may already contain the previous profiler declaration/call
    # after a failed build; normalise those first so retries remain idempotent.
    import re
    framebuffer_text = re.sub(
        r"extern void em8051_profile_snapshot\(unsigned int \*pcs, unsigned int \*pc_counts,.*?\);\s*",
        "",
        framebuffer_text,
        flags=re.S,
    )
    # Remove the complete previously injected diagnostic block. Older versions
    # started with different declarations, so anchor it to the stable Z80 call
    # count instead of assuming the first statement inside the block.
    framebuffer_text, old_overlay_blocks = re.subn(
        r"(\(unsigned long\)z80_profile_calls\);)\s*\{.*?\n        \}",
        r"\1",
        framebuffer_text,
        flags=re.S,
    )
    if old_overlay_blocks > 1:
        raise RuntimeError("Multiple stale diagnostic overlay blocks found.")
    # A previous failed build may have left an older two-argument declaration
    # in framebuffer.c. Remove every generated declaration before inserting the
    # current four-argument signature, so retries cannot create conflicting types.
    framebuffer_text = re.sub(
        r"extern void mw68k_profile_snapshot\([^;]*\);\s*",
        "",
        framebuffer_text,
    )
    framebuffer_text = re.sub(
        r"extern void s18_workram_watch_snapshot\([^;]*\);\s*",
        "",
        framebuffer_text,
    )
    hotspot_decl_anchor = "int naomi_present_argb8888("
    hotspot_decl = """extern void mw68k_profile_snapshot(unsigned int *keys, unsigned int *counts, unsigned int *samples, unsigned int *op0, unsigned int *op1, unsigned int *op2, unsigned int *op3, unsigned int *op4, unsigned int *op5);
extern void mw68k_irq_snapshot(unsigned int *level, unsigned int *vector, unsigned int *pc, unsigned int *sr, unsigned int *count);
extern void s18_workram_watch_snapshot(unsigned int *value, unsigned int *reads, unsigned int *negative_reads, unsigned int *negative_pc, unsigned int *set_pc, unsigned int *set_old, unsigned int *set_new, unsigned int *set_pre_op, unsigned int *set_op, unsigned int *context_d1, unsigned int *context_a7, unsigned int *context_pc, unsigned int *context_sr, unsigned int *context_irq4, unsigned int *context_stack, unsigned int *return_sr, unsigned int *return_pc);\nextern void s18_irq4_watch_snapshot(unsigned int *sets, unsigned int *clears, unsigned int *invalid, unsigned int *last_pc);\nextern void s18_mcu_poll_fast_snapshot(unsigned int *ticks, unsigned int *calls);
extern void s18_audio_timer_snapshot(unsigned int *timer_value, unsigned int *control, unsigned int *status, unsigned int *timer_remaining, unsigned int *reads, unsigned int *low_reads, unsigned int *high_reads, unsigned int *transitions, unsigned int *transition_delta);
extern void em8051_irq_pc_snapshot(unsigned int *pcs, unsigned int *counts);
extern void em8051_irq_snapshot(unsigned int *from, unsigned int *vector,
                                unsigned int *priority, unsigned int *count);
extern void em8051_profile_snapshot(unsigned int *pcs, unsigned int *pc_counts,
                                     unsigned int *ops, unsigned int *op_counts,
                                     unsigned int *hot_bit_address, unsigned int *hot_relative,
                                     unsigned int *flag_change_pc, unsigned int *flag_before,
                                     unsigned int *flag_after, unsigned int *flag_change_count,
                                     unsigned int *flag_set_pc, unsigned int *flag_set_count,
                                     unsigned int *flag_clear_pc, unsigned int *flag_clear_count);

"""
    if framebuffer_text.count(hotspot_decl_anchor) != 1:
        raise RuntimeError("Cannot install 8051 hotspot display: framebuffer function anchor changed.")
    framebuffer_text = framebuffer_text.replace(hotspot_decl_anchor, hotspot_decl + hotspot_decl_anchor, 1)
    hotspot_overlay_anchor = """            (unsigned long)z80_profile_calls);"""
    # Remove obsolete YM timer and duplicate 8051 diagnostic rows left by
    # earlier local builds. The current rows are re-added below in one block.
    framebuffer_text = re.sub(
        r'\s*video_draw_debug_text\(\s*\d+\s*,\s*\d+\s*,\s*'
        r'rgb\([^)]*\),\s*"(?:YT:|TA:|MPC:|MOP:|MISR:|MPF:)[^"]+".*?\);',
        '',
        framebuffer_text,
        flags=re.S,
    )
    # MBT3 was removed from the current display but can survive in framebuffer.c
    # from earlier builds. Remove that exact call regardless of its position/color.
    framebuffer_text = re.sub(
        r'\s*video_draw_debug_text\(\s*\d+\s*,\s*\d+\s*,\s*'
        r'rgb\([^)]*\),\s*"MBT3:[^"]+".*?\);',
        '',
        framebuffer_text,
        flags=re.S,
    )
    hotspot_overlay = hotspot_overlay_anchor + """
        {
            if (z80_context_valid) {
                video_draw_debug_text(8, 224, rgb(80, 220, 220),
                    "ZC:%02X %02X %02X %02X %02X %02X %02X %02X",
                    z80_context[0], z80_context[1], z80_context[2], z80_context[3],
                    z80_context[4], z80_context[5], z80_context[6], z80_context[7]);
                video_draw_debug_text(8, 232, rgb(80, 220, 220),
                    "ZC:%02X %02X %02X %02X %02X %02X %02X %02X",
                    z80_context[8], z80_context[9], z80_context[10], z80_context[11],
                    z80_context[12], z80_context[13], z80_context[14], z80_context[15]);
            }

            video_draw_debug_text(
                8, 192, rgb(80, 220, 220),
                "ZJ:%04X D:%02X T:%u N:%u",
                z80_jr_target, z80_jr_disp, z80_jr_taken, z80_jr_not_taken);
            {
                unsigned int yt_value, yt_control, yt_status, yt_remaining;
                unsigned int yt_reads, yt_low, yt_high, yt_transitions, yt_delta;
                s18_audio_timer_snapshot(&yt_value, &yt_control, &yt_status,
                    &yt_remaining, &yt_reads, &yt_low, &yt_high,
                    &yt_transitions, &yt_delta);
                video_draw_debug_text(
                    8, 200, rgb(80, 220, 220),
                    "TA:%03X S:%02X rem:%u rd:%u hi:%u tr:%u dt:%u",
                    yt_value, yt_status, yt_remaining,
                    yt_reads, yt_high, yt_transitions, yt_delta);
            }
            unsigned int pcs[3], pc_counts[3], ops[3], op_counts[3];
            unsigned int hot_bit_address, hot_relative;
            unsigned int flag_change_pc, flag_before, flag_after, flag_change_count;
            unsigned int flag_set_pc, flag_set_count, flag_clear_pc, flag_clear_count;
            unsigned int irq_from, irq_vector, irq_priority, irq_count;
            unsigned int irq_pcs[3], irq_pc_counts[3];
            unsigned int mcu_poll_ticks, mcu_poll_calls;
            s18_mcu_poll_fast_snapshot(&mcu_poll_ticks, &mcu_poll_calls);
            em8051_irq_pc_snapshot(irq_pcs, irq_pc_counts);
            em8051_irq_snapshot(&irq_from, &irq_vector, &irq_priority, &irq_count);
            em8051_profile_snapshot(pcs, pc_counts, ops, op_counts,
                                    &hot_bit_address, &hot_relative,
                                    &flag_change_pc, &flag_before, &flag_after,
                                    &flag_change_count, &flag_set_pc, &flag_set_count,
                                    &flag_clear_pc, &flag_clear_count);
            video_draw_debug_text(
                8, 72, rgb(255, 255, 255),
                "MPC:%03X=%u %03X=%u %03X=%u",
                pcs[0], pc_counts[0], pcs[1], pc_counts[1], pcs[2], pc_counts[2]);
            video_draw_debug_text(
                8, 80, rgb(255, 255, 255),
                "MOP:%02X=%u %02X=%u %02X=%u",
                ops[0], op_counts[0], ops[1], op_counts[1], ops[2], op_counts[2]);
            video_draw_debug_text(
                8, 88, rgb(255, 255, 255),
                "MARG:%02X REL:%02X",
                hot_bit_address, hot_relative);
            video_draw_debug_text(
                8, 96, rgb(255, 255, 255),
                "MFLG:%03X %02X>%02X N:%u",
                flag_change_pc, flag_before, flag_after, flag_change_count);
            video_draw_debug_text(
                8, 104, rgb(255, 255, 255),
                "MSET:%03X=%u MCLR:%03X=%u",
                flag_set_pc, flag_set_count, flag_clear_pc, flag_clear_count);
            video_draw_debug_text(
                8, 112, rgb(255, 255, 255),
                "MINT:%03X>%03X P:%u N:%u",
                irq_from, irq_vector, irq_priority, irq_count);
            video_draw_debug_text(
                8, 120, rgb(255, 255, 255),
                "MISR:%03X=%u %03X=%u %03X=%u",
                irq_pcs[0], irq_pc_counts[0], irq_pcs[1], irq_pc_counts[1],
                irq_pcs[2], irq_pc_counts[2]);
            video_draw_debug_text(
                8, 128, rgb(255, 255, 255),
                "MPF:%u TICKS / %u CALLS", mcu_poll_ticks, mcu_poll_calls);
            {
                unsigned int cpu_keys[3], cpu_counts[3], cpu_samples[3];
                unsigned int cpu_op0[3], cpu_op1[3], cpu_op2[3];
                unsigned int cpu_op3[3], cpu_op4[3], cpu_op5[3];
                mw68k_profile_snapshot(cpu_keys, cpu_counts, cpu_samples,
                                       cpu_op0, cpu_op1, cpu_op2,
                                       cpu_op3, cpu_op4, cpu_op5);
                video_draw_debug_text(
                    8, 136, rgb(255, 255, 255),
                    "MBT1:%08X=%u us N:%u", cpu_keys[0], cpu_counts[0], cpu_samples[0]);
                video_draw_debug_text(
                    8, 144, rgb(255, 255, 255),
                    "MBT2:%08X=%u us N:%u", cpu_keys[1], cpu_counts[1], cpu_samples[1]);
                video_draw_debug_text(
                    8, 152, rgb(80, 220, 220),
                    "ZP:%04X/%02X=%u %04X/%02X=%u %04X/%02X=%u",
                    z80_hot_pc[0], z80_hot_opcode[0], z80_hot_count[0],
                    z80_hot_pc[1], z80_hot_opcode[1], z80_hot_count[1],
                    z80_hot_pc[2], z80_hot_opcode[2], z80_hot_count[2]);
                video_draw_debug_text(
                    8, 160, rgb(255, 255, 255),
                    "OP:%04X %04X %04X %04X %04X %04X",
                    cpu_op0[0], cpu_op1[0], cpu_op2[0],
                    cpu_op3[0], cpu_op4[0], cpu_op5[0]);
                video_draw_debug_text(
                    8, 168, rgb(255, 255, 255),
                    "OP2A:%04X %04X %04X",
                    cpu_op0[1], cpu_op1[1], cpu_op2[1]);
                video_draw_debug_text(
                    8, 176, rgb(80, 220, 220),
                    "OP2B:%04X %04X %04X",
                    cpu_op3[1], cpu_op4[1], cpu_op5[1]);
                video_draw_debug_text(
                    8, 184, rgb(80, 220, 220),
                    "OP3A:%04X %04X %04X",
                    cpu_op0[2], cpu_op1[2], cpu_op2[2]);
                {
                    unsigned int watch_value, watch_reads, negative_reads, negative_pc;
                    unsigned int set_pc, set_old, set_new, set_pre_op[6], set_op[6];
                    unsigned int context_d1, context_a7, context_pc, context_sr, context_irq4, context_stack[4];
                    unsigned int return_sr, return_pc;
                    unsigned int irq_sets, irq_clears, irq_invalid, irq_last_pc;
                    unsigned int accepted_irq_level, accepted_irq_vector, accepted_irq_pc, accepted_irq_sr, accepted_irq_count;
                    mw68k_irq_snapshot(&accepted_irq_level, &accepted_irq_vector,
                                       &accepted_irq_pc, &accepted_irq_sr, &accepted_irq_count);
                    s18_workram_watch_snapshot(&watch_value, &watch_reads, &negative_reads,
                                               &negative_pc, &set_pc, &set_old, &set_new,
                                               set_pre_op, set_op, &context_d1, &context_a7,
                                               &context_pc, &context_sr, &context_irq4,
                                               context_stack, &return_sr, &return_pc);
                    s18_irq4_watch_snapshot(&irq_sets, &irq_clears, &irq_invalid, &irq_last_pc);
                    /* RET/IRQ trace was superseded by the targeted Z80 branch trace. */
                }
            }
        }"""
    if framebuffer_text.count(hotspot_overlay_anchor) != 1:
        raise RuntimeError("Cannot install 8051 hotspot display: Z80 overlay anchor changed.")
    framebuffer_text = framebuffer_text.replace(hotspot_overlay_anchor, hotspot_overlay, 1)
    # Measure real presentation cadence independently of the internal phase timers.
    # This reveals delays outside RUN/AUD/RND, including callback scheduling and
    # the previous frame's framebuffer/vblank wait. It is intentionally sampled
    # every present, not inferred from the emulated 57.23 Hz clock.
    if "LINDELANI_PRESENT_PERIOD_V1" not in framebuffer_text:
        period_globals = """/* LINDELANI_PRESENT_PERIOD_V1 */
static unsigned long long last_present_entry_us;
static unsigned int present_period_us;
"""
        globals_anchor = "static unsigned int timing_convert_us, timing_wait_us;\n"
        if framebuffer_text.count(globals_anchor) != 1:
            raise RuntimeError("Cannot install whole-frame timer: framebuffer timing globals changed.")
        framebuffer_text = framebuffer_text.replace(globals_anchor, globals_anchor + period_globals, 1)
        present_anchor = """int naomi_present_argb8888(const uint32_t *source,
                           unsigned int source_width,
                           unsigned int source_height)
{
"""
        present_probe = present_anchor + """    unsigned long long present_entry_us = frame_clock_us();
    diagnostic_overlay_enabled = (++diagnostic_overlay_frame % 30u) == 0u;
    if (last_present_entry_us)
        present_period_us = (unsigned int)(present_entry_us - last_present_entry_us);
    last_present_entry_us = present_entry_us;
"""
        if framebuffer_text.count(present_anchor) != 1:
            raise RuntimeError("Cannot install whole-frame timer: present callback signature changed.")
        framebuffer_text = framebuffer_text.replace(present_anchor, present_probe, 1)
        old_period_overlay = """        video_draw_debug_text(
            8, 16, rgb(0, 255, 255),
            "RND 120f AVG:%lu MIN:%lu MAX:%lu us",
            (unsigned long)render_avg_us,
            (unsigned long)render_min_us,
            (unsigned long)render_max_us);"""
        new_period_overlay = """        video_draw_debug_text(
            8, 16, rgb(0, 255, 255),
            "FRAME:%lu FPS:%u UNACC:%lu us",
            (unsigned long)present_period_us,
            present_period_us ? 1000000u / present_period_us : 0u,
            (unsigned long)(present_period_us > timing_run_us + timing_audio_us + timing_render_us
                ? present_period_us - timing_run_us - timing_audio_us - timing_render_us : 0u));"""
        if framebuffer_text.count(old_period_overlay) != 1:
            raise RuntimeError("Cannot install whole-frame timer: render-window overlay changed.")
        framebuffer_text = framebuffer_text.replace(old_period_overlay, new_period_overlay, 1)
    if ("LINDELANI_PRESENT_PERIOD_V1" not in framebuffer_text
            or "present_period_us = (unsigned int)(present_entry_us - last_present_entry_us);" not in framebuffer_text
            or ('"FRAME:%lu FPS:%u UNACC:%lu us"' not in framebuffer_text
                and '"B:1231F H:%lu J:%lu I:%lu T:%lu"' not in framebuffer_text
                and '"HOST:%lu JVS:%lu OTHER:%lu us"' not in framebuffer_text)):
        raise RuntimeError("Whole-frame presentation timer verification failed.")
    zp_rows = re.findall(
        r'video_draw_debug_text\(\s*8,\s*152,\s*rgb\(80,\s*220,\s*220\),\s*'
        r'"ZP:%04X/%02X=%u %04X/%02X=%u %04X/%02X=%u"',
        framebuffer_text,
    )
    overlay_checks = {
        "8051 profiler": "em8051_profile_snapshot(" in framebuffer_text,
        "8051 PC row": '"MPC:%03X=%u %03X=%u %03X=%u"' in framebuffer_text,
        "8051 opcode row": '"MOP:%02X=%u %02X=%u %02X=%u"' in framebuffer_text,
        "8051 flag row": '"MFLG:%03X %02X>%02X N:%u"' in framebuffer_text,
        "8051 set/clear row": '"MSET:%03X=%u MCLR:%03X=%u"' in framebuffer_text,
        "68000 IRQ snapshot": "mw68k_irq_snapshot(&accepted_irq_level" in framebuffer_text,
        "Z80 branch row": '"ZJ:%04X D:%02X T:%u N:%u"' in framebuffer_text,
        "YM timer row": '"TA:%03X S:%02X rem:%u rd:%u hi:%u tr:%u dt:%u"' in framebuffer_text,
        "YM timer snapshot": "s18_audio_timer_snapshot(&yt_value" in framebuffer_text,
        "single Z80 hotspot row": len(zp_rows) == 1,
        "obsolete MBT3 row absent": '"MBT3:%08X=%u us N:%u"' not in framebuffer_text,
    }
    failed_overlay_checks = [name for name, passed in overlay_checks.items() if not passed]
    if failed_overlay_checks:
        raise RuntimeError("8051 hotspot overlay verification failed: " +
                           ", ".join(failed_overlay_checks))
    # Measure the complete host callback and the JVS poll independently.
    # This separates time inside the callback from time between presentations.
    host_source = root / "system18_host.c"
    header_source = root / "framebuffer.h"
    if not host_source.is_file() or not header_source.is_file():
        raise RuntimeError("Cannot install host timing: public host/header source missing.")
    # Some Windows ZIP extraction paths leave this tracked C source as a
    # zero-byte placeholder. Restore the exact public base file before patching.
    if host_source.stat().st_size == 0:
        print("Restoring empty system18_host.c from the pinned Lindelani source revision...")
        host_url = (
            "https://raw.githubusercontent.com/cdmn1/n1-lindelani/"
            "1e673e25f42ea22ada6aa0ea815a881442d71ede/naomi/system18_host.c"
        )
        host_request = urllib.request.Request(
            host_url, headers={"User-Agent": "n1-lindelani-windows-builder"}
        )
        with urllib.request.urlopen(host_request, timeout=30) as response:
            restored_host = response.read().decode("utf-8")
        if ("int naomi_system18_frame(void)" not in restored_host
                or "s18_run_frame(&machine);" not in restored_host
                or "naomi_present_argb8888(" not in restored_host):
            raise RuntimeError("Pinned system18_host.c failed its content verification.")
        host_source.write_text(restored_host, encoding="utf-8")
        print(f"VERIFIED: restored system18_host.c ({host_source.stat().st_size} bytes).")
    host_text = host_source.read_text(encoding="utf-8")
    header_text = header_source.read_text(encoding="utf-8")
    if "host_frame_start_us" not in host_text:
        host_match = re.search(r"\bnaomi_system18_frame\s*\([^)]*\)\s*\{", host_text)
        if not host_match:
            raise RuntimeError("Cannot install host timing: naomi_system18_frame() was not found in extracted system18_host.c.")
        host_text = host_text[:host_match.end()] + """
    unsigned long long host_frame_start_us = host_clock_us();
    unsigned int host_jvs_us = 0;
    unsigned int host_input_us = 0;
    unsigned int host_tail_us = 0;
""" + host_text[host_match.end():]
        jvs_anchor = """    (void)naomi_jvs_read_inputs(&inputs);

    s18_set_inputs(&machine, &inputs);
"""
        jvs_new = """    unsigned long long host_jvs_start_us = host_clock_us();
    (void)naomi_jvs_read_inputs(&inputs);
    host_jvs_us = (unsigned int)(host_clock_us() - host_jvs_start_us);

    unsigned long long host_input_start_us = host_clock_us();
    s18_set_inputs(&machine, &inputs);
    host_input_us = (unsigned int)(host_clock_us() - host_input_start_us);
"""
        if host_text.count(jvs_anchor) != 1:
            raise RuntimeError("Cannot install host timing: JVS poll anchor changed.")
        host_text = host_text.replace(jvs_anchor, jvs_new, 1)
        end_anchor = """    if (naomi_present_argb8888(pixels, (unsigned int)machine.view_w,
                               S18_SCREEN_H) != 0) {
        last_error = "NAOMI framebuffer format or orientation is unsupported";
        return -1;
    }

    return 0;
"""
        end_new = """    unsigned long long host_tail_start_us = host_clock_us();
    if (naomi_present_argb8888(pixels, (unsigned int)machine.view_w,
                               S18_SCREEN_H) != 0) {
        last_error = "NAOMI framebuffer format or orientation is unsupported";
        return -1;
    }
    host_tail_us = (unsigned int)(host_clock_us() - host_tail_start_us);

    naomi_host_frame_timing_update(
        (unsigned int)(host_clock_us() - host_frame_start_us), host_jvs_us,
        host_input_us, host_tail_us);
    return 0;
"""
        if host_text.count(end_anchor) != 1:
            raise RuntimeError("Cannot install host timing: frame return anchor changed.")
        host_text = host_text.replace(end_anchor, end_new, 1)
        host_text = host_text.replace(
            "int naomi_system18_frame(void)\n",
            "/* LINDELANI_HOST_FRAME_TIMING_V1 */\nint naomi_system18_frame(void)\n", 1
        )
        host_source.write_text(host_text, encoding="utf-8", newline="\n")
    if "LINDELANI_HOST_FRAME_TIMING_V1" not in host_text:
        host_text = host_text.replace("int naomi_system18_frame(void)", "/* LINDELANI_HOST_FRAME_TIMING_V1 */\nint naomi_system18_frame(void)", 1)
        host_source.write_text(host_text, encoding="utf-8")
    if "LINDELANI_HOST_FRAME_TIMING_V1" in host_text and "host_input_us" not in host_text:
        host_text = host_text.replace(
            "    unsigned int host_jvs_us = 0;\\n",
            "    unsigned int host_jvs_us = 0;\\n"
            "    unsigned int host_input_us = 0;\\n"
            "    unsigned int host_tail_us = 0;\\n", 1)
        old_inputs = """    host_jvs_us = (unsigned int)(host_clock_us() - host_jvs_start_us);

    s18_set_inputs(&machine, &inputs);
"""
        new_inputs = """    host_jvs_us = (unsigned int)(host_clock_us() - host_jvs_start_us);

    unsigned long long host_input_start_us = host_clock_us();
    s18_set_inputs(&machine, &inputs);
    host_input_us = (unsigned int)(host_clock_us() - host_input_start_us);
"""
        if host_text.count(old_inputs) != 1:
            raise RuntimeError("Cannot upgrade legacy host input timing.")
        host_text = host_text.replace(old_inputs, new_inputs, 1)
        old_present = """    if (naomi_present_argb8888(pixels, (unsigned int)machine.view_w,
                               S18_SCREEN_H) != 0) {
        last_error = "NAOMI framebuffer format or orientation is unsupported";
        return -1;
    }

    naomi_host_frame_timing_update(
        (unsigned int)(host_clock_us() - host_frame_start_us), host_jvs_us);
"""
        new_present = """    unsigned long long host_tail_start_us = host_clock_us();
    if (naomi_present_argb8888(pixels, (unsigned int)machine.view_w,
                               S18_SCREEN_H) != 0) {
        last_error = "NAOMI framebuffer format or orientation is unsupported";
        return -1;
    }
    host_tail_us = (unsigned int)(host_clock_us() - host_tail_start_us);

    naomi_host_frame_timing_update(
        (unsigned int)(host_clock_us() - host_frame_start_us), host_jvs_us,
        host_input_us, host_tail_us);
"""
        if host_text.count(old_present) != 1:
            raise RuntimeError("Cannot upgrade legacy host presentation timing.")
        host_text = host_text.replace(old_present, new_present, 1)
        host_source.write_text(host_text, encoding="utf-8")

    if "void naomi_host_frame_timing_update" not in header_text:
        header_anchor = "void naomi_frame_timing_update(unsigned int run_us, unsigned int audio_us,\n                               unsigned int render_us);\n"
        if header_text.count(header_anchor) != 1:
            raise RuntimeError("Cannot install host timing: framebuffer header anchor changed.")
        header_text = header_text.replace(
            header_anchor,
            header_anchor + "void naomi_host_frame_timing_update(unsigned int host_us, unsigned int jvs_us, unsigned int input_us, unsigned int tail_us);\n",
            1
        )
        header_source.write_text(header_text, encoding="utf-8", newline="\n")
    else:
        header_text = header_text.replace(
            "void naomi_host_frame_timing_update(unsigned int host_us, unsigned int jvs_us);",
            "void naomi_host_frame_timing_update(unsigned int host_us, unsigned int jvs_us, unsigned int input_us, unsigned int tail_us);")
        header_source.write_text(header_text, encoding="utf-8", newline="\n")
    if "LINDELANI_HOST_FRAME_TIMING_V1" in framebuffer_text and "timing_input_us" not in framebuffer_text:
        old_callback = """static unsigned int timing_host_us, timing_jvs_us;
void naomi_host_frame_timing_update(unsigned int host_us, unsigned int jvs_us)
{
    timing_host_us = host_us;
    timing_jvs_us = jvs_us;
}
"""
        new_callback = """static unsigned int timing_host_us, timing_jvs_us, timing_input_us, timing_tail_us;
void naomi_host_frame_timing_update(unsigned int host_us, unsigned int jvs_us,
                                    unsigned int input_us, unsigned int tail_us)
{
    timing_host_us = host_us;
    timing_jvs_us = jvs_us;
    timing_input_us = input_us;
    timing_tail_us = tail_us;
}
"""
        if framebuffer_text.count(old_callback) != 1:
            raise RuntimeError("Cannot upgrade legacy host timing callback.")
        framebuffer_text = framebuffer_text.replace(old_callback, new_callback, 1)
        old_overlay = """        video_draw_debug_text(
            8, 16, rgb(0, 255, 255),
            "HOST:%lu JVS:%lu OTHER:%lu us",
            (unsigned long)timing_host_us,
            (unsigned long)timing_jvs_us,
            (unsigned long)(timing_host_us > timing_run_us + timing_audio_us +
                timing_render_us + timing_convert_us + timing_wait_us
                ? timing_host_us - timing_run_us - timing_audio_us -
                  timing_render_us - timing_convert_us - timing_wait_us : 0u));"""
        new_overlay = """        video_draw_debug_text(
            8, 16, rgb(0, 255, 255),
            "B:1231F H:%lu J:%lu I:%lu T:%lu",
            (unsigned long)timing_host_us,
            (unsigned long)timing_jvs_us,
            (unsigned long)timing_input_us,
            (unsigned long)timing_tail_us);"""
        if framebuffer_text.count(old_overlay) != 1:
            raise RuntimeError("Cannot upgrade legacy HOST/OTHER overlay.")
        framebuffer_text = framebuffer_text.replace(old_overlay, new_overlay, 1)
    if "LINDELANI_HOST_FRAME_TIMING_V1" not in framebuffer_text:
        fb_anchor = "static int framebuffer_cleared;\n"
        fb_new = """/* LINDELANI_HOST_FRAME_TIMING_V1 */
static unsigned int timing_host_us, timing_jvs_us, timing_input_us, timing_tail_us;
void naomi_host_frame_timing_update(unsigned int host_us, unsigned int jvs_us,
                                    unsigned int input_us, unsigned int tail_us)
{
    timing_host_us = host_us;
    timing_jvs_us = jvs_us;
    timing_input_us = input_us;
    timing_tail_us = tail_us;
}

""" + fb_anchor
        if framebuffer_text.count(fb_anchor) != 1:
            raise RuntimeError("Cannot install host timing: framebuffer globals anchor changed.")
        framebuffer_text = framebuffer_text.replace(fb_anchor, fb_new, 1)
        old_avg = """        video_draw_debug_text(
            8, 16, rgb(0, 255, 255),
            "FRAME:%lu FPS:%u UNACC:%lu us",
            (unsigned long)present_period_us,
            present_period_us ? 1000000u / present_period_us : 0u,
            (unsigned long)(present_period_us > timing_run_us + timing_audio_us + timing_render_us
                ? present_period_us - timing_run_us - timing_audio_us - timing_render_us : 0u));"""
        new_avg = """        video_draw_debug_text(
            8, 16, rgb(0, 255, 255),
            "HOST:%lu JVS:%lu IN:%lu TAIL:%lu us",
            (unsigned long)timing_host_us,
            (unsigned long)timing_jvs_us,
            (unsigned long)timing_input_us,
            (unsigned long)timing_tail_us);"""
        if framebuffer_text.count(old_avg) != 1:
            raise RuntimeError("Cannot install host timing: top timing overlay anchor changed.")
        framebuffer_text = framebuffer_text.replace(old_avg, new_avg, 1)
    if ("LINDELANI_HOST_FRAME_TIMING_V1" not in host_text
            or "naomi_host_frame_timing_update(" not in host_text
            or '"B:1231F H:%lu J:%lu I:%lu T:%lu"' not in framebuffer_text):
        raise RuntimeError("Host frame timing verification failed.")
    framebuffer_source.write_text(framebuffer_text, encoding="utf-8", newline="\n")
    # Split the presentation tail into setup, framebuffer conversion, diagnostic
    # overlay, vblank synchronization and the explicit 807 us pacing delay.
    # The outer TAIL measurement includes all five; FB ends before debug text.
    if "LINDELANI_PRESENTATION_PHASES_V1" not in framebuffer_text:
        old_globals = "static unsigned int timing_convert_us, timing_wait_us;\n"
        new_globals = old_globals + (
            "static unsigned int timing_setup_us, timing_overlay_us, "
            "timing_vblank_us, timing_timer_us;\n"
        )
        if framebuffer_text.count(old_globals) != 1:
            raise RuntimeError("Cannot split presentation timing: framebuffer globals changed.")
        framebuffer_text = framebuffer_text.replace(old_globals, new_globals, 1)

        convert_anchor = "    unsigned long long convert_start_us = frame_clock_us();\n"
        convert_new = convert_anchor + (
            "    timing_setup_us = (unsigned int)(convert_start_us - present_entry_us);\n"
        )
        if framebuffer_text.count(convert_anchor) != 1:
            raise RuntimeError("Cannot split presentation timing: conversion start changed.")
        framebuffer_text = framebuffer_text.replace(convert_anchor, convert_new, 1)

        overlay_anchor = "    if (perf_ready) {\n"
        overlay_new = "    unsigned long long overlay_start_us = frame_clock_us();\n" + overlay_anchor
        if framebuffer_text.count(overlay_anchor) != 1:
            raise RuntimeError("Cannot split presentation timing: diagnostic overlay anchor changed.")
        framebuffer_text = framebuffer_text.replace(overlay_anchor, overlay_new, 1)

        wait_anchor = "    unsigned long long wait_start_us = frame_clock_us();\n"
        wait_new = (
            "    timing_overlay_us = (unsigned int)(frame_clock_us() - overlay_start_us);\n"
            + wait_anchor
        )
        if framebuffer_text.count(wait_anchor) != 1:
            raise RuntimeError("Cannot split presentation timing: wait start changed.")
        framebuffer_text = framebuffer_text.replace(wait_anchor, wait_new, 1)

        old_wait = """    video_display_on_vblank();
    /* libnaomi's default output is 60 Hz; System 18 runs at 57.23 Hz.
     * Add the nominal 807 us period difference after each vblank. */
    timer_wait(807);
    timing_wait_us = (unsigned int)(frame_clock_us() - wait_start_us);"""
        new_wait = """    unsigned long long vblank_start_us = frame_clock_us();
    video_display_on_vblank();
    timing_vblank_us = (unsigned int)(frame_clock_us() - vblank_start_us);
    /* libnaomi's default output is 60 Hz; System 18 runs at 57.23 Hz.
     * Add the nominal 807 us period difference after each vblank. */
    unsigned long long timer_start_us = frame_clock_us();
    timer_wait(807);
    timing_timer_us = (unsigned int)(frame_clock_us() - timer_start_us);
    timing_wait_us = timing_vblank_us + timing_timer_us;"""
        if framebuffer_text.count(old_wait) != 1:
            raise RuntimeError("Cannot split presentation timing: vblank/timer block changed.")
        framebuffer_text = framebuffer_text.replace(old_wait, new_wait, 1)

        old_row = """        video_draw_debug_text(
            8, 16, rgb(0, 255, 255),
            "B:1231F H:%lu J:%lu I:%lu T:%lu",
            (unsigned long)timing_host_us,
            (unsigned long)timing_jvs_us,
            (unsigned long)timing_input_us,
            (unsigned long)timing_tail_us);"""
        new_row = """        video_draw_debug_text(
            8, 16, rgb(0, 255, 255),
            "B:1231F SET:%lu OVL:%lu VB:%lu TW:%lu",
            (unsigned long)timing_setup_us,
            (unsigned long)timing_overlay_us,
            (unsigned long)timing_vblank_us,
            (unsigned long)timing_timer_us);"""
        if framebuffer_text.count(old_row) != 1:
            raise RuntimeError("Cannot split presentation timing: build/host overlay row changed.")
        framebuffer_text = framebuffer_text.replace(old_row, new_row, 1)

        framebuffer_text = framebuffer_text.replace(
            "int naomi_present_argb8888(const uint32_t *source,",
            "/* LINDELANI_PRESENTATION_PHASES_V1 */\nint naomi_present_argb8888(const uint32_t *source,",
            1
        )
    if ("LINDELANI_PRESENTATION_PHASES_V1" not in framebuffer_text
            or "timing_setup_us = (unsigned int)(convert_start_us - present_entry_us);" not in framebuffer_text
            or "timing_overlay_us = (unsigned int)(frame_clock_us() - overlay_start_us);" not in framebuffer_text
            or "timing_vblank_us = (unsigned int)(frame_clock_us() - vblank_start_us);" not in framebuffer_text
            or "timing_timer_us = (unsigned int)(frame_clock_us() - timer_start_us);" not in framebuffer_text
            or '"B:1231F SET:%lu OVL:%lu VB:%lu TW:%lu"' not in framebuffer_text):
        raise RuntimeError("Presentation phase timing verification failed.")

    print("VERIFIED: complete host-frame and JVS input timings installed.")

    framebuffer_source.write_text(framebuffer_text, encoding="utf-8", newline="\n")
    print("VERIFIED: CPU, MCU, sound-board and fast-return/sample-path counters installed.")

    # Always restore the exact pinned public sound implementation before
    # applying instrumentation. This makes retries idempotent and upgrades
    # older profiler-marked source trees instead of trusting stale patches.
    sound_source = source_dir / "src" / "sound.cpp"
    sound_url = (
        "https://raw.githubusercontent.com/sergiomanzur/MoonDancer/"
        "edcb1d4a3da8756f5899f7050578bfe8d191c82d/src/sound.cpp"
    )
    print("Restoring the pinned public sound.cpp before installing the profiler...")
    sound_request = urllib.request.Request(sound_url, headers={"User-Agent": "n1-lindelani-windows-builder"})
    with urllib.request.urlopen(sound_request, timeout=30) as response:
        sound_source.write_bytes(response.read())
    sound_text = sound_source.read_text(encoding="utf-8")
    if "LINDELANI_Z80_PHASE_PROFILE_V1" not in sound_text:
        include_anchor = '#include <string.h>\n'
        if sound_text.count(include_anchor) != 1:
            raise RuntimeError("Cannot install Z80 profiler: sound.cpp include anchor changed.")
        sound_text = sound_text.replace(include_anchor, include_anchor + '#include <sys/time.h>\n', 1)
        global_anchor = "static s18_audio *g_audio;\n"
        global_new = global_anchor + """/* LINDELANI_Z80_PHASE_PROFILE_V1 */
static unsigned long long g_z80_profile_us;
static unsigned long long g_z80_profile_steps;
static unsigned long long z80_profile_clock_us(void)
{
    struct timeval tv;
    gettimeofday(&tv, 0);
    return (unsigned long long)tv.tv_sec * 1000000ull + (unsigned long long)tv.tv_usec;
}
static unsigned long long g_audio_total_us;
static unsigned long long g_audio_profile_calls;
static unsigned int g_audio_profile_sequence;
#define LINDELANI_AUDIO_PROFILE_SAMPLE_MASK 31u
static unsigned int g_silent_sample_count, g_fm_sample_count, g_pcm_sample_count;
static unsigned int g_audio_fast_returns, g_audio_sample_path_calls, g_audio_samples_total;
/* LINDELANI_Z80_PC_HISTOGRAM_V1 */
struct z80_pc_sample { unsigned short count; unsigned char opcode; unsigned char reserved; unsigned char context[16]; };
static struct z80_pc_sample g_z80_pc_samples[65536];
/* LINDELANI_Z80_PROFILE_READ_V1: mirror the interpreter's direct page-map path. */
static inline uint8_t z80_profile_read(z80 *cpu, uint16_t addr)
{
    uint8_t *page = cpu->read_pages[addr >> 8];
    return page ? page[addr & 0xFFu] : cpu->read_byte(cpu->userdata, addr);
}
/* LINDELANI_Z80_CONTEXT_TRACE_V2: context is retained per sampled PC. */
static uint8_t g_z80_context_bytes[16];
static unsigned int g_z80_context_valid;
extern "C" void s18_audio_context_snapshot(unsigned int *bytes, unsigned int *valid)
{
    if (bytes) for (unsigned int i = 0; i < 16; ++i) bytes[i] = g_z80_context_bytes[i];
    if (valid) *valid = g_z80_context_valid;
    g_z80_context_valid = 0;
}
/* LINDELANI_Z80_JR_TRACE_V1: targeted trace of the hot JR NC at 01EF. */
static unsigned int g_z80_jr_taken, g_z80_jr_not_taken;
static unsigned int g_z80_jr_target, g_z80_jr_disp;
extern "C" void s18_audio_profile_take(unsigned int *elapsed_us, unsigned int *steps,
                                        unsigned int *total_us, unsigned int *calls,
                                        unsigned int *silent_samples, unsigned int *fm_samples,
                                        unsigned int *pcm_samples,
                                        unsigned int *hot_pc, unsigned int *hot_opcode,
                                        unsigned int *hot_count,
                                        unsigned int *jr_taken, unsigned int *jr_not_taken,
                                        unsigned int *jr_target, unsigned int *jr_disp)
{
    if (elapsed_us) *elapsed_us = (unsigned int)g_z80_profile_us;
    if (steps) *steps = (unsigned int)g_z80_profile_steps;
    if (total_us) *total_us = (unsigned int)g_audio_total_us;
    if (calls) *calls = (unsigned int)g_audio_profile_calls;
    /* Report actual sample activity, not the muted-return/path-call
     * bookkeeping counters. These values distinguish silence from FM/PCM. */
    if (silent_samples) *silent_samples = g_silent_sample_count;
    if (fm_samples) *fm_samples = g_fm_sample_count;
    if (pcm_samples) *pcm_samples = g_pcm_sample_count;
    if (jr_taken) *jr_taken = g_z80_jr_taken;
    if (jr_not_taken) *jr_not_taken = g_z80_jr_not_taken;
    if (jr_target) *jr_target = g_z80_jr_target;
    if (jr_disp) *jr_disp = g_z80_jr_disp;
    if (hot_pc && hot_opcode && hot_count) {
        for (unsigned int j = 0; j < 3; ++j) hot_pc[j] = hot_opcode[j] = hot_count[j] = 0;
        for (unsigned int i = 0; i < 65536; ++i) {
            const struct z80_pc_sample *e = &g_z80_pc_samples[i];
            for (unsigned int j = 0; j < 3; ++j) if (e->count > hot_count[j]) {
                for (unsigned int k = 2; k > j; --k) {
                    hot_pc[k] = hot_pc[k-1]; hot_opcode[k] = hot_opcode[k-1]; hot_count[k] = hot_count[k-1];
                }
                hot_pc[j] = i; hot_opcode[j] = e->opcode; hot_count[j] = e->count; break;
            }
        }
        if (hot_count[0] != 0) {
            const struct z80_pc_sample *top = &g_z80_pc_samples[hot_pc[0]];
            for (unsigned int i = 0; i < 16; ++i) g_z80_context_bytes[i] = top->context[i];
            g_z80_context_valid = 1;
        } else {
            g_z80_context_valid = 0;
        }
    }
    memset(g_z80_pc_samples, 0, sizeof(g_z80_pc_samples));
    g_z80_jr_taken = g_z80_jr_not_taken = g_z80_jr_target = g_z80_jr_disp = 0;
    g_silent_sample_count = g_fm_sample_count = g_pcm_sample_count = 0;
    g_audio_fast_returns = g_audio_sample_path_calls = g_audio_samples_total = 0;
    g_z80_profile_us = 0;
    g_z80_profile_steps = 0;
    g_audio_total_us = 0;
    g_audio_profile_calls = 0;
}
"""
        if sound_text.count(global_anchor) != 1:
            raise RuntimeError("Cannot install Z80 profiler: sound state anchor changed.")
        sound_text = sound_text.replace(global_anchor, global_new, 1)
        loop_anchor = """    while ((long)(audio->cpu.cyc - start) < cycles) {
        if (audio->i1.irq && audio->cpu.iff1) {"""
        loop_new = """    /* LINDELANI_AUDIO_PROFILE_SAMPLING_V1: one call in 32 is timed.
     * Sampling avoids thousands of expensive gettimeofday calls per frame;
     * sampled durations and instruction counts are scaled to estimate totals. */
    struct audio_profile_scope {
        bool active;
        unsigned long long start;
        explicit audio_profile_scope(bool sample)
            : active(sample), start(sample ? z80_profile_clock_us() : 0) {}
        ~audio_profile_scope() {
            if (active)
                g_audio_total_us += (z80_profile_clock_us() - start) * 32ull;
        }
    } audio_profile((g_audio_profile_sequence++ & LINDELANI_AUDIO_PROFILE_SAMPLE_MASK) == 0u);
    g_audio_profile_calls++;
    unsigned long long z80_start_us = audio_profile.active ? z80_profile_clock_us() : 0;
    unsigned long long z80_steps = 0;
    while ((long)(audio->cpu.cyc - start) < cycles) {
        if (audio->i1.irq && audio->cpu.iff1) {"""
        if sound_text.count(loop_anchor) != 1:
            raise RuntimeError("Cannot install Z80 profiler: instruction loop anchor changed.")
        sound_text = sound_text.replace(loop_anchor, loop_new, 1)
        step_anchor = """        z80_step(&audio->cpu);
    }

    /* Muted mode:"""
        step_new = """        if (audio_profile.active) {
            const unsigned int pc = audio->cpu.pc;
            struct z80_pc_sample *e = &g_z80_pc_samples[pc];
            e->opcode = z80_profile_read(&audio->cpu, (uint16_t)pc);
            for (unsigned int i = 0; i < 16; ++i)
                e->context[i] = z80_profile_read(&audio->cpu, (uint16_t)(pc - 4u + i));
            if (e->count != 0xFFFFu) e->count++;
        }
        const unsigned int trace_jr = audio_profile.active &&
            audio->cpu.pc == 0x01EFu &&
            audio->cpu.read_byte(audio->cpu.userdata, (uint16_t)audio->cpu.pc) == 0x30u;
        unsigned int jr_target = 0, jr_disp = 0;
        if (trace_jr) {
            jr_disp = audio->cpu.read_byte(audio->cpu.userdata, (uint16_t)(audio->cpu.pc + 1u));
            jr_target = (unsigned int)((uint16_t)(audio->cpu.pc + 2u + (int8_t)jr_disp));
            g_z80_jr_target = jr_target;
            g_z80_jr_disp = jr_disp;
        }
        /* LINDELANI_Z80_SCHEDULER_IRQ_FASTPATH_V1 */
        if (audio->cpu.nmi_pending ||
            (audio->cpu.int_pending && audio->cpu.iff1)) {
            z80_step(&audio->cpu);
        } else if (audio->cpu.pc == 0x01EAu &&
                   !audio->cpu.iff_delay &&
                   !audio->cpu.int_pending && !audio->cpu.nmi_pending &&
                   audio->cpu.read_byte(audio->cpu.userdata, 0x01EAu) == 0x3Eu &&
                   audio->cpu.read_byte(audio->cpu.userdata, 0x01EBu) == 0xFFu &&
                   audio->cpu.read_byte(audio->cpu.userdata, 0x01ECu) == 0xDBu &&
                   audio->cpu.read_byte(audio->cpu.userdata, 0x01EDu) == 0x80u &&
                   audio->cpu.read_byte(audio->cpu.userdata, 0x01EEu) == 0x1Fu &&
                   audio->cpu.read_byte(audio->cpu.userdata, 0x01EFu) == 0x30u &&
                   audio->cpu.read_byte(audio->cpu.userdata, 0x01F0u) == 0xF9u) {
            /* LINDELANI_YM1_TIMER_A_POLL_FASTPATH_V1
             * This exact loop is LD A,FF / IN A,(80) / RRA / JR NC,-7.
             * YM timers are advanced only after this Z80 cycle slice (i1.tick),
             * so Timer-A status cannot change while this loop is being run.
             * Batch only when status bit 0 is clear; preserve the final Z80
             * register/flag state, refresh counter and exact 34-T-state loops. */
            const uint8_t timer_status = audio->ym1.read(0);
            if ((timer_status & 1u) == 0u) {
                const unsigned long remaining =
                    (unsigned long)(cycles - (long)(audio->cpu.cyc - start));
                const unsigned long iterations = (remaining + 33ul) / 34ul;
                if (iterations) {
                    const uint8_t result = (uint8_t)((timer_status >> 1) |
                        ((iterations == 1ul && audio->cpu.cf) ? 0x80u : 0u));
                    audio->cpu.a = result;
                    audio->cpu.cf = 0;
                    audio->cpu.nf = 0;
                    audio->cpu.hf = 0;
                    audio->cpu.xf = (result >> 3) & 1u;
                    audio->cpu.yf = (result >> 5) & 1u;
                    audio->cpu.pc = 0x01EAu;
                    audio->cpu.mem_ptr = 0x01EAu;
                    audio->cpu.r = (uint8_t)((audio->cpu.r & 0x80u) |
                        ((audio->cpu.r + iterations * 4ul) & 0x7Fu));
                    audio->cpu.cyc += iterations * 34ul;
                    z80_steps += iterations * 4ul;
                    g_z80_jr_taken += (unsigned int)iterations;
                    g_z80_jr_target = 0x01EAu;
                    g_z80_jr_disp = 0xF9u;
                    audio->diag_ym1_status = timer_status;
                    audio->diag_ym1_reads += (unsigned int)iterations;
                    audio->diag_ym1_low += (unsigned int)iterations;
                    continue;
                }
            }
            if (audio_profile.active &&
                !(audio->cpu.pc >= 0x01EAu && audio->cpu.pc <= 0x01F0u)) {
                const unsigned int pc = audio->cpu.pc;
                struct z80_pc_sample *e = &g_z80_pc_samples[pc];
                e->opcode = z80_profile_read(&audio->cpu, (uint16_t)pc);
                for (unsigned int i = 0; i < 16; ++i)
                    e->context[i] = z80_profile_read(&audio->cpu, (uint16_t)(pc - 4u + i));
                if (e->count != 0xFFFFu) e->count++;
            }
            (void)z80_step_no_interrupts(&audio->cpu);
        } else {
            if (audio_profile.active) {
                const unsigned int pc = audio->cpu.pc;
                struct z80_pc_sample *e = &g_z80_pc_samples[pc];
                e->opcode = z80_profile_read(&audio->cpu, (uint16_t)pc);
                for (unsigned int i = 0; i < 16; ++i)
                    e->context[i] = z80_profile_read(&audio->cpu, (uint16_t)(pc - 4u + i));
                if (e->count != 0xFFFFu) e->count++;
            }
            (void)z80_step_no_interrupts(&audio->cpu);
        }
        if (trace_jr && audio->cpu.pc != 0x01EAu) {
            /* The non-taken branch exits the timer polling loop. */
            g_z80_jr_not_taken++;
        } else if (trace_jr) {
            g_z80_jr_taken++;
        }
        z80_steps++;
    }
    if (audio_profile.active) {
        g_z80_profile_us += (z80_profile_clock_us() - z80_start_us) * 32ull;
        g_z80_profile_steps += z80_steps * 32ull;
    }

    /* Muted mode:"""
        if sound_text.count(step_anchor) != 1:
            raise RuntimeError("Cannot install Z80 profiler: instruction step anchor changed.")
        sound_text = sound_text.replace(step_anchor, step_new, 1)
        fast_anchor = """        audio->i1.tick(cycles);
        audio->i2.tick(cycles);
        return;"""
        fast_new = """        g_audio_fast_returns++;
        audio->i1.tick(cycles);
        audio->i2.tick(cycles);
        return;"""
        if sound_text.count(fast_anchor) != 1:
            raise RuntimeError("Cannot install audio total profiler: muted return anchor changed.")
        sound_text = sound_text.replace(fast_anchor, fast_new, 1)
        sound_source.write_text(sound_text, encoding="utf-8", newline="\n")
    verified_sound = sound_source.read_text(encoding="utf-8")
    if ("LINDELANI_Z80_PHASE_PROFILE_V1" not in verified_sound
            or "g_z80_profile_steps += z80_steps * 32ull;" not in verified_sound
            or "struct audio_profile_scope" not in verified_sound
            or "g_audio_total_us += (z80_profile_clock_us() - start) * 32ull;" not in verified_sound
            or "g_audio_profile_calls++;" not in verified_sound
            or "~audio_profile_scope()" not in verified_sound
            or "LINDELANI_AUDIO_PROFILE_SAMPLING_V1" not in verified_sound):
        raise RuntimeError("Z80/audio total profiler verification failed after writing sound.cpp.")
    print("VERIFIED: Z80 and audio timing are sampled 1-in-32 to minimise profiler overhead; call counts remain exact.")

    # Skip expensive YM3438/RF5C68 sample generation when the sound board has
    # no keyed FM operators, no DAC output and no enabled PCM channels. Keep
    # Z80 execution, YM timer ticks, sample-clock fractions and audio draining.
    if "LINDELANI_SILENT_AUDIO_SKIP_V1" not in verified_sound:
        audio_state_anchor = """    int16_t rf_l = 0, rf_r = 0;

    int16_t ring[RING_SAMPLES];"""
        audio_state_new = """    int16_t rf_l = 0, rf_r = 0;

    /* LINDELANI_SILENT_AUDIO_SKIP_V1 */
    uint8_t ym_addr[2][2]{};
    uint8_t ym_keys[2][6]{};
    uint8_t ym_dac[2]{};
    unsigned long long ym_release_until[2]{};
    uint8_t rf_active_mask = 0;

    int16_t ring[RING_SAMPLES];"""
        if sound_text.count(audio_state_anchor) != 1:
            raise RuntimeError("Cannot install silent-audio skip: sound state anchor changed.")
        sound_text = sound_text.replace(audio_state_anchor, audio_state_new, 1)

        ym_port_anchor = """    case 0x80: a->ym1.write(port & 3, data); break;
    case 0x90: a->ym2.write(port & 3, data); break;"""
        ym_port_new = """    case 0x80:
    case 0x90: {
        unsigned chip = ((port & 0xF0) == 0x90) ? 1u : 0u;
        unsigned offset = port & 3u;
        unsigned bank = (offset >> 1) & 1u;
        if ((offset & 1u) == 0) {
            a->ym_addr[chip][bank] = data;
        } else {
            uint8_t reg = a->ym_addr[chip][bank];
            if (bank == 0 && reg == 0x28) {
                unsigned channel = data & 3u;
                if (channel < 3u) {
                    channel += (data & 4u) ? 3u : 0u;
                    uint8_t old_keys = a->ym_keys[chip][channel];
                    uint8_t new_keys = (data >> 4) & 0x0Fu;
                    a->ym_keys[chip][channel] = new_keys;
                    if (new_keys)
                        a->ym_release_until[chip] = 0;
                    else if (old_keys)
                        a->ym_release_until[chip] =
                            (unsigned long long)a->cpu.cyc + 8000000ull;
                }
            } else if (bank == 0 && reg == 0x2B) {
                a->ym_dac[chip] = data & 0x80u;
            }
        }
        if (chip) a->ym2.write(offset, data);
        else a->ym1.write(offset, data);
        break;
    }"""
        if sound_text.count(ym_port_anchor) != 1:
            raise RuntimeError("Cannot install silent-audio skip: YM port-write anchor changed.")
        sound_text = sound_text.replace(ym_port_anchor, ym_port_new, 1)

        rf_anchor = """    case 0x08:
        for (int i = 0; i < 8; i++) {
            a->rf[i].enable = (uint8_t)((~data >> i) & 1);
            if (!a->rf[i].enable) a->rf[i].addr = (uint32_t)a->rf[i].start << (8 + 11);
        }
        break;"""
        rf_new = """    case 0x08:
        a->rf_active_mask = (uint8_t)(~data);
        for (int i = 0; i < 8; i++) {
            a->rf[i].enable = (uint8_t)((~data >> i) & 1);
            if (!a->rf[i].enable) a->rf[i].addr = (uint32_t)a->rf[i].start << (8 + 11);
        }
        break;"""
        if sound_text.count(rf_anchor) != 1:
            raise RuntimeError("Cannot install silent-audio skip: RF5C68 enable anchor changed.")
        sound_text = sound_text.replace(rf_anchor, rf_new, 1)

        sample_anchor = """    /* One YM3438 sample every 144 input clocks (8 MHz / 144 = 55.6 kHz). */
    audio->ym_frac += cycles;
    int samples = (int)(audio->ym_frac / 144);
    audio->ym_frac %= 144;
    for (int i = 0; i < samples; i++) {"""
        sample_new = """    g_audio_sample_path_calls++;
    /* One YM3438 sample every 144 input clocks (8 MHz / 144 = 55.6 kHz). */
    bool fm_active[2] = { audio->ym_dac[0] != 0, audio->ym_dac[1] != 0 };
    for (int chip = 0; chip < 2; chip++) {
        for (int channel = 0; channel < 6; channel++)
            if (audio->ym_keys[chip][channel]) fm_active[chip] = true;
        if (audio->ym_release_until[chip] > (unsigned long long)audio->cpu.cyc)
            fm_active[chip] = true;
    }
    bool pcm_active = audio->rf_enable && audio->rf_active_mask != 0;
    if (!pcm_active) audio->rf_l = audio->rf_r = 0;
    audio->ym_frac += cycles;
    int samples = (int)(audio->ym_frac / 144);
    audio->ym_frac %= 144;
    g_audio_samples_total += (unsigned int)samples;
    if (!fm_active[0] && !fm_active[1] && !pcm_active)
        g_silent_sample_count += (unsigned int)samples;
    else {
        if (fm_active[0] || fm_active[1]) g_fm_sample_count += (unsigned int)samples;
        if (pcm_active) g_pcm_sample_count += (unsigned int)samples;
    }

    /* No audible sources: preserve timer cadence and clock fractions, but
     * not run either FM operator bank or the PCM mixer for silent samples. */
    if (!fm_active[0] && !fm_active[1] && !pcm_active) {
        for (int i = 0; i < samples; i++) {
            audio->i1.tick(144);
            audio->i2.tick(144);
            audio->rf_frac += 180;
            if (audio->rf_frac >= 384) audio->rf_frac -= 384;
        }
        return;
    }

    for (int i = 0; i < samples; i++) {"""
        if sound_text.count(sample_anchor) != 1:
            raise RuntimeError("Cannot install silent-audio skip: sample loop anchor changed.")
        sound_text = sound_text.replace(sample_anchor, sample_new, 1)

        gen_anchor = """        ymfm::ym3438::output_data o1{}, o2{};
        audio->ym1.generate(&o1, 1);
        audio->ym2.generate(&o2, 1);
        int32_t ymv = (o1.data[0] + o1.data[1] + o2.data[0] + o2.data[1]);"""
        gen_new = """        ymfm::ym3438::output_data o1{}, o2{};
        if (fm_active[0]) audio->ym1.generate(&o1, 1);
        if (fm_active[1]) audio->ym2.generate(&o2, 1);
        int32_t ymv = (o1.data[0] + o1.data[1] + o2.data[0] + o2.data[1]);"""
        if sound_text.count(gen_anchor) != 1:
            raise RuntimeError("Cannot install silent-audio skip: YM sample generation anchor changed.")
        sound_text = sound_text.replace(gen_anchor, gen_new, 1)

        rf_gen_anchor = """        while (audio->rf_frac >= 384) {
            audio->rf_frac -= 384;
            rf_generate(audio);
        }"""
        rf_gen_new = """        while (audio->rf_frac >= 384) {
            audio->rf_frac -= 384;
            if (pcm_active) rf_generate(audio);
            else audio->rf_l = audio->rf_r = 0;
        }"""
        if sound_text.count(rf_gen_anchor) != 1:
            raise RuntimeError("Cannot install silent-audio skip: RF sample-generation anchor changed.")
        sound_text = sound_text.replace(rf_gen_anchor, rf_gen_new, 1)

        sound_source.write_text(sound_text, encoding="utf-8", newline="\n")
        verified_sound = sound_source.read_text(encoding="utf-8")
    if ("LINDELANI_SILENT_AUDIO_SKIP_V1" not in verified_sound
            or "audio->i1.tick(144);" not in verified_sound
            or "!fm_active[0] && !fm_active[1] && !pcm_active" not in verified_sound
            or "if (fm_active[0]) audio->ym1.generate" not in verified_sound
            or "if (pcm_active) rf_generate(audio);" not in verified_sound):
        raise RuntimeError("Silent-audio fast path verification failed after writing sound.cpp.")
    print("VERIFIED: silent audio skips FM/PCM synthesis while preserving Z80 and YM timer progress.")

    # The sound scheduler owns YM IRQ delivery. Avoid running the full Z80
    # interrupt arbiter after every instruction when no interrupt is pending:
    # z80_step_no_interrupts() still applies the EI one-instruction delay, while
    # the full step is retained for pending NMI/accepted maskable interrupts.
    if "LINDELANI_Z80_SCHEDULER_IRQ_FASTPATH_V1" not in verified_sound:
        step_anchor = """        z80_step(&audio->cpu);
        if (trace_jr) {
            if (audio->cpu.pc == jr_target) g_z80_jr_taken++;
            else g_z80_jr_not_taken++;
        }
        z80_steps++;"""
        step_replacement = """        /* LINDELANI_Z80_SCHEDULER_IRQ_FASTPATH_V1 */
        if (audio->cpu.nmi_pending ||
            (audio->cpu.int_pending && audio->cpu.iff1)) {
            z80_step(&audio->cpu);
        } else {
            (void)z80_step_no_interrupts(&audio->cpu);
        }
        if (trace_jr) {
            if (audio->cpu.pc == jr_target) g_z80_jr_taken++;
            else g_z80_jr_not_taken++;
        }
        z80_steps++;"""
        if sound_text.count(step_anchor) != 1:
            raise RuntimeError("Cannot install Z80 scheduler fast path: combined hotspot/scheduler anchor changed.")
        sound_text = sound_text.replace(step_anchor, step_replacement, 1)
        sound_source.write_text(sound_text, encoding="utf-8", newline="\n")
        verified_sound = sound_source.read_text(encoding="utf-8")
    if ("LINDELANI_Z80_SCHEDULER_IRQ_FASTPATH_V1" not in verified_sound
            or "(void)z80_step_no_interrupts(&audio->cpu);" not in verified_sound
            or "audio->cpu.nmi_pending ||" not in verified_sound
            or "LINDELANI_YM1_TIMER_A_POLL_FASTPATH_V1" not in verified_sound
            or "audio->cpu.cyc += iterations * 34ul;" not in verified_sound
            or "g_z80_jr_taken += (unsigned int)iterations;" not in verified_sound):
        raise RuntimeError("Z80 scheduler fast-path verification failed.")
    print("VERIFIED: Z80 interrupt arbitration is skipped on ordinary instructions.")

    # Capture the YM1 Timer-A polling state without changing emulation timing.
    if "LINDELANI_YM1_TIMER_TRACE_V1" not in verified_sound:
        state_anchor = """    int64_t z80_remaining = 0;"""
        state_new = """    int64_t z80_remaining = 0;

    /* LINDELANI_YM1_TIMER_TRACE_V1 */
    uint8_t diag_ym1_timer_a_hi = 0, diag_ym1_timer_a_lo = 0, diag_ym1_timer_ctrl = 0;
    uint8_t diag_ym1_status = 0, diag_ym1_prev_bit = 0;
    bool diag_ym1_have_prev = false;
    unsigned int diag_ym1_reads = 0, diag_ym1_low = 0, diag_ym1_high = 0;
    unsigned int diag_ym1_transitions = 0, diag_ym1_last_delta = 0;
    unsigned int diag_ym1_last_transition_cycle = 0;"""
        if sound_text.count(state_anchor) != 1:
            raise RuntimeError("Cannot install YM1 timer trace: audio-state anchor changed.")
        sound_text = sound_text.replace(state_anchor, state_new, 1)
        read_anchor = """    case 0x80: return a->ym1.read(port & 3);"""
        read_new = """    case 0x80: {
        uint8_t status = a->ym1.read(port & 3);
        if ((port & 3u) == 0u) {
            unsigned int bit = status & 1u;
            a->diag_ym1_status = status;
            a->diag_ym1_reads++;
            if (bit) a->diag_ym1_high++; else a->diag_ym1_low++;
            if (!a->diag_ym1_have_prev || bit != a->diag_ym1_prev_bit) {
                if (a->diag_ym1_have_prev) {
                    a->diag_ym1_last_delta =
                        (unsigned int)(a->cpu.cyc - a->diag_ym1_last_transition_cycle);
                    a->diag_ym1_transitions++;
                }
                a->diag_ym1_prev_bit = (uint8_t)bit;
                a->diag_ym1_last_transition_cycle = a->cpu.cyc;
                a->diag_ym1_have_prev = true;
            }
        }
        return status;
    }"""
        if sound_text.count(read_anchor) != 1:
            raise RuntimeError("Cannot install YM1 timer trace: status-read anchor changed.")
        sound_text = sound_text.replace(read_anchor, read_new, 1)
        reg_anchor = """            uint8_t reg = a->ym_addr[chip][bank];
            if (bank == 0 && reg == 0x28) {"""
        reg_new = """            uint8_t reg = a->ym_addr[chip][bank];
            if (chip == 0u && bank == 0u) {
                if (reg == 0x24) a->diag_ym1_timer_a_hi = data;
                else if (reg == 0x25) a->diag_ym1_timer_a_lo = data & 3u;
                else if (reg == 0x27) a->diag_ym1_timer_ctrl = data;
            }
            if (bank == 0 && reg == 0x28) {"""
        if sound_text.count(reg_anchor) != 1:
            raise RuntimeError("Cannot install YM1 timer trace: register-write anchor changed.")
        sound_text = sound_text.replace(reg_anchor, reg_new, 1)
        snapshot_anchor = """static uint8_t rf_mem_read(s18_audio *a, uint16_t addr);"""
        snapshot_new = snapshot_anchor + """

extern "C" void s18_audio_timer_snapshot(unsigned int *timer_value,
                                           unsigned int *control,
                                           unsigned int *status,
                                           unsigned int *timer_remaining,
                                           unsigned int *reads,
                                           unsigned int *low_reads,
                                           unsigned int *high_reads,
                                           unsigned int *transitions,
                                           unsigned int *transition_delta)
{
    s18_audio *a = g_audio;
    if (!a) {
        if (timer_value) *timer_value = 0;
        if (control) *control = 0;
        if (status) *status = 0;
        if (timer_remaining) *timer_remaining = 0xffffffffu;
        if (reads) *reads = 0;
        if (low_reads) *low_reads = 0;
        if (high_reads) *high_reads = 0;
        if (transitions) *transitions = 0;
        if (transition_delta) *transition_delta = 0;
        return;
    }
    if (timer_value) *timer_value =
        ((((unsigned int)a->diag_ym1_timer_a_hi << 2) | a->diag_ym1_timer_a_lo) & 0x3ffu);
    if (control) *control = a->diag_ym1_timer_ctrl;
    if (status) *status = a->diag_ym1_status;
    if (timer_remaining) *timer_remaining = (unsigned int)a->i1.timer[0];
    if (reads) *reads = a->diag_ym1_reads;
    if (low_reads) *low_reads = a->diag_ym1_low;
    if (high_reads) *high_reads = a->diag_ym1_high;
    if (transitions) *transitions = a->diag_ym1_transitions;
    if (transition_delta) *transition_delta = a->diag_ym1_last_delta;
    a->diag_ym1_reads = a->diag_ym1_low = a->diag_ym1_high = 0;
    a->diag_ym1_transitions = a->diag_ym1_last_delta = 0;
}"""
        if sound_text.count(snapshot_anchor) != 1:
            raise RuntimeError("Cannot install YM1 timer trace: snapshot insertion anchor changed.")
        sound_text = sound_text.replace(snapshot_anchor, snapshot_new, 1)
        sound_source.write_text(sound_text, encoding="utf-8", newline="\n")
        verified_sound = sound_source.read_text(encoding="utf-8")
    if ("LINDELANI_YM1_TIMER_TRACE_V1" not in verified_sound
            or "a->ym1.read(port & 3)" not in verified_sound
            or "a->i1.timer[0]" not in verified_sound
            or "diag_ym1_timer_ctrl = data" not in verified_sound
            or "diag_ym1_last_delta" not in verified_sound):
        raise RuntimeError("YM1 Timer-A trace verification failed after writing sound.cpp.")
    print("VERIFIED: YM1 Timer-A register writes, status transitions and timer countdown are traced without changing emulation.")

    # The parity LUT was benchmarked and did not materially reduce Z80 time.
    # Restore the pinned public interpreter so the next test isolates the
    # scheduler-owned interrupt fast path rather than stacking a neutral patch.
    z80_source = source_dir / "third_party" / "z80.c"
    z80_url = (
        "https://raw.githubusercontent.com/sergiomanzur/MoonDancer/"
        "edcb1d4a3da8756f5899f7050578bfe8d191c82d/third_party/z80.c"
    )
    z80_request = urllib.request.Request(
        z80_url, headers={"User-Agent": "n1-lindelani-windows-builder"}
    )
    with urllib.request.urlopen(z80_request, timeout=30) as response:
        z80_text = response.read().decode("utf-8")
    if ("static void execute_next(z80* const z)" not in z80_text
            or "void z80_step(z80* const z)" not in z80_text
            or "bool z80_step_no_interrupts(z80* const z)" not in z80_text):
        raise RuntimeError("Pinned public Z80 interpreter failed its required-symbol check.")
    z80_source.write_text(z80_text, encoding="utf-8", newline="\n")
    verified_z80 = z80_source.read_text(encoding="utf-8")
    if "LINDELANI_Z80_PARITY_LUT_V1" in verified_z80:
        raise RuntimeError("Neutral Z80 parity experiment was not removed.")
    print("VERIFIED: pinned public Z80 interpreter restored; parity experiment removed.")

    # Fast-path ordinary Z80 memory reads/writes through page pointers. The
    # sound ROM and RAM occupy stable direct-mapped ranges; the RF5C68 window
    # remains on callbacks because it contains registers and banked PCM RAM.
    z80_header = source_dir / "third_party" / "z80.h"
    header_text = z80_header.read_text(encoding="utf-8")
    if "LINDELANI_Z80_PAGE_MAP_V1" not in header_text:
        header_anchor = """  void* userdata;

  unsigned long cyc;"""
        header_replacement = """  void* userdata;

  /* LINDELANI_Z80_PAGE_MAP_V1 */
  uint8_t *read_pages[256];
  uint8_t *write_pages[256];

  unsigned long cyc;"""
        if header_text.count(header_anchor) != 1:
            raise RuntimeError("Cannot install Z80 page map: public struct anchor changed.")
        header_text = header_text.replace(header_anchor, header_replacement, 1)
        z80_header.write_text(header_text, encoding="utf-8", newline="\n")
    verified_header = z80_header.read_text(encoding="utf-8")
    if ("LINDELANI_Z80_PAGE_MAP_V1" not in verified_header
            or "uint8_t *read_pages[256];" not in verified_header
            or "uint8_t *write_pages[256];" not in verified_header):
        raise RuntimeError("Z80 page-map header verification failed.")

    if "LINDELANI_Z80_PAGE_MAP_V1" not in verified_z80:
        rb_anchor = """static inline uint8_t rb(z80* const z, uint16_t addr) {
  return z->read_byte(z->userdata, addr);
}"""
        rb_replacement = """static inline uint8_t rb(z80* const z, uint16_t addr) {
  uint8_t *page = z->read_pages[addr >> 8];
  return page ? page[addr & 0xFF] : z->read_byte(z->userdata, addr);
}"""
        wb_anchor = """static inline void wb(z80* const z, uint16_t addr, uint8_t val) {
  z->write_byte(z->userdata, addr, val);
}"""
        wb_replacement = """static inline void wb(z80* const z, uint16_t addr, uint8_t val) {
  uint8_t *page = z->write_pages[addr >> 8];
  if (page) page[addr & 0xFF] = val;
  else z->write_byte(z->userdata, addr, val);
}"""
        if verified_z80.count(rb_anchor) != 1 or verified_z80.count(wb_anchor) != 1:
            raise RuntimeError("Cannot install Z80 page map: memory helper anchors changed.")
        verified_z80 = verified_z80.replace(rb_anchor, rb_replacement, 1)
        verified_z80 = verified_z80.replace(wb_anchor, wb_replacement, 1)
        init_anchor = """void z80_init(z80* const z) {
  z->read_byte = NULL;"""
        init_replacement = """void z80_init(z80* const z) {
  /* LINDELANI_Z80_PAGE_MAP_V1 */
  for (unsigned page = 0; page < 256; page++) {
    z->read_pages[page] = NULL;
    z->write_pages[page] = NULL;
  }
  z->read_byte = NULL;"""
        if verified_z80.count(init_anchor) != 1:
            raise RuntimeError("Cannot install Z80 page map: initialisation anchor changed.")
        verified_z80 = verified_z80.replace(init_anchor, init_replacement, 1)
        z80_source.write_text(verified_z80, encoding="utf-8", newline="\n")
    verified_z80 = z80_source.read_text(encoding="utf-8")
    if ("LINDELANI_Z80_PAGE_MAP_V1" not in verified_z80
            or "z->read_pages[addr >> 8]" not in verified_z80
            or "z->write_pages[addr >> 8]" not in verified_z80):
        raise RuntimeError("Z80 page-map interpreter verification failed.")

    # Route 16-bit memory operations through the same page-map helpers.
    # Upstream rw/ww bypass rb/wb and were still using callbacks twice per word.
    if "LINDELANI_Z80_WORD_PAGE_MAP_V1" not in verified_z80:
        rw_anchor = """static inline uint16_t rw(z80* const z, uint16_t addr) {
  return (z->read_byte(z->userdata, addr + 1) << 8) |
         z->read_byte(z->userdata, addr);
}"""
        rw_replacement = """/* LINDELANI_Z80_WORD_PAGE_MAP_V1 */
static inline uint16_t rw(z80* const z, uint16_t addr) {
  return ((uint16_t)rb(z, (uint16_t)(addr + 1u)) << 8) |
         rb(z, addr);
}"""
        ww_anchor = """static inline void ww(z80* const z, uint16_t addr, uint16_t val) {
  z->write_byte(z->userdata, addr, val & 0xFF);
  z->write_byte(z->userdata, addr + 1, val >> 8);
}"""
        ww_replacement = """static inline void ww(z80* const z, uint16_t addr, uint16_t val) {
  wb(z, addr, val & 0xFF);
  wb(z, (uint16_t)(addr + 1u), val >> 8);
}"""
        if verified_z80.count(rw_anchor) != 1 or verified_z80.count(ww_anchor) != 1:
            raise RuntimeError("Cannot install Z80 word page map: rw/ww anchors changed.")
        verified_z80 = verified_z80.replace(rw_anchor, rw_replacement, 1)
        verified_z80 = verified_z80.replace(ww_anchor, ww_replacement, 1)
        z80_source.write_text(verified_z80, encoding="utf-8", newline="\n")
    verified_z80 = z80_source.read_text(encoding="utf-8")
    if ("LINDELANI_Z80_WORD_PAGE_MAP_V1" not in verified_z80
            or "rb(z, (uint16_t)(addr + 1u))" not in verified_z80
            or "wb(z, (uint16_t)(addr + 1u)" not in verified_z80):
        raise RuntimeError("Z80 word page-map verification failed.")
    print("VERIFIED: 16-bit Z80 memory reads and writes also use direct page pointers.")

    if "LINDELANI_Z80_PAGE_MAP_V1" not in verified_sound:
        map_anchor = """static void rf_reg_write(s18_audio *a, unsigned offset, uint8_t data);
static uint8_t rf_mem_read(s18_audio *a, uint16_t addr);"""
        map_replacement = """static void rf_reg_write(s18_audio *a, unsigned offset, uint8_t data);
static uint8_t rf_mem_read(s18_audio *a, uint16_t addr);
/* LINDELANI_Z80_PAGE_MAP_V1 */
static void z80_map_bank(s18_audio *a)
{
    for (unsigned page = 0; page < 0x20; page++) {
        unsigned offset = (((unsigned)a->bank * 0x2000u) + page * 0x100u)
                          & (SOUND_ROM_SIZE - 1u);
        a->cpu.read_pages[0xA0u + page] = a->rom + offset;
    }
}
static void z80_map_memory(s18_audio *a)
{
    for (unsigned page = 0; page < 0xA0; page++)
        a->cpu.read_pages[page] = a->rom + page * 0x100u;
    z80_map_bank(a);
    for (unsigned page = 0xE0; page < 0x100; page++) {
        uint8_t *ram_page = a->ram + (page - 0xE0u) * 0x100u;
        a->cpu.read_pages[page] = ram_page;
        a->cpu.write_pages[page] = ram_page;
    }
}"""
        if verified_sound.count(map_anchor) != 1:
            raise RuntimeError("Cannot install Z80 page map: sound memory-map anchor changed.")
        verified_sound = verified_sound.replace(map_anchor, map_replacement, 1)
        bank_anchor = """    case 0xA0: a->bank = data; break;"""
        bank_replacement = """    case 0xA0:
        a->bank = data;
        z80_map_bank(a);
        break;"""
        if verified_sound.count(bank_anchor) != 1:
            raise RuntimeError("Cannot install Z80 page map: bank-switch anchor changed.")
        verified_sound = verified_sound.replace(bank_anchor, bank_replacement, 1)
        setup_anchor = """    a->cpu.userdata = a;
    a->ym1.reset();"""
        setup_replacement = """    a->cpu.userdata = a;
    z80_map_memory(a);
    a->ym1.reset();"""
        if verified_sound.count(setup_anchor) != 1:
            raise RuntimeError("Cannot install Z80 page map: CPU setup anchor changed.")
        verified_sound = verified_sound.replace(setup_anchor, setup_replacement, 1)
        sound_source.write_text(verified_sound, encoding="utf-8", newline="\n")
    verified_sound = sound_source.read_text(encoding="utf-8")
    if ("LINDELANI_Z80_PAGE_MAP_V1" not in verified_sound
            or "z80_map_memory(a);" not in verified_sound
            or "z80_map_bank(a);" not in verified_sound):
        raise RuntimeError("Z80 page-map sound integration verification failed.")
    print("VERIFIED: Z80 ROM/RAM reads and RAM writes use direct page pointers.")

    if ("g_audio_fast_returns++;" not in verified_sound
            or "g_audio_sample_path_calls++;" not in verified_sound
            or "g_audio_samples_total += (unsigned int)samples;" not in verified_sound):
        raise RuntimeError("Audio path diagnostic counters are missing from sound.cpp.")
    print("VERIFIED: audio fast-return, sample-path and generated-sample counters installed.")

    # Restore the pinned public 8051 core, retain the low-risk stopped-timer
    # fast path, and sample actual instruction dispatches. Sampling one in 32
    # executed instructions keeps diagnostic overhead low while exposing hot PCs.
    mcu_core_source = source_dir / "third_party" / "emu8051" / "core.c"
    mcu_core_url = (
        "https://raw.githubusercontent.com/sergiomanzur/MoonDancer/"
        "edcb1d4a3da8756f5899f7050578bfe8d191c82/third_party/emu8051/core.c"
    )
    print("Restoring pinned public 8051 core before installing instruction hotspot sampling...")
    mcu_core_request = urllib.request.Request(
        mcu_core_url, headers={"User-Agent": "n1-lindelani-windows-builder"}
    )
    with urllib.request.urlopen(mcu_core_request, timeout=30) as response:
        mcu_core_text = response.read().decode("utf-8")

    include_anchor = '#include "emu8051.h"\n'
    profile_globals = """#include <stdint.h>

    /* LINDELANI_8051_HOTSPOT_PROFILE_V1: sampled instruction PCs/opcodes. */
    static uint32_t g_8051_profile_divider;
    static uint32_t g_8051_pc_samples[4096];
    static uint32_t g_8051_opcode_samples[256];
    static uint8_t g_8051_hot_bit_address;
    static uint8_t g_8051_hot_relative;
    static uint16_t g_8051_flag_change_pc;
    static uint8_t g_8051_flag_before, g_8051_flag_after;
    static uint32_t g_8051_flag_change_count;
    static uint16_t g_8051_flag_set_pc, g_8051_flag_clear_pc;
    static uint32_t g_8051_flag_set_count, g_8051_flag_clear_count;
    /* LINDELANI_8051_IRQ_TRACE_V1 */
    static uint16_t g_8051_irq_from, g_8051_irq_vector;
    static uint8_t g_8051_irq_priority;
    static uint32_t g_8051_irq_count;
    static uint32_t g_8051_irq_pc_samples[4096];
    static uint8_t g_8051_irq_trace_active;
    void em8051_irq_pc_snapshot(unsigned int *pcs, unsigned int *counts)
    {
        unsigned int i, j;
        for (i = 0; i < 3; ++i) pcs[i] = counts[i] = 0;
        for (i = 0; i < 4096; ++i) {
            uint32_t n = g_8051_irq_pc_samples[i];
            for (j = 0; j < 3; ++j) if (n > counts[j]) {
                unsigned int k;
                for (k = 2; k > j; --k) { pcs[k] = pcs[k-1]; counts[k] = counts[k-1]; }
                pcs[j] = i; counts[j] = n; break;
            }
        }
        memset(g_8051_irq_pc_samples, 0, sizeof(g_8051_irq_pc_samples));
    }
    void em8051_irq_snapshot(unsigned int *from, unsigned int *vector,
                             unsigned int *priority, unsigned int *count)
    {
        if (from) *from = g_8051_irq_from;
        if (vector) *vector = g_8051_irq_vector;
        if (priority) *priority = g_8051_irq_priority;
        if (count) *count = g_8051_irq_count;
    }

    void em8051_profile_snapshot(unsigned int *pcs, unsigned int *pc_counts,
                                 unsigned int *ops, unsigned int *op_counts,
                                 unsigned int *hot_bit_address, unsigned int *hot_relative,
                                 unsigned int *flag_change_pc, unsigned int *flag_before,
                                 unsigned int *flag_after, unsigned int *flag_change_count,
                                 unsigned int *flag_set_pc, unsigned int *flag_set_count,
                                 unsigned int *flag_clear_pc, unsigned int *flag_clear_count)
    {
        unsigned int i, j;
        for (i = 0; i < 3; ++i) {
            pcs[i] = pc_counts[i] = 0;
            ops[i] = op_counts[i] = 0;
        }
        if (hot_bit_address) *hot_bit_address = g_8051_hot_bit_address;
        if (hot_relative) *hot_relative = g_8051_hot_relative;
        if (flag_change_pc) *flag_change_pc = g_8051_flag_change_pc;
        if (flag_before) *flag_before = g_8051_flag_before;
        if (flag_after) *flag_after = g_8051_flag_after;
        if (flag_change_count) *flag_change_count = g_8051_flag_change_count;
        if (flag_set_pc) *flag_set_pc = g_8051_flag_set_pc;
        if (flag_set_count) *flag_set_count = g_8051_flag_set_count;
        if (flag_clear_pc) *flag_clear_pc = g_8051_flag_clear_pc;
        if (flag_clear_count) *flag_clear_count = g_8051_flag_clear_count;
        for (i = 0; i < 4096; ++i) {
            uint32_t count = g_8051_pc_samples[i];
            for (j = 0; j < 3; ++j) {
                if (count > pc_counts[j]) {
                    unsigned int k;
                    for (k = 2; k > j; --k) {
                        pcs[k] = pcs[k - 1];
                        pc_counts[k] = pc_counts[k - 1];
                    }
                    pcs[j] = i;
                    pc_counts[j] = count;
                    break;
                }
            }
        }
        for (i = 0; i < 256; ++i) {
            uint32_t count = g_8051_opcode_samples[i];
            for (j = 0; j < 3; ++j) {
                if (count > op_counts[j]) {
                    unsigned int k;
                    for (k = 2; k > j; --k) {
                        ops[k] = ops[k - 1];
                        op_counts[k] = op_counts[k - 1];
                    }
                    ops[j] = i;
                    op_counts[j] = count;
                    break;
                }
            }
        }
        memset(g_8051_pc_samples, 0, sizeof(g_8051_pc_samples));
        memset(g_8051_opcode_samples, 0, sizeof(g_8051_opcode_samples));
    }

    """
    if mcu_core_text.count(include_anchor) != 1:
        raise RuntimeError("Cannot install 8051 hotspot profiler: include anchor changed.")
    mcu_core_text = mcu_core_text.replace(
        include_anchor, include_anchor + profile_globals, 1
    )

    irq_anchor = "    // some interrupt occurs; perform LCALL\n";
    irq_replacement = irq_anchor + """    /* LINDELANI_8051_IRQ_TRACE_V1 */
        g_8051_irq_from = aCPU->mPC;
        g_8051_irq_vector = (uint16_t)dest_ip;
        g_8051_irq_priority = hi ? 1u : 0u;
        g_8051_irq_count++;
        if (dest_ip == 0x003u) g_8051_irq_trace_active = 1;

    """
    if mcu_core_text.count(irq_anchor) != 1:
        raise RuntimeError("Cannot install 8051 IRQ trace: interrupt entry anchor changed.")
    mcu_core_text = mcu_core_text.replace(irq_anchor, irq_replacement, 1)

    timer_anchor = "static void timer_tick(struct em8051 *aCPU)\n{\n"
    timer_replacement = timer_anchor + """    /* LINDELANI_8051_TIMER_IDLE_FASTPATH_V1 */
        if (!(aCPU->mSFR[REG_TCON] & (TCONMASK_TR0 | TCONMASK_TR1)))
            return;

    """
    if mcu_core_text.count(timer_anchor) != 1:
        raise RuntimeError("Cannot install 8051 timer fast path: timer_tick anchor changed.")
    mcu_core_text = mcu_core_text.replace(timer_anchor, timer_replacement, 1)

    instruction_anchor = """            aCPU->mTickDelay = aCPU->op[aCPU->mCodeMem[aCPU->mPC & (aCPU->mCodeMemMaxIdx)]](aCPU);"""
    instruction_replacement = """            /* LINDELANI_8051_HOTSPOT_SAMPLE_V1 */
                {
                    uint16_t profile_pc = aCPU->mPC & aCPU->mCodeMemMaxIdx;
                    uint8_t profile_opcode = aCPU->mCodeMem[profile_pc];
                    if (profile_pc == 0x016Au && profile_opcode == 0x20u) {
                        g_8051_hot_bit_address = aCPU->mCodeMem[(profile_pc + 1u) & aCPU->mCodeMemMaxIdx];
                        g_8051_hot_relative = aCPU->mCodeMem[(profile_pc + 2u) & aCPU->mCodeMemMaxIdx];
                    }
                    {
                        uint8_t flag_before = aCPU->mLowerData[0x20];
                        aCPU->mTickDelay = aCPU->op[profile_opcode](aCPU);
                        if (aCPU->mLowerData[0x20] != flag_before) {
                            uint8_t flag_after = aCPU->mLowerData[0x20];
                            g_8051_flag_change_pc = profile_pc;
                            g_8051_flag_before = flag_before;
                            g_8051_flag_after = flag_after;
                            g_8051_flag_change_count++;
                            if (!(flag_before & 0x01u) && (flag_after & 0x01u)) {
                                g_8051_flag_set_pc = profile_pc;
                                g_8051_flag_set_count++;
                            } else if ((flag_before & 0x01u) && !(flag_after & 0x01u)) {
                                g_8051_flag_clear_pc = profile_pc;
                                g_8051_flag_clear_count++;
                            }
                        }
                    }
                    if (g_8051_irq_trace_active && profile_pc < 4096u)
                        g_8051_irq_pc_samples[profile_pc]++;
                    if (g_8051_irq_trace_active && profile_opcode == 0x32u)
                        g_8051_irq_trace_active = 0;
                    if ((++g_8051_profile_divider & 31u) == 0) {
                        if (profile_pc < 4096u)
                            g_8051_pc_samples[profile_pc]++;
                        g_8051_opcode_samples[profile_opcode]++;
                    }
                }"""
    if mcu_core_text.count(instruction_anchor) != 1:
        raise RuntimeError("Cannot install 8051 hotspot sampling: instruction dispatch anchor changed.")
    mcu_core_text = mcu_core_text.replace(instruction_anchor, instruction_replacement, 1)
    if ("LINDELANI_8051_HOTSPOT_PROFILE_V1" not in mcu_core_text
            or "LINDELANI_8051_HOTSPOT_SAMPLE_V1" not in mcu_core_text
            or "LINDELANI_8051_TIMER_IDLE_FASTPATH_V1" not in mcu_core_text
            or "em8051_profile_snapshot(" not in mcu_core_text):
        raise RuntimeError("8051 hotspot profiler verification failed.")
    mcu_core_source.write_text(mcu_core_text, encoding="utf-8", newline="\n")
    verified_mcu_core = mcu_core_source.read_text(encoding="utf-8")
    if ("LINDELANI_8051_HOTSPOT_SAMPLE_V1" not in verified_mcu_core
            or "g_8051_opcode_samples[profile_opcode]++;" not in verified_mcu_core):
        raise RuntimeError("8051 instruction sample hook was not written successfully.")
    print("VERIFIED: sampled 8051 instruction PCs and opcodes are available for the on-screen profiler.")

    # Restore the exact pinned public MCU scheduler. The previous custom
    # instruction runner was neutral/slightly slower in the user's benchmark;
    # keep the canonical per-machine-cycle scheduling for this diagnostic build.
    mcu_source = source_dir / "src" / "mcu.c"
    mcu_url = (
        "https://raw.githubusercontent.com/sergiomanzur/MoonDancer/"
        "edcb1d4a3da8756f5899f7050578bfe8d191c82/src/mcu.c"
    )
    print("Restoring the pinned upstream 8051 MCU scheduler...")
    mcu_request = urllib.request.Request(
        mcu_url, headers={"User-Agent": "n1-lindelani-windows-builder"}
    )
    with urllib.request.urlopen(mcu_request, timeout=30) as response:
        mcu_text = response.read().decode("utf-8")
    if "tick(&mcu->cpu);" not in mcu_text or "for (int i = 0; i < ticks; i++)" not in mcu_text:
        raise RuntimeError("Pinned upstream 8051 MCU scheduler failed verification.")
    poll_fastpath = """
/* LINDELANI_8051_POLL_FASTFORWARD_V1 */
static unsigned int g_mcu_poll_fast_ticks;
static unsigned int g_mcu_poll_fast_calls;
void s18_mcu_poll_fast_snapshot(unsigned int *ticks, unsigned int *calls)
{
    if (ticks) *ticks = g_mcu_poll_fast_ticks;
    if (calls) *calls = g_mcu_poll_fast_calls;
    g_mcu_poll_fast_ticks = 0;
    g_mcu_poll_fast_calls = 0;
}
static int mcu_poll_fastforwardable(s18_mcu_t *mcu)
{
    struct em8051 *cpu = &mcu->cpu;
    unsigned int pc = cpu->mPC & cpu->mCodeMemMaxIdx;
    uint8_t tcon = cpu->mSFR[REG_TCON];
    if (pc != 0x016Au || cpu->mTickDelay != 1u) return 0;
    if (cpu->mCodeMem[pc] != 0x20u ||
        cpu->mCodeMem[(pc + 1u) & cpu->mCodeMemMaxIdx] != 0x00u ||
        cpu->mCodeMem[(pc + 2u) & cpu->mCodeMemMaxIdx] != 0xFDu) return 0;
    if (!(cpu->mLowerData[0x20] & 0x01u)) return 0;
    if (cpu->mInterruptActive || cpu->serial_interrupt_trigger) return 0;
    if (cpu->mSFR[REG_PCON] & 0x03u) return 0;
    if (tcon & (TCONMASK_TR0 | TCONMASK_TR1 | TCONMASK_IE0 |
                TCONMASK_IE1 | TCONMASK_TF0 | TCONMASK_TF1)) return 0;
    if (mcu->int0_pending || mcu->int1_pending) return 0;
    return 1;
}
"""
    if "LINDELANI_8051_POLL_FASTFORWARD_V1" in mcu_text:
        raise RuntimeError("8051 polling fast-forward patch was unexpectedly already present.")
    mcu_text = mcu_text.replace(
        "static s18_mcu_t *g_mcu;\n",
        "static s18_mcu_t *g_mcu;\n" + poll_fastpath,
        1,
    )
    loop_anchor = """        tick(&mcu->cpu);"""
    loop_replacement = """        /* The firmware's verified JB 00,FD loop leaves the complete MCU
         * state unchanged on every tick. With timers and all interrupt
         * sources idle, consume the rest of this scheduler slice in one go.
         * External INT0/INT1 are latched between s18_mcu_run() calls, so the
         * next call will take the normal path as soon as one is pending. */
        if (mcu_poll_fastforwardable(mcu)) {
            g_mcu_poll_fast_ticks += (unsigned int)(ticks - i);
            g_mcu_poll_fast_calls++;
            break;
        }
        tick(&mcu->cpu);"""
    if mcu_text.count(loop_anchor) != 1:
        raise RuntimeError("Cannot install 8051 polling fast-forward: tick loop anchor changed.")
    mcu_text = mcu_text.replace(loop_anchor, loop_replacement, 1)
    if ("LINDELANI_8051_POLL_FASTFORWARD_V1" not in mcu_text
            or "mcu_poll_fastforwardable(mcu)" not in mcu_text
            or "g_mcu_poll_fast_ticks += (unsigned int)(ticks - i);" not in mcu_text):
        raise RuntimeError("8051 polling fast-forward verification failed.")
    mcu_source.write_text(mcu_text, encoding="utf-8", newline="\n")
    print("VERIFIED: exact idle JB polling loop can fast-forward only while all interrupts/timers are inactive.")

    # Always start from the exact pinned, public CPU glue so profiling cannot
    # silently miss because a stale/modified local file has different anchors.
    # This replaces only m68k_glue.c; generated_game.c and all ROM-derived
    # material remain untouched.
    glue = source_dir / "src" / "m68k_glue.c"
    url = (
        "https://raw.githubusercontent.com/sergiomanzur/MoonDancer/"
        "edcb1d4a3da8756f5899f7050578bfe8d191c82d/src/m68k_glue.c"
    )
    print("Restoring the pinned public m68k_glue.c before installing the profiler...")
    request = urllib.request.Request(url, headers={"User-Agent": "n1-lindelani-windows-builder"})
    with urllib.request.urlopen(request, timeout=30) as response:
        glue_text = response.read().decode("utf-8")
    required_definitions = (
        "void mw_m68k_init(", "void mw_m68k_reset(",
        "void mw_m68k_run(", "int64_t mw68k_time(",
        "uint32_t mw68k_current_pc(",
    )
    if not all(symbol in glue_text for symbol in required_definitions):
        raise RuntimeError("Pinned upstream m68k_glue.c failed its required-symbol check.")

    # Apply each patch once and assert its unique anchor. Any drift is fatal:
    # never produce another apparently successful but unprofiled BIN.
    patches = [
        (
            "static int64_t g_cpu_time;\n",
            """static int64_t g_cpu_time;

/* LINDELANI_RUNTIME_PROFILE_V2: ROM-independent CPU-path diagnostics. */
extern void naomi_perf_update(unsigned int enabled, unsigned int blocks,
                              unsigned long long compiled_cycles,
                              unsigned long long fallback_cycles,
                              unsigned int compiled_calls,
                              unsigned int fallback_calls,
                              unsigned int last_miss_pc);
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
    naomi_perf_update(g_use_recomp ? 1u : 0u, (unsigned)mw_block_count,
                      (unsigned long long)g_profile_compiled_cycles,
                      (unsigned long long)g_profile_fallback_cycles,
                      (unsigned)g_profile_compiled_calls,
                      (unsigned)g_profile_fallback_calls,
                      (unsigned)g_profile_last_miss_pc);
    fprintf(stderr,
            "LINDELANI PERF: compiled=%llu cycles (%u%%), interpreter=%llu cycles, "
            "compiled_calls=%llu fallback_calls=%llu last_miss=%06X blocks=%u\\n",
            (unsigned long long)g_profile_compiled_cycles, pct,
            (unsigned long long)g_profile_fallback_cycles,
            (unsigned long long)g_profile_compiled_calls,
            (unsigned long long)g_profile_fallback_calls,
            (unsigned)g_profile_last_miss_pc, (unsigned)mw_block_count);
    fflush(stderr);
}
"""
        ),
        (
            '        g_use_recomp = (!no && mw_block_count > 0) ? 1 : 0;\n',
            '''        g_use_recomp = (!no && mw_block_count > 0) ? 1 : 0;
        fprintf(stderr, "LINDELANI PERF: recompiler=%s blocks=%u\\n",
                g_use_recomp ? "enabled" : "disabled", (unsigned)mw_block_count);
        fflush(stderr);
        naomi_perf_update(g_use_recomp ? 1u : 0u, (unsigned)mw_block_count,
                          0ull, 0ull, 0u, 0u, 0u);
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
            '        g_cpu_time += spent;\n        remaining -= spent;\n',
            '''        g_cpu_time += spent;
        g_profile_compiled_cycles += (uint64_t)spent;
        g_profile_report_cycles += (uint64_t)spent;
        remaining -= spent;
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
            '            mw68k_from_musashi(&g_rec);\n            return;\n',
            '''            mw68k_from_musashi(&g_rec);
            profile_report();
            return;
'''
        ),
        (
            '    mw68k_to_musashi(&g_rec);\n}\n',
            '''    mw68k_to_musashi(&g_rec);
    profile_report();
}
'''
        ),
    ]
    for anchor, injected in patches:
        count = glue_text.count(anchor)
        if count != 1:
            raise RuntimeError(
                "Cannot install runtime profiler safely: expected exactly one "
                f"pinned-source anchor, found {count}: {anchor[:100]!r}"
            )
        glue_text = glue_text.replace(anchor, injected, 1)


    # Split the emulated 68000 work from the 8751 MCU and sound-board work.
    # gettimeofday is sampled around each component; results are summed over
    # the two CPU slices in one frame and then reset.
    if "LINDELANI_CPU_PHASE_PROFILE_V1" not in glue_text:
        include_anchor = '#include <string.h>\n'
        if glue_text.count(include_anchor) != 1:
            raise RuntimeError("Cannot install CPU phase profiler: include anchor changed.")
        glue_text = glue_text.replace(include_anchor, include_anchor + '#include <sys/time.h>\n', 1)
        state_anchor = "static int64_t g_cpu_time;\n"
        state_new = state_anchor + """/* LINDELANI_CPU_PHASE_PROFILE_V1 */
static unsigned long long g_cpu_compiled_us, g_cpu_mcu_us, g_cpu_sound_us;
static unsigned int g_cpu_phase_calls, g_cpu_sound_calls;
extern void naomi_cpu_phase_update(unsigned int compiled_us, unsigned int mcu_us, unsigned int sound_us);
extern void naomi_z80_phase_update(unsigned int elapsed_us, unsigned int steps, unsigned int total_us, unsigned int calls, unsigned int silent_samples, unsigned int fm_samples, unsigned int pcm_samples);
extern void naomi_z80_hotspots_update(unsigned int *pcs, unsigned int *ops, unsigned int *counts, unsigned int jr_taken, unsigned int jr_not_taken, unsigned int jr_target, unsigned int jr_disp, unsigned int *context, unsigned int context_valid);
extern void s18_audio_context_snapshot(unsigned int *bytes, unsigned int *valid);
extern void s18_audio_profile_take(unsigned int *elapsed_us, unsigned int *steps, unsigned int *total_us, unsigned int *calls, unsigned int *silent_samples, unsigned int *fm_samples, unsigned int *pcm_samples, unsigned int *hot_pc, unsigned int *hot_opcode, unsigned int *hot_count, unsigned int *jr_taken, unsigned int *jr_not_taken, unsigned int *jr_target, unsigned int *jr_disp);
static unsigned long long cpu_profile_clock_us(void)
{
    struct timeval tv;
    gettimeofday(&tv, 0);
    return (unsigned long long)tv.tv_sec * 1000000ull + (unsigned long long)tv.tv_usec;
}
"""
        if glue_text.count(state_anchor) != 1:
            raise RuntimeError("Cannot install CPU phase profiler: state anchor changed.")
        glue_text = glue_text.replace(state_anchor, state_new, 1)

        # Time every MCU and audio advance, including reset-hold and stopped paths.
        mcu_call = "                s18_mcu_run(m->mcu, slice);"
        mcu_repl = """                { unsigned long long t = cpu_profile_clock_us();
                  s18_mcu_run(m->mcu, slice);
                  g_cpu_mcu_us += cpu_profile_clock_us() - t; }"""
        audio_call = "                s18_audio_run(m->audio, (slice * 8) / 10);"
        audio_repl = """                { s18_audio_run(m->audio, (slice * 8) / 10); g_cpu_sound_calls++; }"""
        if glue_text.count(mcu_call) != 3 or glue_text.count(audio_call) != 3:
            raise RuntimeError("Cannot install CPU phase profiler: reset/stopped peripheral call sites changed.")
        glue_text = glue_text.replace(mcu_call, mcu_repl)
        glue_text = glue_text.replace(audio_call, audio_repl)

        # The interpreter fallback also advances peripherals using the actual
        # number of cycles executed (ran), so include it in the same totals.
        ran_mcu = "            s18_mcu_run(m->mcu, ran);"
        ran_audio = "            s18_audio_run(m->audio, (ran * 8) / 10);"
        ran_mcu_repl = """            { unsigned long long t = cpu_profile_clock_us();
              s18_mcu_run(m->mcu, ran);
              g_cpu_mcu_us += cpu_profile_clock_us() - t; }"""
        ran_audio_repl = """            { s18_audio_run(m->audio, (ran * 8) / 10); g_cpu_sound_calls++; }"""
        if glue_text.count(ran_mcu) != 1 or glue_text.count(ran_audio) != 1:
            raise RuntimeError("Cannot install CPU phase profiler: interpreter peripheral call sites changed.")
        glue_text = glue_text.replace(ran_mcu, ran_mcu_repl, 1)
        glue_text = glue_text.replace(ran_audio, ran_audio_repl, 1)

        compiled_call = "        int ok = mw68k_run_compiled(m, &g_rec, chunk);"
        compiled_repl = """        unsigned long long cpu_t = cpu_profile_clock_us();
        int ok = mw68k_run_compiled(m, &g_rec, chunk);
        g_cpu_compiled_us += cpu_profile_clock_us() - cpu_t;"""
        if glue_text.count(compiled_call) != 1:
            raise RuntimeError("Cannot install CPU phase profiler: compiled call site changed.")
        glue_text = glue_text.replace(compiled_call, compiled_repl, 1)
        normal_mcu = "                s18_mcu_run(m->mcu, spent);"
        normal_audio = "                s18_audio_run(m->audio, (spent * 8) / 10);"
        normal_mcu_repl = """                { unsigned long long t = cpu_profile_clock_us();
                  s18_mcu_run(m->mcu, spent);
                  g_cpu_mcu_us += cpu_profile_clock_us() - t; }"""
        normal_audio_repl = """                { s18_audio_run(m->audio, (spent * 8) / 10); g_cpu_sound_calls++; }"""
        if glue_text.count(normal_mcu) != 1 or glue_text.count(normal_audio) != 1:
            raise RuntimeError("Cannot install CPU phase profiler: active peripheral call sites changed.")
        glue_text = glue_text.replace(normal_mcu, normal_mcu_repl, 1)
        glue_text = glue_text.replace(normal_audio, normal_audio_repl, 1)
        # The earlier runtime-profiler patch inserts profile_report() at
        # this exact function exit, so anchor against that already-patched form.
        finish_anchor = "    mw68k_to_musashi(&g_rec);\n    profile_report();\n}\n"
        finish_repl = """    mw68k_to_musashi(&g_rec);
    profile_report();
    if (++g_cpu_phase_calls >= 2u) {
        { unsigned int z80_us = 0, z80_steps = 0, audio_us = 0, audio_calls = 0;
          unsigned int silent_samples = 0, fm_samples = 0, pcm_samples = 0;
          unsigned int hot_pc[3] = {0}, hot_opcode[3] = {0}, hot_count[3] = {0};
          unsigned int jr_taken = 0, jr_not_taken = 0, jr_target = 0, jr_disp = 0;
          unsigned int z80_context[16] = {0}, z80_context_valid = 0;
          s18_audio_context_snapshot(z80_context, &z80_context_valid);
          s18_audio_profile_take(&z80_us, &z80_steps, &audio_us, 0,
                                 &silent_samples, &fm_samples, &pcm_samples,
                                 hot_pc, hot_opcode, hot_count,
                                 &jr_taken, &jr_not_taken, &jr_target, &jr_disp);
          naomi_z80_hotspots_update(hot_pc, hot_opcode, hot_count,
                                    jr_taken, jr_not_taken, jr_target, jr_disp,
                                    z80_context, z80_context_valid);
          audio_calls = g_cpu_sound_calls;
          naomi_cpu_phase_update((unsigned int)g_cpu_compiled_us,
                                 (unsigned int)g_cpu_mcu_us, audio_us);
          naomi_z80_phase_update(z80_us, z80_steps, audio_us, audio_calls,
                                 silent_samples, fm_samples, pcm_samples); }
        g_cpu_compiled_us = g_cpu_mcu_us = g_cpu_sound_us = 0;
        g_cpu_sound_calls = 0;
        g_cpu_phase_calls = 0;
    }
}
"""
        if glue_text.count(finish_anchor) != 1:
            raise RuntimeError("Cannot install CPU phase profiler: frame-slice completion anchor changed.")
        glue_text = glue_text.replace(finish_anchor, finish_repl, 1)
    if "LINDELANI_CPU_PHASE_PROFILE_V1" not in glue_text:
        raise RuntimeError("CPU phase profiler marker missing.")
    if "g_cpu_sound_us += cpu_profile_clock_us()" in glue_text:
        raise RuntimeError("Per-call outer audio timing was not removed; profiler overhead would remain.")
    print("VERIFIED: compiled 68000, MCU and sound-board execution are timed separately.")
    if "LINDELANI_RUNTIME_PROFILE_V2" not in glue_text:
        raise RuntimeError("Runtime profiler marker missing after instrumentation.")
    if "LINDELANI PERF: recompiler=%s" not in glue_text or "LINDELANI PERF: compiled=%llu" not in glue_text:
        raise RuntimeError("Runtime profiler output checks failed.")
    glue.write_text(glue_text, encoding="utf-8", newline="\n")
    verified = glue.read_text(encoding="utf-8")
    if "LINDELANI_RUNTIME_PROFILE_V2" not in verified:
        raise RuntimeError("Runtime profiler verification failed after writing m68k_glue.c.")
    print("VERIFIED: runtime profiler V2 installed in m68k_glue.c.")
    print("VERIFIED: recompiler state and compiled/interpreter counters will be emitted to stderr.")

    # Restore the pinned public recompiler and sample translated basic-block
    # entry points. This identifies hot game-code loops without touching the
    # ROM-derived generated_game.c or adding timing calls to every instruction.
    recomp_source = source_dir / "src" / "recomp.c"
    recomp_url = (
        "https://raw.githubusercontent.com/sergiomanzur/MoonDancer/"
        "edcb1d4a3da8756f5899f7050578bfe8d191c82d/src/recomp.c"
    )
    print("Restoring pinned public recomp.c before installing the 68000 hot-block sampler...")
    recomp_request = urllib.request.Request(
        recomp_url, headers={"User-Agent": "n1-lindelani-windows-builder"}
    )
    with urllib.request.urlopen(recomp_request, timeout=30) as response:
        recomp_text = response.read().decode("utf-8")
    if "int mw68k_run_compiled(" not in recomp_text or "while (s->cycles - start < cycles) {" not in recomp_text:
        raise RuntimeError("Pinned recomp.c failed its hot-block sampler anchors.")
    include_anchor = '#include "fd1094.h"\n'
    sampler_code = """/* LINDELANI_M68K_BLOCK_PROFILE_V6 */
volatile uint32_t mw68k_profile_instruction_pc;
/* LINDELANI_M68K_ACCEPTED_IRQ_TRACE_V1 */
static unsigned int g_mw68k_last_irq_level, g_mw68k_last_irq_vector;
static unsigned int g_mw68k_last_irq_pc, g_mw68k_last_irq_sr, g_mw68k_irq_count;
void mw68k_irq_snapshot(unsigned int *level, unsigned int *vector,
                        unsigned int *pc, unsigned int *sr, unsigned int *count) {
    if (level) *level = g_mw68k_last_irq_level;
    if (vector) *vector = g_mw68k_last_irq_vector;
    if (pc) *pc = g_mw68k_last_irq_pc;
    if (sr) *sr = g_mw68k_last_irq_sr;
    if (count) *count = g_mw68k_irq_count;
}
extern void s18_irq4_trace_write(s18_t *m, int value);
#define LINDELANI_M68K_PROFILE_WINDOW_FRAMES 120u
static struct { uint32_t key, samples, cycles, host_us; uint16_t op[6]; } g_m68k_hot_blocks[4096];
static uint32_t g_m68k_hot_divider;
volatile uint32_t mw68k_profile_current_pc;
static uint32_t g_mw68k_block_history[4];
void mw68k_profile_history(unsigned int *pcs) {
    if (pcs) for (unsigned int i = 0; i < 4; ++i) pcs[i] = g_mw68k_block_history[i];
}
static mw68k_t *g_mw68k_profile_state;
void mw68k_profile_context(unsigned int *d1, unsigned int *a7,
                           unsigned int *pc, unsigned int *sr) {
    if (d1) *d1 = g_mw68k_profile_state ? g_mw68k_profile_state->d[1] : 0;
    if (a7) *a7 = g_mw68k_profile_state ? g_mw68k_profile_state->a[7] : 0;
    if (pc) *pc = g_mw68k_profile_state ? g_mw68k_profile_state->pc : 0;
    if (sr) *sr = g_mw68k_profile_state ? g_mw68k_profile_state->sr : 0;
}
static unsigned long long mw68k_profile_clock_us(void) { struct timeval tv; gettimeofday(&tv, 0); return (unsigned long long)tv.tv_sec * 1000000ull + (unsigned long long)tv.tv_usec; }
static int mw68k_profile_should_sample(void) { return ((++g_m68k_hot_divider & 63u) == 0u); }
static uint32_t g_m68k_profile_frames;
static unsigned int g_m68k_published_keys[3];
static unsigned int g_m68k_published_costs[3];
static unsigned int g_m68k_published_samples[3];
static unsigned int g_m68k_published_op[6][3];

static void mw68k_profile_sample(s18_t *m, uint32_t key, uint32_t cycles, uint32_t host_us)
{
    /* One sample per 64 translated block executions; rank over a fixed
     * 120-frame window so rankings do not fluctuate from frame to frame. */
    unsigned int slot = (unsigned int)((key * 2654435761u) >> 20) & 4095u;
    if (g_m68k_hot_blocks[slot].key != key) {
        g_m68k_hot_blocks[slot].key = key;
        g_m68k_hot_blocks[slot].samples = 0;
        g_m68k_hot_blocks[slot].cycles = 0;
        g_m68k_hot_blocks[slot].host_us = 0;
        for (unsigned int i = 0; i < 6u; ++i)
            g_m68k_hot_blocks[slot].op[i] =
                s18_fetch16(m, (key & 0x00FFFFFFu) + i * 2u);
    }
    g_m68k_hot_blocks[slot].samples++;
    g_m68k_hot_blocks[slot].cycles += cycles;
    g_m68k_hot_blocks[slot].host_us += host_us;
}

void mw68k_profile_snapshot(unsigned int *keys, unsigned int *costs, unsigned int *samples,
                            unsigned int *op0, unsigned int *op1,
                            unsigned int *op2, unsigned int *op3,
                            unsigned int *op4, unsigned int *op5)
{
    /* Called once per presented frame. Publish only after a complete window;
     * keep displaying the previous completed window in between. */
    if (++g_m68k_profile_frames >= LINDELANI_M68K_PROFILE_WINDOW_FRAMES) {
        unsigned int top_keys[3] = {0, 0, 0};
        unsigned int top_costs[3] = {0, 0, 0};
        unsigned int top_samples[3] = {0, 0, 0};
        unsigned int top_op[6][3] = {{0}};
        for (unsigned int i = 0; i < 4096u; ++i) {
            unsigned int cost = g_m68k_hot_blocks[i].host_us;
            unsigned int rank = 3u;
            for (unsigned int j = 0; j < 3u; ++j) {
                if (cost > top_costs[j]) {
                    rank = j;
                    break;
                }
            }
            if (rank < 3u) {
                for (unsigned int j = 2u; j > rank; --j) {
                    top_costs[j] = top_costs[j - 1u];
                    top_keys[j] = top_keys[j - 1u];
                    top_samples[j] = top_samples[j - 1u];
                    for (unsigned int k = 0; k < 6u; ++k)
                        top_op[k][j] = top_op[k][j - 1u];
                }
                top_costs[rank] = cost;
                top_keys[rank] = g_m68k_hot_blocks[i].key;
                top_samples[rank] = g_m68k_hot_blocks[i].samples;
                for (unsigned int k = 0; k < 6u; ++k)
                    top_op[k][rank] = g_m68k_hot_blocks[i].op[k];
            }
            g_m68k_hot_blocks[i].cycles = 0;
            g_m68k_hot_blocks[i].host_us = 0;
            g_m68k_hot_blocks[i].samples = 0;
        }
        for (unsigned int i = 0; i < 3u; ++i) {
            g_m68k_published_keys[i] = top_keys[i];
            g_m68k_published_costs[i] = top_costs[i];
            g_m68k_published_samples[i] = top_samples[i];
            for (unsigned int k = 0; k < 6u; ++k)
                g_m68k_published_op[k][i] = top_op[k][i];
        }
        g_m68k_profile_frames = 0;
    }
    for (unsigned int i = 0; i < 3u; ++i) {
        if (keys) keys[i] = g_m68k_published_keys[i];
        if (costs) costs[i] = g_m68k_published_costs[i];
        if (samples) samples[i] = g_m68k_published_samples[i];
        if (op0) op0[i] = g_m68k_published_op[0][i];
        if (op1) op1[i] = g_m68k_published_op[1][i];
        if (op2) op2[i] = g_m68k_published_op[2][i];
        if (op3) op3[i] = g_m68k_published_op[3][i];
        if (op4) op4[i] = g_m68k_published_op[4][i];
        if (op5) op5[i] = g_m68k_published_op[5][i];
    }
}
"""
    if recomp_text.count(include_anchor) != 1:
        raise RuntimeError("Cannot install 68000 sampler: recomp.c include anchor changed.")
    recomp_text = recomp_text.replace(include_anchor, include_anchor + "#include <sys/time.h>\n" + sampler_code, 1)
    irq_entry_anchor = """    uint32_t vector = mw68k_fetch_vector(m, 0x60u + (uint32_t)level * 4u);
    mw_push32(m, s, s->pc);"""
    irq_entry_patch = """    uint32_t vector = mw68k_fetch_vector(m, 0x60u + (uint32_t)level * 4u);
    g_mw68k_last_irq_level = (unsigned int)level;
    g_mw68k_last_irq_vector = vector;
    g_mw68k_last_irq_pc = s->pc;
    g_mw68k_last_irq_sr = s->sr;
    g_mw68k_irq_count++;
    mw_push32(m, s, s->pc);"""
    if recomp_text.count(irq_entry_anchor) != 1:
        raise RuntimeError("Cannot trace accepted IRQ: mw68k_take_irq anchor changed.")
    recomp_text = recomp_text.replace(irq_entry_anchor, irq_entry_patch, 1)
    if recomp_text.count("m->irq4_pending = 0;") != 2:
        raise RuntimeError("Cannot instrument IRQ4 writes: expected two pinned clear sites.")
    recomp_text = recomp_text.replace("m->irq4_pending = 0;", "s18_irq4_trace_write(m, 0);")
    loop_anchor = "    while (s->cycles - start < cycles) {\n"
    loop_patch = loop_anchor + """        uint32_t profile_key = ((uint32_t)fd1094_state(&m->fd) << 24) | (s->pc & 0x00FFFFFFu);
        mw68k_profile_current_pc = profile_key & 0x00FFFFFFu;
        for (unsigned int h = 3; h > 0; --h) g_mw68k_block_history[h] = g_mw68k_block_history[h - 1];
        g_mw68k_block_history[0] = mw68k_profile_current_pc;
        g_mw68k_profile_state = s;
        int64_t profile_cycles_before = s->cycles;
        int profile_this = mw68k_profile_should_sample();
        unsigned long long profile_host_before = profile_this ? mw68k_profile_clock_us() : 0;
"""
    if recomp_text.count(loop_anchor) != 1:
        raise RuntimeError("Cannot install 68000 sampler: compiled-run loop anchor changed.")
    recomp_text = recomp_text.replace(loop_anchor, loop_patch, 1)
    if recomp_text.count("                ins->fn(m, s);\n") != 1 or recomp_text.count("        bfn(m, s);\n") != 1:
        raise RuntimeError("Cannot install 68000 cycle sampler: block execution anchors changed.")
    recomp_text = recomp_text.replace(
        "                ins->fn(m, s);\n",
        "                ins->fn(m, s);\n                if (profile_this) mw68k_profile_sample(m, profile_key, (uint32_t)(s->cycles - profile_cycles_before), (uint32_t)(mw68k_profile_clock_us() - profile_host_before));\n",
        1,
    )
    recomp_text = recomp_text.replace(
        "        bfn(m, s);\n",
        "        bfn(m, s);\n        if (profile_this) mw68k_profile_sample(m, profile_key, (uint32_t)(s->cycles - profile_cycles_before), (uint32_t)(mw68k_profile_clock_us() - profile_host_before));\n",
        1,
    )
    if ("LINDELANI_M68K_BLOCK_PROFILE_V6" not in recomp_text
            or "LINDELANI_M68K_PROFILE_WINDOW_FRAMES 120u" not in recomp_text
            or "mw68k_profile_snapshot(" not in recomp_text
            or "volatile uint32_t mw68k_profile_instruction_pc;" not in recomp_text
            or "s18_irq4_trace_write(m, 0);" not in recomp_text
            or "LINDELANI_M68K_ACCEPTED_IRQ_TRACE_V1" not in recomp_text
            or "g_mw68k_last_irq_vector = vector;" not in recomp_text
            or "void mw68k_irq_snapshot(" not in recomp_text):
        raise RuntimeError("68000 hot-block sampler / IRQ4 trace verification failed.")
    # LINDELANI_M68K_INTERRUPT_WAIT_FASTPATH_V1: this exact ROM loop polls
    # work RAM $E02C until IRQ4 decrements it below zero. Keep IRQ sampling
    # at the existing 200-cycle boundary, but skip the repeated TST/BPL pair.
    wait_anchor = """    if (s->stopped)
        return 1;

    int64_t start = s->cycles;"""
    wait_patch = """    if (s->stopped)
        return 1;

    /* MoonDancer first-text IRQ wait: TST.W $E02C / BPL.S $003086.
     * IRQ4 is still accepted at the normal entry boundary above. Advance
     * the same number of 26-cycle polling iterations, then let the caller
     * run MCU/audio for those cycles and sample any newly raised IRQ. */
    if ((s->pc & 0x00FFFFFFu) == 0x003086u &&
        (s->sr & 0x0700u) < 0x0400u &&
        !(m->workram[0x202Cu] & 0x80u)) {
        int wait_cycles = ((cycles + 25) / 26) * 26;
        s->cycles += wait_cycles;
        s->link_fn = 0;
        return 1;
    }

    int64_t start = s->cycles;"""
    if recomp_text.count(wait_anchor) != 1:
        raise RuntimeError("Cannot install 68000 interrupt-wait fast path: pinned run entry changed.")
    recomp_text = recomp_text.replace(wait_anchor, wait_patch, 1)
    if ("TST.W $E02C / BPL.S $003086" not in recomp_text
            or "int wait_cycles = ((cycles + 25) / 26) * 26;" not in recomp_text
            or "s->link_fn = 0;" not in recomp_text):
        raise RuntimeError("68000 interrupt-wait fast path verification failed.")
    recomp_source.write_text(recomp_text, encoding="utf-8", newline="\n")
    print("VERIFIED: 68000 hot-block sampler V6 installed (120-frame windows, sampled host execution time, sample counts and six decrypted words).")

    # The source tree is restored and instrumented above on every run. Do not
    # trust an existing sound.o: stale objects would silently omit the current
    # profiler/activity counters while leaving the rest of the image up to date.
    if ("LINDELANI_Z80_PHASE_PROFILE_V1" not in verified_sound
            or "LINDELANI_SILENT_AUDIO_SKIP_V1" not in verified_sound
            or "g_silent_sample_count += (unsigned int)samples;" not in verified_sound
            or "g_fm_sample_count += (unsigned int)samples;" not in verified_sound
            or "g_pcm_sample_count += (unsigned int)samples;" not in verified_sound):
        raise RuntimeError("Refusing to build: sound.cpp activity instrumentation is incomplete.")
    build_tree = root / "build"
    sound_objects = list(build_tree.rglob("sound.o")) if build_tree.is_dir() else []
    z80_objects = list(build_tree.rglob("z80.o")) if build_tree.is_dir() else []
    mcu_core_objects = list(build_tree.rglob("core.o")) if build_tree.is_dir() else []
    recomp_objects = list(build_tree.rglob("recomp.o")) if build_tree.is_dir() else []
    s18_objects = list(build_tree.rglob("s18.o")) if build_tree.is_dir() else []
    for stale_object in sound_objects + z80_objects + mcu_core_objects + recomp_objects + s18_objects:
        stale_object.unlink()
        print(f"Removed stale object to force recompilation: {stale_object.relative_to(root)}")
    if sound_objects:
        print(f"VERIFIED: removed {len(sound_objects)} existing sound.o object(s).")
    else:
        print("VERIFIED: no existing sound.o object; sound.cpp will compile on first build.")
    if z80_objects:
        print(f"VERIFIED: removed {len(z80_objects)} existing z80.o object(s).")
    else:
        print("VERIFIED: no existing z80.o object; z80.c will compile on first build.")

    # Restore the pinned public bus implementation, then align 315-5195
    # accesses with MAME's 16-bit address-space semantics: handler offsets are
    # word offsets, and only the low (odd-address) byte lane is connected.
    s18_source = source_dir / "src" / "s18.c"
    s18_url = (
        "https://raw.githubusercontent.com/sergiomanzur/MoonDancer/"
        "edcb1d4a3da8756f5899f7050578bfe8d191c82d/src/s18.c"
    )
    print("Restoring pinned public s18.c before correcting mapper bus offsets...")
    s18_request = urllib.request.Request(
        s18_url, headers={"User-Agent": "n1-lindelani-windows-builder"}
    )
    with urllib.request.urlopen(s18_request, timeout=30) as response:
        s18_text = response.read().decode("utf-8")

    read8_anchor = "    return s18_mapper_read(m, address);\n"
    read16_anchor = "    return (uint16_t)(0xFF00 | s18_mapper_read(m, address));\n"
    write8_anchor = "    s18_mapper_write(m, address, data);\n"
    if (s18_text.count(read8_anchor) != 1
            or s18_text.count(read16_anchor) != 1
            or s18_text.count(write8_anchor) != 1):
        raise RuntimeError("Pinned s18.c mapper bus anchors changed; refusing an unsafe patch.")

    s18_text = s18_text.replace(
        read8_anchor,
        "    /* 315-5195 is connected to the low byte lane only. */\n"
        "    return (address & 1u) ? s18_mapper_read(m, address >> 1) : 0xFF;\n",
        1,
    )
    s18_text = s18_text.replace(
        read16_anchor,
        "    /* 16-bit bus handlers receive a word offset, not a byte address. */\n"
        "    return (uint16_t)(0xFF00u | s18_mapper_read(m, address >> 1));\n",
        1,
    )
    s18_text = s18_text.replace(
        write8_anchor,
        "    /* Ignore the disconnected high byte lane. */\n"
        "    if (address & 1u)\n"
        "        s18_mapper_write(m, address >> 1, data);\n",
        1,
    )
    if ("s18_mapper_read(m, address >> 1)" not in s18_text
            or "s18_mapper_write(m, address >> 1, data)" not in s18_text
            or "s18_mapper_read(m, address);" in s18_text
            or "s18_mapper_write(m, address, data);" in s18_text):
        raise RuntimeError("315-5195 word-offset patch verification failed.")
    s18_text = s18_text.replace(
        "/* Bus                                                                 */",
        "/* LINDELANI_MAPPER_WORD_OFFSETS_V1 */\n/* Bus                                                                 */",
        1,
    )
    read16_work_anchor = """    if (address >= 0xFFC000) {
        return be16(&m->workram[address & 0x3FFF]);
    }
"""
    write16_work_anchor = """    if (address >= 0xFFC000) {
        set_be16(&m->workram[address & 0x3FFF], data);
        return;
    }"""
    if s18_text.count(read16_work_anchor) != 1 or s18_text.count(write16_work_anchor) != 1:
        raise RuntimeError("Cannot install work-RAM flag watchpoint: bus anchors changed.")
    irq4_trace = """/* LINDELANI_IRQ4_WRITE_TRACE_V1 */
extern volatile unsigned int mw68k_profile_instruction_pc;
static unsigned int g_irq4_trace_sets, g_irq4_trace_clears, g_irq4_trace_invalid;
static unsigned int g_irq4_trace_last_pc;
void s18_irq4_trace_write(s18_t *m, int value)
{
    m->irq4_pending = value;
    g_irq4_trace_last_pc = mw68k_profile_instruction_pc;
    if (value == 0) g_irq4_trace_clears++;
    else if (value == 1) g_irq4_trace_sets++;
    else g_irq4_trace_invalid++;
}
void s18_irq4_watch_snapshot(unsigned int *sets, unsigned int *clears,
                             unsigned int *invalid, unsigned int *last_pc)
{
    if (sets) *sets = g_irq4_trace_sets;
    if (clears) *clears = g_irq4_trace_clears;
    if (invalid) *invalid = g_irq4_trace_invalid;
    if (last_pc) *last_pc = g_irq4_trace_last_pc;
}
"""
    mapper_write_anchor = "void s18_mapper_write(s18_t *m, uint32_t offset, uint8_t data)\n"
    if s18_text.count(mapper_write_anchor) != 1:
        raise RuntimeError("Cannot instrument IRQ4: mapper-write anchor changed.")
    s18_text = s18_text.replace(mapper_write_anchor, irq4_trace + mapper_write_anchor, 1)
    if s18_text.count("m->irq4_pending = 1;") != 2:
        raise RuntimeError("Cannot instrument IRQ4: expected two pinned set sites.")
    s18_text = s18_text.replace("m->irq4_pending = 1;", "s18_irq4_trace_write(m, 1);")

    watch_state = """/* LINDELANI_WORKRAM_FLAG_WATCH_V1 */
extern volatile uint32_t mw68k_profile_current_pc;
extern volatile unsigned int mw68k_profile_instruction_pc;
extern void mw68k_profile_context(unsigned int *d1, unsigned int *a7,
                                   unsigned int *pc, unsigned int *sr);
static unsigned int g_moondancer_watch_reads, g_moondancer_watch_negative_reads;
static unsigned int g_moondancer_watch_value, g_moondancer_watch_read_pc, g_moondancer_watch_negative_pc;
static unsigned int g_moondancer_watch_set_pc, g_moondancer_watch_set_old, g_moondancer_watch_set_new;
static unsigned int g_moondancer_watch_set_pre_op[6], g_moondancer_watch_set_op[6];
static unsigned int g_moondancer_watch_d1, g_moondancer_watch_a7, g_moondancer_watch_pc, g_moondancer_watch_sr, g_moondancer_watch_irq4, g_moondancer_watch_stack[4];
static unsigned int g_moondancer_watch_return_sr, g_moondancer_watch_return_pc;
void s18_workram_watch_snapshot(unsigned int *value, unsigned int *reads,
                                unsigned int *negative_reads, unsigned int *negative_pc,
                                unsigned int *set_pc, unsigned int *set_old,
                                unsigned int *set_new, unsigned int *set_pre_op, unsigned int *set_op,
                                unsigned int *context_d1, unsigned int *context_a7,
                                unsigned int *context_pc, unsigned int *context_sr,
                                unsigned int *context_irq4, unsigned int *context_stack,
                                unsigned int *return_sr, unsigned int *return_pc)
{
    if (value) *value = g_moondancer_watch_value;
    if (context_d1) *context_d1 = g_moondancer_watch_d1;
    if (context_a7) *context_a7 = g_moondancer_watch_a7;
    if (context_pc) *context_pc = g_moondancer_watch_pc;
    if (context_sr) *context_sr = g_moondancer_watch_sr;
    if (context_irq4) *context_irq4 = g_moondancer_watch_irq4;
    if (context_stack) for (unsigned int i = 0; i < 4; i++) context_stack[i] = g_moondancer_watch_stack[i];
    if (return_sr) *return_sr = g_moondancer_watch_return_sr;
    if (return_pc) *return_pc = g_moondancer_watch_return_pc;
    if (reads) *reads = g_moondancer_watch_reads;
    if (negative_reads) *negative_reads = g_moondancer_watch_negative_reads;
    if (negative_pc) *negative_pc = g_moondancer_watch_negative_pc;
    if (set_pc) *set_pc = g_moondancer_watch_set_pc;
    if (set_old) *set_old = g_moondancer_watch_set_old;
    if (set_new) *set_new = g_moondancer_watch_set_new;
    if (set_pre_op) for (unsigned int i = 0; i < 6; i++) set_pre_op[i] = g_moondancer_watch_set_pre_op[i];
    if (set_op) for (unsigned int i = 0; i < 6; i++) set_op[i] = g_moondancer_watch_set_op[i];
    g_moondancer_watch_reads = g_moondancer_watch_negative_reads = 0;
}
"""
    read16_work_repl = """    if (address >= 0xFFC000) {
        uint16_t value = be16(&m->workram[address & 0x3FFF]);
        if (address == 0xFFE02C) {
            g_moondancer_watch_reads++;
            g_moondancer_watch_value = value;
            g_moondancer_watch_read_pc = mw68k_profile_instruction_pc;
            if (value & 0x8000u) {
                g_moondancer_watch_negative_reads++;
                g_moondancer_watch_negative_pc = mw68k_profile_instruction_pc;
            }
        }
        return value;
    }
"""
    write16_work_repl = """    if (address >= 0xFFC000) {
        if (address == 0xFFE02C) {
            if (data & 0x8000u) {
                g_moondancer_watch_set_old = be16(&m->workram[address & 0x3FFF]);
                g_moondancer_watch_set_new = data;
                g_moondancer_watch_set_pc = mw68k_profile_instruction_pc;
                mw68k_profile_context(&g_moondancer_watch_d1, &g_moondancer_watch_a7,
                                      &g_moondancer_watch_pc, &g_moondancer_watch_sr);
                g_moondancer_watch_pc = mw68k_profile_instruction_pc;
                g_moondancer_watch_irq4 = m->irq4_pending;
                if (m->irq4_pending != 0 && m->irq4_pending != 1)
                    g_irq4_trace_invalid++;
                /* MOVEM.L (A7)+,0x3FFF restores 14 longs (56 bytes).
                 * The standard 68000 exception frame follows immediately:
                 * saved SR word, then interrupted PC long. */
                {
                    unsigned int frame = (g_moondancer_watch_a7 + 60u) & 0x3FFFu;
                    g_moondancer_watch_return_sr = be16(&m->workram[frame]);
                    g_moondancer_watch_return_pc =
                        ((unsigned int)be16(&m->workram[(frame + 2u) & 0x3FFFu]) << 16) |
                        (unsigned int)be16(&m->workram[(frame + 4u) & 0x3FFFu]);
                }
                for (unsigned int i = 0; i < 6; i++) {
                    g_moondancer_watch_set_pre_op[i] = s18_fetch16(m, (mw68k_profile_instruction_pc - 12u + i * 2u) & 0x00FFFFFFu);
                    g_moondancer_watch_set_op[i] = s18_fetch16(m, (mw68k_profile_instruction_pc + i * 2u) & 0x00FFFFFFu);
                }
            }
        }
        set_be16(&m->workram[address & 0x3FFF], data);
        return;
    }"""
    s18_text = s18_text.replace(read16_work_anchor, read16_work_repl, 1)
    s18_text = s18_text.replace(write16_work_anchor, write16_work_repl, 1)
    s18_text = s18_text.replace("/* Bus                                                                 */",
                                watch_state + "\n/* Bus                                                                 */", 1)
    if ("LINDELANI_WORKRAM_FLAG_WATCH_V1" not in s18_text
            or "g_moondancer_watch_reads++" not in s18_text
            or "g_moondancer_watch_negative_reads++" not in s18_text
            or "g_moondancer_watch_set_pc = mw68k_profile_instruction_pc" not in s18_text
            or "mw68k_profile_instruction_pc - 12u + i * 2u" not in s18_text
            or "mw68k_profile_instruction_pc + i * 2u" not in s18_text
            or "g_moondancer_watch_set_op[i] = s18_fetch16" not in s18_text
            or "LINDELANI_IRQ4_WRITE_TRACE_V1" not in s18_text
            or "s18_irq4_trace_write(m, 1);" not in s18_text):
        raise RuntimeError("Work-RAM flag watchpoint verification failed.")

    s18_source.write_text(s18_text, encoding="utf-8", newline="\n")
    print("VERIFIED: 315-5195 reads/writes use word offsets and the connected low byte lane.")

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

    rebuilt_sound_objects = list((root / "build").rglob("sound.o"))
    if not rebuilt_sound_objects:
        raise SystemExit("Build completed without producing sound.o; audio instrumentation was not compiled.")
    newest_sound_object = max(rebuilt_sound_objects, key=lambda path: path.stat().st_mtime_ns)
    if newest_sound_object.stat().st_mtime_ns < sound_source.stat().st_mtime_ns:
        raise SystemExit("sound.o is older than the instrumented sound.cpp; refusing to package an unverified image.")
    print(f"VERIFIED: freshly compiled audio object: {newest_sound_object.relative_to(root)}")

    rebuilt_s18_objects = list((root / "build").rglob("s18.o"))
    if not rebuilt_s18_objects:
        raise SystemExit("Build completed without producing s18.o; mapper word-offset correction was not compiled.")
    newest_s18_object = max(rebuilt_s18_objects, key=lambda path: path.stat().st_mtime_ns)
    if newest_s18_object.stat().st_mtime_ns < s18_source.stat().st_mtime_ns:
        raise SystemExit("s18.o is older than the corrected s18.c; refusing to package an unverified image.")
    print(f"VERIFIED: freshly compiled mapper object: {newest_s18_object.relative_to(root)}")

    rebuilt_z80_objects = list((root / "build").rglob("z80.o"))
    if not rebuilt_z80_objects:
        raise SystemExit("Build completed without producing z80.o; scheduler fast path was not compiled.")
    newest_z80_object = max(rebuilt_z80_objects, key=lambda path: path.stat().st_mtime_ns)
    if newest_z80_object.stat().st_mtime_ns < z80_source.stat().st_mtime_ns:
        raise SystemExit("z80.o is older than the restored/verified z80.c; refusing to package an unverified image.")
    print(f"VERIFIED: freshly compiled Z80 object: {newest_z80_object.relative_to(root)}")

    rebuilt_mcu_core_objects = list((root / "build").rglob("core.o"))
    if not rebuilt_mcu_core_objects:
        raise SystemExit("Build completed without producing the 8051 core.o object; timer fast path was not compiled.")
    newest_mcu_core_object = max(rebuilt_mcu_core_objects, key=lambda path: path.stat().st_mtime_ns)
    if newest_mcu_core_object.stat().st_mtime_ns < mcu_core_source.stat().st_mtime_ns:
        raise SystemExit("8051 core.o is older than the instrumented core.c; refusing to package an unverified image.")
    print(f"VERIFIED: freshly compiled 8051 object: {newest_mcu_core_object.relative_to(root)}")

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

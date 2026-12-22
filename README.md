# N1 Lindelani

Native Sega NAOMI 1 port investigation for [MoonDancer](https://github.com/sergiomanzur/MoonDancer), the independent Michael Jackson's Moonwalker (Sega System 18) runtime.

## Target

Real Sega NAOMI 1 hardware (SH-4 CPU and PowerVR 2 graphics) loaded through the existing NetDIMM netboot workflow. Do not introduce NAOMI 2-only dependencies. Performance and full-speed operation remain unproven until measured on the cabinet.

## Source audit

MoonDancer v0.9.2b is a native C/C++ implementation of the Sega System 18 board, not a MAME frontend. The machine model is the reusable part; the desktop/mobile host layer is not directly usable on NAOMI.

Reusable core modules include:

- `src/s18.c` — System 18 machine, memory map, timing and device integration.
- `src/fd1094.c`, `src/m68k_glue.c`, `src/recomp.c` — FD1094 and 68000 execution.
- `src/video.c` — software framebuffer renderer.
- `src/mcu.c` — 8751 MCU.
- `src/sound.cpp` — Z80 and YM3438 sound board.

The current SDL2/ImGui host (`main_sdl.c`) owns desktop display, audio, input, settings and file handling. The headless host is useful for deterministic tests but is not a NAOMI executable.

Key integration seams:

- **Video:** `s18_render_frame()` produces a CPU-side 32-bit ARGB framebuffer. `naomi/framebuffer.c` converts it to the NAOMI RGB0555 software framebuffer, scaling the original 320x224 view to 640x448 and keeping the wider 560-pixel view centred at 1:1; optimize only after measuring it.
- **Input:** `naomi/jvs_input.c` now maps the NAOMI MIE/JVS cabinet player controls into active-low System 18 inputs. It does not poll Dreamcast controllers or use an external serial connection. Coin-meter support is intentionally deferred; the initial target is the cabinet service button and required player controls.
- **Audio:** `naomi/audio_bridge.c` connects mono PCM output to libnaomi's AICA stereo ringbuffer. `naomi/system18_host.c` owns the machine/device lifecycle and frame loop, including JVS polling, audio pumping, rendering and vblank presentation. In the full build, `main.c` mounts the embedded ROMFS and starts the host from `rom:/`.
- **Storage:** the native build embeds the user's local ROM set in libnaomi's read-only cartridge ROMFS. `romfs_init_default()` mounts it as `rom://`; the MoonDancer file loader then uses ordinary stdio. The ROMs and FD1094 key are not committed.
- **Timing:** preserve the System 18 frame cadence of 57.23 Hz and measure actual SH-4 frame execution time.

`src/generated_game.c` is intentionally not shipped. The NAOMI build supplies a local empty fallback for both recompiler tables and uses the Musashi interpreter; this avoids an unresolved basic-block table in the pinned upstream empty fallback. ROM-derived static recompiler output must be generated locally from the owner's ROM and must not be committed or redistributed.

## NAOMI toolchain

Use [Softdrink117/libnaomi](https://github.com/Softdrink117/libnaomi) as the toolchain and system-library reference. Its documented setup builds SH-4 GCC 9.4.0, ARM GCC 8.5.0, binutils 2.34 and newlib 4.1.0. Its shared project Makefile defaults to C++11, while MoonDancer requires C++17; `naomi/Makefile` now explicitly selects C++17. libnaomi provides the JVS, AICA ringbuffer, PowerVR/video and POSIX/cart/NetDIMM facilities used by the native host layer. See [docs/PORTING.md](docs/PORTING.md) for porting constraints, [docs/CORE_INTEGRATION.md](docs/CORE_INTEGRATION.md) for the pinned core source manifest, and [docs/TOOLCHAIN_SETUP.md](docs/TOOLCHAIN_SETUP.md) for the reproducible Linux toolchain setup. Run [naomi/prepare-libnaomi.sh](naomi/prepare-libnaomi.sh) against the pinned libnaomi checkout to apply the required audio ringbuffer safety patch before rebuilding libnaomi. The full-build helper verifies the patch marker in the installed `libnaomi.a` archive before compiling the game.

## Host regression suite

After fetching the pinned MoonDancer source checkout, run `sh naomi/tests/run-host-tests.sh` from the repository root. The suite verifies the complete pinned MoonDancer patchset and covers JVS mapping, framebuffer conversion, the FD1094 cache, AICA audio buffering, System 18 startup/shutdown, program/tile/sprite ROM loading, local ZIP extraction/size/CRC validation, ROMFS layout, NAOMI header construction, and the Windows helper scripts. Packaging tests use synthetic data only. It needs a host C/C++ compiler but does not require the SH-4 toolchain, proprietary ROM files or cabinet hardware. Passing these tests does not establish that the NAOMI executable cross-compiles or runs at full speed. The same suite now runs automatically on pushes and pull requests through GitHub Actions, and can be started manually from the repository's **Actions → NAOMI host regression tests → Run workflow** page. The workflow deliberately creates no artifacts or caches, so it does not consume persistent Actions storage. It validates host-side code only; it does not produce the final NAOMI game image. A separate **NAOMI SH-4 core compile** workflow builds the pinned cross-toolchains and patched libnaomi on an ephemeral GitHub runner, compiles every native CORE=1 object, and links the complete native executable without requiring a local ROM set, then prints ELF section sizes, section placement and the largest linked symbols so static memory use can be reviewed. It needs no local Linux environment or proprietary ROM files. It is also available under **Actions → NAOMI SH-4 core compile → Run workflow**. It publishes only a ROM-independent interpreter-fallback executable as a GitHub Release asset; it does not use Actions artifacts or caches. Superseded cross-toolchain runs are cancelled so only the newest source revision continues.

## Build modes

The default `make` remains a small diagnostic ROM for initial NAOMI video/NetDIMM bring-up. `make CORE=1` selects the native MoonDancer System 18 runtime, mounts the appended ROMFS and runs the game core. The full runtime and its startup error screen are connected at source level. The 24 native CORE=1 objects have previously cross-compiled successfully. The latest CI workflow has now successfully compiled all 24 native CORE=1 objects, linked the complete ROM-independent NAOMI executable, and generated the linker map. Static review reports 496,208 bytes of `.text`, 61,932 bytes of `.rodata`, 12,008 bytes of `.data`, and 1,981,148 bytes of `.bss`. The largest individual static allocations include the 715,984-byte System 18 machine state, 501,760-byte frame buffer, 327,680-byte Musashi cycle table, and 262,144-byte Musashi instruction jump table. This is a useful static baseline, not a runtime memory or performance measurement.

The pinned, audio-patched libnaomi toolchain currently builds on Linux. The native core is compiled and linked in GitHub Actions. A Windows CI workflow builds the generic MoonDancer headless interpreter and packages the patched source tree without ROM data.

The user-facing build must not require Docker, WSL, or a Linux installation. libnaomi's pinned toolchain bootstrap is Linux-oriented, so native SH-4 compilation currently runs in GitHub Actions while ROM-dependent processing stays on your Windows PC. The [NAOMI Windows host tools release](https://github.com/cdmn1/n1-lindelani/releases/tag/naomi-windows-tools) contains `mwalk_headless.exe`, `mwalk_recompiler.exe`, `moondancer-naomi-sources.zip`, and `naomi_packager.exe`. These are built on Windows CI and contain no game ROMs or ROM-derived code. `naomi/build-image.bat` uses your local `mwalk.zip`, the release's `naomi-core-interpreter.bin`, and `naomi_packager.exe` to validate/extract the 19 ROM/key files, create ROMFS, and produce `lindelani.bin`. It does not require Python. This first image uses the Musashi interpreter fallback and is intended for initial boot/compatibility testing, not as a performance-ready build. `naomi/generate-recompiler.bat` uses the other release tools plus your local `mwalk.zip` to generate `generated_game.c` on your PC. That file is ROM-derived and must remain local. Compiling that generated source into the final optimized SH-4 executable still requires a Windows-compatible SH-4 toolchain; this is the remaining build-workflow problem. Do not treat a Docker-based local build as supported.

For the full build, place your own locally obtained `mwalk.zip` in `naomi/` (or pass its path to `sh build-full.sh /path/to/mwalk.zip`). The helper extracts only the 19 required ROM/key files, verifies their exact sizes and CRC32 values, and keeps the archive and extracted files local and ignored by Git. There is no automatic ROM download. After sourcing the libnaomi toolchain environment, run `sh build-full.sh` from `naomi/`. The helper checks the toolchain and ROM set, fetches the pinned core if needed, generates local translations, performs a clean `CORE=1` cross-build, and reports the resulting binary size and SHA-256. It does not upload ROM data or build artifacts. Running this shell helper currently requires the Linux-based libnaomi toolchain; it is not the Windows user workflow. Before expecting gameplay performance, generate the local trace-guided 68000 translations from the same ROM set:

```sh
cd naomi
sh fetch-moondancer.sh
sh generate-recompiler.sh
make CORE=1
```

For a ROM directory outside the default folder, pass the same path to both commands: `sh generate-recompiler.sh /path/to/roms` and `make CORE=1 ROM_DIR=/path/to/roms`. The recompiler helper builds MoonDancer's headless interpreter on the development PC, records executed 68000 addresses, and generates `src/generated_game.c` inside the ignored dependency checkout. The NAOMI Makefile automatically uses it; the generated source is ROM-derived and must never be committed or redistributed. Without it, the Musashi interpreter fallback is retained for bring-up only. The final command creates `naomi/lindelani.bin` with the game data appended as ROMFS. The local ROM directory and generated source are ignored by Git. To compile only the core objects without ROM data, use `make CORE=1 core-objects`; to link the complete native executable without ROM data, use `make CORE=1 core-link`. The latter produces the linker map at `naomi/build/naomi.map` for memory-layout inspection. The 256 MB and 512 MB DIMM capacities are not extra NAOMI system RAM, so runtime memory must be budgeted independently.

## Milestones

1. **Native bring-up:** build a minimal NAOMI executable with ROM header/entrypoint; initialize video and display a stable test pattern.
2. **Hardware interfaces:** read the cabinet service button and required JVS player/start controls; verify AICA output; confirm cart/NetDIMM file access. Coin input is not an initial requirement.
3. **Core cross-build:** compile the portable System 18 core for SH-4 without SDL/ImGui; complete ROM-independent link and inspect static memory and binary size (CI passed). Runtime heap/stack headroom remains to be measured.
4. **Video integration:** transfer the 320x224 software frame to PowerVR efficiently; verify colors, aspect ratio and stable 57.23 Hz presentation.
5. **Machine integration:** cross-build and run the System 18 core with locally generated game translation; sound and JVS controls are connected at source level. Add persistent NVRAM after the first stable boot.
6. **Performance:** profile on real NAOMI 1 and optimize only where measurements show a bottleneck.
7. **Netboot release:** package a tested executable for the existing NetDIMM workflow.

## Acceptance criteria

- Reproducible clean build using documented toolchain versions.
- Boots on real NAOMI 1 through NetDIMM and displays a stable image.
- JVS service button, required directions, buttons and start inputs work. Coin inputs are out of scope for the initial port.
- AICA audio works without underruns.
- Sustains the 57.23 Hz target in gameplay, verified on hardware.
- No ROMs, keys, generated game code or copyrighted assets committed.

## Current status

- [x] Repository scaffold and NAOMI 1 target documented.
- [x] Initial MoonDancer source architecture audit recorded in [issue #1](https://github.com/cdmn1/n1-lindelani/issues/1).
- [x] Initial libnaomi video bring-up source and Makefile added under `naomi/`.
- [x] Verified libnaomi's C++11 default and set the project to C++17 for MoonDancer.
- [x] Documented the JVS, AICA, video, storage and frame-budget integration plan in [docs/PORTING.md](docs/PORTING.md).
- [x] Pinned the inspected MoonDancer core source set and core-only integration boundary in [docs/CORE_INTEGRATION.md](docs/CORE_INTEGRATION.md).
- [x] Verified libnaomi's RGB0555 packing and guarded the direct framebuffer adapter against vertical orientation.
- [x] Add a pinned sparse checkout helper and optional core-only SH-4 object build target.
- [x] Cross-compile all native CORE=1 source objects with the SH-4 toolchain.
- [ ] Link the complete native CORE=1 executable in ROM-independent SH-4 CI.
- [ ] Inspect linker-map section placement and static memory usage for the ROM-independent executable.
- [ ] Boot the diagnostic binary on real hardware.
- [x] First-pass AICA bridge and callable System 18 runtime host added; all 24 native CORE=1 objects have cross-compiled successfully (complete link and hardware validation still pending).
- [x] Embed the local game ROM set in cartridge ROMFS and connect the full-build entrypoint to the System 18 host (source-level; ROM-independent core link verified, ROM-backed build pending).
- [x] Add local MoonDancer ROM-loader hardening and streaming patches: program, tile and sprite data now load into final buffers with small bounded staging, and the fully overwritten sprite destination is not needlessly zeroed; MCU and sound ROM reads validate exact file sizes and paths. The FD1094 decrypted instruction cache is capped at two 512 KiB entries (1 MiB maximum) instead of potentially retaining all 256 key states.
- [x] Add a local trace-guided static recompiler workflow; generated ROM-derived C remains in the ignored dependency checkout.
- [x] Add stage-specific startup/frame error messages to the native runtime so hardware bring-up failures are identifiable.
- [ ] Verify cabinet service-button mapping and required JVS controls; validate AICA output on hardware.
- [x] Add callable System 18 host lifecycle and frame loop (all native objects cross-compiled and ROM-independent executable linked).
- [x] System 18 core object cross-build with pinned SH-4 toolchain (24 native C/C++ objects compiled).
- [x] Complete native executable link (ROM-independent CI check passed).
- [x] Review linker-map section placement and static memory usage for the ROM-independent executable.
- [ ] Full game integration and hardware performance validation.

The native core has successfully cross-compiled (all 24 objects), and the complete ROM-independent NAOMI executable has linked successfully in GitHub Actions. The generated linker map has been reviewed: the ROM-independent image uses 496,208 bytes of `.text`, 61,932 bytes of `.rodata`, 12,008 bytes of `.data`, and 1,981,148 bytes of `.bss` (about 1.89 MiB). The `.text` through `.bss` span about 2.45 MiB from the configured 0x0C021000 load address. This is well within the NAOMI's 32 MiB main RAM at link time, leaving substantial room for the runtime's dynamically allocated ROM and graphics buffers; the final margin still needs measuring with the generated recompiler and ROM-backed build. The ROM-backed game build and real-hardware boot remain outstanding. The toolchain bootstrap procedure is documented in [docs/TOOLCHAIN_SETUP.md](docs/TOOLCHAIN_SETUP.md) and is now exercised by the ephemeral GitHub Actions cross-build workflow.
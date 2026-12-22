# System 18 core integration

## Upstream revision

The core integration is based on the MoonDancer upstream repository:

- Repository: https://github.com/sergiomanzur/MoonDancer
- Revision inspected: `edcb1d4a3da8756f5899f7050578bfe8d191c82d`
- Build definition: upstream `CMakeLists.txt`
- Target platform: Sega NAOMI 1 (SH-4), using Softdrink117/libnaomi.
- libnaomi revision inspected: `50ab64dce9643e3f09eb46a62297b6510a1ae630`.

This is a source manifest and porting contract, not a vendored copy of MoonDancer. Keep upstream source and its license notices intact when bringing it into a local development checkout. Do not commit game ROMs, FD1094 keys, decrypted ROMs, generated ROM-derived code, or other copyrighted game data.

## Core target only

The upstream CMake project separates the reusable `mwsystem18` library from the SDL2/ImGui desktop host. The NAOMI port must build the core only. Do not build or link `mwalk`, `mwalk_launcher`, SDL2, ImGui, Android/JNI, desktop ZIP loading, or host UI code.

The exact upstream source partition at the inspected revision is:

### `mwsystem18` library

| Source | Language |
| --- | --- |
| `src/s18.c` | C |
| `src/display.c` | C |
| `src/fd1094.c` | C |
| `src/m68k_glue.c` | C |
| `src/rom_loader.c` | C |
| `src/video.c` | C |
| `src/recomp.c` | C |
| `src/generated_game.c` or local `naomi/generated_game_empty.c` | C |
| `src/sound.cpp` | C++ |
| `src/mcu.c` | C |
| `third_party/emu8051/core.c` | C |
| `third_party/emu8051/opcodes.c` | C |
| `third_party/emu8051/disasm.c` | C |
| `third_party/z80.c` | C |
| `third_party/ymfm/ymfm_opn.cpp` | C++ |
| `third_party/ymfm/ymfm_adpcm.cpp` | C++ |
| `third_party/ymfm/ymfm_ssg.cpp` | C++ |

The library's include directories are `src`, `third_party`, `third_party/ymfm`, and `third_party/emu8051`.

### Separate Musashi dependency

Upstream CMake builds Musashi as its own static library and links it publicly into `mwsystem18`:

| Source | Language |
| --- | --- |
| `third_party/musashi/m68kcpu.c` | C |
| `third_party/musashi/m68kops.c` | C |
| `third_party/musashi/softfloat/softfloat.c` | C |

Its public include directories are `src` and `third_party/musashi`. Keep this target boundary when creating the NAOMI make rules; these objects are linked into the final executable but are not part of the `mwsystem18` source list itself.

When no local ROM-derived `src/generated_game.c` exists, the NAOMI Makefile uses `naomi/generated_game_empty.c` instead of upstream `src/generated_game_empty.c`. The pinned upstream fallback defines `mw_blocks` but omits `mw_bb_blocks`, even though `src/recomp.c` references both tables; using it unchanged leaves unresolved symbols at link time. The local fallback defines both tables as empty, selecting the Musashi interpreter path in the NAOMI build. The fetch helper copies that fixed fallback into the ignored dependency checkout only so its host-side CMake target can be built before ROM-derived code exists; the pinned upstream commit itself is not changed. Any generated recompiler source must be generated locally from the user's own legally obtained ROM/key data and stay out of version control.

## Language and compiler settings

- C standard: GNU C11 (upstream requires C11).
- C++ standard: C++17 (upstream requires C++17).
- Keep C and C++ compilation separate; the mixed core must link with the C++ driver/runtime.
- The libnaomi make rules default to C++11, so the project must explicitly set `CPPSTD := c++17`.
- Start with the upstream source list and conservative compatibility changes. Do not blindly import desktop compiler flags or enable host-specific optimizations.

## NAOMI memory and frame contract

The `s18_t` machine state contains substantial fixed-size ROM, RAM, palette, and device arrays. Allocate the machine state in static storage or from the heap; never put it on the SH-4 main thread's stack. The renderer also owns sizeable frame and priority buffers. Check the combined static and dynamic memory footprint against NAOMI 1's actual memory budget before adding caches or extra frame copies. A 256 MB or 512 MB NetDIMM does not increase system RAM.

The upstream renderer produces a CPU-side 32-bit ARGB framebuffer. The NAOMI display adapter converts it to libnaomi's 16-bit RGB0555 software framebuffer. The original 320x224 viewport is centred and enlarged 2x to 640x448 on a 640x480 output; wider 560-pixel views remain 1:1 and centred. This is a correctness-first CPU conversion path, not a performance claim. The upstream emulation frame cadence is 57.23 Hz (about 17.47 ms per frame); do not assume a full frame can be rendered inside that budget until measured on real NAOMI 1 hardware.

## Game-data loading and memory high-water

The core expects local extracted files through standard C file I/O; it does not require SDL or a desktop ZIP loader for these paths. `mw_load_roms()` reads the two 256 KiB 68000 program banks (`epr-13235.a6` and `epr-13234.a5`) and the 8 KiB FD1094 key (`317-0159.key`), then streams the program banks in 4 KiB chunks directly into the 512 KiB machine ROM buffer, avoiding the former two 256 KiB heap staging buffers. The key is required for the encrypted CPU path and must remain user-supplied local data.

`s18_video_init()` separately loads three tile ROM files (`mpr-13216.b1`, `mpr-13217.b2`, `mpr-13218.b3`) and four pairs of sprite ROM files:

- High-byte banks: `mpr-13231.a11`, `mpr-13230.a10`, `mpr-13229.a9`, `epr-13228.a8`.
- Low-byte banks: `mpr-13224.b11`, `mpr-13223.b10`, `mpr-13222.b9`, `epr-13221.b8`.

The protection MCU and sound board require additional files. Their loaders now reject truncated paths, failed seeks, incorrect file sizes, short reads, and close errors before reporting successful initialization:

- Protection MCU: `315-5437.ic4` (4 KiB).
- Sound program/data ROMs: `epr-13225.a4` (128 KiB), `mpr-13219.b4` (256 KiB), `mpr-13220.b5` (256 KiB), and `mpr-13249.b6` (256 KiB).

The sound device allocates a 2 MiB ROM region and its other runtime state on the heap; the MCU device is also heap-allocated. Include these allocations in the target memory high-water measurement. The sound ROM files are read directly into the sound device's allocated ROM area. The program-ROM interleave likewise uses two 4 KiB stack buffers rather than allocating another 512 KiB during startup.

### First-pass memory accounting (not a measured target result)

The pinned source gives a useful lower-bound estimate before the first hardware run:

- `s18_t`'s explicitly sized arrays total 707,616 bytes, before structure fields and the FD1094 state.
- The renderer's persistent frame and priority arrays total 627,200 bytes (`560 × 224 × 4` plus `560 × 224`).
- Decoded graphics assets reserve 786,432 bytes for tile data and 2,097,152 bytes for interleaved sprite data.
- The sound device reserves at least 2,301,952 bytes for its 2 MiB sound ROM, 8 KiB RAM, 64 KiB PCM RAM, and 65,536-sample signed-16-bit audio ring, before CPU/emulator state.

Those explicitly sized regions alone are approximately 6.22 MiB, excluding the MCU, allocator overhead, libnaomi state, stack, and other globals. The registered 4,096-sample stereo AICA ringbuffer is allocated in AICA sound RAM by libnaomi, not in SH-4 main RAM; the SH-4-side audio bridge's pending sample array is 2 KiB. Video loading reads tile planes directly into their final 768 KiB allocation and interleaves sprite ROM pairs through two 4 KiB buffers, reducing sprite staging from 512 KiB to 8 KiB. Across program, tile, and sprite loading, these changes eliminate 1.75 MiB of temporary heap staging; the program and sprite paths each use at most 8 KiB of chunk buffers during their separate loading stages. These are source-derived estimates, not measured free-RAM figures. NAOMI 1's available RAM must be measured after boot and during initialization before declaring the budget safe.

For the first full link, `CORE=1` now emits `build/naomi.map`. Preserve that map when diagnosing static placement or unexpected BSS growth; do not infer runtime heap headroom from the ELF map alone.

The video loader reads tile planes directly into their final allocation and streams each sprite ROM pair through two 4 KiB buffers before interleaving it into the persistent sprite buffer. The sound-board object now uses non-throwing allocation and reports allocation failure through the existing startup error path. The FD1094 decryptor's upstream cache could retain one 512 KiB decrypted ROM for every one of its 256 key states (up to 128 MiB). The NAOMI patch replaces that unbounded cache with a two-entry MRU cache: it retains the current program key and the IRQ key together, caps decrypted instruction ROM storage at 1 MiB, and returns an unmapped instruction value instead of aborting if an allocation fails. This is a source-derived upper bound, not a measured runtime footprint. Measure the actual peak allocation on target hardware; these changes reduce startup pressure but do not replace a real NAOMI 1 memory measurement. Do not copy game ROM files into this repository or CI artifacts.

The existing file-loading functions use `fopen`, `fread`, `fseek`, `ftell`, and `fclose`. libnaomi provides a read-only cartridge ROMFS that is appended to the executable image and mounted with `romfs_init_default()`. The full build packages the user's local ROM directory into this ROMFS; the host passes `rom:/` to MoonDancer, which constructs ordinary `rom://filename` paths. This avoids inventing a filesystem mount or relying on a host-side `/media/NAOMI` path at runtime. The NetDIMM carries the executable plus ROMFS data, while NAOMI system RAM remains a separate fixed resource.

## NAOMI runtime host layer

`naomi/system18_host.c` now owns the first complete host-side lifecycle: it keeps the machine in static storage, allocates temporary ROM/key staging buffers only during startup and frees them immediately after `s18_init()` copies them, loads the program ROMs, initializes the 68000 bridge and machine, loads video assets, creates the protection MCU and sound board, enables real audio synthesis, and starts the AICA bridge. Its frame function polls MIE/JVS, releases controls on a failed poll, runs one System 18 frame, pumps audio, renders the frame, converts it to RGB0555, and swaps the NAOMI framebuffer at vblank. Because libnaomi's default output mode is 60 Hz while System 18 runs at 57.23 Hz, the first host adds the nominal 807 microsecond period difference after each vblank; cabinet timing must still be measured and tuned on hardware. The caller must initialize libnaomi video first with `video_init(VIDEO_COLOR_1555)`, mount the embedded cartridge filesystem with `romfs_init_default()`, then call the start/frame/stop API with `rom:/` as the ROM directory. The full-build `main.c` now performs this sequence. Shutdown unwinds audio, MCU, video, and machine resources in reverse order. The video loader can partially allocate assets before reporting a missing ROM, so the host explicitly runs video shutdown on that failure path.

The full-build entrypoint is now wired to this host module. `CORE=1` enables the runtime, mounts the appended ROMFS, starts the System 18 host and runs frames. The default build remains the diagnostic ROM. This source-level integration has not yet been cross-compiled or booted.

## Runtime initialization contract

The upstream headless host establishes the integration order. The NAOMI host should preserve the same device lifecycle while replacing only the host I/O:

1. Keep the `s18_t` machine in static storage. Allocate the temporary 512 KiB program ROM / 8 KiB FD1094 key buffers from the heap during startup, then free them immediately after `s18_init()` copies them; do not copy the headless host's automatic local arrays onto the small main-thread stack.
2. Load and interleave the two program ROM banks plus the key with `mw_load_roms()`.
3. Call `s18_init()`, initialize the 68000 glue with `mw_m68k_init()`, then reset the CPU with `mw_m68k_reset()`.
4. Initialize graphics assets with `s18_video_init()`, then create the protection MCU with `s18_mcu_create()` and the sound board with `s18_audio_create()`. Check every return value; the MCU and sound devices are required for normal board operation.
5. Set the System 18 viewport to original 320x224 framing initially with `s18_set_view(&machine, 0)`. Do not enable the 560-pixel enhanced viewport until its output and cabinet framing are validated.
6. Each emulated frame, call `naomi_jvs_read_inputs()` to poll cabinet controls through the NAOMI MIE/JVS bridge, translate them into active-low `s18_inputs_t`, call `s18_set_inputs()`, run `s18_run_frame()`, render with `s18_render_frame()`, transfer the image, and present at vblank. The adapter maps the cabinet/player service controls and deliberately leaves all coin inputs inactive; no coin-meter implementation is required for the initial port.
7. On shutdown, destroy the audio and MCU devices, shut down video assets, and call `s18_shutdown()`.

The headless host calls `s18_audio_set_fast(1)` when it does not need captured audio. That mode still runs the Z80/MCU handshake but skips FM/PCM synthesis. A real game port that should produce sound must explicitly select synthesis mode (`s18_audio_set_fast(0)`) and drain samples with `s18_audio_read()`. The returned samples are mono signed 16-bit PCM at `s18_audio_sample_rate()` = 8,000,000 / 144 Hz (approximately 55.56 kHz). Bridge these to AICA deliberately; do not assume the emulator's sample rate matches libnaomi's default ringbuffer rate.

## Input and audio integration status

- Cabinet input is through the NAOMI's built-in MIE (Maple I/O Emulator) bridge to the JVS I/O board. `naomi/jvs_input.c` now provides the first System 18 active-low adapter. KOS identifies this device as `MAPLE_FUNC_MIE`; this is not a standard Dreamcast controller and the game must not poll `MAPLE_FUNC_CONTROLLER` devices for cabinet controls. No external serial connection is required.
- The pinned libnaomi implementation in `libnaomi/maple.c` already communicates with the MIE. `maple_request_jvs_buttons()` sends the MIE I/O request (`0x86`) with its optimised JVS button-read subcommand (`0x27`) and fetches the JVS report. The API name is historical; the data source is the cabinet's JVS I/O board through the NAOMI MIE bridge, not a Dreamcast gamepad.
- MoonDancer's `s18_inputs_t` fields are active-low. Preserve that polarity when translating the active/high JVS button values. The MIE panel status bits are PSW1 = cabinet TEST and PSW2 = cabinet SERVICE; the adapter maps PSW2 to System 18 service and intentionally does not map PSW1.
- Coin-meter reporting is intentionally out of scope for the initial port. The libnaomi optimised button report does not expose coin meters, and no extra JVS polling path or coin-counter emulation should be added unless a later requirement justifies it. The System 18 coin inputs remain inactive (released). Do not map service or TEST switches to coin.
- A first AICA bridge now exists in `naomi/audio_bridge.c`. It initializes libnaomi audio, registers a 16-bit stereo ringbuffer at the core's native sample rate (within libnaomi's documented 8–96 kHz range), and writes the mono core samples independently to the left and right channels. This uses libnaomi's `audio_write_mono_data()` API, avoiding an extra interleaved staging copy.
- The pinned libnaomi revision has a signed/unsigned comparison defect in both mono and stereo ringbuffer writers when available space is zero or negative. Apply `patches/libnaomi-audio-ringbuffer-availability.patch` before building/installing libnaomi; it makes zero/negative availability produce a zero-length write and keeps positive comparisons type-safe.
- The bridge uses a phase accumulator to schedule 970/971 samples per 57.23 Hz game frame. It retains separate left/right offsets when AICA accepts partial writes, so one channel cannot silently skip samples accepted by the other.
- Call `s18_audio_set_fast(0)` before running the game, then call `naomi_audio_start(audio)` after `s18_audio_create()`. Call `naomi_audio_pump_frame()` once after each `s18_run_frame()`. During shutdown call `naomi_audio_stop()` before `s18_audio_destroy()`.
- This is source-level integration only: the bridge has not yet been cross-compiled or measured on NAOMI 1. Confirm AICA underrun behavior, sustained timing, and audible output before treating audio as validated.
- The cabinet's actual JVS wiring and control mapping must be checked on the user's NAOMI 1 setup; do not assume emulator keyboard mappings are equivalent.

## Video adapter constraints

libnaomi's software framebuffer is a double-buffered, uncached VRAM surface. `video_framebuffer()` returns the buffer currently being drawn to; `video_display_on_vblank()` performs the display swap. The default libnaomi framebuffer is 640x480, while MoonDancer's output is 320x224 or up to 560x224. The current adapter centers the source image in that surface and assumes horizontal cabinet orientation. It must reject vertical orientation until a correct rotated-copy path is implemented.

The libnaomi `VIDEO_COLOR_1555` mode uses RGB0555 with no alpha threshold. Its pixel packing is `0x8000 | (R5 << 10) | (G5 << 5) | B5`. The top bit is set by the RGB0555 packing macro; it is not an alpha test. Conversion from ARGB8888 therefore uses the source's R/G/B channels and sets bit 15.

## Local source checkout and cross-compile target

The repository includes `naomi/fetch-moondancer.sh`. Run it from any working directory to create a sparse, detached checkout at `naomi/deps/moondancer`, pinned to the MoonDancer revision above. It fetches the core, headless host and trace-recompiler scripts, refuses to overwrite an existing checkout, verifies and applies `patches/moondancer-video-loader.patch`, `patches/moondancer-rom-loader.patch`, `patches/moondancer-program-rom-streaming.patch`, `patches/moondancer-tile-rom-streaming.patch`, `patches/moondancer-sprite-rom-streaming.patch`, `patches/moondancer-video-cleanup.patch`, `patches/moondancer-audio-allocation.patch`, `patches/moondancer-device-rom-validation.patch`, and `patches/moondancer-fd1094-cache.patch`; it also fetches the exact `arcade-decomp` decoder revision used by the generator. It also supplies the fixed local empty fallback for the host CMake build. The checkout and all derived files remain under the Git-ignored `naomi/deps/` directory. The video patch validates the initial ROM loader; the tile-streaming patch validates all three tile ROMs and checks the final tile-buffer allocation before reading; the sprite-streaming patch validates each high/low ROM pair and reduces temporary sprite staging from 512 KiB to 8 KiB and avoids zeroing the fully overwritten 2 MiB destination; the video-cleanup patch removes the superseded whole-file loader and a redundant sprite-allocation guard; the program-ROM streaming patch removes 512 KiB of temporary heap staging; the audio-allocation patch makes the large sound-board allocation fail cleanly rather than relying on throwing `new`; the device-ROM validation patch hardens MCU and sound ROM file loading; the ROM-loader patch checks path truncation and both file seeks before reading the program ROMs and FD1094 key.

After installing libnaomi and sourcing its environment:

```sh
cd naomi
sh fetch-moondancer.sh
make CORE=1 core-objects
```

The default `make` still builds only the small diagnostic ROM. `CORE=1 core-objects` compiles the full core source set, including `system18_host.c`, for SH-4 without requiring game ROMs/keys. For performance work, first place the 19 required local files in `naomi/roms/moonwalker/` (or set `ROM_DIR` to another directory), then run `sh generate-recompiler.sh [ROM_DIR]`. This builds MoonDancer's native headless interpreter on the development PC, records executed 68000 PCs, and runs its trace-guided static recompiler. The generated `src/generated_game.c` stays inside the ignored dependency checkout and is automatically selected by the NAOMI Makefile; it is derived from the user's ROM and must never be committed or redistributed. Without that generated file, the build uses the local empty tables and Musashi interpreter fallback, which is useful for bring-up but is not yet a performance claim. For a full executable, run `make CORE=1`. `check-romset.py` verifies all filenames and exact byte sizes and CRC32 values before `romfsgen` packages the 19 files into `build/romfs.bin`; `makerom.py` appends that data after the executable sections. The local ROM directory is Git-ignored.

The object files are written under `naomi/build/`, and both the dependency checkout and build directory are excluded from version control. Do not upload these intermediate objects as CI artifacts.

## Build and verification sequence

1. Establish a clean, reproducible libnaomi toolchain environment and build its minimal example.
2. Build the NAOMI diagnostic program and verify the resulting ROM header and entrypoints.
3. Build the core object files for SH-4 without the desktop front end.
4. Resolve compiler/linker incompatibilities without changing emulation behavior.
5. Generate local static 68000 translations from a headless interpreter trace, then build the full ROMFS-linked NAOMI executable using the local ROM/key set.
6. Verify boot, video, the cabinet service button and required player controls, audio, and sustained frame timing on real NAOMI 1 hardware. Coin input is not part of the initial acceptance test. Flycast is a secondary diagnostic only.

Do not upload large intermediate build directories or retain repeated CI artifacts. If CI is introduced, keep it to a compile/link check and retain only a small final binary when explicitly useful.

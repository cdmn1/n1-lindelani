# NAOMI 1 porting notes

This document records implementation constraints verified against the current MoonDancer source and Softdrink117/libnaomi APIs.

## Build contract

- Target: Sega NAOMI 1 / SH-4 little-endian.
- Toolchain documented by libnaomi: SH-4 GCC 9.4.0, ARM GCC 8.5.0, binutils 2.34, newlib 4.1.0.
- libnaomi's shared Makefile defaults `CPPSTD` to `c++11`; MoonDancer's CMake project requires C++17. Set `CPPSTD := c++17` in the NAOMI project Makefile before including `Makefile.base`.
- libnaomi's project Makefile is the supported pattern: `SRCS`, include `${NAOMI_BASE}/tools/Makefile.base`, then call `${MAKEROM}` with the binary section and entrypoints.

## Core boundary

The portable core is the source list in MoonDancer's `mwsystem18` target, plus Musashi and the MCU/Z80/FM dependencies. Do not compile the SDL2 front end, ImGui UI, desktop launcher, host-port implementation or desktop ZIP loader into the NAOMI executable.

The NAOMI build uses the local empty-table fallback and Musashi interpreter until a trace-guided `src/generated_game.c` has been generated from the user's own ROM. `naomi/generate-recompiler.sh` builds the headless interpreter on the development PC, records executed 68000 PCs and runs the pinned static recompiler. The generated C remains under the ignored `naomi/deps/` checkout and is automatically selected by the NAOMI Makefile; it must never be committed or redistributed.

## Machine state and memory

`s18_t` owns the 512 KiB program ROM image, FD1094 key/state, System 18 RAM and video-device RAM. Keep the machine object in static storage, not on the stack. The renderer additionally reserves about 612 KiB for its full-width frame and priority buffers, and `s18_video_init()` loads the three tile ROM parts (`mpr-13216.b1`, `mpr-13217.b2`, `mpr-13218.b3`) into heap memory. The upstream FD1094 decryptor cached a full 512 KiB decrypted ROM for every key state, potentially retaining 128 MiB. The NAOMI patch limits this to two MRU entries (1 MiB maximum), which retains the normal program key and interrupt key together while keeping memory bounded. Add explicit accounting for:

- `sizeof(s18_t)`;
- the renderer's 32-bit output frame (560 x 224 maximum in the current core);
- the priority bitmap;
- audio synthesis state and the PCM staging/ringbuffer;
- code, stack, libnaomi and any ROM/key storage.

The currently known fixed graphics/decryption allocations alone total about 4.35 MiB: 768 KiB tile ROM, 2 MiB sprite ROM, 560 x 224 x 5 bytes (about 612 KiB) for the renderer frame and priority buffers, and up to 1 MiB for the two-entry FD1094 cache. The sound-board object also contains fixed arrays for its 2 MiB sound ROM, 8 KiB Z80 RAM, 64 KiB PCM RAM and 128 KiB mono sample ring: about 2.20 MiB before its CPU/FM state. The `s18_t` machine structure is approximately 716 KiB by field accounting, not yet compiler-measured on SH-4. Together, the currently identified graphics/decryption, sound-array and machine-state footprints are roughly 7.25 MiB. This still excludes MCU/device overhead, code, stack, libnaomi, allocator overhead and temporary startup buffers; the exact total must be taken from the SH-4 link map and runtime measurements. A 256 MB or 512 MB NetDIMM is not extra SH-4 RAM. It is not a reason to allocate large buffers without accounting.

## NAOMI MIE/JVS input path

Use the NAOMI's built-in MIE (Maple I/O Emulator) bridge to the cabinet JVS I/O board. The established KallistiOS interface identifies this device as `MAPLE_FUNC_MIE`; it is **not** a standard Dreamcast controller, and the port must not enumerate or poll `MAPLE_FUNC_CONTROLLER` devices as its cabinet input source. No external serial adapter or serial connection is required.

The pinned libnaomi implementation has its own direct MIE/JVS path in `libnaomi/maple.c`. Its `maple_request_jvs_buttons()` function sends the MIE I/O request (`0x86`) with the optimised JVS button-read subcommand (`0x27`), then fetches and parses the JVS report. Despite the historical function naming, this is cabinet JVS input through the NAOMI MIE bridge, not Dreamcast gamepad polling. The returned `jvs_buttons_t` fields are active/high booleans.

MoonDancer's `s18_inputs_t` is active-low. Convert each cabinet switch by clearing the corresponding System 18 bit when the JVS input is active. Keep this translation in one explicit adapter; do not pass through libnaomi's generic controller mapping or assume Dreamcast button semantics.

**Coin input and coin-meter reporting are explicitly deferred from the initial port.** The System 18 coin inputs remain released/inactive; do not add a separate coin poll or coin-counter emulation. The initial input scope is the cabinet-panel SERVICE switch, player controls and start buttons. MIE panel PSW1 is TEST and PSW2 is SERVICE; the adapter maps PSW2 to System 18 service and does not map PSW1. Player service inputs remain separate. Do not map any TEST or SERVICE switch to coin.

System 18 P1/P2 direction and action bits are documented in `src/s18.h`. Coin/start/service signals live in `s18_inputs_t.service`. The JVS system TEST switch, cabinet-panel PSW1/PSW2, and NAOMI-board TEST input are distinct system controls; none should be invented as a player button. No external serial connection is required.

## Host-side regression tests

Host-compiler regression tests exercise the NAOMI adapters and System 18 host lifecycle without requiring the SH-4 toolchain or cabinet hardware. After fetching the pinned dependency checkout with `sh naomi/fetch-moondancer.sh`, run the complete seven-test suite from the repository root with:

```sh
sh naomi/tests/run-host-tests.sh
```

Individual tests can also be run separately:

```sh
sh naomi/tests/test-jvs-input.sh
sh naomi/tests/test-framebuffer.sh
sh naomi/tests/test-fd1094-cache.sh
sh naomi/tests/test-audio-bridge.sh
sh naomi/tests/test-system18-host.sh
sh naomi/tests/test-program-rom-loader.sh
sh naomi/tests/test-video-rom-loader.sh
```

The JVS test covers released defaults, P1/P2 directions and buttons, player start/service, PSW1 TEST versus PSW2 SERVICE, inactive coin bits and failed-poll handling. The framebuffer test covers ARGB8888-to-RGB0555 conversion, original-view 2x scaling, enhanced-view 1x centring, vblank swaps and invalid input rejection. The FD1094 cache test exercises normal/interrupt key retention, replacement of the least-recently-used slot and cleanup. It requires the pinned dependency checkout created by `sh naomi/fetch-moondancer.sh`. The audio bridge test stubs AICA and the core audio reader to exercise sample-rate rejection, ringbuffer-registration cleanup, sustained back-pressure, the 4096-frame queue cap, unequal partial left/right writes and stereo alignment. The System 18 host test exercises startup rollback at each initialization stage, cleanup order, retry after failure, duplicate-start rejection, released-input fallback after a failed JVS poll, frame errors and idempotent shutdown. The program-ROM loader test requires the pinned dependency checkout and checks synthetic high/low bank interleaving across chunk boundaries, key loading and truncated-file rejection. The video-ROM loader test includes the pinned video implementation directly and checks all three tile planes, all four sprite-bank interleaves, chunk boundaries, missing tile files, truncated sprite files and partial-initialization cleanup. These are host-side regression tests, not substitutes for SH-4 compilation or real NAOMI hardware validation.

## Video path

The current core's `s18_render_frame()` returns a CPU-side 32-bit ARGB framebuffer (pixels are initialized with `0xFF` alpha). The renderer owns a static 560 x 224 x 4-byte frame buffer (about 490 KiB) and a 560 x 224 priority bitmap (about 122 KiB), together roughly 612 KiB. Begin with a correct 320 x 224 image. `naomi/framebuffer.c` now contains the first presentation adapter: it converts ARGB8888 pixels to libnaomi's RGB0555 software framebuffer, centers the source at native 1:1 size, and clears unused borders. This is intentionally a correctness baseline, not a performance claim. The adapter swaps the framebuffer at vblank and adds an initial nominal 807 microsecond delay to match the System 18 57.23 Hz cadence against libnaomi's default 60 Hz mode; actual cabinet timing still needs measurement. The final implementation should use a measured low-copy path or PowerVR texture upload.

Do not mix software framebuffer drawing with TA rendering in the wrong order: libnaomi documents that TA rendering overwrites the framebuffer and software drawing should happen after `ta_render()` and before `video_display_on_vblank()`.

## Audio path

MoonDancer exposes mono signed 16-bit PCM through `s18_audio_read()` at approximately 55.56 kHz. `naomi/audio_bridge.c` registers libnaomi's 16-bit stereo ringbuffer at that native rate and duplicates the mono stream using `audio_write_mono_data()` independently for left and right channels. It schedules 970/971 samples per 57.23 Hz frame and retains partial-write offsets. If AICA back-pressure persists, the bridge caps unsent source audio at 4096 frames (about 74 ms) by discarding the oldest not-yet-submitted samples; it never discards a partially submitted stereo chunk, preserving left/right alignment and preventing unbounded latency. The pinned libnaomi build must include `patches/libnaomi-audio-ringbuffer-availability.patch`, which prevents signed/unsigned availability errors in the mono/stereo ringbuffer writers. Keep MCU/Z80 timing active even when synthesis is muted during host-side trace generation.

## Persistent data

The full NAOMI build packages the user's 19 validated ROM/key files into libnaomi's read-only cartridge ROMFS using `romfsgen`, then appends that data to the NetDIMM image with `makerom.py`. `main.c` mounts it with `romfs_init_default()` and passes `rom:/` to the System 18 host; the loader accesses ordinary `rom://filename` paths through stdio. `check-romset.py` validates exact filenames, sizes and CRC32 values before packaging. The local ROM directory, temporary ROM ZIP and generated ROM-derived C stay under Git-ignored paths. NVRAM persistence is a later task; do not assume the ROMFS is writable or commit any proprietary payload.

## Frame budget

The System 18 core targets 57.23 Hz, or approximately 17.47 ms per emulated frame. Record separate timings for CPU/device execution, rendering and audio synthesis. Only hardware profiling can establish whether the NAOMI 1 can sustain full speed.

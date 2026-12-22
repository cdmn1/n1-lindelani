# NAOMI 1 porting notes

This document records implementation constraints verified against the current MoonDancer source and Softdrink117/libnaomi APIs.

## Build contract

- Target: Sega NAOMI 1 / SH-4 little-endian.
- Toolchain documented by libnaomi: SH-4 GCC 9.4.0, ARM GCC 8.5.0, binutils 2.34, newlib 4.1.0.
- libnaomi's shared Makefile defaults `CPPSTD` to `c++11`; MoonDancer's CMake project requires C++17. Set `CPPSTD := c++17` in the NAOMI project Makefile before including `Makefile.base`.
- libnaomi's project Makefile is the supported pattern: `SRCS`, include `${NAOMI_BASE}/tools/Makefile.base`, then call `${MAKEROM}` with the binary section and entrypoints.

## Core boundary

The portable core is the source list in MoonDancer's `mwsystem18` target, plus Musashi and the MCU/Z80/FM dependencies. Do not compile the SDL2 front end, ImGui UI, desktop launcher, host-port implementation or desktop ZIP loader into the NAOMI executable.

The first core build should deliberately use `src/generated_game_empty.c` and the Musashi interpreter. The generated recompiler source is ROM-derived and remains a local build product.

## Machine state and memory

`s18_t` owns the 512 KiB program ROM image, FD1094 key/state, System 18 RAM and video-device RAM. Keep the machine object in static storage, not on the stack. Add explicit accounting for:

- `sizeof(s18_t)`;
- the renderer's 32-bit output frame (560 x 224 maximum in the current core);
- the priority bitmap;
- audio synthesis state and the PCM staging/ringbuffer;
- code, stack, libnaomi and any ROM/key storage.

A 256 MB or 512 MB NetDIMM is not extra SH-4 RAM. It is not a reason to allocate large buffers without accounting.

## JVS mapping

MoonDancer's `s18_inputs_t` is active-low. The libnaomi `jvs_buttons_t` fields are active/high booleans. Poll via `maple_poll_buttons()` and `maple_buttons_held()` (or request the raw JVS packet) once per frame, then clear the corresponding bit in the System 18 byte for each pressed control.

System 18 P1/P2 direction and action bits are documented in `src/s18.h`. Coin/start/service signals live in `s18_inputs_t.service`. Do not conflate the cabinet's JVS button numbering with System 18's logical button numbering; keep the mapping in one explicit table and verify it on the cabinet.

## Video path

The current core's `s18_render_frame()` returns a CPU-side 32-bit framebuffer. Begin with a correct 320 x 224 image. The libnaomi software framebuffer is uncached VRAM, while its TA/PowerVR path has separate render-list requirements. A first implementation can use the software framebuffer as a correctness baseline; the final implementation should upload/convert into a PowerVR texture or use another measured low-copy path.

Do not mix software framebuffer drawing with TA rendering in the wrong order: libnaomi documents that TA rendering overwrites the framebuffer and software drawing should happen after `ta_render()` and before `video_display_on_vblank()`.

## Audio path

MoonDancer exposes `s18_audio_read()` and `s18_audio_sample_rate()`. libnaomi exposes `audio_register_ringbuffer()` and `audio_write_stereo_data()`. The port needs to convert the core's mono samples to interleaved stereo initially (duplicate L/R), then write bounded chunks while tracking partial writes/underruns. Keep MCU/Z80 timing active even when the audio output is disabled during bring-up.

## Persistent data

The desktop `romdir` convention is not a NAOMI storage design. The port needs an explicit ROM/key source and NVRAM destination supported by libnaomi's POSIX/cart/ROMFS facilities. ROMs, keys and generated game code must remain local and untracked. Do not commit any proprietary payload or ask CI to fetch it.

## Frame budget

The System 18 core targets 57.23 Hz, or approximately 17.47 ms per emulated frame. Record separate timings for CPU/device execution, rendering and audio synthesis. Only hardware profiling can establish whether the NAOMI 1 can sustain full speed.

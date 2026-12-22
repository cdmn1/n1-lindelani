# N1 Lindelani

Native Sega NAOMI port investigation for [MoonDancer](https://github.com/sergiomanzur/MoonDancer), the independent Michael Jackson's Moonwalker (Sega System 18) runtime.

## Goal

Run MoonDancer on real Sega NAOMI hardware through the existing NetDIMM netboot workflow. This is a native SH-4/NAOMI target, not a PC emulator hosted on another device.

## Important constraints

MoonDancer currently targets desktop/mobile hosts. Its SDL2 front end, ImGui UI, desktop filesystem/preferences, and host audio/input paths are not NAOMI-compatible.

The System 18 machine core is the most promising reusable component, but it still needs a NAOMI platform layer:

- SH-4 cross-compilation with the [libnaomi toolchain](https://github.com/DragonMinded/libnaomi).
- NAOMI video output using the PowerVR graphics hardware (the current renderer produces a software framebuffer).
- NAOMI/JVS input mapping.
- NAOMI audio output and timing.
- ROM loading and persistent NVRAM using NAOMI-accessible storage.
- Frame pacing and performance validation on real hardware.

The MoonDancer repository does not ship `src/generated_game.c`. Its README says this file is generated locally from the user's own ROM and must not be redistributed. The fallback `src/generated_game_empty.c` uses the Musashi interpreter; performance on the NAOMI is unknown and must be measured rather than assumed.

No ROMs, keys, generated game code, or copyrighted game assets belong in this repository.

## Development approach

1. **Portability audit:** isolate the System 18 core from SDL/UI/desktop dependencies; identify compiler, threading, memory, and floating-point assumptions.
2. **NAOMI bring-up:** build a minimal libnaomi application that initializes video, input, audio, and reports frame timing.
3. **Core integration:** compile and link the reusable MoonDancer machine core for SH-4, initially with a headless/framebuffer diagnostic path.
4. **Video and input:** present the System 18 frame on NAOMI and map JVS controls, coin, start, and service inputs.
5. **Audio and persistence:** integrate sound output and NVRAM save/load.
6. **Performance:** profile frame time on hardware; optimize the renderer and CPU execution path as required.
7. **Netboot release:** package a tested NAOMI executable for the existing NetDIMM workflow.

## Status

Initial repository scaffold only. No NAOMI build or hardware test has been completed yet.
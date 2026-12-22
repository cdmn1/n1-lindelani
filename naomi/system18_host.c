#include <stdint.h>
#include <stdlib.h>

#include "audio_bridge.h"
#include "framebuffer.h"
#include "jvs_input.h"
#include "system18_host.h"
#include "mcu.h"
#include "rom_loader.h"
#include "s18.h"
#include "sound.h"
#include "video.h"

/* MoonDancer's 68000 bridge entrypoints are implemented in m68k_glue.c. */
void mw_m68k_init(s18_t *machine);
void mw_m68k_reset(s18_t *machine);

/*
 * Keep the large machine state out of the SH-4 startup stack. ROM staging
 * buffers are allocated only during startup and released immediately after
 * s18_init() copies them into the machine state.
 */
static s18_t machine;
static s18_mcu_t *protection_mcu;
static s18_audio_t *sound_board;
static int machine_initialized;
static int video_initialized;
static int running;

int naomi_system18_start(const char *rom_directory)
{
    uint8_t *program_rom;
    uint8_t *fd1094_key;

    if (!rom_directory || running || machine_initialized) {
        return -1;
    }

    program_rom = (uint8_t *)malloc(0x80000);
    fd1094_key = (uint8_t *)malloc(0x2000);
    if (!program_rom || !fd1094_key) {
        free(program_rom);
        free(fd1094_key);
        return -1;
    }

    if (mw_load_roms(rom_directory, program_rom, fd1094_key) != 0) {
        free(program_rom);
        free(fd1094_key);
        return -1;
    }

    s18_init(&machine, program_rom, fd1094_key);
    free(program_rom);
    free(fd1094_key);
    machine_initialized = 1;

    mw_m68k_init(&machine);
    mw_m68k_reset(&machine);

    /* The upstream loader can allocate tile/sprite buffers before a later
     * ROM read fails, so mark it active before entering the initializer. */
    video_initialized = 1;
    if (s18_video_init(&machine, rom_directory) != 0) {
        naomi_system18_stop();
        return -1;
    }

    protection_mcu = s18_mcu_create(&machine, rom_directory);
    if (!protection_mcu) {
        naomi_system18_stop();
        return -1;
    }

    sound_board = s18_audio_create(&machine, rom_directory);
    if (!sound_board) {
        naomi_system18_stop();
        return -1;
    }

    /* The headless host uses fast mode when it doesn't need real audio.
     * NAOMI must synthesize samples and send them to the AICA bridge. */
    s18_audio_set_fast(0);
    if (naomi_audio_start(sound_board) != 0) {
        naomi_system18_stop();
        return -1;
    }

    s18_set_view(&machine, 0);
    running = 1;
    return 0;
}

int naomi_system18_frame(void)
{
    s18_inputs_t inputs;
    uint32_t *pixels;

    if (!running) {
        return -1;
    }

    /* A failed poll releases controls rather than leaving a stuck input. */
    inputs.p1 = 0xFF;
    inputs.p2 = 0xFF;
    inputs.p3 = 0xFF;
    inputs.service = 0xFF;
    inputs.coinage = 0xFF;
    inputs.dsw = 0xFD;
    (void)naomi_jvs_read_inputs(&inputs);

    s18_set_inputs(&machine, &inputs);
    s18_run_frame(&machine);
    naomi_audio_pump_frame();

    pixels = s18_render_frame(&machine);
    if (!pixels) {
        return -1;
    }

    if (naomi_present_argb8888(pixels, (unsigned int)machine.view_w,
                               S18_SCREEN_H) != 0) {
        return -1;
    }

    return 0;
}

void naomi_system18_stop(void)
{
    if (sound_board) {
        naomi_audio_stop();
        s18_audio_destroy(sound_board);
        sound_board = 0;
    }

    if (protection_mcu) {
        s18_mcu_destroy(protection_mcu);
        protection_mcu = 0;
    }

    if (video_initialized) {
        s18_video_shutdown();
        video_initialized = 0;
    }

    if (machine_initialized) {
        s18_shutdown(&machine);
        machine_initialized = 0;
    }

    running = 0;
}

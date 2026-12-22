#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "system18_host.h"
#include "s18.h"
#include "rom_loader.h"
#include "video.h"
#include "mcu.h"
#include "sound.h"

static int rom_result;
static int video_result;
static int mcu_fail;
static int audio_fail;
static int audio_start_result;
static int poll_result;
static int present_result;
static int render_null;

static unsigned int init_count;
static unsigned int shutdown_count;
static unsigned int video_init_count;
static unsigned int video_shutdown_count;
static unsigned int mcu_create_count;
static unsigned int mcu_destroy_count;
static unsigned int audio_create_count;
static unsigned int audio_destroy_count;
static unsigned int audio_start_count;
static unsigned int audio_stop_count;
static unsigned int audio_pump_count;
static unsigned int frame_count;
static unsigned int present_count;

struct s18_mcu { int marker; };

static int fast_mode;
static s18_inputs_t last_inputs;
static uint8_t pixels[320 * 224];
static s18_mcu_t mcu_instance;
static s18_audio_t audio_instance;

int mw_load_roms(const char *dir, uint8_t *rom, uint8_t *key)
{
    (void)dir;
    memset(rom, 1, 0x80000);
    memset(key, 2, 0x2000);
    return rom_result;
}

void s18_init(s18_t *machine, const uint8_t *rom, const uint8_t *key)
{
    (void)rom;
    (void)key;
    ++init_count;
    machine->view_w = 320;
}

void s18_shutdown(s18_t *machine)
{
    (void)machine;
    ++shutdown_count;
}

void s18_set_view(s18_t *machine, int enhanced)
{
    (void)enhanced;
    machine->view_w = 320;
}

void mw_m68k_init(s18_t *machine) { (void)machine; }
void mw_m68k_reset(s18_t *machine) { (void)machine; }

int s18_video_init(s18_t *machine, const char *dir)
{
    (void)machine;
    (void)dir;
    ++video_init_count;
    return video_result;
}

void s18_video_shutdown(void) { ++video_shutdown_count; }

s18_mcu_t *s18_mcu_create(s18_t *machine, const char *dir)
{
    (void)machine;
    (void)dir;
    ++mcu_create_count;
    return mcu_fail ? NULL : &mcu_instance;
}

void s18_mcu_destroy(s18_mcu_t *mcu)
{
    assert(mcu == &mcu_instance);
    ++mcu_destroy_count;
}

s18_audio_t *s18_audio_create(s18_t *machine, const char *dir)
{
    (void)machine;
    (void)dir;
    ++audio_create_count;
    return audio_fail ? NULL : &audio_instance;
}

void s18_audio_destroy(s18_audio_t *audio)
{
    assert(audio == &audio_instance);
    ++audio_destroy_count;
}

void s18_audio_set_fast(int fast) { fast_mode = fast; }

int naomi_audio_start(s18_audio_t *audio)
{
    assert(audio == &audio_instance);
    ++audio_start_count;
    return audio_start_result;
}

void naomi_audio_pump_frame(void) { ++audio_pump_count; }
void naomi_audio_stop(void) { ++audio_stop_count; }

int naomi_jvs_read_inputs(s18_inputs_t *out)
{
    (void)out;
    return poll_result;
}

void s18_set_inputs(s18_t *machine, const s18_inputs_t *inputs)
{
    machine->inputs = *inputs;
    last_inputs = *inputs;
}

void s18_run_frame(s18_t *machine)
{
    (void)machine;
    ++frame_count;
}

uint32_t *s18_render_frame(s18_t *machine)
{
    (void)machine;
    return render_null ? NULL : (uint32_t *)pixels;
}

int naomi_present_argb8888(const uint32_t *source,
                           unsigned int width, unsigned int height)
{
    assert(source != NULL);
    assert(width == 320);
    assert(height == 224);
    ++present_count;
    return present_result;
}

static void reset_scenario(void)
{
    rom_result = 0;
    video_result = 0;
    mcu_fail = 0;
    audio_fail = 0;
    audio_start_result = 0;
    poll_result = 0;
    present_result = 0;
    render_null = 0;
}

int main(void)
{
    reset_scenario();
    rom_result = -1;
    assert(naomi_system18_start("rom:/") == -1);
    assert(strcmp(naomi_system18_error(),
                  "Program ROM or FD1094 key could not be loaded") == 0);
    assert(init_count == 0 && shutdown_count == 0);

    reset_scenario();
    video_result = -1;
    assert(naomi_system18_start("rom:/") == -1);
    assert(video_shutdown_count == 1 && shutdown_count == 1);
    assert(mcu_create_count == 0 && audio_create_count == 0);

    reset_scenario();
    mcu_fail = 1;
    assert(naomi_system18_start("rom:/") == -1);
    assert(video_shutdown_count == 2 && shutdown_count == 2);
    assert(mcu_create_count == 1 && mcu_destroy_count == 0);

    reset_scenario();
    audio_fail = 1;
    assert(naomi_system18_start("rom:/") == -1);
    assert(mcu_destroy_count == 1);
    assert(video_shutdown_count == 3 && shutdown_count == 3);

    reset_scenario();
    audio_start_result = -1;
    assert(naomi_system18_start("rom:/") == -1);
    assert(audio_stop_count == 1 && audio_destroy_count == 1);
    assert(mcu_destroy_count == 2);
    assert(video_shutdown_count == 4 && shutdown_count == 4);

    reset_scenario();
    assert(naomi_system18_start("rom:/") == 0);
    assert(strcmp(naomi_system18_error(), "Unknown runtime error") == 0);
    assert(fast_mode == 0);
    assert(naomi_system18_start("rom:/") == -1);

    /* A failed JVS poll must leave the host's released defaults in place. */
    poll_result = -1;
    assert(naomi_system18_frame() == 0);
    assert(last_inputs.p1 == 0xFF && last_inputs.p2 == 0xFF);
    assert(last_inputs.p3 == 0xFF && last_inputs.service == 0xFF);
    assert(last_inputs.coinage == 0xFF && last_inputs.dsw == 0xFD);
    assert(frame_count == 1 && audio_pump_count == 1 && present_count == 1);

    render_null = 1;
    assert(naomi_system18_frame() == -1);
    assert(strcmp(naomi_system18_error(),
                  "System 18 renderer returned no frame") == 0);

    render_null = 0;
    present_result = -1;
    assert(naomi_system18_frame() == -1);
    assert(strcmp(naomi_system18_error(),
                  "NAOMI framebuffer format or orientation is unsupported") == 0);

    naomi_system18_stop();
    naomi_system18_stop();
    assert(audio_stop_count == 2 && audio_destroy_count == 2);
    assert(mcu_destroy_count == 3);
    assert(video_shutdown_count == 5 && shutdown_count == 5);

    puts("System 18 host lifecycle, rollback, retry, input fallback and frame-error tests passed");
    return 0;
}

#include "framebuffer.h"

#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include <sys/time.h>

#include <naomi/video.h>
#include <naomi/timer.h>

/*
 * libnaomi VIDEO_COLOR_1555 stores pixels as:
 *   bit 15: set by RGB0555 packing, bits 10..14: red, bits 5..9: green,
 *   bits 0..4: blue. There is no alpha-threshold test in this mode.
 *
 * MoonDancer's renderer produces 0xAARRGGBB pixels. Keep this deliberately
 * simple first: a CPU conversion into the uncached software framebuffer.
 * It is a correctness baseline, not the final performance path.
 */
static int framebuffer_cleared;

static int perf_ready;
static unsigned int perf_enabled;
static unsigned int perf_blocks;
static unsigned int perf_compiled_percent;
static unsigned int perf_compiled_calls;
static unsigned int perf_fallback_calls;
static unsigned int perf_last_miss_pc;
static unsigned int timing_run_us, timing_audio_us, timing_render_us;
static unsigned int timing_convert_us, timing_wait_us;

/* Renderer timing is summarized in 120-frame windows so static and busy
 * scenes can be compared without relying on a single-frame reading. */
static unsigned int render_window_frames;
static unsigned long long render_window_total_us;
static unsigned int render_window_min_us = 0xFFFFFFFFu;
static unsigned int render_window_max_us;
static unsigned int render_avg_us;
static unsigned int render_min_us;
static unsigned int render_max_us;
static unsigned int renderer_prep_us, renderer_tile_us;
static unsigned int renderer_map_us, renderer_text_us;
static unsigned int renderer_vdp_us, renderer_sprite_us;

static unsigned long long frame_clock_us(void)
{
    struct timeval tv;
    gettimeofday(&tv, 0);
    return (unsigned long long)tv.tv_sec * 1000000ull + (unsigned long long)tv.tv_usec;
}

void naomi_renderer_breakdown_update(unsigned int prep_us,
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
}

void naomi_frame_timing_update(unsigned int run_us, unsigned int audio_us,
                               unsigned int render_us)
{
    timing_run_us = run_us;
    timing_audio_us = audio_us;
    timing_render_us = render_us;

    render_window_total_us += render_us;
    if (render_us < render_window_min_us)
        render_window_min_us = render_us;
    if (render_us > render_window_max_us)
        render_window_max_us = render_us;
    render_window_frames++;

    if (render_window_frames >= 120u) {
        render_avg_us = (unsigned int)(render_window_total_us / render_window_frames);
        render_min_us = render_window_min_us;
        render_max_us = render_window_max_us;
        render_window_frames = 0;
        render_window_total_us = 0;
        render_window_min_us = 0xFFFFFFFFu;
        render_window_max_us = 0;
    } else if (render_window_frames == 1u) {
        /* Show useful live numbers during the first two seconds after boot. */
        render_avg_us = render_us;
        render_min_us = render_us;
        render_max_us = render_us;
    } else {
        render_avg_us = (unsigned int)(render_window_total_us / render_window_frames);
        render_min_us = render_window_min_us;
        render_max_us = render_window_max_us;
    }
}

/* Called by the 68000 bridge; values are copied for the next video frame. */
void naomi_perf_update(unsigned int enabled, unsigned int blocks,
                       unsigned long long compiled_cycles,
                       unsigned long long fallback_cycles,
                       unsigned int compiled_calls,
                       unsigned int fallback_calls,
                       unsigned int last_miss_pc)
{
    unsigned long long total = compiled_cycles + fallback_cycles;
    perf_enabled = enabled;
    perf_blocks = blocks;
    perf_compiled_percent = total
        ? (unsigned int)((compiled_cycles * 100ull) / total) : 0;
    perf_compiled_calls = compiled_calls;
    perf_fallback_calls = fallback_calls;
    perf_last_miss_pc = last_miss_pc;
    perf_ready = 1;
}

static inline uint16_t argb8888_to_rgb0555(uint32_t pixel)
{
    uint16_t red = (uint16_t)((pixel >> 19) & 0x1F);
    uint16_t green = (uint16_t)((pixel >> 11) & 0x1F);
    uint16_t blue = (uint16_t)((pixel >> 3) & 0x1F);
    return (uint16_t)(0x8000 | (red << 10) | (green << 5) | blue);
}

int naomi_present_argb8888(const uint32_t *source,
                           unsigned int source_width,
                           unsigned int source_height)
{
    /* Direct row-major copies are only correct in horizontal orientation. */
    if (!source || !source_width || !source_height || video_depth() != 2 || video_is_vertical())
        return -1;

    uint16_t *destination = (uint16_t *)video_framebuffer();
    unsigned int screen_width = video_width();
    unsigned int screen_height = video_height();
    if (!destination || !screen_width || !screen_height)
        return -1;

    unsigned long long convert_start_us = frame_clock_us();

    /*
     * The original System 18 viewport is 320x224. On the NAOMI's 640x480
     * output, integer 2x scaling gives a 640x448 image with 16-pixel
     * top/bottom borders. Wider 560-pixel views remain 1:1 and centred.
     */
    unsigned int scale = 1;
    while (source_width <= screen_width / (scale + 1) &&
           source_height <= screen_height / (scale + 1))
        ++scale;

    /* The game image dimensions and viewport are fixed after startup. Clear
     * the framebuffer once to establish black borders; clearing all 640x480
     * pixels on every frame needlessly doubles uncached VRAM traffic. */
    if (!framebuffer_cleared) {
        video_fill_screen(rgb(0, 0, 0));
        framebuffer_cleared = 1;
    }

    if (scale > 1)
    {
        unsigned int output_width = source_width * scale;
        unsigned int output_height = source_height * scale;
        unsigned int destination_x = (screen_width - output_width) / 2;
        unsigned int destination_y = (screen_height - output_height) / 2;

        for (unsigned int y = 0; y < source_height; ++y)
        {
            const uint32_t *src = source + y * source_width;
            unsigned int output_y = destination_y + y * scale;
            uint16_t *first_row = destination +
                output_y * screen_width + destination_x;

            /* The common NAOMI mode is exactly 2x. Pack the two identical
             * RGB0555 pixels into one aligned 32-bit store, halving the
             * number of uncached framebuffer write transactions. */
            if (scale == 2 && (((uintptr_t)first_row & 3u) == 0))
            {
                uint32_t *dst32 = (uint32_t *)first_row;
                for (unsigned int x = 0; x < source_width; ++x)
                {
                    uint32_t pixel = argb8888_to_rgb0555(src[x]);
                    uint32_t pair = pixel | (pixel << 16);
                    dst32[x] = pair;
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
            }

            for (unsigned int sy = 1; sy < scale; ++sy)
            {
                uint16_t *next_row = first_row + sy * screen_width;
                memcpy(next_row, first_row, output_width * sizeof(uint16_t));
            }
        }
    }
    else
    {
        unsigned int copy_width = source_width < screen_width ? source_width : screen_width;
        unsigned int copy_height = source_height < screen_height ? source_height : screen_height;
        unsigned int source_x = (source_width - copy_width) / 2;
        unsigned int source_y = (source_height - copy_height) / 2;
        unsigned int destination_x = (screen_width - copy_width) / 2;
        unsigned int destination_y = (screen_height - copy_height) / 2;

        for (unsigned int y = 0; y < copy_height; ++y)
        {
            const uint32_t *src = source + (source_y + y) * source_width + source_x;
            uint16_t *dst = destination + (destination_y + y) * screen_width + destination_x;
            for (unsigned int x = 0; x < copy_width; ++x)
                dst[x] = argb8888_to_rgb0555(src[x]);
        }
    }

    timing_convert_us = (unsigned int)(frame_clock_us() - convert_start_us);

    /* Keep diagnostics in the top border so they do not cover gameplay. */
    if (perf_ready) {
        video_draw_debug_text(
            8, 0, rgb(255, 255, 255),
            "M68K R:%s B:%u C:%u%% CC:%u FC:%u PC:%06X",
            perf_enabled ? "ON" : "OFF",
            perf_blocks,
            perf_compiled_percent,
            perf_compiled_calls,
            perf_fallback_calls,
            perf_last_miss_pc);
        video_draw_debug_text(
            8, 8, rgb(255, 255, 0),
            "RUN:%lu AUD:%lu RND:%lu FB:%lu WAIT:%lu us",
            (unsigned long)timing_run_us,
            (unsigned long)timing_audio_us,
            (unsigned long)timing_render_us,
            (unsigned long)timing_convert_us,
            (unsigned long)timing_wait_us);
        video_draw_debug_text(
            8, 16, rgb(0, 255, 255),
            "RND 120f AVG:%lu MIN:%lu MAX:%lu us",
            (unsigned long)render_avg_us,
            (unsigned long)render_min_us,
            (unsigned long)render_max_us);
        video_draw_debug_text(
            8, 24, rgb(255, 128, 0),
            "MAP:%lu TXT:%lu VDP:%lu us",
            (unsigned long)renderer_map_us,
            (unsigned long)renderer_text_us,
            (unsigned long)renderer_vdp_us);
        video_draw_debug_text(
            8, 32, rgb(255, 128, 0),
            "PREP:%lu TILE:%lu SPR:%lu us",
            (unsigned long)renderer_prep_us,
            (unsigned long)renderer_tile_us,
            (unsigned long)renderer_sprite_us);
    }

    unsigned long long wait_start_us = frame_clock_us();
    video_display_on_vblank();
    /* libnaomi's default output is 60 Hz; System 18 runs at 57.23 Hz.
     * Add the nominal 807 us period difference after each vblank. */
    timer_wait(807);
    timing_wait_us = (unsigned int)(frame_clock_us() - wait_start_us);
    return 0;
}

#include "framebuffer.h"

#include <stddef.h>
#include <stdint.h>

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

    unsigned int copy_width = source_width < screen_width ? source_width : screen_width;
    unsigned int copy_height = source_height < screen_height ? source_height : screen_height;
    unsigned int source_x = (source_width - copy_width) / 2;
    unsigned int source_y = (source_height - copy_height) / 2;
    unsigned int destination_x = (screen_width - copy_width) / 2;
    unsigned int destination_y = (screen_height - copy_height) / 2;

    /* Clear the screen so that smaller source images have clean borders. */
    video_fill_screen(rgb(0, 0, 0));

    for (unsigned int y = 0; y < copy_height; ++y)
    {
        const uint32_t *src = source + (source_y + y) * source_width + source_x;
        uint16_t *dst = destination + (destination_y + y) * screen_width + destination_x;
        for (unsigned int x = 0; x < copy_width; ++x)
            dst[x] = argb8888_to_rgb0555(src[x]);
    }

    video_display_on_vblank();
    /* libnaomi's default output is 60 Hz; System 18 runs at 57.23 Hz.
     * Add the nominal 807 us period difference after each vblank. */
    timer_wait(807);
    return 0;
}

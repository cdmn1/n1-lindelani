#include <stdint.h>
#include <naomi/video.h>

/* First hardware milestone: prove the NAOMI 1 video path and NetDIMM boot. */
void main(void)
{
    uint32_t frame = 0;

    video_init(VIDEO_COLOR_1555);
    video_set_background_color(rgb(8, 12, 24));

    while (1)
    {
        video_fill_screen(rgb(8, 12, 24));
        video_draw_debug_text(24, 32, rgb(255, 255, 255), "N1 LINDELANI");
        video_draw_debug_text(24, 56, rgb(80, 220, 160), "NAOMI 1 VIDEO BRING-UP");
        video_draw_debug_text(24, 88, rgb(220, 220, 220), "NetDIMM boot successful");
        video_draw_debug_text(24, 112, rgb(220, 220, 220), "PowerVR video initialized");
        video_draw_debug_text(24, 152, rgb(255, 210, 80), "Frame: %lu", (unsigned long)frame++);
        video_display_on_vblank();
    }
}

/* libnaomi's ROM format supports a separate test entrypoint. */
void test(void)
{
    video_init(VIDEO_COLOR_1555);
    video_set_background_color(rgb(8, 12, 24));

    while (1)
    {
        video_fill_screen(rgb(8, 12, 24));
        video_draw_debug_text(24, 32, rgb(255, 255, 255), "N1 LINDELANI TEST MODE");
        video_display_on_vblank();
    }
}
#include <stdint.h>
#include <naomi/video.h>

#ifdef LINDELANI_CORE
#include <naomi/romfs.h>
#include "system18_host.h"

static void show_status(const char *message)
{
    video_fill_screen(rgb(8, 12, 24));
    video_draw_debug_text(24, 32, rgb(255, 255, 255), "N1 LINDELANI");
    video_draw_debug_text(24, 64, rgb(80, 220, 160), "%s", message);
    video_display_on_vblank();
}

static void show_error(const char *message)
{
    while (1)
    {
        video_fill_screen(rgb(8, 12, 24));
        video_draw_debug_text(24, 32, rgb(255, 255, 255), "N1 LINDELANI");
        video_draw_debug_text(24, 64, rgb(255, 100, 100), "%s", message);
        video_display_on_vblank();
    }
}

/* Native System 18 runtime. The user-supplied ROM set is embedded in the
 * NetDIMM image and exposed by libnaomi's read-only cartridge ROMFS. */
void main(void)
{
    video_init(VIDEO_COLOR_1555);
    video_set_background_color(rgb(8, 12, 24));
    show_status("BOOT 1: VIDEO INITIALIZED");

    show_status("BOOT 2: MOUNTING CARTRIDGE ROMFS");
    if (romfs_init_default() != 0)
    {
        show_error("Cartridge ROMFS could not be mounted");
    }

    /* rom:/ + /filename becomes the POSIX path rom://filename. */
    show_status("BOOT 3: STARTING SYSTEM 18");
    if (naomi_system18_start("rom:/") != 0)
    {
        romfs_free_default();
        show_error(naomi_system18_error());
    }

    show_status("BOOT 4: ENTERING GAME LOOP");
    while (naomi_system18_frame() == 0)
    {
    }

    naomi_system18_stop();
    romfs_free_default();
    show_error(naomi_system18_error());
}

#else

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

#endif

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

#ifndef LINDELANI_TEST_VIDEO_H
#define LINDELANI_TEST_VIDEO_H
#include <stdint.h>
unsigned int video_depth(void);
int video_is_vertical(void);
uint16_t *video_framebuffer(void);
unsigned int video_width(void);
unsigned int video_height(void);
void video_fill_screen(uint16_t color);
void video_display_on_vblank(void);
static inline uint16_t rgb(unsigned int r, unsigned int g, unsigned int b)
{
    return (uint16_t)(0x8000u | ((r & 31u) << 10) | ((g & 31u) << 5) | (b & 31u));
}
#endif

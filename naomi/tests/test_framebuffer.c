#include <assert.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include "framebuffer.h"
#include <naomi/video.h>

#define W 640u
#define H 480u
static uint16_t frame[W * H];
static unsigned int swaps;
static unsigned int waited;

unsigned int video_depth(void) { return 2; }
int video_is_vertical(void) { return 0; }
uint16_t *video_framebuffer(void) { return frame; }
unsigned int video_width(void) { return W; }
unsigned int video_height(void) { return H; }
void video_fill_screen(uint16_t color)
{
    for (unsigned int i = 0; i < W * H; ++i) frame[i] = color;
}
void video_display_on_vblank(void) { ++swaps; }
void timer_wait(unsigned int microseconds) { waited += microseconds; }

static uint16_t convert(uint32_t p)
{
    return (uint16_t)(0x8000u | (((p >> 19) & 31u) << 10) |
                      (((p >> 11) & 31u) << 5) | ((p >> 3) & 31u));
}

int main(void)
{
    uint32_t *source = (uint32_t *)malloc(320u * 224u * sizeof(uint32_t));
    assert(source);
    for (unsigned int i = 0; i < 320u * 224u; ++i)
        source[i] = 0xFF000000u | ((i * 2654435761u) & 0x00FFFFFFu);

    assert(naomi_present_argb8888(source, 320, 224) == 0);
    assert(frame[0] == 0x8000u);
    assert(frame[16u * W] == convert(source[0]));
    assert(frame[16u * W + 1] == convert(source[0]));
    assert(frame[17u * W] == convert(source[0]));
    assert(frame[16u * W + 2] == convert(source[1]));
    assert(frame[15u * W] == 0x8000u);
    assert(frame[464u * W] == 0x8000u);
    assert(swaps == 1 && waited == 807);

    /* A 560-pixel enhanced view remains 1:1 and is horizontally centred. */
    uint32_t wide[560u * 224u];
    for (unsigned int i = 0; i < 560u * 224u; ++i)
        wide[i] = 0xFF123456u;
    assert(naomi_present_argb8888(wide, 560, 224) == 0);
    assert(frame[128u * W + 39u] == 0x8000u);
    assert(frame[128u * W + 40u] == convert(0xFF123456u));
    assert(frame[128u * W + 599u] == convert(0xFF123456u));
    assert(frame[128u * W + 600u] == 0x8000u);
    assert(swaps == 2 && waited == 1614);

    assert(naomi_present_argb8888(NULL, 320, 224) == -1);
    assert(swaps == 2);
    puts("Framebuffer conversion/scaling tests passed");
    free(source);
    return 0;
}

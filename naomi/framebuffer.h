#ifndef N1_LINDELANI_FRAMEBUFFER_H
#define N1_LINDELANI_FRAMEBUFFER_H

#include <stdint.h>

/*
 * Present a CPU-side ARGB8888 image into libnaomi's current RGB0555
 * software framebuffer. The source is centered at native 1:1 size.
 *
 * Returns 0 on success, -1 if the destination framebuffer is unavailable
 * or has an unsupported pixel depth.
 */
void naomi_frame_timing_update(unsigned int run_us, unsigned int audio_us,
                               unsigned int render_us);

int naomi_present_argb8888(const uint32_t *source,
                           unsigned int source_width,
                           unsigned int source_height);

#endif

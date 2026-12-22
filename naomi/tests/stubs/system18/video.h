#ifndef LINDELANI_HOST_TEST_VIDEO_H
#define LINDELANI_HOST_TEST_VIDEO_H
#include "s18.h"
int s18_video_init(s18_t *, const char *);
void s18_video_shutdown(void);
uint32_t *s18_render_frame(s18_t *);
#endif

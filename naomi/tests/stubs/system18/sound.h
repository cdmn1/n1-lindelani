#ifndef LINDELANI_HOST_TEST_SOUND_H
#define LINDELANI_HOST_TEST_SOUND_H
#include "s18.h"
struct s18_audio { int marker; };
s18_audio_t *s18_audio_create(s18_t *, const char *);
void s18_audio_destroy(s18_audio_t *);
#endif

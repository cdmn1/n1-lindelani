#ifndef LINDELANI_TEST_SOUND_H
#define LINDELANI_TEST_SOUND_H

#include <stdint.h>

typedef struct s18_audio {
    unsigned int next_sample;
    unsigned int reads;
    unsigned int frames_read;
} s18_audio_t;

int s18_audio_sample_rate(void);
int s18_audio_read(s18_audio_t *audio, int16_t *out, int frames);

#endif

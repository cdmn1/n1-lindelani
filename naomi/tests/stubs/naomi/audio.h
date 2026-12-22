#ifndef LINDELANI_TEST_NAOMI_AUDIO_H
#define LINDELANI_TEST_NAOMI_AUDIO_H

#include <stdint.h>

typedef enum {
    AUDIO_FORMAT_16BIT = 1
} audio_format_t;

typedef enum {
    AUDIO_CHANNEL_LEFT = 0,
    AUDIO_CHANNEL_RIGHT = 1
} audio_channel_t;

void audio_init(void);
int audio_register_ringbuffer(audio_format_t format, unsigned int sample_rate,
                              unsigned int samples);
void audio_unregister_ringbuffer(void);
void audio_free(void);
int audio_write_mono_data(audio_channel_t channel, const int16_t *samples,
                          unsigned int count);

#endif

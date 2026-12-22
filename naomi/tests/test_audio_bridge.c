#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "naomi/audio.h"
#include "sound.h"

int naomi_audio_start(s18_audio_t *audio);
void naomi_audio_pump_frame(void);
void naomi_audio_stop(void);

static int sample_rate = 55555;
static int registration_result;
static int stalled;
static unsigned int max_left = 200;
static unsigned int max_right = 251;
static int16_t left_samples[20000];
static int16_t right_samples[20000];
static unsigned int left_count;
static unsigned int right_count;
static unsigned int init_count;
static unsigned int register_count;
static unsigned int unregister_count;
static unsigned int free_count;

void audio_init(void)
{
    ++init_count;
}

int audio_register_ringbuffer(audio_format_t format, unsigned int rate,
                              unsigned int samples)
{
    assert(format == AUDIO_FORMAT_16BIT);
    assert(rate == (unsigned int)sample_rate);
    assert(samples == 4096);
    ++register_count;
    return registration_result;
}

void audio_unregister_ringbuffer(void)
{
    ++unregister_count;
}

void audio_free(void)
{
    ++free_count;
}

int audio_write_mono_data(audio_channel_t channel, const int16_t *samples,
                          unsigned int count)
{
    unsigned int limit = channel == AUDIO_CHANNEL_LEFT ? max_left : max_right;
    unsigned int written = count < limit ? count : limit;
    int16_t *destination = channel == AUDIO_CHANNEL_LEFT
        ? left_samples : right_samples;
    unsigned int *destination_count = channel == AUDIO_CHANNEL_LEFT
        ? &left_count : &right_count;

    if (stalled)
        return 0;

    assert(*destination_count + written <= 20000);
    memcpy(destination + *destination_count, samples,
           written * sizeof(*samples));
    *destination_count += written;
    return (int)written;
}

int s18_audio_sample_rate(void)
{
    return sample_rate;
}

int s18_audio_read(s18_audio_t *audio, int16_t *out, int frames)
{
    assert(audio != NULL);
    assert(out != NULL);
    assert(frames >= 0);
    ++audio->reads;
    audio->frames_read += (unsigned int)frames;
    for (int i = 0; i < frames; ++i)
        out[i] = (int16_t)(audio->next_sample++ & 0x7FFFu);
    return frames;
}

static unsigned int samples_for_frame(unsigned int *phase)
{
    *phase += (unsigned int)sample_rate * 100u;
    unsigned int samples = *phase / 5723u;
    *phase %= 5723u;
    return samples;
}

int main(void)
{
    s18_audio_t audio = {0};
    unsigned int phase = 0;
    unsigned int first_chunk;
    unsigned int next_frame_samples;
    unsigned int requested_total = 0;

    /* Reject unsupported rates and clean up a failed AICA registration. */
    sample_rate = 7999;
    assert(naomi_audio_start(&audio) == -1);
    assert(init_count == 0);

    sample_rate = 55555;
    registration_result = -1;
    assert(naomi_audio_start(&audio) == -1);
    assert(free_count == 1);

    registration_result = 0;
    assert(naomi_audio_start(&audio) == 0);
    assert(init_count == 2 && register_count == 2);
    assert(naomi_audio_start(&audio) == -1);

    /*
     * Hold AICA writes for eight frames. The first 970-sample chunk becomes
     * pending; the remaining source queue is capped at 4096 by dropping its
     * oldest samples. On recovery, another frame of excess is discarded
     * before the queued samples are submitted.
     */
    first_chunk = samples_for_frame(&phase);
    requested_total += first_chunk;
    stalled = 1;
    for (unsigned int frame = 1; frame < 8; ++frame) {
        requested_total += samples_for_frame(&phase);
        naomi_audio_pump_frame();
    }
    /* Include frame zero, which is pumped separately to create pending data. */
    naomi_audio_pump_frame();
    assert(audio.frames_read > first_chunk);

    next_frame_samples = samples_for_frame(&phase);
    requested_total += next_frame_samples;
    unsigned int first_after_recovery =
        audio.next_sample + next_frame_samples;

    stalled = 0;
    for (unsigned int frame = 0; frame < 12; ++frame)
        naomi_audio_pump_frame();

    assert(left_count > first_chunk);
    assert(left_count == right_count);
    for (unsigned int i = 0; i < left_count; ++i)
        assert(left_samples[i] == right_samples[i]);

    assert(left_samples[0] == 0);
    assert((unsigned int)(uint16_t)left_samples[first_chunk] ==
           (first_after_recovery & 0x7FFFu));

    /* After the intentional queue drop, both channels remain sample-aligned. */
    for (unsigned int i = first_chunk + 1; i < left_count; ++i)
        assert((uint16_t)(left_samples[i] - left_samples[i - 1]) == 1);

    naomi_audio_stop();
    assert(unregister_count == 1);
    assert(free_count == 2);

    puts("Audio bridge lifecycle, queue cap, partial writes and stereo alignment tests passed");
    return 0;
}

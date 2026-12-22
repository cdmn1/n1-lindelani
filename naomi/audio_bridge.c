#include <stdint.h>
#include "naomi/audio.h"
#include "sound.h"

#define NAOMI_AUDIO_RING_SAMPLES 4096
#define NAOMI_AUDIO_CHUNK_FRAMES 1024
/* Keep at most ~74 ms of queued source audio when AICA is back-pressured. */
#define NAOMI_AUDIO_MAX_QUEUED_FRAMES 4096

static s18_audio_t *game_audio;
static int audio_ready;
static int16_t pending[NAOMI_AUDIO_CHUNK_FRAMES];
static unsigned int pending_count;
static unsigned int left_offset;
static unsigned int right_offset;
static uint32_t frame_phase;
static unsigned int queued_frames;

/*
 * MoonDancer emits mono signed 16-bit samples at 8 MHz / 144.
 * libnaomi's stereo ringbuffer accepts mono writes independently per
 * channel, so we feed the same samples to left and right without resampling.
 */
int naomi_audio_start(s18_audio_t *audio)
{
    int rate;

    if (!audio || audio_ready) {
        return -1;
    }

    rate = s18_audio_sample_rate();
    if (rate < 8000 || rate > 96000) {
        return -1;
    }

    audio_init();
    if (audio_register_ringbuffer(AUDIO_FORMAT_16BIT, (unsigned int)rate,
                                  NAOMI_AUDIO_RING_SAMPLES) < 0) {
        audio_free();
        return -1;
    }

    game_audio = audio;
    pending_count = 0;
    left_offset = 0;
    right_offset = 0;
    frame_phase = 0;
    queued_frames = 0;
    audio_ready = 1;
    return 0;
}

/*
 * Call once after each s18_run_frame(). The phase accumulator schedules
 * 970/971 samples per 57.23 Hz game frame, matching the source sample rate.
 * Per-channel offsets preserve data if the AICA ringbuffer accepts only a
 * partial write on either side.
 */
void naomi_audio_pump_frame(void)
{
    unsigned int requested;
    unsigned int guard = 0;

    if (!audio_ready || !game_audio) {
        return;
    }

    frame_phase += (uint32_t)s18_audio_sample_rate() * 100u;
    requested = frame_phase / 5723u;
    frame_phase %= 5723u;
    queued_frames += requested;

    /*
     * The game continues running if AICA temporarily stops accepting data.
     * Do not let that turn into an ever-growing audio delay: discard the
     * oldest not-yet-submitted samples and retain only the newest 4096.
     * A pending stereo chunk is deliberately left untouched so the two
     * channels remain sample-aligned if one channel accepted more than the
     * other before back-pressure occurred.
     */
    if (queued_frames > NAOMI_AUDIO_MAX_QUEUED_FRAMES) {
        int16_t discard[NAOMI_AUDIO_CHUNK_FRAMES];
        unsigned int excess = queued_frames - NAOMI_AUDIO_MAX_QUEUED_FRAMES;

        while (excess > 0) {
            unsigned int batch = excess > NAOMI_AUDIO_CHUNK_FRAMES
                ? NAOMI_AUDIO_CHUNK_FRAMES : excess;
            (void)s18_audio_read(game_audio, discard, (int)batch);
            queued_frames -= batch;
            excess -= batch;
        }
    }

    while (guard++ < 8) {
        int left_written = 0;
        int right_written = 0;

        if (pending_count == 0) {
            unsigned int batch;
            if (queued_frames == 0) {
                return;
            }
            batch = queued_frames > NAOMI_AUDIO_CHUNK_FRAMES
                ? NAOMI_AUDIO_CHUNK_FRAMES : queued_frames;
            pending_count = (unsigned int)s18_audio_read(
                game_audio, pending, (int)batch);
            queued_frames -= batch;
            left_offset = 0;
            right_offset = 0;
            if (pending_count == 0) {
                return;
            }
        }

        if (left_offset < pending_count) {
            left_written = audio_write_mono_data(
                AUDIO_CHANNEL_LEFT, pending + left_offset,
                pending_count - left_offset);
            if (left_written > 0) {
                left_offset += (unsigned int)left_written;
            }
        }

        if (right_offset < pending_count) {
            right_written = audio_write_mono_data(
                AUDIO_CHANNEL_RIGHT, pending + right_offset,
                pending_count - right_offset);
            if (right_written > 0) {
                right_offset += (unsigned int)right_written;
            }
        }

        if (left_offset == pending_count &&
            right_offset == pending_count) {
            pending_count = 0;
            continue;
        }

        /* No forward progress: retain the pending samples for next frame. */
        if (left_written <= 0 && right_written <= 0) {
            return;
        }
    }
}

void naomi_audio_stop(void)
{
    if (!audio_ready) {
        return;
    }

    audio_unregister_ringbuffer();
    audio_free();
    game_audio = 0;
    audio_ready = 0;
    pending_count = 0;
    left_offset = 0;
    right_offset = 0;
    frame_phase = 0;
    queued_frames = 0;
}

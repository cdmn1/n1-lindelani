#ifndef LINDELANI_NAOMI_AUDIO_BRIDGE_H
#define LINDELANI_NAOMI_AUDIO_BRIDGE_H

#include "sound.h"

#ifdef __cplusplus
extern "C" {
#endif

int naomi_audio_start(s18_audio_t *audio);
void naomi_audio_pump_frame(void);
void naomi_audio_stop(void);

#ifdef __cplusplus
}
#endif

#endif

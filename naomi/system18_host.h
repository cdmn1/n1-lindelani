#ifndef LINDELANI_NAOMI_SYSTEM18_HOST_H
#define LINDELANI_NAOMI_SYSTEM18_HOST_H

#ifdef __cplusplus
extern "C" {
#endif

/* rom_directory contains the extracted, user-supplied Moonwalker ROM set. */
const char *naomi_system18_error(void);
int naomi_system18_start(const char *rom_directory);
int naomi_system18_frame(void);
void naomi_system18_stop(void);

#ifdef __cplusplus
}
#endif

#endif

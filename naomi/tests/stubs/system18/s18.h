#ifndef LINDELANI_HOST_TEST_S18_H
#define LINDELANI_HOST_TEST_S18_H
#include <stdint.h>
#define S18_SCREEN_H 224
typedef struct {
    uint8_t p1, p2, p3, service, coinage, dsw;
} s18_inputs_t;
typedef struct s18 {
    unsigned int view_w;
    s18_inputs_t inputs;
} s18_t;
typedef struct s18_audio s18_audio_t;
typedef struct s18_mcu s18_mcu_t;
void s18_init(s18_t *, const uint8_t *, const uint8_t *);
void s18_shutdown(s18_t *);
void s18_set_inputs(s18_t *, const s18_inputs_t *);
void s18_set_view(s18_t *, int);
void s18_run_frame(s18_t *);
void s18_audio_set_fast(int);
#endif

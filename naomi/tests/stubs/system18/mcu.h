#ifndef LINDELANI_HOST_TEST_MCU_H
#define LINDELANI_HOST_TEST_MCU_H
#include "s18.h"
s18_mcu_t *s18_mcu_create(s18_t *, const char *);
void s18_mcu_destroy(s18_mcu_t *);
#endif

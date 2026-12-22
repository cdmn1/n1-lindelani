#ifndef LINDELANI_JVS_INPUT_H
#define LINDELANI_JVS_INPUT_H

#include "s18.h"

/*
 * Read cabinet controls through the NAOMI MIE/JVS bridge.
 * Returns 0 when a fresh JVS sample was obtained, negative on failure.
 * Coin meter support is deliberately separate and is not faked as a button.
 */
int naomi_jvs_read_inputs(s18_inputs_t *out);

#endif

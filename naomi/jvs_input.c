#include <stdint.h>
#include <naomi/maple.h>

#include "jvs_input.h"

/* System 18 inputs are active-low; libnaomi's JVS button fields are active-high. */
static void clear_if_pressed(uint8_t *value, uint8_t mask, uint8_t pressed)
{
    if (pressed)
    {
        *value = (uint8_t)(*value & (uint8_t)~mask);
    }
}

int naomi_jvs_read_inputs(s18_inputs_t *out)
{
    jvs_buttons_t jvs;

    if (!out)
    {
        return -1;
    }

    /*
     * maple_poll_buttons() is libnaomi's NAOMI MIE/JVS poll path. It sends
     * the MIE-specific JVS input request; this does not enumerate or poll
     * ordinary Dreamcast controller devices.
     */
    if (maple_poll_buttons() != 0)
    {
        return -1;
    }

    jvs = maple_buttons_held();

    /* Released is 1 on System 18's active-low ports. */
    out->p1 = 0xFF;
    out->p2 = 0xFF;
    out->p3 = 0xFF;
    out->service = 0xFF;
    out->coinage = 0xFF;
    out->dsw = 0xFD;

    /* Player 1: B1/B2/B3 and directions. */
    clear_if_pressed(&out->p1, 0x01, jvs.player1.button1);
    clear_if_pressed(&out->p1, 0x02, jvs.player1.button2);
    clear_if_pressed(&out->p1, 0x04, jvs.player1.button3);
    clear_if_pressed(&out->p1, 0x10, jvs.player1.down);
    clear_if_pressed(&out->p1, 0x20, jvs.player1.up);
    clear_if_pressed(&out->p1, 0x40, jvs.player1.right);
    clear_if_pressed(&out->p1, 0x80, jvs.player1.left);

    /* Player 2 uses the same System 18 bit layout. */
    clear_if_pressed(&out->p2, 0x01, jvs.player2.button1);
    clear_if_pressed(&out->p2, 0x02, jvs.player2.button2);
    clear_if_pressed(&out->p2, 0x04, jvs.player2.button3);
    clear_if_pressed(&out->p2, 0x10, jvs.player2.down);
    clear_if_pressed(&out->p2, 0x20, jvs.player2.up);
    clear_if_pressed(&out->p2, 0x40, jvs.player2.right);
    clear_if_pressed(&out->p2, 0x80, jvs.player2.left);

    /* Player start/service and the cabinet-panel SERVICE switch (MIE PSW2). */
    clear_if_pressed(&out->service, 0x08, jvs.player1.service);
    clear_if_pressed(&out->service, 0x10, jvs.player1.start);
    clear_if_pressed(&out->service, 0x20, jvs.player2.start);
    clear_if_pressed(&out->service, 0x40, jvs.player2.service);
    clear_if_pressed(&out->service, 0x04, jvs.psw2); /* PSW2 = panel service */

    /*
     * Coin bits 0, 1 and 7 remain inactive by design for the initial port.
     * Test inputs are not player buttons and are not mapped to service.
     */
    return 0;
}

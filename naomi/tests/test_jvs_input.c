#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "jvs_input.h"
#include <naomi/maple.h>

static jvs_buttons_t sample;
static int poll_result;

int maple_poll_buttons(void) { return poll_result; }
jvs_buttons_t maple_buttons_held(void) { return sample; }

static void read_sample(s18_inputs_t *in)
{
    memset(in, 0, sizeof(*in));
    assert(naomi_jvs_read_inputs(in) == 0);
}

int main(void)
{
    s18_inputs_t in;
    memset(&sample, 0, sizeof(sample));
    poll_result = 0;
    read_sample(&in);
    assert(in.p1 == 0xFF && in.p2 == 0xFF && in.p3 == 0xFF);
    assert(in.service == 0xFF && in.coinage == 0xFF);
    assert(in.dsw == 0xFD);

    sample.player1.button1 = 1;
    sample.player1.button2 = 1;
    sample.player1.button3 = 1;
    sample.player1.up = 1;
    sample.player1.down = 1;
    sample.player1.left = 1;
    sample.player1.right = 1;
    sample.player1.start = 1;
    sample.player1.service = 1;
    sample.player2.button1 = 1;
    sample.player2.button2 = 1;
    sample.player2.button3 = 1;
    sample.player2.up = 1;
    sample.player2.down = 1;
    sample.player2.left = 1;
    sample.player2.right = 1;
    sample.player2.start = 1;
    sample.player2.service = 1;
    sample.psw1 = 1;
    sample.psw2 = 1;
    read_sample(&in);
    assert(in.p1 == 0x08);
    assert(in.p2 == 0x08);
    assert((in.service & 0x7C) == 0x00);
    assert((in.service & 0x83) == 0x83);
    assert(in.coinage == 0xFF);

    /* TEST (PSW1) alone must not activate SERVICE; PSW2 must. */
    memset(&sample, 0, sizeof(sample));
    sample.psw1 = 1;
    read_sample(&in);
    assert(in.service == 0xFF);
    sample.psw1 = 0;
    sample.psw2 = 1;
    read_sample(&in);
    assert((in.service & 0x04) == 0);

    /* A failed MIE/JVS poll is reported and leaves the caller's data alone.
       The frame host initializes released inputs before calling this adapter. */
    poll_result = -1;
    memset(&in, 0xA5, sizeof(in));
    assert(naomi_jvs_read_inputs(&in) == -1);
    assert(in.p1 == 0xA5 && in.service == 0xA5);
    puts("JVS mapping tests passed");
    return 0;
}

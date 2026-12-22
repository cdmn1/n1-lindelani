#ifndef LINDELANI_TEST_MAPLE_H
#define LINDELANI_TEST_MAPLE_H
typedef struct {
    struct {
        unsigned button1, button2, button3;
        unsigned up, down, left, right;
        unsigned start, service;
    } player1, player2, player3;
    unsigned psw1, psw2;
} jvs_buttons_t;
int maple_poll_buttons(void);
jvs_buttons_t maple_buttons_held(void);
#endif

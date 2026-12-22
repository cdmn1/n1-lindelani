#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include "fd1094.h"

int main(void)
{
    uint8_t key[FD1094_KEY_SIZE] = {0};
    uint8_t *encrypted = (uint8_t *)calloc(1, FD1094_ROM_SIZE);
    fd1094_t fd;
    const uint8_t *program_key;
    const uint8_t *irq_key;

    assert(encrypted);
    key[0] = 0xFE; /* The FD1094 uses this key while servicing interrupts. */
    fd1094_init(&fd, key, encrypted);
    fd1094_change_state(&fd, 0x002A);

    program_key = fd1094_decrypted_rom(&fd, 0x2A);
    assert(program_key);
    assert(fd.rom_cache_valid[0] || fd.rom_cache_valid[1]);

    fd1094_irq_ack(&fd);
    assert(fd1094_state(&fd) == 0xFE);
    irq_key = fd1094_decrypted_rom(&fd, fd1094_state(&fd));
    assert(irq_key && irq_key != program_key);

    fd1094_rte(&fd);
    assert(fd1094_state(&fd) == 0x2A);
    assert(fd1094_decrypted_rom(&fd, fd1094_state(&fd)) == program_key);

    /* A third key replaces the least-recently-used slot, not the live key. */
    fd1094_change_state(&fd, 0x002B);
    assert(fd1094_decrypted_rom(&fd, fd1094_state(&fd)));
    assert(fd.rom_cache_state[0] == 0x2A);
    assert(fd.rom_cache_state[1] == 0x2B);
    assert(fd1094_decrypted_rom(&fd, 0x2A) == program_key);
    assert(FD1094_CACHE_SLOTS == 2);

    fd1094_shutdown(&fd);
    assert(fd.rom_cache[0] == NULL && fd.rom_cache[1] == NULL);
    free(encrypted);
    puts("FD1094 bounded-cache tests passed");
    return 0;
}

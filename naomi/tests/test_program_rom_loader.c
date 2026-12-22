#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include "rom_loader.h"

static uint8_t program_rom[0x80000];
static uint8_t key[0x2000];

static uint8_t high_value(size_t i)
{
    return (uint8_t)(i * 17u + (i >> 8));
}

static uint8_t low_value(size_t i)
{
    return (uint8_t)(i * 29u + (i >> 7));
}

static int write_pattern(const char *path, size_t size, int kind)
{
    uint8_t buffer[4096];
    FILE *file = fopen(path, "wb");
    if (!file)
        return -1;

    for (size_t offset = 0; offset < size; offset += sizeof(buffer)) {
        size_t count = size - offset;
        if (count > sizeof(buffer))
            count = sizeof(buffer);
        for (size_t i = 0; i < count; ++i) {
            size_t index = offset + i;
            if (kind == 0)
                buffer[i] = high_value(index);
            else if (kind == 1)
                buffer[i] = low_value(index);
            else
                buffer[i] = (uint8_t)(index * 7u);
        }
        if (fwrite(buffer, 1, count, file) != count) {
            fclose(file);
            return -1;
        }
    }

    return fclose(file);
}

static void make_path(char *out, size_t size, const char *dir,
                      const char *name)
{
    int written = snprintf(out, size, "%s/%s", dir, name);
    assert(written >= 0 && (size_t)written < size);
}

int main(void)
{
    char directory[] = "/tmp/lindelani-rom-loader-XXXXXX";
    char high_path[256], low_path[256], key_path[256];
    static const size_t probes[] = {
        0, 1, 4095, 4096, 4097, 8191, 8192,
        0x1FFFF, 0x20000, 0x3FFFE, 0x3FFFF
    };

    assert(mkdtemp(directory) != NULL);
    make_path(high_path, sizeof(high_path), directory, "epr-13235.a6");
    make_path(low_path, sizeof(low_path), directory, "epr-13234.a5");
    make_path(key_path, sizeof(key_path), directory, "317-0159.key");

    assert(write_pattern(high_path, 0x40000, 0) == 0);
    assert(write_pattern(low_path, 0x40000, 1) == 0);
    assert(write_pattern(key_path, 0x2000, 2) == 0);

    assert(mw_load_roms(directory, program_rom, key) == 0);
    for (size_t p = 0; p < sizeof(probes) / sizeof(probes[0]); ++p) {
        size_t i = probes[p];
        assert(program_rom[i * 2] == high_value(i));
        assert(program_rom[i * 2 + 1] == low_value(i));
    }
    for (size_t i = 0; i < sizeof(key); ++i)
        assert(key[i] == (uint8_t)(i * 7u));

    /* Exact-size validation must reject a truncated program bank. */
    assert(write_pattern(high_path, 0x3FFFF, 0) == 0);
    assert(mw_load_roms(directory, program_rom, key) == -1);

    assert(unlink(high_path) == 0);
    assert(unlink(low_path) == 0);
    assert(unlink(key_path) == 0);
    assert(rmdir(directory) == 0);

    puts("Program ROM streaming, bank interleave, chunk boundaries and size validation passed");
    return 0;
}

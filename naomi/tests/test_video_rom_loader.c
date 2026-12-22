#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

/* Include the pinned implementation so this test can inspect its static
 * decoded-ROM buffers without adding a production test-only API. */
#include "../deps/moondancer/src/video.c"

static const char *tile_names[3] = {
    "mpr-13216.b1", "mpr-13217.b2", "mpr-13218.b3"
};
static const char *sprite_high_names[4] = {
    "mpr-13231.a11", "mpr-13230.a10", "mpr-13229.a9", "epr-13228.a8"
};
static const char *sprite_low_names[4] = {
    "mpr-13224.b11", "mpr-13223.b10", "mpr-13222.b9", "epr-13221.b8"
};
static const size_t probes[] = {
    0, 1, 4095, 4096, 4097, 0x1FFFF, 0x20000, 0x3FFFE, 0x3FFFF
};

static uint8_t tile_value(size_t offset, unsigned int bank)
{
    return (uint8_t)(offset * 3u + bank * 11u);
}

static uint8_t high_value(size_t offset, unsigned int bank)
{
    return (uint8_t)(offset * 17u + bank * 13u);
}

static uint8_t low_value(size_t offset, unsigned int bank)
{
    return (uint8_t)(offset * 29u + bank * 7u);
}

static int write_rom(const char *directory, const char *name,
                     size_t size, int kind, unsigned int bank)
{
    char path[512];
    uint8_t buffer[4096];
    int length = snprintf(path, sizeof(path), "%s/%s", directory, name);
    if (length < 0 || (size_t)length >= sizeof(path))
        return -1;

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
                buffer[i] = tile_value(index, bank);
            else if (kind == 1)
                buffer[i] = high_value(index, bank);
            else
                buffer[i] = low_value(index, bank);
        }
        if (fwrite(buffer, 1, count, file) != count) {
            fclose(file);
            return -1;
        }
    }

    return fclose(file);
}

static void remove_rom(const char *directory, const char *name)
{
    char path[512];
    int length = snprintf(path, sizeof(path), "%s/%s", directory, name);
    assert(length >= 0 && (size_t)length < sizeof(path));
    assert(unlink(path) == 0);
}

static void create_complete_set(const char *directory)
{
    for (unsigned int bank = 0; bank < 3; ++bank)
        assert(write_rom(directory, tile_names[bank], 0x40000, 0, bank) == 0);
    for (unsigned int bank = 0; bank < 4; ++bank) {
        assert(write_rom(directory, sprite_high_names[bank],
                         0x40000, 1, bank) == 0);
        assert(write_rom(directory, sprite_low_names[bank],
                         0x40000, 2, bank) == 0);
    }
}

int main(void)
{
    char directory[] = "/tmp/lindelani-video-loader-XXXXXX";
    uint8_t *tile_probe;
    uint16_t *sprite_probe;

    assert(mkdtemp(directory) != NULL);
    create_complete_set(directory);

    /* Exercise the patched streaming helpers directly as well as through
     * the complete device initializer below. */
    tile_probe = (uint8_t *)malloc(0x40000);
    sprite_probe = (uint16_t *)malloc(0x40000 * sizeof(uint16_t));
    assert(tile_probe != NULL && sprite_probe != NULL);
    assert(load_file_into(directory, tile_names[0], tile_probe, 0x40000) == 0);
    assert(load_sprite_pair(directory, sprite_high_names[0],
                            sprite_low_names[0], sprite_probe) == 0);
    for (size_t p = 0; p < sizeof(probes) / sizeof(probes[0]); ++p) {
        size_t offset = probes[p];
        assert(tile_probe[offset] == tile_value(offset, 0));
        assert(sprite_probe[offset] ==
               (uint16_t)(((uint16_t)high_value(offset, 0) << 8) |
                          low_value(offset, 0)));
    }
    free(tile_probe);
    free(sprite_probe);

    assert(s18_video_init(NULL, directory) == 0);
    assert(tile_rom != NULL && tile_rom_size == 0xC0000);
    assert(sprite_rom != NULL && sprite_rom_words == 0x100000);

    for (unsigned int bank = 0; bank < 3; ++bank) {
        for (size_t p = 0; p < sizeof(probes) / sizeof(probes[0]); ++p) {
            size_t offset = probes[p];
            assert(tile_rom[bank * 0x40000 + offset] ==
                   tile_value(offset, bank));
        }
    }

    for (unsigned int bank = 0; bank < 4; ++bank) {
        for (size_t p = 0; p < sizeof(probes) / sizeof(probes[0]); ++p) {
            size_t offset = probes[p];
            uint16_t expected = (uint16_t)(
                ((uint16_t)high_value(offset, bank) << 8) |
                low_value(offset, bank));
            assert(sprite_rom[bank * 0x40000 + offset] == expected);
        }
    }

    s18_video_shutdown();
    assert(tile_rom == NULL && sprite_rom == NULL);

    /* A missing tile plane must release the partially allocated tile image. */
    remove_rom(directory, tile_names[2]);
    assert(s18_video_init(NULL, directory) == -1);
    assert(tile_rom == NULL && sprite_rom == NULL);
    s18_video_shutdown();

    /* A truncated sprite bank must leave both allocations safely releasable. */
    assert(write_rom(directory, tile_names[2], 0x40000, 0, 2) == 0);
    assert(write_rom(directory, sprite_high_names[1], 0x3FFFF, 1, 1) == 0);
    assert(s18_video_init(NULL, directory) == -1);
    assert(tile_rom != NULL && sprite_rom != NULL);
    s18_video_shutdown();
    assert(tile_rom == NULL && sprite_rom == NULL);

    for (unsigned int bank = 0; bank < 3; ++bank)
        remove_rom(directory, tile_names[bank]);
    for (unsigned int bank = 0; bank < 4; ++bank) {
        remove_rom(directory, sprite_high_names[bank]);
        remove_rom(directory, sprite_low_names[bank]);
    }
    assert(rmdir(directory) == 0);

    puts("Tile loading, sprite bank interleave, chunk boundaries and failure cleanup passed");
    return 0;
}

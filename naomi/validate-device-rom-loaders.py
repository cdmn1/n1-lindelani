#!/usr/bin/env python3
"""Harden the System 18 sound and MCU ROM readers with exact source replacements."""
from pathlib import Path
import sys


def replace_once(path: Path, old: str, new: str) -> None:
    source = path.read_text()
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"expected one target block in {path}, found {count}")
    path.write_text(source.replace(old, new, 1))


if len(sys.argv) != 3:
    raise SystemExit("usage: validate-device-rom-loaders.py path/to/sound.cpp path/to/mcu.c")

sound_old = """static int load(const char *dir, const char *name, uint8_t *dst, size_t expected)
{
    char path[1024];
    snprintf(path, sizeof(path), "%s/%s", dir, name);
    FILE *f = fopen(path, "rb");
    if (!f) return -1;
    size_t got = fread(dst, 1, expected, f);
    fclose(f);
    return got == expected ? 0 : -1;
}"""
sound_new = """static int load(const char *dir, const char *name, uint8_t *dst, size_t expected)
{
    char path[1024];
    int pathlen = snprintf(path, sizeof(path), "%s/%s", dir, name);
    if (pathlen < 0 || (size_t)pathlen >= sizeof(path)) {
        fprintf(stderr, "sound: ROM path too long for %s\\n", name);
        return -1;
    }
    FILE *f = fopen(path, "rb");
    if (!f) {
        fprintf(stderr, "sound: cannot open %s\\n", path);
        return -1;
    }
    if (fseek(f, 0, SEEK_END) != 0) {
        fclose(f);
        return -1;
    }
    long len = ftell(f);
    if (len < 0 || (size_t)len != expected || fseek(f, 0, SEEK_SET) != 0) {
        fprintf(stderr, "sound: invalid ROM size for %s\\n", path);
        fclose(f);
        return -1;
    }
    size_t got = fread(dst, 1, expected, f);
    int close_result = fclose(f);
    return got == expected && close_result == 0 ? 0 : -1;
}"""

mcu_old = """    char path[1024];
    snprintf(path, sizeof(path), "%s/315-5437.ic4", romdir);
    FILE *f = fopen(path, "rb");
    if (!f) {
        fprintf(stderr, "mcu: cannot open %s\\n", path);
        free(m);
        return NULL;
    }
    if (fread(m->rom, 1, sizeof(m->rom), f) != sizeof(m->rom)) {
        fprintf(stderr, "mcu: short read on %s\\n", path);
        fclose(f);
        free(m);
        return NULL;
    }
    fclose(f);"""
mcu_new = """    char path[1024];
    int pathlen = snprintf(path, sizeof(path), "%s/315-5437.ic4", romdir);
    if (pathlen < 0 || (size_t)pathlen >= sizeof(path)) {
        fprintf(stderr, "mcu: ROM path is too long\\n");
        free(m);
        return NULL;
    }
    FILE *f = fopen(path, "rb");
    if (!f) {
        fprintf(stderr, "mcu: cannot open %s\\n", path);
        free(m);
        return NULL;
    }
    if (fseek(f, 0, SEEK_END) != 0) {
        fclose(f);
        free(m);
        return NULL;
    }
    long len = ftell(f);
    if (len < 0 || (size_t)len != sizeof(m->rom) ||
        fseek(f, 0, SEEK_SET) != 0) {
        fprintf(stderr, "mcu: invalid ROM size for %s\\n", path);
        fclose(f);
        free(m);
        return NULL;
    }
    if (fread(m->rom, 1, sizeof(m->rom), f) != sizeof(m->rom)) {
        fprintf(stderr, "mcu: short read on %s\\n", path);
        fclose(f);
        free(m);
        return NULL;
    }
    if (fclose(f) != 0) {
        free(m);
        return NULL;
    }"""

replace_once(Path(sys.argv[1]), sound_old, sound_new)
replace_once(Path(sys.argv[2]), mcu_old, mcu_new)

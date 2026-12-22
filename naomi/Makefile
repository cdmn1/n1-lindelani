# Build with the Softdrink117/libnaomi toolchain installed and env.sh sourced.

# MoonDancer's sound implementation is C++17. libnaomi defaults to C++11,
# so override it explicitly for the mixed C/C++ core build.
CPPSTD := c++17
CSTD := gnu11

# CORE=1 builds the native System 18 host and embeds the local ROM set in a
# read-only cartridge filesystem. The default remains the diagnostic ROM.
CORE ?= 0
MOONDANCER_DIR ?= deps/moondancer

ifeq ($(CORE),1)
ROM_TITLE := MoonDancer - NAOMI 1
else
ROM_TITLE := N1 Lindelani - NAOMI 1 Bring-up
endif

all: lindelani.bin

SRCS += main.c framebuffer.c

ifeq ($(CORE),1)
# Use local ROM-derived static translations when generated; otherwise retain
# the portable Musashi interpreter fallback.
ifneq ($(wildcard $(MOONDANCER_DIR)/src/generated_game.c),)
GAME_RECOMP_SOURCE := $(MOONDANCER_DIR)/src/generated_game.c
else
GAME_RECOMP_SOURCE := generated_game_empty.c
endif

CORE_SRCS := \
    $(MOONDANCER_DIR)/src/s18.c \
    $(MOONDANCER_DIR)/src/display.c \
    $(MOONDANCER_DIR)/src/fd1094.c \
    $(MOONDANCER_DIR)/src/m68k_glue.c \
    $(MOONDANCER_DIR)/src/rom_loader.c \
    $(MOONDANCER_DIR)/src/video.c \
    $(MOONDANCER_DIR)/src/recomp.c \
    system18_host.c \
    $(GAME_RECOMP_SOURCE) \
    $(MOONDANCER_DIR)/src/sound.cpp \
    $(MOONDANCER_DIR)/src/mcu.c \
    $(MOONDANCER_DIR)/third_party/emu8051/core.c \
    $(MOONDANCER_DIR)/third_party/emu8051/opcodes.c \
    $(MOONDANCER_DIR)/third_party/emu8051/disasm.c \
    $(MOONDANCER_DIR)/third_party/z80.c \
    $(MOONDANCER_DIR)/third_party/ymfm/ymfm_opn.cpp \
    $(MOONDANCER_DIR)/third_party/ymfm/ymfm_adpcm.cpp \
    $(MOONDANCER_DIR)/third_party/ymfm/ymfm_ssg.cpp \
    $(MOONDANCER_DIR)/third_party/musashi/m68kcpu.c \
    $(MOONDANCER_DIR)/third_party/musashi/m68kops.c \
    $(MOONDANCER_DIR)/third_party/musashi/softfloat/softfloat.c

SRCS += $(CORE_SRCS) audio_bridge.c jvs_input.c
FLAGS += -DLINDELANI_CORE
# GCC 9.4's SH-4 optimizer crashes on the large interpreter/recompiler TU at -O3.
# Keep the native core build deterministic while using a safer optimization level.
FLAGS += -O1
# Match upstream's warning policy: retain warnings but don't turn every legacy
# third-party warning into a hard failure during the first cross-compile.
ENABLE_WALL ?= 0
FLAGS += -Wextra -Wno-unused-parameter \
    -I$(MOONDANCER_DIR)/src \
    -I$(MOONDANCER_DIR)/third_party \
    -I$(MOONDANCER_DIR)/third_party/ymfm \
    -I$(MOONDANCER_DIR)/third_party/emu8051 \
    -I$(MOONDANCER_DIR)/third_party/musashi
endif

include ${NAOMI_BASE}/tools/Makefile.base

ifeq ($(CORE),1)
# Preserve a linker map with section placement and static footprint details.
NAOMI_SH_LDFLAGS += -Map=build/naomi.map
endif

ifeq ($(CORE),1)
# The ROMs and FD1094 key are user-supplied locally. They are packed into the
# NetDIMM image as ROMFS data and are never committed to this repository.
ROM_DIR ?= roms/moonwalker
ROMFS_BIN := build/romfs.bin
GAME_ROM_FILES := \
    epr-13235.a6 epr-13234.a5 317-0159.key \
    mpr-13216.b1 mpr-13217.b2 mpr-13218.b3 \
    mpr-13231.a11 mpr-13230.a10 mpr-13229.a9 epr-13228.a8 \
    mpr-13224.b11 mpr-13223.b10 mpr-13222.b9 epr-13221.b8 \
    315-5437.ic4 epr-13225.a4 mpr-13219.b4 mpr-13220.b5 mpr-13249.b6
ROMFS_INPUTS := $(addprefix $(ROM_DIR)/,$(GAME_ROM_FILES))

$(ROMFS_BIN): $(ROMFS_INPUTS) check-romset.py ${ROMFSGEN_FILE}
	${VENV_PYTHON3} check-romset.py "$(ROM_DIR)"
	@rm -rf build/romfs-root
	@mkdir -p build/romfs-root
	cp $(ROMFS_INPUTS) build/romfs-root/
	${ROMFSGEN} $@ build/romfs-root

CORE_ROMFS_DEP := $(ROMFS_BIN)
CORE_ROMFS_ARGS := --align-before-data 4 --filedata $(ROMFS_BIN)
endif

# Compile the complete core without requiring the final game integration.
# This catches SH-4 compiler and source-compatibility issues independently.
ifeq ($(CORE),1)
CORE_OBJECTS := $(addprefix build/,$(addsuffix .o,$(basename $(CORE_SRCS) audio_bridge.c jvs_input.c main.c framebuffer.c)))
.PHONY: core-objects
core-objects: $(CORE_OBJECTS)
endif

# Link the complete NAOMI executable without requiring a local copyrighted ROM set.
.PHONY: core-link
core-link: $(NAOMI_BIN_FILE)
	@test -s "$(NAOMI_BIN_FILE)"
	@echo "Linked native NAOMI executable: $(NAOMI_BIN_FILE)"

lindelani.bin: ${MAKEROM_FILE} ${NAOMI_BIN_FILE} $(CORE_ROMFS_DEP)
	${MAKEROM} $@ \
		--title "$(ROM_TITLE)" \
		--publisher "cdmn1" \
		--serial "${SERIAL}" \
		--section ${NAOMI_BIN_FILE},${START_ADDR} \
		--entrypoint ${MAIN_ADDR} \
		--main-binary-includes-test-binary \
		--test-entrypoint ${TEST_ADDR} \
		$(CORE_ROMFS_ARGS)

.PHONY: clean
clean:
	rm -rf build lindelani.bin

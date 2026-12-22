# Build with the Softdrink117/libnaomi toolchain installed and env.sh sourced.

# MoonDancer's sound implementation is C++17. libnaomi defaults to C++11,
# so override it explicitly for the mixed C/C++ core build.
CPPSTD := c++17
CSTD := gnu11

# CORE=1 adds the pinned, locally fetched MoonDancer core sources. The default
# build remains the small diagnostic ROM until the core has been cross-compiled.
CORE ?= 0
MOONDANCER_DIR ?= deps/moondancer

all: lindelani.bin

SRCS += main.c framebuffer.c

ifeq ($(CORE),1)
CORE_SRCS := \
    $(MOONDANCER_DIR)/src/s18.c \
    $(MOONDANCER_DIR)/src/display.c \
    $(MOONDANCER_DIR)/src/fd1094.c \
    $(MOONDANCER_DIR)/src/m68k_glue.c \
    $(MOONDANCER_DIR)/src/rom_loader.c \
    $(MOONDANCER_DIR)/src/video.c \
    $(MOONDANCER_DIR)/src/recomp.c \
    $(MOONDANCER_DIR)/src/generated_game_empty.c \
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

# Compile the complete core without requiring the final game integration.
# This catches SH-4 compiler and source-compatibility issues independently.
ifeq ($(CORE),1)
CORE_OBJECTS := $(addprefix build/,$(addsuffix .o,$(basename $(CORE_SRCS) audio_bridge.c jvs_input.c)))
.PHONY: core-objects
core-objects: $(CORE_OBJECTS)
endif

lindelani.bin: ${MAKEROM_FILE} ${NAOMI_BIN_FILE}
	${MAKEROM} $@ \
		--title "N1 Lindelani - NAOMI 1 Bring-up" \
		--publisher "cdmn1" \
		--serial "${SERIAL}" \
		--section ${NAOMI_BIN_FILE},${START_ADDR} \
		--entrypoint ${MAIN_ADDR} \
		--main-binary-includes-test-binary \
		--test-entrypoint ${TEST_ADDR}

.PHONY: clean
clean:
	rm -rf build lindelani.bin

# Build with the Softdrink117/libnaomi toolchain installed and env.sh sourced.

# MoonDancer's sound implementation is C++17. libnaomi defaults to C++11,
# so override it explicitly even while the initial bring-up target is C-only.
CPPSTD := c++17
CSTD := gnu11

all: lindelani.bin

SRCS += main.c framebuffer.c

include ${NAOMI_BASE}/tools/Makefile.base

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

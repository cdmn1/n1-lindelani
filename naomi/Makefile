# Build with the Softdrink117/libnaomi toolchain installed and env.sh sourced.

all: lindelani.bin

SRCS += main.c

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
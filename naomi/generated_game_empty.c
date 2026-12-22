#include "recomp.h"

/*
 * The pinned upstream empty fallback defines mw_blocks but omits the
 * mw_bb_blocks table referenced by recomp.c. Keep both empty tables here so
 * the interpreter-only NAOMI build links without any ROM-derived code.
 */
const mw_block_t mw_blocks[] = { { 0u, 0, 0 } };
const unsigned mw_block_count = 0;

const mw_block_t mw_bb_blocks[] = { { 0u, 0, 0 } };
const unsigned mw_bb_block_count = 0;

/* texts - the baked table (texts_data.c, generated) as texts.c reads it. */
#pragma once

#include <stdint.h>

#include "texts/texts.h"

extern const char *const texts_codes[TEXTS_LANGUAGE_COUNT];
extern const char *const texts_table[TEXT_COUNT][TEXTS_LANGUAGE_COUNT];
extern const uint64_t texts_source_hash;

/*
 * texts - every text the companion shows, by id, in the six languages of LIA.
 *
 * The texts are written once, in resources/texts.json; tools/glyphs/bake.ps1 turns them into C
 * (texts_ids.h, texts_data.c) together with the glyphs they need. Portable C: it runs
 * unchanged in the host tests.
 */
#pragma once

#include <stddef.h>
#include <stdint.h>

#include "texts/texts_ids.h"

#ifdef __cplusplus
extern "C" {
#endif

/**
 * @brief A text in a language, in UTF-8.
 *
 * @return Never NULL: "" for an unknown id, the English text for an unknown language.
 */
const char *texts_get(text_id_t id, texts_language_t language);

/**
 * @brief The language a code names: its first part, in any case ("fr", "FR", "fr-FR", "zh-CN").
 *
 * @return English for a code it does not know, an empty one or none.
 */
texts_language_t texts_language_of(const char *code);

/** @brief The two-letter code of a language ("en" for one it does not know). */
const char *texts_code(texts_language_t language);

/** @brief The hash of the texts file the table was baked from (FNV-1a 64, lines ending in LF). */
uint64_t texts_baked_from(void);

/**
 * @brief A text with a number in it: its first "{}" replaced by the number, in decimal
 * ("{} %" and 60 give "60 %"). A text without "{}" is copied as it is; what does not fit in
 * `out` is cut between two characters.
 *
 * @return The length written.
 */
size_t texts_with_number(const char *pattern, int number, char *out, size_t size);

/**
 * @brief A text with a value in it: its first "{}" replaced by `value` (an amount already
 * written in the language's way, a count with its word). NULL is no value. Cut as above.
 *
 * @return The length written.
 */
size_t texts_with_text(const char *pattern, const char *value, char *out, size_t size);

/**
 * @brief A day of a month, written the language's way (« 23 déc. », « Dec 23 », « 12月23日 »).
 *
 * @param month 1 to 12.
 * @param day 1 to 31.
 * @return The length written; 0, and "", for a month or a day that is none. Cut as above.
 */
size_t texts_date(texts_language_t language, int month, int day, char *out, size_t size);

#ifdef __cplusplus
}
#endif

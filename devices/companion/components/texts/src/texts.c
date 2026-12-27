/* texts - every text by id and language (see texts.h). */
#include "texts/texts.h"

#include <stdbool.h>
#include <stddef.h>
#include <string.h>

#include "texts_internal.h"

const char *texts_get(text_id_t id, texts_language_t language)
{
    if ((unsigned)id >= (unsigned)TEXT_COUNT) {
        return "";
    }
    if ((unsigned)language >= (unsigned)TEXTS_LANGUAGE_COUNT) {
        language = TEXTS_EN;
    }
    const char *text = texts_table[id][language];
    return text != NULL ? text : "";
}

static char lower(char c)
{
    return c >= 'A' && c <= 'Z' ? (char)(c - 'A' + 'a') : c;
}

texts_language_t texts_language_of(const char *code)
{
    if (code == NULL) {
        return TEXTS_EN;
    }
    size_t length = 0;
    while (code[length] != '\0' && code[length] != '-' && code[length] != '_') {
        length++;
    }
    if (length == 2) {
        for (int i = 0; i < TEXTS_LANGUAGE_COUNT; i++) {
            const char *known = texts_codes[i];
            if (known[0] == lower(code[0]) && known[1] == lower(code[1]) && known[2] == '\0') {
                return (texts_language_t)i;
            }
        }
    }
    return TEXTS_EN;
}

const char *texts_code(texts_language_t language)
{
    return texts_codes[(unsigned)language < (unsigned)TEXTS_LANGUAGE_COUNT ? language : TEXTS_EN];
}

uint64_t texts_baked_from(void)
{
    return texts_source_hash;
}

/* Bytes of the UTF-8 character that starts with `lead` (1 for a byte that starts none). */
static size_t character_length(unsigned char lead)
{
    return lead >= 0xF0u ? 4u : lead >= 0xE0u ? 3u : lead >= 0xC0u ? 2u : 1u;
}

/* Append whole characters of `text` while they fit; false when some did not. */
static bool append(char *out, size_t size, size_t *used, const char *text, size_t length)
{
    for (size_t i = 0; i < length;) {
        size_t bytes = character_length((unsigned char)text[i]);
        bytes = bytes < length - i ? bytes : length - i;
        if (*used + bytes + 1 > size) {
            return false;
        }
        memcpy(out + *used, text + i, bytes);
        *used += bytes;
        i += bytes;
    }
    return true;
}

size_t texts_with_number(const char *pattern, int number, char *out, size_t size)
{
    if (out == NULL || size == 0) {
        return 0;
    }
    out[0] = '\0';
    if (pattern == NULL) {
        return 0;
    }
    /* The number in decimal, written from its end. */
    char digits[16];
    size_t first = sizeof(digits);
    long long value = number;
    const bool negative = value < 0;
    value = negative ? -value : value;
    do {
        digits[--first] = (char)('0' + (int)(value % 10));
        value /= 10;
    } while (value > 0);
    if (negative) {
        digits[--first] = '-';
    }
    char number_text[sizeof(digits) + 1];
    memcpy(number_text, digits + first, sizeof(digits) - first);
    number_text[sizeof(digits) - first] = '\0';
    return texts_with_text(pattern, number_text, out, size);
}

size_t texts_with_text(const char *pattern, const char *value, char *out, size_t size)
{
    if (out == NULL || size == 0) {
        return 0;
    }
    out[0] = '\0';
    if (pattern == NULL) {
        return 0;
    }
    value = value != NULL ? value : "";
    const char *slot = strstr(pattern, "{}");
    size_t used = 0;
    if (slot == NULL) {
        append(out, size, &used, pattern, strlen(pattern));
    } else if (append(out, size, &used, pattern, (size_t)(slot - pattern)) &&
               append(out, size, &used, value, strlen(value))) {
        append(out, size, &used, slot + 2, strlen(slot + 2));
    }
    out[used] = '\0';
    return used;
}

/* A month's text is its date's pattern, the day in its place; the twelve follow each other. */
_Static_assert(TEXT_DATE_DECEMBER - TEXT_DATE_JANUARY == 11, "one text a month, in their order");

size_t texts_date(texts_language_t language, int month, int day, char *out, size_t size)
{
    if (out == NULL || size == 0) {
        return 0;
    }
    out[0] = '\0';
    if (month < 1 || month > 12 || day < 1 || day > 31) {
        return 0;
    }
    const text_id_t pattern = (text_id_t)((int)TEXT_DATE_JANUARY + month - 1);
    return texts_with_number(texts_get(pattern, language), day, out, size);
}

/*
 * json_lite - reading JSON without allocating. A document is validated whole, once; its members
 * are then found by name and read into the caller's buffers, always bounded: a value that does
 * not fit is refused, never cut. Portable C: it runs unchanged in the host tests.
 *
 * What it reads: LIA's Live door's answers and the voice agent's messages, objects of strings,
 * integers, booleans and nulls, an object or two inside. Nesting deeper than
 * JSON_READ_MAX_DEPTH is refused.
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/** How deep objects and arrays may nest in a document. */
#define JSON_READ_MAX_DEPTH 16

typedef enum {
    JSON_ABSENT = 0, /**< No such member (or not read from an object). */
    JSON_NULL,
    JSON_FALSE,
    JSON_TRUE,
    JSON_NUMBER,
    JSON_STRING,
    JSON_OBJECT,
    JSON_ARRAY,
} json_kind_t;

/** A value inside a validated document: its kind and the bytes it spans there. */
typedef struct {
    json_kind_t kind;
    const char *at;
    size_t len;
} json_value_t;

/**
 * @brief Whether `text` is exactly one well-formed JSON value, whitespace around it allowed.
 *
 * @param len The text's length in bytes (it need not be terminated).
 * @param[out] out The document's value, when it is well formed.
 */
bool json_read_document(const char *text, size_t len, json_value_t *out);

/**
 * @brief The member `name` of an object of a validated document.
 *
 * @return The member's value; JSON_ABSENT when `object` is not an object or has no such member.
 *         When a name repeats, the first member counts.
 */
json_value_t json_read_member(const json_value_t *object, const char *name);

/** @brief The element at `index` of an array (from 0); JSON_ABSENT past its end or for a value
 *  that is not an array. Each call reads from the start: for the short arrays of a frame. */
json_value_t json_read_element(const json_value_t *array, size_t index);

/**
 * @brief A string value, unescaped to UTF-8 and terminated.
 *
 * @param max The size of `out`, terminator included.
 * @param[out] length The bytes written before the terminator (may be NULL).
 * @return false when the value is not a string, does not fit, or holds a character a C string
 *         cannot carry (U+0000) or an unpaired surrogate.
 */
bool json_read_string(const json_value_t *value, char *out, size_t max, size_t *length);

/**
 * @brief The bytes a string value takes once unescaped, terminator not counted.
 *
 * @return false when the value is not a string a C buffer can carry (see json_read_string).
 */
bool json_read_string_length(const json_value_t *value, size_t *length);

/**
 * @brief An integer value within [min, max].
 *
 * @return false for any other value: a fraction, an exponent, a number out of range.
 */
bool json_read_int(const json_value_t *value, int64_t min, int64_t max, int64_t *out);

/**
 * @brief A number value (integer, fraction or exponent) within [min, max].
 *
 * @return false for any other value: not a number, not finite once read, out of range, or a
 *         numeral longer than JSON_NUMBER_TEXT_MAX bytes (refused, never rounded).
 */
bool json_read_number(const json_value_t *value, double min, double max, double *out);

/** The longest numeral json_read_number reads, in bytes. */
#define JSON_NUMBER_TEXT_MAX 63

/** @brief A boolean value; false when the value is not one. */
bool json_read_bool(const json_value_t *value, bool *out);

#ifdef __cplusplus
}
#endif

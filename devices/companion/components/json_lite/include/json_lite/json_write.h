/*
 * json_lite - writing the JSON the device sends, into the caller's buffer. Strings are escaped,
 * their UTF-8 made valid (a broken sequence becomes U+FFFD, the replacement character) and cut,
 * at a character boundary, to a number of characters; a body that does not fit is refused whole,
 * never cut. Portable C: it runs unchanged in the host tests.
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    char *out;
    size_t max;
    size_t len;
    bool overflow;
} json_writer_t;

/** @brief Start writing into `out` (`max` bytes, terminator included). */
void json_write_begin(json_writer_t *w, char *out, size_t max);

/** @brief Write `text` as it is: punctuation, a member name, a value already validated. */
void json_write_raw(json_writer_t *w, const char *text);

/** @brief Write `len` bytes of `text` as they are. */
void json_write_rawn(json_writer_t *w, const char *text, size_t len);

/**
 * @brief Write `text` as a JSON string of at most `max_chars` characters (0: all of it).
 *
 * A character is a code point; each byte of a broken UTF-8 sequence counts as one, written as
 * U+FFFD. A NULL text is written as null.
 */
void json_write_string(json_writer_t *w, const char *text, size_t max_chars);

/** @brief Whether everything written fit; the text is then terminated, else it is emptied. */
bool json_write_end(json_writer_t *w);

#ifdef __cplusplus
}
#endif

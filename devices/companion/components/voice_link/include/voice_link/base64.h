/*
 * voice_link - base64 (RFC 4648, the standard alphabet) for the voice's frames: what a WebSocket
 * provider sends and takes as audio inside JSON. Portable C, nothing allocated: it runs
 * unchanged in the host tests.
 *
 * Decoding reads the text as a JSON string may carry it: a slash escaped as "\/" is a slash, and
 * the padding may be left out. Anything else is refused whole, never decoded in part.
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/** The characters `len` bytes take once encoded (padded, without a terminator). */
size_t base64_encoded_length(size_t len);

/** The most bytes `len` characters of base64 decode to. */
size_t base64_decoded_max(size_t len);

/**
 * @brief `len` bytes encoded into `out`, terminated.
 *
 * @param max `out`'s size: the encoding and its terminator must fit, or nothing is written.
 * @param[out] written The characters written, terminator excluded.
 */
bool base64_encode(const uint8_t *in, size_t len, char *out, size_t max, size_t *written);

/**
 * @brief `len` characters of base64 decoded into `out`.
 *
 * @return false for a text that is not base64 or a result longer than `max` (nothing is then
 *         to be read from `out`).
 */
bool base64_decode(const char *in, size_t len, uint8_t *out, size_t max, size_t *written);

#ifdef __cplusplus
}
#endif

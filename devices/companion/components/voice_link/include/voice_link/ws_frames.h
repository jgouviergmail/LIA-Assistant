/*
 * voice_link - what the WebSocket protocols share to read and write their JSON frames. Portable C,
 * nothing allocated.
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "json_lite/json_read.h"
#include "json_lite/json_write.h"
#include "voice_link/ws_protocol.h"

#ifdef __cplusplus
extern "C" {
#endif

/** A frame that is one JSON object; false for anything else. */
bool ws_frame_object(const char *frame, size_t len, json_value_t *doc);

/** Member `name` of `object`, a string, unescaped into `out` (`max` with its terminator); false
 *  when absent, of another kind or longer than `max`. */
bool ws_text(const json_value_t *object, const char *name, char *out, size_t max);

/** The bytes between a string value's quotes, as the frame carries them (escapes kept). */
bool ws_raw_text(const json_value_t *value, const char **at, size_t *len);

/** Start writing a frame into `out`; end it: true when it fit (`out->len` then set). */
void ws_begin(json_writer_t *w, ws_frame_t *out);
bool ws_end(json_writer_t *w, ws_frame_t *out);

/** `bytes` of PCM written as base64 (no quotes); the frame overflows when they do not fit. */
void ws_write_base64(json_writer_t *w, const uint8_t *pcm, size_t bytes);

/** `text` as a JSON string inside the JSON document an outer string holds: the inner string
 *  (its quotes included) escaped once more for the outer one, whose own quotes the caller
 *  writes around the whole document. */
void ws_write_string_in_string(json_writer_t *w, const char *text);

/** `text` percent-encoded into `out` (`max` with its terminator; unreserved characters kept). */
bool ws_url_encode(const char *text, char *out, size_t max);

/** Whether `token` may stand in a header as one value of a list: visible ASCII, no comma. */
bool ws_header_token(const char *token);

#ifdef __cplusplus
}
#endif

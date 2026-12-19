/*
 * companion_app - the status card's « Last session » (spec § 6.7): how the last press that opened
 * ended and, when the voice came, how long it listened (« 2:07 — Connection lost »), or how it
 * ended alone (« Key refused »). Since the device started: before any, nothing (the card shows a
 * dash). Packed into one word, so that the task that ends sessions and the one that shows the
 * card share it without a lock. Portable C.
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "companion_app/listening.h"
#include "texts/texts.h"

#ifdef __cplusplus
extern "C" {
#endif

/** The longest listening a packed word keeps (24 bits: 194 days); beyond, this. */
#define LAST_SESSION_LISTENED_MAX_S 0xFFFFFFu

typedef struct {
    bool known;          /**< A press opened since the start. */
    notice_t notice;     /**< How it ended. */
    bool was_live;       /**< The voice came. */
    uint32_t listened_s; /**< How long it listened, its closing apart. */
} last_session_t;

/** @brief One word; 0 is « none ». */
uint32_t last_session_pack(const last_session_t *last);

/** @brief The word back; a word no pack wrote reads as none. */
last_session_t last_session_unpack(uint32_t word);

/** @brief The card's value, cut whole characters short of `size` if it must be. `clock`: how long
 *  it listened as the listening clock writes it (layer_clock_format), read only when the voice
 *  came; the caller formats it, so that this core needs no screen.
 *  @return The length written; 0 when there is nothing to say. */
size_t last_session_line(const last_session_t *last, const char *clock, texts_language_t language,
                         char *out, size_t size);

#ifdef __cplusplus
}
#endif

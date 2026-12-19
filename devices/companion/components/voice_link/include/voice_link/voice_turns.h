/*
 * voice_link - the exchanges of a WebSocket wire's conversation, as LIA keeps them: what the
 * person said, then what the voice said, closed when the voice's turn is over. A provider tells
 * words whole (Realtime, ElevenLabs) or in fragments (Gemini): fragments join as they come,
 * whole words with a space. A side longer than a turn holds is cut at a character. Portable C.
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>

#include "voice_link/transcript.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    transcript_turn_t turn;
    size_t person_length;
    size_t voice_length;
} voice_turns_t;

/** @brief A new conversation: nothing heard. */
void voice_turns_reset(voice_turns_t *t);

/** @brief Words heard: the voice's (`voice`) or the person's; a fragment joins the last words as
 *  it is, whole words take a space before them. NULL or "" adds nothing. */
void voice_turns_heard(voice_turns_t *t, bool voice, const char *text, bool fragment);

/** @brief The voice's turn is over: the exchange heard, when anything was (then emptied). */
bool voice_turns_done(voice_turns_t *t, transcript_turn_t *out);

#ifdef __cplusplus
}
#endif

/*
 * voice_link - the conversation's turns, from the room's transcription streams (topic
 * "lk.transcription"). The SDK shows no stream attribute (no segment, no "final"), so the turns
 * are rebuilt from the streams' shape, measured on a real conversation (plan T9):
 *  - the person's words arrive as short successive streams, each a newer version of what they
 *    are saying: a version replaces the last one when they begin with the same word, and
 *    follows it otherwise (a new utterance before any answer);
 *  - the agent's words arrive in pieces, one stream per part of its answer: appended;
 *  - a turn is complete when the person speaks again after the agent spoke (an answer in
 *    several parts stays one turn), or when the session ends.
 * An answer cut by the person keeps what was said: what its stream brings after the cut is
 * dropped. Pure code, run unchanged in the host tests; one transcript per session.
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "constants.h"

#ifdef __cplusplus
extern "C" {
#endif

/** One exchange, as LIA keeps it: either side may be empty, not both. */
typedef struct {
    char person[LIA_TURN_TEXT_MAX_BYTES];
    char agent[LIA_TURN_TEXT_MAX_BYTES];
} transcript_turn_t;

typedef struct {
    bool used;
    bool from_agent;
    bool space_before; /**< An agent's later part: a space before its first piece. */
    uint32_t turn;     /**< The turn the stream belongs to: a later one drops its pieces. */
    size_t length;
    char id[VOICE_STREAM_ID_MAX];
    char text[LIA_TURN_TEXT_MAX_BYTES]; /**< A person's stream: its version, until it closes. */
} transcript_stream_t;

/** Large (about 50 KB): the caller keeps it in PSRAM. */
typedef struct {
    transcript_stream_t streams[VOICE_TRANSCRIPT_STREAMS];
    uint32_t turn;
    size_t person_length;
    size_t utterance; /**< Where the person's current utterance begins in `person`. */
    size_t agent_length;
    char person[LIA_TURN_TEXT_MAX_BYTES];
    char agent[LIA_TURN_TEXT_MAX_BYTES];
} transcript_t;

/** @brief Start afresh: a new session. */
void transcript_reset(transcript_t *t);

/**
 * @brief A stream opens.
 *
 * @return true when it completes a turn (the person speaks again after the agent spoke): the
 *         turn is then in *turn. A stream beyond those followed is ignored.
 */
bool transcript_open(transcript_t *t, const char *stream_id, bool from_agent,
                     transcript_turn_t *turn);

/** @brief A piece of a stream (UTF-8); a stream not followed is ignored. */
void transcript_chunk(transcript_t *t, const char *stream_id, const char *text, size_t len);

/** @brief A stream closes, complete or cut. */
void transcript_close(transcript_t *t, const char *stream_id);

/** @brief The session ends: the turn under way, when anything was heard. */
bool transcript_flush(transcript_t *t, transcript_turn_t *turn);

#ifdef __cplusplus
}
#endif

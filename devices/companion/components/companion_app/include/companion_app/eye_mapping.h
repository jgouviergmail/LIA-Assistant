/*
 * companion_app - what the eyes show of the conversation (spec § 6.4): connecting, attentive,
 * hearing, thinking, looking up (its variant by the lookup's family), speaking, ending; and its
 * beats: a lookup that came back, marked by how it ended, and the turn handed over once the
 * agent has finished. Derived from real signals: the listening's phase, the microphone's level
 * after the front end, the agent's voice as played, the lookups in flight, what LIA's door says
 * of each lookup. A level counts a little after it fell, so the eyes do not flicker between
 * words. Pure code with an injected clock, run in the host tests.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "companion_app/listening.h"
#include "eyes/eyes.h"

#ifdef __cplusplus
extern "C" {
#endif

/** The kind of work a lookup does, as LIA names it: its seven families. The first is LIA's
 *  "generic", and whatever this device cannot tell: a lookup not answered yet, a word it does not
 *  know. */
typedef enum {
    LOOKUP_FAMILY_UNKNOWN = 0,
    LOOKUP_FAMILY_READING,
    LOOKUP_FAMILY_EXPLORING,
    LOOKUP_FAMILY_CALCULATING,
    LOOKUP_FAMILY_ORGANIZING,
    LOOKUP_FAMILY_COMMUNICATING,
    LOOKUP_FAMILY_CREATING,
    LOOKUP_FAMILY_COUNT, /**< How many there are, not one. */
} lookup_family_t;

/** How a lookup ended, as LIA says it: what is evidence of an end is told apart, the rest
 *  ("cancelled", "waiting", "unknown", a word this device does not know, none) is the first. */
typedef enum {
    LOOKUP_OUTCOME_NONE = 0,
    LOOKUP_OUTCOME_SUCCEEDED,
    LOOKUP_OUTCOME_PREPARED, /**< Something was prepared and awaits the person's word. */
    LOOKUP_OUTCOME_FAILED,
    LOOKUP_OUTCOME_COUNT, /**< How many there are, not one. */
} lookup_outcome_t;

typedef struct {
    int64_t heard_until_ms;  /**< The person's speech counts until then. */
    int64_t voice_until_ms;  /**< The agent's voice counts until then. */
    int64_t asked_last_ms;   /**< When the agent was last given something to answer: the person
                                  spoke, a lookup ran. */
    int64_t voice_last_ms;   /**< When the agent's voice was last heard. */
    bool answered;           /**< The agent spoke since it was last given something to answer. */
    bool owes_turn;          /**< The agent spoke, and the turn was not handed over since. */
} eye_mapping_t;

void eye_mapping_init(eye_mapping_t *map);

/** @brief LIA's word for a lookup's family, read; a word that is none of the seven is
 *  LOOKUP_FAMILY_UNKNOWN. */
lookup_family_t lookup_family_of(const char *word);

/** @brief LIA's word for how a lookup ended, read. */
lookup_outcome_t lookup_outcome_of(const char *word);

/**
 * @brief The beat the eyes play when a lookup comes back: a mark of its own for each end that is
 * evidence (EYES_SCENE_LOOKUP_DONE, _READY, _FAILED), a blink while `still_running` others are in
 * flight (the eyes stay on the work), EYES_SCENE_NONE for an end that is evidence of nothing.
 */
eyes_scene_id_t eye_lookup_mark(lookup_outcome_t outcome, int still_running);

/** @brief A level in dBFS as the eyes take it: 0 in silence, 1 for a loud voice. */
float eye_level_of(float dbfs);

/** @brief The eyes' state now. After a lookup the agent owes its answer: the eyes think until it
 *  speaks, or for their while. */
eyes_state_t eye_state(eye_mapping_t *map, listen_phase_t phase, float mic_dbfs,
                       float voice_dbfs, int lookups, lookup_family_t family, int64_t now_ms);

/**
 * @brief Whether the eyes hand the turn over now (« over to you », EYES_SCENE_HAND_OVER): once,
 * when the agent has spoken and has been silent for EYES_HAND_OVER_AFTER_MS (the end of its
 * turn, not a pause in a sentence), and nobody took the turn meanwhile. `shown` is the state
 * eye_state() just answered at `now_ms`: only an attentive face hands anything over, never one
 * that looks something up or thinks its answer over.
 */
bool eye_hand_over(eye_mapping_t *map, eyes_state_t shown, int64_t now_ms);

#ifdef __cplusplus
}
#endif

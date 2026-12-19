/* companion_app - what the eyes show of the conversation (see eye_mapping.h). */
#include "companion_app/eye_mapping.h"

#include <string.h>

#include "constants.h"

void eye_mapping_init(eye_mapping_t *map)
{
    memset(map, 0, sizeof(*map));
    map->answered = true; /* nobody spoke yet: nothing to think over */
}

/* Each family: LIA's word for it (`ActivityFamily`, the door's contract) and the state the eyes
 * show while one of its lookups runs. */
static const struct {
    const char *word;
    eyes_state_t state;
} k_families[] = {
    [LOOKUP_FAMILY_UNKNOWN] = {"generic", EYES_LOOKUP_GENERIC},
    [LOOKUP_FAMILY_READING] = {"reading", EYES_LOOKUP_READING},
    [LOOKUP_FAMILY_EXPLORING] = {"exploring", EYES_LOOKUP_EXPLORING},
    [LOOKUP_FAMILY_CALCULATING] = {"calculating", EYES_LOOKUP_CALCULATING},
    [LOOKUP_FAMILY_ORGANIZING] = {"organizing", EYES_LOOKUP_ORGANIZING},
    [LOOKUP_FAMILY_COMMUNICATING] = {"communicating", EYES_LOOKUP_COMMUNICATING},
    [LOOKUP_FAMILY_CREATING] = {"creating", EYES_LOOKUP_CREATING},
};

_Static_assert(sizeof(k_families) / sizeof(k_families[0]) == LOOKUP_FAMILY_COUNT,
               "every family has its row");

lookup_family_t lookup_family_of(const char *word)
{
    for (int family = 0; word != NULL && family < LOOKUP_FAMILY_COUNT; family++) {
        if (strcmp(word, k_families[family].word) == 0) {
            return (lookup_family_t)family;
        }
    }
    return LOOKUP_FAMILY_UNKNOWN;
}

/* Each end that is evidence: LIA's word for it (`ActivityOutcome`) and the mark the eyes give
 * it. */
static const struct {
    const char *word;
    eyes_scene_id_t mark;
} k_outcomes[] = {
    [LOOKUP_OUTCOME_NONE] = {NULL, EYES_SCENE_NONE},
    [LOOKUP_OUTCOME_SUCCEEDED] = {"succeeded", EYES_SCENE_LOOKUP_DONE},
    [LOOKUP_OUTCOME_PREPARED] = {"prepared", EYES_SCENE_LOOKUP_READY},
    [LOOKUP_OUTCOME_FAILED] = {"failed", EYES_SCENE_LOOKUP_FAILED},
};

_Static_assert(sizeof(k_outcomes) / sizeof(k_outcomes[0]) == LOOKUP_OUTCOME_COUNT,
               "every outcome has its row");

lookup_outcome_t lookup_outcome_of(const char *word)
{
    for (int outcome = LOOKUP_OUTCOME_NONE + 1; word != NULL && outcome < LOOKUP_OUTCOME_COUNT;
         outcome++) {
        if (strcmp(word, k_outcomes[outcome].word) == 0) {
            return (lookup_outcome_t)outcome;
        }
    }
    return LOOKUP_OUTCOME_NONE;
}

eyes_scene_id_t eye_lookup_mark(lookup_outcome_t outcome, int still_running)
{
    if ((unsigned)outcome >= LOOKUP_OUTCOME_COUNT || outcome == LOOKUP_OUTCOME_NONE) {
        return EYES_SCENE_NONE;
    }
    return still_running > 0 ? EYES_SCENE_BLINK : k_outcomes[outcome].mark;
}

float eye_level_of(float dbfs)
{
    const float level =
        (dbfs - EYES_LEVEL_FLOOR_DBFS) / (EYES_LEVEL_TOP_DBFS - EYES_LEVEL_FLOOR_DBFS);
    return level < 0.0f ? 0.0f : level > 1.0f ? 1.0f : level;
}

static eyes_state_t lookup_state(lookup_family_t family)
{
    return k_families[(unsigned)family < LOOKUP_FAMILY_COUNT ? family : LOOKUP_FAMILY_UNKNOWN]
        .state;
}

eyes_state_t eye_state(eye_mapping_t *map, listen_phase_t phase, float mic_dbfs,
                       float voice_dbfs, int lookups, lookup_family_t family, int64_t now_ms)
{
    if (phase != LISTEN_LIVE) {
        map->owes_turn = false; /* a turn is owed within a conversation, and to no other */
    }
    switch (phase) {
    case LISTEN_IDLE:
        return EYES_IDLE;
    case LISTEN_OPENING:
    case LISTEN_JOINING:
        return EYES_CONNECTING;
    case LISTEN_CLOSING:
        return EYES_ENDING;
    case LISTEN_LIVE:
        break;
    }
    if (mic_dbfs >= EYES_MIC_SPEECH_DBFS) {
        map->heard_until_ms = now_ms + EYES_SPEECH_HOLD_MS;
        map->asked_last_ms = now_ms;
        map->answered = false;
        map->owes_turn = false; /* the person took the turn: nothing is left to hand over */
    }
    if (voice_dbfs >= EYES_VOICE_SPEECH_DBFS) {
        map->voice_until_ms = now_ms + EYES_SPEECH_HOLD_MS;
        map->voice_last_ms = now_ms;
        map->answered = true;
        map->owes_turn = true;
    }
    if (lookups > 0) {
        /* A lookup is the agent at work, and what comes back is its to tell: the eyes will
         * think once it is back, and a thinking face hands no turn over. */
        map->asked_last_ms = now_ms;
        map->answered = false;
        return lookup_state(family);
    }
    if (now_ms < map->voice_until_ms) {
        return EYES_SPEAKING;
    }
    if (now_ms < map->heard_until_ms) {
        return EYES_HEARING;
    }
    if (!map->answered && now_ms - map->asked_last_ms < EYES_THINKING_MAX_MS) {
        return EYES_THINKING;
    }
    return EYES_ATTENTIVE;
}

bool eye_hand_over(eye_mapping_t *map, eyes_state_t shown, int64_t now_ms)
{
    if (!map->owes_turn || shown != EYES_ATTENTIVE ||
        now_ms - map->voice_last_ms < EYES_HAND_OVER_AFTER_MS) {
        return false;
    }
    map->owes_turn = false;
    return true;
}

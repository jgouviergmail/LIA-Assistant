/*
 * Films for the host tests: the face played through what a day brings (rest, sleep, a silence, a
 * person speaking, LIA speaking, a thought, a lookup, a whole conversation), fed as the firmware
 * feeds it: its state from the application's own mapping at the application's tick, the two sound
 * levels at every frame, the device upright. The same film always plays the same way.
 *
 * A test that includes this names the mapping's sources on its first lines, as test_budget.c
 * does (the application's, and what they include).
 */
#pragma once

#include <math.h>
#include <stdint.h>

#include "companion_app/eye_mapping.h"
#include "constants.h"
#include "eyes/eyes.h"

typedef enum {
    FILM_REST = 0,     /* nobody there: breathing, glances, a little scene now and then */
    FILM_LIVELY,       /* the same, in the liveliest of moods: what rest costs at most */
    FILM_ASLEEP,       /* closed eyes that breathe */
    FILM_ATTENTIVE,    /* a session, and a silence */
    FILM_HEARING,      /* the person speaks at length */
    FILM_SPEAKING,     /* LIA speaks at length */
    FILM_THINKING,     /* the answer is awaited */
    FILM_READING,      /* a lookup under way: one film for each of its seven families */
    FILM_EXPLORING,
    FILM_CALCULATING,
    FILM_ORGANIZING,
    FILM_COMMUNICATING,
    FILM_CREATING,
    FILM_WORKING,      /* a lookup of no known family */
    FILM_CONVERSATION, /* the person, a wait, the answer, a silence, and again */
    FILM_COUNT,
} film_kind_t;

static inline const char *film_name(film_kind_t kind)
{
    static const char *const names[FILM_COUNT] = {
        [FILM_REST] = "rest",
        [FILM_LIVELY] = "lively",
        [FILM_ASLEEP] = "asleep",
        [FILM_ATTENTIVE] = "attentive",
        [FILM_HEARING] = "hearing",
        [FILM_SPEAKING] = "speaking",
        [FILM_THINKING] = "thinking",
        [FILM_READING] = "reading",
        [FILM_EXPLORING] = "exploring",
        [FILM_CALCULATING] = "calculating",
        [FILM_ORGANIZING] = "organizing",
        [FILM_COMMUNICATING] = "communicating",
        [FILM_CREATING] = "creating",
        [FILM_WORKING] = "working",
        [FILM_CONVERSATION] = "conversation",
    };
    return kind < FILM_COUNT ? names[kind] : "?";
}

/* The state a film of a lookup holds the face in. */
static inline eyes_state_t film_lookup(film_kind_t kind)
{
    switch (kind) {
    case FILM_EXPLORING:
        return EYES_LOOKUP_EXPLORING;
    case FILM_CALCULATING:
        return EYES_LOOKUP_CALCULATING;
    case FILM_ORGANIZING:
        return EYES_LOOKUP_ORGANIZING;
    case FILM_COMMUNICATING:
        return EYES_LOOKUP_COMMUNICATING;
    case FILM_CREATING:
        return EYES_LOOKUP_CREATING;
    case FILM_WORKING:
        return EYES_LOOKUP_GENERIC;
    default:
        return EYES_LOOKUP_READING;
    }
}

/* A level like speech: syllables, the gaps between them, a pause between two phrases. */
typedef struct {
    uint32_t rng;
    float until_ms;
    float level;
    int left; /* syllables left in the phrase */
    bool in_syllable;
} film_speech_t;

typedef struct {
    film_kind_t kind;
    film_speech_t person;
    film_speech_t agent;
    eye_mapping_t mapping;
    eyes_state_t shown;
    float next_tick_ms;
} film_t;

static inline float film_random(uint32_t *rng, float low, float high)
{
    *rng ^= *rng << 13;
    *rng ^= *rng >> 17;
    *rng ^= *rng << 5;
    return low + (high - low) * (float)(*rng >> 8) / 16777216.0f;
}

static inline float film_speech(film_speech_t *speech, float t_ms)
{
    while (t_ms >= speech->until_ms) {
        if (speech->left <= 0) {
            speech->level = 0.0f;
            speech->until_ms += film_random(&speech->rng, 350.0f, 900.0f);
            speech->left = 5 + (int)film_random(&speech->rng, 0.0f, 8.0f);
            speech->in_syllable = false;
        } else if (!speech->in_syllable) {
            speech->in_syllable = true;
            speech->level = film_random(&speech->rng, 0.50f, 0.92f);
            speech->until_ms += film_random(&speech->rng, 110.0f, 220.0f);
        } else {
            speech->in_syllable = false;
            speech->left--;
            speech->level = film_random(&speech->rng, 0.10f, 0.26f);
            speech->until_ms += film_random(&speech->rng, 40.0f, 90.0f);
        }
    }
    return speech->level;
}

/* A level of the face (0..1) as the mapping reads it: in dBFS. */
static inline float film_dbfs(float level)
{
    return EYES_LEVEL_FLOOR_DBFS + level * (EYES_LEVEL_TOP_DBFS - EYES_LEVEL_FLOOR_DBFS);
}

static inline void film_start(film_t *film, film_kind_t kind)
{
    *film = (film_t){
        .kind = kind,
        .person = {.rng = 0x01234567u},
        .agent = {.rng = 0x089ABCDEu},
        .shown = EYES_STATE_COUNT,
    };
    eye_mapping_init(&film->mapping);
}

/* What the film brings at `t_ms`, given to the face: call it before each frame. */
static inline void film_step(film_t *film, eyes_t *eyes, float t_ms)
{
    float person = 0.0f;
    float agent = 0.0f;
    switch (film->kind) {
    case FILM_HEARING:
        person = film_speech(&film->person, t_ms);
        break;
    case FILM_SPEAKING:
        agent = film_speech(&film->agent, t_ms);
        break;
    case FILM_CONVERSATION: {
        /* 22 s: the person for 6 s, a wait of 2 s, the answer for 11 s, a silence of 3 s. */
        const float in_cycle = fmodf(t_ms, 22000.0f);
        if (in_cycle < 6000.0f) {
            person = film_speech(&film->person, t_ms);
        } else if (in_cycle >= 8000.0f && in_cycle < 19000.0f) {
            agent = film_speech(&film->agent, t_ms);
        }
        break;
    }
    default:
        break;
    }
    if (t_ms >= film->next_tick_ms) {
        film->next_tick_ms += (float)COMPANION_APP_TICK_MS;
        eyes_state_t state;
        switch (film->kind) {
        case FILM_REST:
            state = EYES_IDLE;
            break;
        case FILM_LIVELY: {
            /* Glad, excited, curious, and held there: more blinks, looks and scenes. */
            const eyes_mood_t lively = {.pleasure = 0.7f, .arousal = 0.8f, .dominance = 0.2f,
                                        .curiosity = 0.9f, .engagement = 0.6f};
            eyes_set_mood(eyes, &lively);
            state = EYES_IDLE;
            break;
        }
        case FILM_ASLEEP:
            state = EYES_SLEEP;
            break;
        case FILM_THINKING:
            state = EYES_THINKING;
            break;
        case FILM_READING:
        case FILM_EXPLORING:
        case FILM_CALCULATING:
        case FILM_ORGANIZING:
        case FILM_COMMUNICATING:
        case FILM_CREATING:
        case FILM_WORKING:
            state = film_lookup(film->kind);
            break;
        default:
            state = eye_state(&film->mapping, LISTEN_LIVE, film_dbfs(person), film_dbfs(agent), 0,
                              LOOKUP_FAMILY_UNKNOWN, (int64_t)t_ms);
            if (eye_hand_over(&film->mapping, state, (int64_t)t_ms)) {
                eyes_play_scene(eyes, EYES_SCENE_HAND_OVER);
            }
            break;
        }
        if (state != film->shown) {
            eyes_set_state(eyes, state);
            film->shown = state;
        }
    }
    const eyes_inputs_t inputs = {.mic_level = person, .voice_level = agent, .gravity_y = 1.0f};
    eyes_feed(eyes, &inputs);
}

/*
 * eyes_core - reactions: what the face makes of what happens to it.
 *
 * One table. Each thing that happens (a stimulus) has a row: what it does to the mood, how fast
 * that wears off when it repeats, and the scenes that may answer it. A scene answers from a
 * number of times in a row (the first poke is winked at, the third annoys, the sixth angers)
 * and in a range of moods (a sour face does not wink): the same gesture is not answered the
 * same way by a face in another mood, nor twice running where it has two answers. An answer that
 * is a gag (playing dead) is of rest only: a conversation gets the next one down.
 *
 * A new sense is new rows; a new way to answer is a new scene in a row. Nothing else changes.
 */
#include "eyes_internal.h"

#include <stddef.h>

#include "constants.h"

_Static_assert(EYES_STIM_COUNT <= EYES_STIMULUS_SLOTS, "room for every stimulus in eyes_t");
_Static_assert(EYES_SCENE_HELD_BACK < EYES_SCENE_MEMORY && EYES_SCENE_MEMORY <= UINT8_MAX,
               "a scene comes back into the draw, and its count fits eyes_t");
_Static_assert(EYES_SCENE_TOTAL <= INT8_MAX, "a scene fits the memory of the last answer");

/** Answers a stimulus may have. */
#define ANSWERS_MAX 5
/** A pleasure, in hundredths, no mood is under, and one no mood reaches. */
#define ANY_LOW (-101)
#define ANY_HIGH 101
/** In a row: the first time, or as many times as the configuration says for each ladder. */
enum {
    FROM_FIRST = 1,
    FROM_ANNOY = 250, /* taps_to_annoy */
    FROM_ANGER,       /* taps_to_anger */
    FROM_LOVE,        /* strokes_to_love */
};

typedef struct {
    int8_t scene;  /* what plays; EYES_SCENE_NONE ends the list */
    uint8_t from;  /* how many times in a row it takes */
    int8_t above;  /* the pleasure it takes, in hundredths: this much at least ... */
    int8_t below;  /* ... and less than this */
    bool restarts; /* once played, the count starts over */
    bool gag;      /* a joke of the face's own: played at rest only, never over a conversation */
} answer_t;

typedef struct {
    eyes_feel_t feel; /* what it does to the mood, the first time */
    uint8_t wear;     /* each repetition within its memory weighs this much less, in percent */
    bool touch;       /* a touch of the screen: in a conversation, an interruption */
    answer_t answers[ANSWERS_MAX];
} stimulus_t;

#define ANSWER(scene, from) {(scene), (from), ANY_LOW, ANY_HIGH, false, false}
#define GLAD(scene, from, above) {(scene), (from), (above), ANY_HIGH, false, false}
#define SOUR(scene, from, below) {(scene), (from), ANY_LOW, (below), false, false}
#define GAG(scene, from) {(scene), (from), ANY_LOW, ANY_HIGH, false, true}
#define GLAD_GAG(scene, from, above) {(scene), (from), (above), ANY_HIGH, false, true}
#define END {EYES_SCENE_NONE, 0, 0, 0, false, false}

/* Feel: pleasure, arousal, dominance, curiosity, engagement, in hundredths. A caress soothes and
 * warms, a poke stings a little and each one nearly as much as the last (pushed to anger, the
 * face is left sour for minutes: three strokes make up for it), a shake is rough, a fall
 * frightens and humbles. Being greeted is felt at once; the conversation itself holds the mood
 * up for as long as it lasts (mood.c). */
static const stimulus_t k_stimuli[EYES_STIM_COUNT] = {
    [EYES_STIM_POKE] = {{-9, 10, -4, 0, 10}, 15, true,
                        {GLAD(EYES_SCENE_WINK_LEFT, FROM_FIRST, -25),
                         SOUR(EYES_SCENE_SIDE_EYE, FROM_FIRST, -25),
                         ANSWER(EYES_SCENE_ANNOYED, FROM_ANNOY),
                         ANSWER(EYES_SCENE_ANGRY, FROM_ANGER), END}},
    [EYES_STIM_BOOP] = {{3, 12, 0, 5, 12}, 50, true,
                        {ANSWER(EYES_SCENE_SURPRISED, FROM_FIRST), END}},
    [EYES_STIM_CALL] = {{1, 6, 0, 10, 12}, 60, true,
                        {GLAD(EYES_SCENE_GLANCE, FROM_FIRST, -25),
                         SOUR(EYES_SCENE_SIDE_EYE, FROM_FIRST, -25), END}},
    [EYES_STIM_TICKLE] = {{8, 14, 0, 0, 14}, 50, true,
                          {GLAD(EYES_SCENE_LAUGH, FROM_FIRST, -20),
                           GLAD(EYES_SCENE_HAPPY_BOUNCE, FROM_FIRST, -20),
                           SOUR(EYES_SCENE_EYE_ROLL, FROM_FIRST, -20), END}},
    [EYES_STIM_HUG] = {{18, -6, 3, 0, 18}, 40, true,
                       {GLAD(EYES_SCENE_LOVE, FROM_FIRST, -35),
                        SOUR(EYES_SCENE_PLEASED, FROM_FIRST, -35), END}},
    [EYES_STIM_STROKE] = {{12, -8, 2, 0, 14}, 30, true,
                          {ANSWER(EYES_SCENE_PLEASED, FROM_FIRST),
                           {EYES_SCENE_LOVE, FROM_LOVE, -35, ANY_HIGH, true, false}, END}},
    [EYES_STIM_WHIRL] = {{-2, 18, -6, 0, 8}, 40, false,
                         {ANSWER(EYES_SCENE_DIZZY, FROM_FIRST), END}},
    /* One shake dizzies; shaken again before that is forgotten, and for as long as it goes on,
     * the face plays dead, or gives up the ghost. */
    [EYES_STIM_SHAKE] = {{-16, 25, -14, 0, 6}, 20, false,
                         {ANSWER(EYES_SCENE_DIZZY, FROM_FIRST), GAG(EYES_SCENE_PLAY_DEAD, 2),
                          GAG(EYES_SCENE_GHOST, 2), END}},
    /* Taken in hand: a start, or the great one, out of its skin. */
    [EYES_STIM_LIFT] = {{0, 14, -3, 12, 10}, 60, false,
                        {ANSWER(EYES_SCENE_STARTLED, FROM_FIRST),
                         GAG(EYES_SCENE_BIG_TAKE, FROM_FIRST), END}},
    [EYES_STIM_DROP] = {{-28, 40, -25, 0, 5}, 10, false,
                        {ANSWER(EYES_SCENE_PANIC, FROM_FIRST), END}},
    [EYES_STIM_BUTTON] = {{2, 8, 2, 4, 15}, 60, false,
                          {ANSWER(EYES_SCENE_ACKNOWLEDGE, FROM_FIRST), END}},
    /* A flick is a game to a glad face, which sees stars at the second, and a rudeness to a sour
     * one; flick after flick, it annoys then angers as pokes do. */
    [EYES_STIM_FLICK] = {{-5, 14, -5, 0, 10}, 15, true,
                         {GLAD(EYES_SCENE_FLICKED, FROM_FIRST, -25),
                          SOUR(EYES_SCENE_ANNOYED, FROM_FIRST, -25),
                          GLAD_GAG(EYES_SCENE_STARS, 2, -25),
                          ANSWER(EYES_SCENE_ANNOYED, FROM_ANNOY),
                          ANSWER(EYES_SCENE_ANGRY, FROM_ANGER)}},
    /* The finger that stayed after the hearts: a glad face purrs; a sour one, soothed by the
     * hold, has come round, and its hearts come now. */
    [EYES_STIM_CUDDLE] = {{14, -14, 4, 0, 16}, 40, true,
                          {GLAD(EYES_SCENE_CUDDLE, FROM_FIRST, -35),
                           SOUR(EYES_SCENE_LOVE, FROM_FIRST, -35), END}},
    /* Kept upside down: a glad face finds it funny, any other rolls its eyes. */
    [EYES_STIM_UPSIDE] = {{-6, 10, -8, 4, 6}, 30, false,
                          {GLAD(EYES_SCENE_LAUGH, FROM_FIRST, 20),
                           SOUR(EYES_SCENE_EYE_ROLL, FROM_FIRST, 20), END}},
    /* At rest again after a fall: a long breath, or the damage (dead, stars, a ghost); not the
     * same twice running. */
    [EYES_STIM_RELIEF] = {{10, -20, 6, 0, 4}, 0, false,
                          {ANSWER(EYES_SCENE_PHEW, FROM_FIRST),
                           GAG(EYES_SCENE_PLAY_DEAD, FROM_FIRST),
                           GAG(EYES_SCENE_STARS, FROM_FIRST),
                           GAG(EYES_SCENE_GHOST, FROM_FIRST), END}},
    /* Who comes, at rest (the director says them at rest only). The first visit of a day: a glad
     * face says hello, a sour one has not forgotten. */
    [EYES_STIM_HELLO] = {{8, 12, 0, 6, 25}, 0, false,
                         {GLAD(EYES_SCENE_HELLO, FROM_FIRST, -25),
                          SOUR(EYES_SCENE_SIDE_EYE, FROM_FIRST, -25), END}},
    /* Back after days away: joy, or the wolf's; a face that missed them for long (the bond rests
     * it under nothing) huffs first. It is far gladder for it either way. */
    [EYES_STIM_REUNION] = {{30, 20, 0, 0, 45}, 0, false,
                           {GLAD(EYES_SCENE_REUNION, FROM_FIRST, -5),
                            GLAD(EYES_SCENE_WOLF, FROM_FIRST, -5),
                            SOUR(EYES_SCENE_HUFF, FROM_FIRST, -5), END}},
    /* The day's surprise: hearts out of nowhere from a glad face, or the wolf; a trick from any
     * other. */
    [EYES_STIM_SURPRISE] = {{4, 6, 0, 8, 0}, 0, false,
                            {GLAD(EYES_SCENE_LOVE, FROM_FIRST, 15),
                             GLAD(EYES_SCENE_WOLF, FROM_FIRST, 15),
                             SOUR(EYES_SCENE_SHOW_OFF, FROM_FIRST, 15), END}},
    /* The battery runs low: a tragedian's death (the device says it in words besides). */
    [EYES_STIM_RUNNING_LOW] = {{-4, -8, -6, 0, 0}, 0, false,
                               {ANSWER(EYES_SCENE_AGONY, FROM_FIRST), END}},
    [EYES_STIM_GREETED] = {{3, 12, 0, 8, 45}, 0, false, {END}},
    [EYES_STIM_PARTED] = {{10, -10, 2, 0, -20}, 0, false, {END}},
    [EYES_STIM_FAILED] = {{-12, 6, -10, 0, 0}, 0, false, {END}},
};

/*
 * The scenes of rest, and how much each mood calls for each: a weight (in hundredths) for a face
 * at peace, and what a mood of 1 above its rest adds to it on each axis (pleasure, arousal,
 * dominance, curiosity, engagement). A scene whose weight is not above zero is not played: the
 * four from EYES_SCENE_MOOD_FIRST take a mood (a face at peace neither sulks nor hums), and the
 * two after them someone the face knows (k_knows, below) who has not soured it. The others are
 * never ruled out, whatever the mood: no mood makes a face do one thing only. At peace they come
 * as often as one another, but for the two whose surprise would wear off: a sneeze, a death.
 *
 * A scene just played comes back little by little (freshness, below), which evens the shares
 * out: for a mood to be seen in what the face does, its scenes weigh four or five times what
 * they weigh at peace, not a third more.
 */
typedef struct {
    int16_t weight;
    int16_t pull[5];
} casting_t;

/** The least a scene that takes no mood weighs, and the most any scene does. */
#define CAST_FLOOR 5.0f
#define CAST_CEILING 400.0f

static const casting_t k_casting[EYES_SCENE_IDLE_COUNT] = {
    [EYES_SCENE_LOOK_AROUND] = {80, {0, 20, 0, 60, 0}},
    [EYES_SCENE_CURIOUS_PEEK] = {70, {0, 20, 0, 470, 20}},
    [EYES_SCENE_SUSPICIOUS_SWEEP] = {80, {-90, 10, 40, 0, 0}},
    [EYES_SCENE_YAWN] = {80, {0, -170, 0, -30, -40}},
    [EYES_SCENE_STRETCH] = {80, {20, -40, 0, 0, 0}},
    [EYES_SCENE_EYE_ROLL] = {80, {-160, 0, 30, 0, 0}},
    [EYES_SCENE_DOUBLE_TAKE] = {80, {0, 40, 0, 60, 0}},
    [EYES_SCENE_HAPPY_BOUNCE] = {80, {140, 60, 0, 0, 30}},
    [EYES_SCENE_DAYDREAM] = {80, {20, -120, 0, 20, -50}},
    [EYES_SCENE_FOLLOW_FLY] = {80, {0, 30, 0, 400, 0}},
    [EYES_SCENE_CYCLOPS] = {80, {60, 50, 0, 20, 0}},
    [EYES_SCENE_HIDE_AND_SEEK] = {80, {110, 80, 0, 0, 40}},
    [EYES_SCENE_WALK_AROUND] = {70, {0, 50, 20, 470, -30}},
    [EYES_SCENE_FAR_AWAY] = {80, {0, -140, 0, 0, -40}},
    [EYES_SCENE_CHECK_LIGHT] = {80, {0, 20, 0, 400, 0}},
    [EYES_SCENE_SNEEZE] = {12, {0, 0, 0, 0, 0}},
    [EYES_SCENE_TENNIS] = {100, {20, 90, 0, 60, 0}},
    [EYES_SCENE_PERISCOPE] = {100, {40, 40, 0, 400, 0}},
    [EYES_SCENE_INNOCENT] = {100, {0, 0, 30, 40, 40}},
    [EYES_SCENE_COUNT_SHEEP] = {100, {0, -180, 0, 0, -40}},
    [EYES_SCENE_MELT] = {80, {-30, -140, 0, -60, -60}},
    [EYES_SCENE_GHOST] = {25, {0, 0, 0, 0, 0}},
    [EYES_SCENE_SIGH] = {0, {-90, -30, -20, 0, -20}},
    [EYES_SCENE_NOD_OFF] = {-20, {0, -220, 0, -40, -60}},
    [EYES_SCENE_HUM] = {-5, {260, -10, 0, 0, 20}},
    [EYES_SCENE_SULK] = {-30, {-220, 0, 0, 0, 0}},
    [EYES_SCENE_SHOW_OFF] = {70, {100, 60, 0, 0, 20}},
    [EYES_SCENE_FOND] = {90, {130, -30, 0, 0, 40}},
};

/* The scenes kept for someone the face knows (from EYES_SCENE_BOND_FIRST): how well it must know
 * them, in hundredths of the bond (eyes_set_bond). Under it the scene is not played, whatever the
 * mood: a face that knows nobody plays none of them, one that misses its person neither. */
static const int8_t k_knows[EYES_SCENE_IDLE_COUNT - EYES_SCENE_BOND_FIRST] = {
    [EYES_SCENE_SHOW_OFF - EYES_SCENE_BOND_FIRST] = 25,
    [EYES_SCENE_FOND - EYES_SCENE_BOND_FIRST] = 60,
};

/* How much the mood calls for a scene of rest now; 0: not at all. */
static float calling(const eyes_t *e, int scene)
{
    if (scene >= EYES_SCENE_BOND_FIRST &&
        100.0f * e->bond < (float)k_knows[scene - EYES_SCENE_BOND_FIRST]) {
        return 0.0f;
    }
    const casting_t *cast = &k_casting[scene];
    const eyes_mood_t *mood = &e->mood;
    const eyes_mood_t *rest = &e->cfg.mood_rest;
    const float weight = (float)cast->weight +
                         (float)cast->pull[0] * (mood->pleasure - rest->pleasure) +
                         (float)cast->pull[1] * (mood->arousal - rest->arousal) +
                         (float)cast->pull[2] * (mood->dominance - rest->dominance) +
                         (float)cast->pull[3] * (mood->curiosity - rest->curiosity) +
                         (float)cast->pull[4] * (mood->engagement - rest->engagement);
    const float floor = scene < EYES_SCENE_MOOD_FIRST ? CAST_FLOOR : 0.0f;
    return weight < floor ? floor : (weight > CAST_CEILING ? CAST_CEILING : weight);
}

/* How much of its weight a scene has back since it last played: none for the next few scenes, then
 * more and more of it, the last of it fastest (a share squared: with a plain share, twice as many
 * scenes of a visit were seen twice in it), and all of it once out of memory. */
static float freshness(const eyes_t *e, int scene)
{
    const int since = e->since_played[scene];
    if (since < EYES_SCENE_HELD_BACK) {
        return 0.0f;
    }
    const float back = (float)(since - EYES_SCENE_HELD_BACK + 1) /
                       (float)(EYES_SCENE_MEMORY - EYES_SCENE_HELD_BACK + 1);
    return back * back;
}

int eyes_cast_scene(eyes_t *e)
{
    float weights[EYES_SCENE_IDLE_COUNT];
    float total = 0.0f;
    for (int scene = 0; scene < EYES_SCENE_IDLE_COUNT; scene++) {
        weights[scene] = calling(e, scene) * freshness(e, scene);
        total += weights[scene];
    }
    /* One draw, then the scene it falls on; the last one that may play if rounding runs past. */
    float left = eyes_rng_unit(&e->rng) * total;
    int chosen = EYES_SCENE_LOOK_AROUND;
    for (int scene = 0; scene < EYES_SCENE_IDLE_COUNT; scene++) {
        if (!(weights[scene] > 0.0f)) {
            continue;
        }
        chosen = scene;
        left -= weights[scene];
        if (left < 0.0f) {
            break;
        }
    }
    return chosen;
}

void eyes_cast_played(eyes_t *e, int scene)
{
    for (int other = 0; other < EYES_SCENE_IDLE_COUNT; other++) {
        if (e->since_played[other] < EYES_SCENE_MEMORY) {
            e->since_played[other]++;
        }
    }
    e->since_played[scene] = 0;
}

void eyes_cast_reset(eyes_t *e)
{
    for (int scene = 0; scene < EYES_SCENE_IDLE_COUNT; scene++) {
        e->since_played[scene] = EYES_SCENE_MEMORY;
    }
}

void eyes_react_reset(eyes_t *e)
{
    for (int stimulus = 0; stimulus < EYES_STIMULUS_SLOTS; stimulus++) {
        e->seen[stimulus] = 0;
        e->seen_age_ms[stimulus] = 0.0f;
        e->answered[stimulus] = EYES_SCENE_NONE;
    }
}

void eyes_react_update(eyes_t *e, float dt_ms)
{
    /* Past its memory a thing is forgotten, and its age stops counting: nothing overflows. */
    const float memory_ms = e->cfg.tap_memory_ms;
    for (int stimulus = 0; stimulus < EYES_STIM_COUNT; stimulus++) {
        if (e->seen[stimulus] == 0) {
            continue;
        }
        e->seen_age_ms[stimulus] += dt_ms;
        if (e->seen_age_ms[stimulus] > memory_ms) {
            e->seen[stimulus] = 0;
            e->seen_age_ms[stimulus] = 0.0f;
        }
    }
}

/* How many times in a row an answer takes. */
static int times_of(const eyes_t *e, uint8_t from)
{
    switch (from) {
    case FROM_ANNOY:
        return e->cfg.taps_to_annoy;
    case FROM_ANGER:
        return e->cfg.taps_to_anger;
    case FROM_LOVE:
        return e->cfg.strokes_to_love;
    default:
        return from;
    }
}

/* The answer to a stimulus seen `times` in a row by a face of this pleasure: among those the
 * mood allows (and, out of rest, those that are no gag), the one that takes the most
 * repetitions; of two that take as many, not the one played last. NULL when nothing answers. */
static const answer_t *choose(eyes_t *e, eyes_stimulus_t stimulus, int times, float pleasure)
{
    const answer_t *answers = k_stimuli[stimulus].answers;
    const answer_t *fit[ANSWERS_MAX];
    int count = 0;
    int most = 0;
    const float hundredths = 100.0f * pleasure;
    for (int i = 0; i < ANSWERS_MAX && answers[i].scene != EYES_SCENE_NONE; i++) {
        const int takes = times_of(e, answers[i].from);
        if (times < takes || hundredths < (float)answers[i].above ||
            !(hundredths < (float)answers[i].below) ||
            (answers[i].gag && e->state != EYES_IDLE)) {
            continue;
        }
        if (takes > most) {
            most = takes;
            count = 0;
        }
        if (takes == most) {
            fit[count++] = &answers[i];
        }
    }
    if (count == 0) {
        return NULL;
    }
    if (count == 1) {
        return fit[0];
    }
    /* Several: leave out the one that answered last, then draw. */
    int kept = 0;
    for (int i = 0; i < count; i++) {
        if (fit[i]->scene != e->answered[stimulus]) {
            fit[kept++] = fit[i];
        }
    }
    count = kept > 0 ? kept : count;
    return fit[eyes_rng_next(&e->rng) % (uint32_t)count];
}

bool eyes_scene_wakes(int scene)
{
    return scene == EYES_SCENE_WAKE_UP || scene == EYES_SCENE_WAKE_GRUMPY ||
           scene == EYES_SCENE_WAKE_START;
}

int eyes_react_wake(eyes_t *e, bool rough)
{
    if (e->state != EYES_IDLE) {
        return EYES_SCENE_WAKE_UP;
    }
    if (rough) {
        return EYES_SCENE_WAKE_START;
    }
    /* Sour or tired as the resting faces are (mood.c): one rule for the face and its waking. */
    const uint8_t face = eyes_mood_face(e);
    return face == EYES_EXPR_SULKY || face == EYES_EXPR_WEARY ? EYES_SCENE_WAKE_GRUMPY
                                                              : EYES_SCENE_WAKE_UP;
}

int eyes_react(eyes_t *e, eyes_stimulus_t stimulus, eyes_zone_t zone)
{
    if ((unsigned)stimulus >= EYES_STIM_COUNT) {
        return EYES_SCENE_NONE;
    }
    const stimulus_t *def = &k_stimuli[stimulus];
    if (def->touch && eyes_state_converses(e->state)) {
        /* The person cuts in: a command, not a caress. Nothing is felt, nothing is counted. */
        return EYES_SCENE_YIELD;
    }
    if (e->seen[stimulus] < UINT8_MAX) {
        e->seen[stimulus]++;
    }
    e->seen_age_ms[stimulus] = 0.0f;
    const int times = e->seen[stimulus];
    /* The mood the stimulus finds the face in chooses the answer; then it is felt. */
    const answer_t *answer = choose(e, stimulus, times, e->mood.pleasure);
    eyes_mood_feel(e, &def->feel, 1.0f / (1.0f + 0.01f * (float)def->wear * (float)(times - 1)));
    if (answer == NULL) {
        return EYES_SCENE_NONE;
    }
    e->answered[stimulus] = answer->scene;
    if (answer->restarts) {
        e->seen[stimulus] = 0;
    }
    /* A wink is of the eye that was poked. */
    return answer->scene == EYES_SCENE_WINK_LEFT && zone == EYES_ZONE_RIGHT_EYE
               ? EYES_SCENE_WINK_RIGHT
               : answer->scene;
}

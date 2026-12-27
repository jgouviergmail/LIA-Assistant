/*
 * eyes_core - the mood: five values that explain what the face does when nothing asks of it.
 *
 * What happens to the face moves them (react.c says by how much); left alone, each leans back to
 * its rest in its own time. The rest of the arousal follows the hour, when the hour is known: a
 * face is not as lively at three in the morning as at eleven. The rest of the pleasure follows
 * the bond: a face that knows its person is gladder of itself, one left alone for days sourer.
 * Nothing here draws a number at random: the same events at the same times give the same mood.
 */
#include "eyes_internal.h"

#include <math.h>
#include <stddef.h>
#include <string.h>

#include "constants.h"

/** The hours of the day's curve; the last one meets the first. */
#define DAY_HOURS 24

/* How far from its rest the hour takes the arousal, in hundredths, hour by hour from midnight:
 * drowsy in the small hours, liveliest late in the morning, a dip after lunch, the afternoon
 * picking up, then winding down. */
static const int8_t k_day[DAY_HOURS] = {
    -45, -50, -50, -50, -50, -45, -30, -10, 5, 15, 25, 25, 15, 0, -5, 5, 10, 10, 5, 0, -10, -20,
    -30, -40,
};

/* What a conversation under way adds to each axis's rest, for as long as it lasts: someone is
 * there, and the face is taken up with them, a little livelier and gladder than alone. */
static const eyes_feel_t k_conversing = {5, 15, 0, 10, 70};

/* A value brought into its range; one that is no finite number answers `otherwise`. */
static float into(float value, float low, float high, float otherwise)
{
    if (!isfinite(value)) {
        return otherwise;
    }
    return value < low ? low : (value > high ? high : value);
}

/* Where the day takes the arousal at this hour (0 to 24, as eyes_set_hour() keeps it), -1..1;
 * nothing for an hour nobody knows (negative). */
static float day_of(float hour)
{
    if (!(hour >= 0.0f)) {
        return 0.0f;
    }
    const int from = (int)hour % DAY_HOURS;
    const int to = (from + 1) % DAY_HOURS;
    const float along = hour - floorf(hour);
    return 0.01f * ((float)k_day[from] + ((float)k_day[to] - (float)k_day[from]) * along);
}

static void keep_in_bounds(const eyes_t *e, eyes_mood_t *mood)
{
    const eyes_mood_t *rest = &e->cfg.mood_rest;
    mood->pleasure = into(mood->pleasure, -1.0f, 1.0f, rest->pleasure);
    mood->arousal = into(mood->arousal, -1.0f, 1.0f, rest->arousal);
    mood->dominance = into(mood->dominance, -1.0f, 1.0f, rest->dominance);
    mood->curiosity = into(mood->curiosity, 0.0f, 1.0f, rest->curiosity);
    mood->engagement = into(mood->engagement, 0.0f, 1.0f, rest->engagement);
}

/* The share of its way to its rest an axis keeps over `dt_ms`: exact at any step, so the same at
 * any frame rate. */
static float keeps(float dt_ms, float settle_ms)
{
    return expf(-dt_ms / settle_ms);
}

/* The five axes' shares for this step: worked out when the time between two frames or a settling
 * time changed, kept otherwise (eyes_kept_steps_t). */
static const eyes_mood_t *keeps_for(eyes_t *e, float dt_ms)
{
    const eyes_mood_t *settle = &e->cfg.mood_settle_ms;
    eyes_kept_steps_t *kept = &e->kept;
    if (kept->mood_dt_ms == dt_ms &&
        memcmp(&kept->mood_settle_ms, settle, sizeof(*settle)) == 0) {
        return &kept->mood_keeps;
    }
    kept->mood_dt_ms = dt_ms;
    kept->mood_settle_ms = *settle;
    kept->mood_keeps = (eyes_mood_t){
        .pleasure = keeps(dt_ms, settle->pleasure),
        .arousal = keeps(dt_ms, settle->arousal),
        .dominance = keeps(dt_ms, settle->dominance),
        .curiosity = keeps(dt_ms, settle->curiosity),
        .engagement = keeps(dt_ms, settle->engagement),
    };
    kept->worked_out++;
    return &kept->mood_keeps;
}

void eyes_mood_reset(eyes_t *e)
{
    e->mood = e->cfg.mood_rest;
    e->hour = -1.0f;
    e->rest_face = EYES_EXPR_NEUTRAL;
}

uint8_t eyes_mood_face(eyes_t *e)
{
    /* Each face is taken past one bound and left past another. Sour shows before tired, tired
     * before glad. */
    const eyes_mood_t *mood = &e->mood;
    const uint8_t now = e->rest_face;
    const bool sulky =
        mood->pleasure <= (now == EYES_EXPR_SULKY ? EYES_MOOD_SULK_UNTIL : EYES_MOOD_SULK_BELOW);
    const bool weary =
        mood->arousal <= (now == EYES_EXPR_WEARY ? EYES_MOOD_WEARY_UNTIL : EYES_MOOD_WEARY_BELOW);
    const bool content = mood->pleasure >=
                         (now == EYES_EXPR_CONTENT ? EYES_MOOD_CONTENT_UNTIL : EYES_MOOD_CONTENT_ABOVE);
    e->rest_face = sulky     ? EYES_EXPR_SULKY
                   : weary   ? EYES_EXPR_WEARY
                   : content ? EYES_EXPR_CONTENT
                             : EYES_EXPR_NEUTRAL;
    return e->rest_face;
}

float eyes_mood_pace(const eyes_t *e, float share)
{
    if (e->state != EYES_IDLE) {
        return 1.0f;
    }
    return into(1.0f - share * e->mood.arousal, EYES_MOOD_PACE_MIN, EYES_MOOD_PACE_MAX, 1.0f);
}

void eyes_mood_update(eyes_t *e, float dt_ms)
{
    if (!(dt_ms > 0.0f)) {
        return;
    }
    const eyes_mood_t *keep = keeps_for(e, dt_ms);
    eyes_mood_t *mood = &e->mood;
    /* Where each axis leans to now: its rest, moved by the hour, by the bond and by a
     * conversation. */
    eyes_mood_t rest = e->cfg.mood_rest;
    rest.arousal += e->cfg.mood_day_swing * day_of(e->hour);
    rest.pleasure += e->cfg.mood_bond_swing * e->bond;
    if (eyes_state_converses(e->state)) {
        rest.pleasure += 0.01f * (float)k_conversing.pleasure;
        rest.arousal += 0.01f * (float)k_conversing.arousal;
        rest.dominance += 0.01f * (float)k_conversing.dominance;
        rest.curiosity += 0.01f * (float)k_conversing.curiosity;
        rest.engagement += 0.01f * (float)k_conversing.engagement;
    }
    keep_in_bounds(e, &rest);
    mood->pleasure = rest.pleasure + (mood->pleasure - rest.pleasure) * keep->pleasure;
    mood->arousal = rest.arousal + (mood->arousal - rest.arousal) * keep->arousal;
    mood->dominance = rest.dominance + (mood->dominance - rest.dominance) * keep->dominance;
    mood->curiosity = rest.curiosity + (mood->curiosity - rest.curiosity) * keep->curiosity;
    mood->engagement = rest.engagement + (mood->engagement - rest.engagement) * keep->engagement;
    keep_in_bounds(e, mood);
}

void eyes_mood_feel(eyes_t *e, const eyes_feel_t *felt, float weight)
{
    if (!(weight > 0.0f)) {
        return;
    }
    const float share = 0.01f * (weight < 1.0f ? weight : 1.0f);
    e->mood.pleasure += share * (float)felt->pleasure;
    e->mood.arousal += share * (float)felt->arousal;
    e->mood.dominance += share * (float)felt->dominance;
    e->mood.curiosity += share * (float)felt->curiosity;
    e->mood.engagement += share * (float)felt->engagement;
    keep_in_bounds(e, &e->mood);
}

void eyes_get_mood(const eyes_t *e, eyes_mood_t *out)
{
    *out = e->mood;
}

void eyes_set_mood(eyes_t *e, const eyes_mood_t *mood)
{
    if (mood == NULL) {
        return;
    }
    e->mood = *mood;
    keep_in_bounds(e, &e->mood);
}

void eyes_set_hour(eyes_t *e, float hour)
{
    e->hour = hour >= 0.0f && hour <= (float)DAY_HOURS ? hour : -1.0f;
}

void eyes_set_bond(eyes_t *e, float warmth)
{
    e->bond = into(warmth, -1.0f, 1.0f, 0.0f);
}

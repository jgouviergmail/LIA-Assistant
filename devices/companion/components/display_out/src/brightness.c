/* display_out - how bright the panel is (see brightness.h). */
#include "display_out/brightness.h"

#include <math.h>

#include "constants.h"

void brightness_config_default(brightness_config_t *cfg)
{
    *cfg = (brightness_config_t){
        .active_percent = DISPLAY_BRIGHTNESS_ACTIVE_PERCENT,
        .rest_percent = DISPLAY_BRIGHTNESS_REST_PERCENT,
        .asleep_percent = DISPLAY_BRIGHTNESS_ASLEEP_PERCENT,
        .mood_swing_percent = DISPLAY_BRIGHTNESS_MOOD_SWING_PERCENT,
        .startled_lift_percent = DISPLAY_BRIGHTNESS_STARTLED_LIFT_PERCENT,
        .ceiling_percent = 100, /* the panel's own; the person's is set by the caller */
        .step_percent = DISPLAY_BRIGHTNESS_STEP_PERCENT,
        .fast_step_percent = DISPLAY_BRIGHTNESS_FAST_STEP_PERCENT,
    };
}

static int within(int value, int low, int high)
{
    return value < low ? low : value > high ? high : value;
}

/* Dim is the person's to choose, dark is not: at the lowest level they may set, the dimmest
 * moment (sleep) still rounds to a point of light. */
_Static_assert(2 * DISPLAY_BRIGHTNESS_ASLEEP_PERCENT * DISPLAY_BRIGHTNESS_LEVEL_MIN_PERCENT >=
                   DISPLAY_BRIGHTNESS_ACTIVE_PERCENT,
               "at the lowest level a person may choose, sleeping eyes are still lit");

/* One of the template's levels at the person's: the same share of it, to the nearest point. */
static int at_level(int template_percent, int level)
{
    return (int)lroundf((float)template_percent * (float)level /
                        (float)DISPLAY_BRIGHTNESS_ACTIVE_PERCENT);
}

void brightness_config_set_level(brightness_config_t *cfg, int level_percent)
{
    const int level = within(level_percent, DISPLAY_BRIGHTNESS_LEVEL_MIN_PERCENT, 100);
    cfg->active_percent = level;
    cfg->rest_percent = at_level(DISPLAY_BRIGHTNESS_REST_PERCENT, level);
    cfg->asleep_percent = at_level(DISPLAY_BRIGHTNESS_ASLEEP_PERCENT, level);
    cfg->mood_swing_percent = at_level(DISPLAY_BRIGHTNESS_MOOD_SWING_PERCENT, level);
    cfg->startled_lift_percent = at_level(DISPLAY_BRIGHTNESS_STARTLED_LIFT_PERCENT, level);
}

int brightness_level_of(int kept_percent, int ceiling_percent)
{
    const bool a_level = kept_percent >= DISPLAY_BRIGHTNESS_LEVEL_MIN_PERCENT && kept_percent <= 100;
    return within(a_level ? kept_percent : DISPLAY_BRIGHTNESS_ACTIVE_PERCENT,
                  DISPLAY_BRIGHTNESS_LEVEL_MIN_PERCENT,
                  within(ceiling_percent, DISPLAY_BRIGHTNESS_LEVEL_MIN_PERCENT, 100));
}

void brightness_face(brightness_moment_t *moment, const eyes_status_t *face,
                     const eyes_mood_t *mood, bool card)
{
    /* Closed eyes are kept dim; the card in their place is read, at the light of rest. */
    moment->asleep = face->asleep && !card;
    /* The face shows its mood at rest only (eyes.h): there alone the light takes it. A sour face
     * dims, and so does a tired one; a lively one shines no more for it. */
    const float weary = mood->arousal < 0.0f ? mood->arousal : 0.0f;
    moment->glad = !card && face->state == EYES_IDLE ? mood->pleasure + weary : 0.0f;
    moment->startled = !card && (face->reaction_scene == EYES_SCENE_SURPRISED ||
                                 face->reaction_scene == EYES_SCENE_STARTLED ||
                                 face->reaction_scene == EYES_SCENE_BIG_TAKE);
}

int brightness_wanted(const brightness_config_t *cfg, const brightness_moment_t *moment)
{
    if (!moment->lit || moment->fading_out || moment->want_dark) {
        return 0;
    }
    const int ceiling = within(cfg->ceiling_percent, 0, 100);
    if (moment->asleep || moment->listening) {
        return within(moment->asleep ? cfg->asleep_percent : cfg->active_percent, 0, ceiling);
    }
    if (cfg->rest_percent <= 0) {
        return 0; /* a rest set to dark stays dark, whatever the face */
    }
    /* At rest the light follows the face: a mood that is no number is none; a sour face is
     * dimmed, never put out. */
    const float glad = moment->glad >= -1.0f && moment->glad <= 1.0f ? moment->glad
                       : moment->glad > 1.0f                         ? 1.0f
                       : moment->glad < -1.0f                        ? -1.0f
                                                                     : 0.0f;
    const int swing = cfg->mood_swing_percent > 0 ? cfg->mood_swing_percent : 0;
    const int lift = moment->startled && cfg->startled_lift_percent > 0
                         ? cfg->startled_lift_percent
                         : 0;
    const int mood = (int)lroundf(glad * (float)swing);
    return within(within(cfg->rest_percent + mood + lift, 1, 100), 0, ceiling);
}

int brightness_step(const brightness_config_t *cfg, int current, int wanted, bool fast)
{
    int step = fast ? cfg->fast_step_percent : cfg->step_percent;
    step = step < 1 ? 1 : step;
    if (current < wanted) {
        return current + step < wanted ? current + step : wanted;
    }
    if (current > wanted) {
        return current - step > wanted ? current - step : wanted;
    }
    return current;
}

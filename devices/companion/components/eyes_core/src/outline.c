/*
 * eyes_core - the outline of one eye, ready to be drawn.
 *
 * Two passes over a row of points across the eye: sample the shape, round its corners.
 *
 * Rounding is a morphological opening by a disc: the shape is shrunk by the disc's radius, then
 * grown back by the same. Because every eye has one lit interval per column, both steps are a
 * ball rolled along the upper and the lower edges, a few comparisons per point. The radius is a
 * whole number of steps, so the eye's two sides come back exactly where they were.
 */
#include "eyes/eyes_outline.h"

#include <math.h>

#include "eyes/eyes_shape.h"

/** Pixels between two points across the eye; the outline is straight in between. */
#define TARGET_STEP_PX 1.0f
/** The upper edge of a column where nothing is lit (its lower edge is the opposite). */
#define NOTHING 1.0e9f
/** The rounding disc is at most this share of the eye's thickest place: it never erases it. */
#define FILLET_MAX_SHARE 0.45f
/** Most steps the rounding disc reaches on each side. */
#define FILLET_MAX_STEPS 32

static inline float clamp(float value, float low, float high)
{
    return value < low ? low : (value > high ? high : value);
}

/* Of two numbers. Not fminf and fmaxf: those are calls into the math library, which settle what
 * to do with values that are not numbers; rounding the corners makes thousands a frame. */
static inline float lower_of(float a, float b)
{
    return a < b ? a : b;
}

static inline float higher_of(float a, float b)
{
    return a > b ? a : b;
}

static bool lit(const eyes_outline_t *outline, int point)
{
    return outline->bottom[point] > outline->top[point];
}

static void put_out(eyes_outline_t *outline, int point)
{
    outline->top[point] = NOTHING;
    outline->bottom[point] = -NOTHING;
    outline->trim_top[point] = 0.0f;
    outline->trim_bottom[point] = 0.0f;
}

/* Round every corner: shrink the shape by a disc of `reach` steps, grow it back by the same. */
static void round_corners(eyes_outline_t *outline, int reach)
{
    const int count = outline->count;
    float arc[FILLET_MAX_STEPS + 1]; /* how far the disc reaches up and down, by step aside */
    const float radius = (float)reach * outline->step;
    for (int j = 0; j <= reach; j++) {
        const float aside = (float)j * outline->step;
        const float square = radius * radius - aside * aside;
        arc[j] = square > 0.0f ? sqrtf(square) : 0.0f;
    }

    /* Shrunk: where the centre of the disc may be. Nowhere within its radius of the sides. */
    float shrunk_top[EYES_OUTLINE_MAX_POINTS];
    float shrunk_bottom[EYES_OUTLINE_MAX_POINTS];
    bool fits = false;
    for (int i = 0; i < count; i++) {
        float top = NOTHING;
        float bottom = -NOTHING;
        if (i >= reach && i <= count - 1 - reach) {
            top = -NOTHING;
            bottom = NOTHING;
            for (int j = -reach; j <= reach; j++) {
                const float reach_up = arc[j < 0 ? -j : j];
                top = higher_of(top, outline->top[i + j] + reach_up);
                bottom = lower_of(bottom, outline->bottom[i + j] - reach_up);
            }
        }
        const bool here = bottom >= top;
        shrunk_top[i] = here ? top : NOTHING;
        shrunk_bottom[i] = here ? bottom : -NOTHING;
        fits = fits || here;
    }
    if (!fits) {
        return; /* the disc fits nowhere: the shape is kept as it is */
    }

    /* Grown back: everything the disc covers. Rounding only removes, never adds. */
    for (int i = 0; i < count; i++) {
        float top = NOTHING;
        float bottom = -NOTHING;
        const int from = i - reach < 0 ? 0 : i - reach;
        const int to = i + reach > count - 1 ? count - 1 : i + reach;
        for (int k = from; k <= to; k++) {
            if (shrunk_bottom[k] >= shrunk_top[k]) {
                const float reach_up = arc[k < i ? i - k : k - i];
                top = lower_of(top, shrunk_top[k] - reach_up);
                bottom = higher_of(bottom, shrunk_bottom[k] + reach_up);
            }
        }
        top = higher_of(top, outline->top[i]);
        bottom = lower_of(bottom, outline->bottom[i]);
        if (bottom > top) {
            outline->trim_top[i] = top - outline->top[i];
            outline->trim_bottom[i] = outline->bottom[i] - bottom;
            outline->top[i] = top;
            outline->bottom[i] = bottom;
        } else {
            put_out(outline, i);
        }
    }
}

void eyes_outline_build(const eyes_shape_t *shape, eyes_side_t side, eyes_outline_t *outline)
{
    outline->count = 0;
    if (!(shape->hw > 0.0f) || !(shape->hh > 0.0f)) {
        return;
    }
    int count = (int)lroundf(2.0f * shape->hw / TARGET_STEP_PX) + 1;
    count = count < 2 ? 2 : (count > EYES_OUTLINE_MAX_POINTS ? EYES_OUTLINE_MAX_POINTS : count);
    outline->step = 2.0f * shape->hw / (float)(count - 1);
    outline->x_first = shape->cx - shape->hw;

    /* The shape, point by point; the last point is the eye's right side exactly. */
    float thickest = 0.0f;
    outline->count = count;
    for (int i = 0; i < count; i++) {
        const float x = i == count - 1 ? shape->cx + shape->hw
                                       : outline->x_first + (float)i * outline->step;
        if (eyes_shape_column(shape, side, x, &outline->top[i], &outline->bottom[i])) {
            thickest = higher_of(thickest, outline->bottom[i] - outline->top[i]);
            outline->trim_top[i] = 0.0f;
            outline->trim_bottom[i] = 0.0f;
        } else {
            put_out(outline, i);
        }
    }
    if (!(thickest > 0.0f)) {
        outline->count = 0;
        return;
    }

    /* Round the corners, unless the shape has none sharper than the disc: no lid, and corners
     * of its own that are at least as round. */
    const float corner = clamp(shape->radius, 0.0f, shape->hw < shape->hh ? shape->hw : shape->hh);
    const float radius = fminf(shape->fillet, FILLET_MAX_SHARE * thickest);
    int reach = (int)floorf(radius / outline->step);
    reach = reach > FILLET_MAX_STEPS ? FILLET_MAX_STEPS : reach;
    const bool has_lids = shape->lid_top > 0.0f || shape->lid_bottom > 0.0f;
    if (reach >= 1 && (has_lids || corner < radius)) {
        round_corners(outline, reach);
    }
}

bool eyes_outline_column(const eyes_outline_t *outline, float x, float *top, float *bottom)
{
    if (outline->count < 2) {
        return false;
    }
    const float place = (x - outline->x_first) / outline->step;
    if (!(place >= 0.0f) || place > (float)(outline->count - 1)) {
        return false;
    }
    int i = (int)place;
    i = i > outline->count - 2 ? outline->count - 2 : i;
    const float along = place - (float)i;
    if (!lit(outline, i) || !lit(outline, i + 1)) {
        return false;
    }
    *top = outline->top[i] + (outline->top[i + 1] - outline->top[i]) * along;
    *bottom = outline->bottom[i] + (outline->bottom[i + 1] - outline->bottom[i]) * along;
    return true;
}

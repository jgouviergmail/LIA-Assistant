/*
 * eyes_core - the outline of one eye, ready to be drawn.
 *
 * Two passes over a row of points across the eye: sample the shape, round its corners.
 *
 * Rounding is a morphological opening by a disc: the shape is shrunk by the disc's radius, then
 * grown back by the same. Because every eye has one lit interval per column, both steps are a
 * ball rolled along the upper and the lower edges, a few comparisons per point.
 *
 * The ball goes from point to point, and to the last places it can take between two of them:
 * against each side of the eye, so that the sides come back exactly where they were, and into
 * each sharp corner. Kept to whole points, a corner that a lid moves slowly would wait, then jump
 * by a column.
 */
#include "eyes/eyes_outline.h"

#include <math.h>
#include <stddef.h>

#include "eyes/eyes_shape.h"

/** Pixels between two points across the eye; the outline is straight in between. */
#define TARGET_STEP_PX 1.0f
/** The upper edge of a column where nothing is lit (its lower edge is the opposite). */
#define NOTHING 1.0e9f
/** The rounding disc is at most this share of the eye's thickest place: it never erases it. */
#define FILLET_MAX_SHARE 0.45f
/** Most steps the rounding disc reaches on each side. */
#define FILLET_MAX_STEPS 32
/** Most last places of the disc: the two ends of an eye, or of an eye a cheek cuts in two. */
#define MAX_STOPS 4

/* The rounding disc. */
typedef struct {
    float radius;                    /* in pixels */
    float reach;                     /* the same, in steps */
    int whole;                       /* whole steps it reaches on each side */
    float arc[FILLET_MAX_STEPS + 1]; /* how far it reaches up and down, by step aside */
} disc_t;

/* Where the disc's centre may be, at one place along the row of points: from `top` to `bottom`,
 * nowhere when they are crossed. */
typedef struct {
    float place; /* in steps */
    float top;
    float bottom;
} spot_t;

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

/* Is a point the outline's? One where it comes to nothing, its two edges touching, is. */
static bool held(const eyes_outline_t *outline, int point)
{
    return outline->bottom[point] >= outline->top[point];
}

static void put_out(eyes_outline_t *outline, int point)
{
    outline->top[point] = NOTHING;
    outline->bottom[point] = -NOTHING;
    outline->trim_top[point] = 0.0f;
    outline->trim_bottom[point] = 0.0f;
}

/* How far a disc reaches up and down, this far aside from its centre; nothing past its edge. */
static float reach_up(float radius, float aside)
{
    const float square = radius * radius - aside * aside;
    return square > 0.0f ? sqrtf(square) : 0.0f;
}

static disc_t disc_of(float radius, float step)
{
    disc_t disc = {.radius = radius, .reach = radius / step};
    disc.whole = (int)disc.reach;
    for (int j = 0; j <= disc.whole; j++) {
        disc.arc[j] = reach_up(radius, (float)j * step);
    }
    return disc;
}

static bool fits(const spot_t *spot)
{
    return spot->bottom >= spot->top;
}

/* The disc's centre against a side of the eye, between two points as a rule: `from` and `to` are
 * the points the disc covers there. */
static spot_t against_side(const eyes_outline_t *outline, const disc_t *disc, float place, int from,
                           int to)
{
    spot_t spot = {.place = place, .top = -NOTHING, .bottom = NOTHING};
    for (int k = from; k <= to; k++) {
        const float up = reach_up(disc->radius, ((float)k - place) * outline->step);
        spot.top = higher_of(spot.top, outline->top[k] + up);
        spot.bottom = lower_of(spot.bottom, outline->bottom[k] - up);
    }
    return spot;
}

/* Between a place where the disc fits and the next one, where it does not, it still fits part of
 * the way: until its room, which goes evenly from one to the other, comes to nothing. */
static spot_t last_between(const spot_t *in, const spot_t *out)
{
    const float room = in->bottom - in->top;
    const float part = room / (room + (out->top - out->bottom));
    const float middle_in = 0.5f * (in->top + in->bottom);
    const float middle_out = 0.5f * (out->top + out->bottom);
    const float y = middle_in + part * (middle_out - middle_in);
    return (spot_t){
        .place = in->place + part * (out->place - in->place), .top = y, .bottom = y};
}

/*
 * Shrink the shape by the disc: where its centre may be at each whole point, in `top` and
 * `bottom`, crossed where it does not fit. Returns how many last places it has, 0 when it fits
 * nowhere.
 */
static int shrink(const eyes_outline_t *outline, const disc_t *disc,
                  float top[EYES_OUTLINE_MAX_POINTS], float bottom[EYES_OUTLINE_MAX_POINTS],
                  spot_t stops[MAX_STOPS])
{
    const int last = outline->count - 1;
    const int first_in = (int)ceilf(disc->reach); /* the first whole point clear of the side */
    for (int i = 0; i <= last; i++) {
        top[i] = NOTHING;
        bottom[i] = -NOTHING;
        if (i < first_in || i > last - first_in) {
            continue;
        }
        float highest = -NOTHING;
        float lowest = NOTHING;
        for (int j = -disc->whole; j <= disc->whole; j++) {
            const float up = disc->arc[j < 0 ? -j : j];
            highest = higher_of(highest, outline->top[i + j] + up);
            lowest = lower_of(lowest, outline->bottom[i + j] - up);
        }
        top[i] = highest;
        bottom[i] = lowest;
    }

    /* From one side to the other: a last place wherever the disc begins or ceases to fit. */
    const int covered = (int)(2.0f * disc->reach);
    const spot_t right =
        against_side(outline, disc, (float)last - disc->reach, last - covered, last);
    spot_t before = against_side(outline, disc, disc->reach, 0, covered);
    int count = 0;
    if (fits(&before)) {
        stops[count++] = before;
    }
    for (int i = first_in; i <= last - first_in + 1 && count < MAX_STOPS; i++) {
        const spot_t here =
            i <= last - first_in ? (spot_t){(float)i, top[i], bottom[i]} : right;
        if (fits(&before) != fits(&here)) {
            stops[count++] = fits(&before) ? last_between(&before, &here)
                                           : last_between(&here, &before);
        }
        before = here;
    }
    if (fits(&before) && count < MAX_STOPS) {
        stops[count++] = before;
    }
    return count;
}

/* What the disc covers at a point from its last places. The first point past it, where no other
 * place reaches, is where the outline comes to nothing: to that point the light is drawn. */
static void cover_from_stops(const eyes_outline_t *outline, const disc_t *disc,
                             const spot_t *stops, int count, int point, float *top, float *bottom)
{
    const spot_t *past = NULL;
    for (int s = 0; s < count; s++) {
        const float aside = fabsf((float)point - stops[s].place) * outline->step;
        if (aside < disc->radius) {
            const float up = reach_up(disc->radius, aside);
            *top = lower_of(*top, stops[s].top - up);
            *bottom = higher_of(*bottom, stops[s].bottom + up);
        } else if (aside < disc->radius + outline->step) {
            past = &stops[s];
        }
    }
    if (*bottom < *top && past != NULL && held(outline, point)) {
        *top = clamp(past->top, outline->top[point], outline->bottom[point]);
        *bottom = clamp(past->bottom, outline->top[point], outline->bottom[point]);
    }
}

/* Round every corner: shrink the shape by a disc, grow it back by the same. */
static void round_corners(eyes_outline_t *outline, float radius)
{
    const int last = outline->count - 1;
    const disc_t disc = disc_of(radius, outline->step);
    float shrunk_top[EYES_OUTLINE_MAX_POINTS];
    float shrunk_bottom[EYES_OUTLINE_MAX_POINTS];
    spot_t stops[MAX_STOPS];
    if (2.0f * disc.reach > (float)last) {
        return; /* the disc is wider than the eye: the shape is kept as it is */
    }
    const int stop_count = shrink(outline, &disc, shrunk_top, shrunk_bottom, stops);
    if (stop_count == 0) {
        return; /* it fits nowhere: the same */
    }

    /* The light goes from the first place of the disc to its last one, to a part of a pixel. */
    outline->x_from = outline->x_first + (stops[0].place - disc.reach) * outline->step;
    outline->x_to = outline->x_first + (stops[stop_count - 1].place + disc.reach) * outline->step;

    /* Grown back: everything the disc covers. Rounding only removes, never adds. */
    for (int i = 0; i <= last; i++) {
        float top = NOTHING;
        float bottom = -NOTHING;
        const int from = i - disc.whole < 0 ? 0 : i - disc.whole;
        const int to = i + disc.whole > last ? last : i + disc.whole;
        for (int k = from; k <= to; k++) {
            if (shrunk_bottom[k] >= shrunk_top[k]) {
                const float up = disc.arc[k < i ? i - k : k - i];
                top = lower_of(top, shrunk_top[k] - up);
                bottom = higher_of(bottom, shrunk_bottom[k] + up);
            }
        }
        cover_from_stops(outline, &disc, stops, stop_count, i, &top, &bottom);
        top = higher_of(top, outline->top[i]);
        bottom = lower_of(bottom, outline->bottom[i]);
        if (bottom >= top) {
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
    outline->x_from = outline->x_first;
    outline->x_to = shape->cx + shape->hw;

    /* The shape, point by point; the last point is the eye's right side exactly. */
    float thickest = 0.0f;
    outline->count = count;
    for (int i = 0; i < count; i++) {
        const float x = i == count - 1 ? shape->cx + shape->hw
                                       : outline->x_first + (float)i * outline->step;
        put_out(outline, i);
        if (eyes_shape_column(shape, side, x, &outline->top[i], &outline->bottom[i])) {
            thickest = higher_of(thickest, outline->bottom[i] - outline->top[i]);
        }
    }
    if (!(thickest > 0.0f)) {
        outline->count = 0;
        return;
    }

    /* Round the corners, unless the shape has none sharper than the disc: no lid, and corners
     * of its own that are at least as round. */
    const float corner = clamp(shape->radius, 0.0f, shape->hw < shape->hh ? shape->hw : shape->hh);
    const float radius = lower_of(lower_of(shape->fillet, FILLET_MAX_SHARE * thickest),
                                  (float)FILLET_MAX_STEPS * outline->step);
    const bool has_lids = shape->lid_top > 0.0f || shape->lid_bottom > 0.0f;
    if (radius > 0.0f && (has_lids || corner < radius)) {
        round_corners(outline, radius);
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
    if (!held(outline, i) || !held(outline, i + 1)) {
        return false;
    }
    *top = outline->top[i] + (outline->top[i + 1] - outline->top[i]) * along;
    *bottom = outline->bottom[i] + (outline->bottom[i + 1] - outline->bottom[i]) * along;
    return *bottom > *top;
}

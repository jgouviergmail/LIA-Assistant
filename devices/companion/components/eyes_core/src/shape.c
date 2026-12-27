/* eyes_core - the shape of one eye, column by column, before its corners are rounded. */
#include "eyes/eyes_shape.h"

#include <math.h>

/** A column this close to a side of the eye, in pixels, is the side (eyes_shape.h). */
#define SIDE_SLACK_PX 0.001f

static float clamp(float value, float low, float high)
{
    return value < low ? low : (value > high ? high : value);
}

bool eyes_shape_column(const eyes_shape_t *shape, eyes_side_t side, float x, float *top,
                       float *bottom)
{
    const float hw = shape->hw;
    const float hh = shape->hh;
    const float lid_top = clamp(shape->lid_top, 0.0f, 1.0f);
    if (!(hw > 0.0f) || !(hh > 0.0f) || fabsf(x - shape->cx) > hw + SIDE_SLACK_PX ||
        lid_top >= 1.0f) {
        return false;
    }
    const float dx = clamp(x - shape->cx, -hw, hw);

    /* The rounded rectangle: shorter inside the corner zones. */
    const float radius = clamp(shape->radius, 0.0f, hw < hh ? hw : hh);
    const float into_corner = fabsf(dx) - (hw - radius);
    float half = hh;
    if (into_corner > 0.0f) {
        const float reach = radius * radius - into_corner * into_corner;
        half = hh - radius + (reach > 0.0f ? sqrtf(reach) : 0.0f);
    }

    /* How far across the eye this column is, -1..1: what a bend, an arched lid and a curved
     * cheek are measured by, and nothing else. An eye with none of the three (the open, unbent
     * eye of most frames) is spared the division: each of them is then nothing times it, the
     * same nothing whatever it is. */
    const float rise = clamp(shape->lid_bottom, 0.0f, 1.0f) * 2.0f * hh;
    const float curve = clamp(shape->lid_bottom_curve, -1.0f, 2.0f);
    const bool curved =
        shape->bend != 0.0f || shape->lid_top_arch != 0.0f || (rise > 0.0f && curve != 0.0f);
    const float u = curved ? dx / hw : 0.0f;

    /* The bend moves the middle of the eye and leaves its ends: the lids move with it. */
    const float shift = shape->bend * (1.0f - u * u);
    float lit_top = shape->cy - half + shift;
    float lit_bottom = shape->cy + half + shift;

    /*
     * The upper lid. Its closure is measured at its highest corner; the tilt lowers the other
     * side, by `tilt` pixels per pixel towards the nose; the arch lowers its two ends, as an
     * arc does: a quarter of the drop half way to a side.
     */
    const float tilt = shape->lid_top_tilt;
    const float towards_nose = side == EYES_LEFT ? dx : -dx;
    const float lid = shape->cy - hh + lid_top * 2.0f * hh + fabsf(tilt) * hw +
                      tilt * towards_nose + shape->lid_top_arch * u * u + shift;
    if (lid > lit_top) {
        lit_top = lid;
    }

    /* The lower lid: an arch, highest at the middle of the eye, flat when it has no curve; curved
     * the other way, lowest at the middle and higher towards the corners (a squint). */
    if (rise > 0.0f) {
        const float cheek = shape->cy + hh - rise + curve * rise * u * u + shift;
        if (cheek < lit_bottom) {
            lit_bottom = cheek;
        }
    }
    *top = lit_top;
    *bottom = lit_bottom;
    return lit_bottom > lit_top;
}

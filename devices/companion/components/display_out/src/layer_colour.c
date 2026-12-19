/* display_out - what has a colour of its own on the face (see layer_colour.h). */
#include "display_out/layer_colour.h"

#include <math.h>
#include <stdbool.h>
#include <stddef.h>

#include "constants.h"
#include "eyes/eyes_shape.h"

void layer_colour_config_default(layer_colour_config_t *cfg)
{
    *cfg = (layer_colour_config_t){
        .across = DISPLAY_GLINT_ACROSS,
        .down = DISPLAY_GLINT_DOWN,
        .radius = DISPLAY_GLINT_RADIUS,
        .min_radius_px = DISPLAY_GLINT_MIN_RADIUS_PX,
        .heart_ink = {DISPLAY_HEART_RED, DISPLAY_HEART_GREEN, DISPLAY_HEART_BLUE},
        .heart_across = DISPLAY_HEART_GLINT_ACROSS,
        .heart_up = DISPLAY_HEART_GLINT_UP,
        .heart_radius = DISPLAY_HEART_GLINT_RADIUS,
    };
}

void layer_colour_init(layer_colour_t *colour, const layer_colour_config_t *cfg, float gamma)
{
    colour->cfg = *cfg;
    frame_plan_build_palette(colour->white, gamma, FRAME_PLAN_WHITE);
    frame_plan_build_palette(colour->red, gamma, cfg->heart_ink);
}

/* A pixel as the panel reads it (high byte first) and as a program does, both ways. */
static unsigned in_reading_order(uint16_t stored)
{
    return (unsigned)((stored >> 8) | ((stored & 0xFFu) << 8));
}

static uint16_t as_stored(unsigned pixel)
{
    return (uint16_t)((pixel >> 8) | ((pixel & 0xFFu) << 8));
}

/* `from` taken `share` (0 to 1) of the way to `to`, colour by colour. */
static uint16_t towards(uint16_t from, uint16_t to, float share)
{
    if (share >= 1.0f) {
        return to;
    }
    const unsigned a = in_reading_order(from);
    const unsigned b = in_reading_order(to);
    const int shifts[3] = {11, 5, 0};
    const unsigned masks[3] = {0x1Fu, 0x3Fu, 0x1Fu};
    unsigned out = 0;
    for (int colour = 0; colour < 3; colour++) {
        const float start = (float)((a >> shifts[colour]) & masks[colour]);
        const float end = (float)((b >> shifts[colour]) & masks[colour]);
        out |= (unsigned)lroundf(start + (end - start) * share) << shifts[colour];
    }
    return as_stored(out);
}

/* The pixels of the band within `reach` of a point, [x0, x1) x [y0, y1); false when none. In
 * floats first: no figure out of an int's range is ever turned into one. */
static bool reached(float cx, float cy, float reach, const eyes_rect_t *band, int *x0, int *x1,
                    int *y0, int *y1)
{
    const float left = fmaxf(cx - reach, (float)band->x);
    const float right = fminf(cx + reach, (float)(band->x + band->w));
    const float top = fmaxf(cy - reach, (float)band->y);
    const float bottom = fminf(cy + reach, (float)(band->y + band->h));
    if (!(left < right) || !(top < bottom)) {
        return false;
    }
    *x0 = (int)floorf(left);
    *x1 = (int)ceilf(right);
    *y0 = (int)floorf(top);
    *y1 = (int)ceilf(bottom);
    return true;
}

/* A highlight: the pixels of a disc the band holds, each taken towards the white at the band's
 * coverage, by as much of it as the disc covers; nothing where nothing is lit. */
static void shine(const layer_colour_t *colour, float cx, float cy, float radius,
                  const eyes_rect_t *band, const uint8_t *coverage, uint16_t *pixels, int stride)
{
    if (!(radius >= colour->cfg.min_radius_px) || !isfinite(radius) || !isfinite(cx) ||
        !isfinite(cy)) {
        return; /* too small to be seen (a closing eye, a heart coming), or no number */
    }
    int x0;
    int x1;
    int y0;
    int y1;
    if (!reached(cx, cy, radius + 1.0f, band, &x0, &x1, &y0, &y1)) {
        return;
    }
    for (int y = y0; y < y1; y++) {
        const float dy = (float)y + 0.5f - cy;
        for (int x = x0; x < x1; x++) {
            const float dx = (float)x + 0.5f - cx;
            const float share = radius + 0.5f - sqrtf(dx * dx + dy * dy);
            const int at = (y - band->y) * stride + (x - band->x);
            if (share > 0.0f && coverage[at] != 0) {
                pixels[at] = towards(pixels[at], colour->white[coverage[at]], share);
            }
        }
    }
}

/* One heart: red as far as its mask is lit (its reach, grown with it: what else is lit beyond
 * keeps the ink), then its highlight on its right lobe, turned and grown with it as the mask is
 * drawn (sprite.c). */
static void heart(const layer_colour_t *colour, const eyes_sprite_instance_t *shape,
                  const eyes_sprites_t *masks, const eyes_rect_t *band, const uint8_t *coverage,
                  uint16_t *pixels, int stride)
{
    const float side = (float)EYES_SPRITE_SIZE;
    const float reach = masks->reach[EYES_SPRITE_HEART - 1] * shape->scale + 1.0f;
    if (!(shape->scale > 0.0f) || !isfinite(reach) || !isfinite(shape->x) ||
        !isfinite(shape->y) || !isfinite(shape->angle)) {
        return;
    }
    int x0;
    int x1;
    int y0;
    int y1;
    if (reached(shape->x, shape->y, reach, band, &x0, &x1, &y0, &y1)) {
        for (int y = y0; y < y1; y++) {
            const float dy = (float)y + 0.5f - shape->y;
            for (int x = x0; x < x1; x++) {
                const int at = (y - band->y) * stride + (x - band->x);
                const float dx = (float)x + 0.5f - shape->x;
                /* Black stays black: only what is lit is worked out. */
                if (coverage[at] != 0 && dx * dx + dy * dy <= reach * reach) {
                    pixels[at] = colour->red[coverage[at]];
                }
            }
        }
    }
    const layer_colour_config_t *cfg = &colour->cfg;
    const float u = cfg->heart_across * side;
    const float v = -cfg->heart_up * side; /* the mask's rows go down */
    const float cos_a = cosf(shape->angle);
    const float sin_a = sinf(shape->angle);
    const float at_x = shape->x + shape->scale * (u * cos_a - v * sin_a);
    const float at_y = shape->y + shape->scale * (u * sin_a + v * cos_a);
    shine(colour, at_x, at_y, cfg->heart_radius * side * shape->scale, band, coverage, pixels,
          stride);
}

void layer_colour_hearts(const layer_colour_t *colour, const eyes_sprite_instance_t *shapes,
                         int count, const eyes_sprites_t *masks, const eyes_rect_t *band,
                         const uint8_t *coverage, uint16_t *pixels, int stride)
{
    if (masks == NULL) {
        return; /* no masks, no shape drawn (eyes.h): no heart to colour */
    }
    for (int i = 0; i < count; i++) {
        if (shapes[i].kind == EYES_SPRITE_HEART) {
            heart(colour, &shapes[i], masks, band, coverage, pixels, stride);
        }
    }
}

void layer_colour_eyes(const layer_colour_t *colour, const eyes_pose_t *pose,
                       const eyes_rect_t *band, const uint8_t *coverage, uint16_t *pixels,
                       int stride)
{
    /* On its column of each eye, a share of the lit height below the lit top: a lid that comes
     * down takes it down, smaller, into what it leaves lit. */
    const layer_colour_config_t *cfg = &colour->cfg;
    for (int side = 0; side < EYES_COUNT; side++) {
        const eyes_shape_t *eye = &pose->eye[side];
        const float cx = eye->cx + cfg->across * eye->hw;
        float lit_top = 0.0f;
        float lit_bottom = 0.0f;
        if (!isfinite(cx) ||
            !eyes_shape_column(eye, (eyes_side_t)side, cx, &lit_top, &lit_bottom)) {
            continue; /* a hidden eye, a closed one, or a pose that is no number */
        }
        shine(colour, cx, lit_top + cfg->down * (lit_bottom - lit_top),
              cfg->radius * fminf(eye->hw, 0.5f * (lit_bottom - lit_top)), band, coverage,
              pixels, stride);
    }
}

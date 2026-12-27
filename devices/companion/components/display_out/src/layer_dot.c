/* display_out - the listening dot (see layer_dot.h). */
#include "display_out/layer_dot.h"

#include <math.h>
#include <string.h>

#include "constants.h"

#define TWO_PI 6.28318531f

/* Its places, in units of its wander: a turn around the middle, never twice the same in a
 * row, each as often as the others. */
static const int8_t k_walk[][2] = {
    {0, 0}, {1, 0}, {1, 1}, {0, 1}, {-1, 1}, {-1, 0}, {-1, -1}, {0, -1}, {1, -1},
};

#define WALK_LENGTH ((uint8_t)(sizeof(k_walk) / sizeof(k_walk[0])))

void layer_dot_config_default(layer_dot_config_t *cfg)
{
    *cfg = (layer_dot_config_t){
        .radius_px = DISPLAY_DOT_RADIUS_PX,
        .margin_px = DISPLAY_DOT_MARGIN_PX,
        .wander_px = DISPLAY_DOT_WANDER_PX,
        .move_ms = (float)DISPLAY_DOT_MOVE_MS,
        .breath_ms = (float)DISPLAY_DOT_BREATH_MS,
        .blink_ms = (float)DISPLAY_DOT_BLINK_MS,
        .level_low = DISPLAY_DOT_LEVEL_LOW,
        .level_high = DISPLAY_DOT_LEVEL_HIGH,
    };
}

void layer_dot_config_round(layer_dot_config_t *cfg)
{
    cfg->top = true;
}

/* The middle of its walk: the top right corner, or the top of a round screen. */
static int centre_x_of(const layer_dot_t *dot)
{
    return dot->cfg.top ? dot->screen_w / 2 : dot->screen_w - dot->cfg.margin_px;
}

/* Its light now, a share of the full colour: red and asked to, it blinks; otherwise it breathes. */
static float light_of(const layer_dot_t *dot)
{
    const layer_dot_config_t *cfg = &dot->cfg;
    if (dot->blinking && !dot->next.listening) {
        return dot->blink_phase < 0.5f ? cfg->level_high : 0.0f;
    }
    const float breath = 0.5f - 0.5f * cosf(TWO_PI * dot->breath_phase);
    return cfg->level_low + (cfg->level_high - cfg->level_low) * breath;
}

/* What the next frame shows, from the dot's place and light. */
static void compose(layer_dot_t *dot)
{
    const layer_dot_config_t *cfg = &dot->cfg;
    const float share = light_of(dot);
    dot->next.dx = (int16_t)(k_walk[dot->place][0] * cfg->wander_px);
    dot->next.cx = (int16_t)(centre_x_of(dot) + dot->next.dx);
    dot->next.cy = (int16_t)(cfg->margin_px + k_walk[dot->place][1] * cfg->wander_px);
    dot->next.level = (uint8_t)lroundf(255.0f * fminf(fmaxf(share, 0.0f), 1.0f));
}

void layer_dot_init(layer_dot_t *dot, const layer_dot_config_t *cfg, int screen_w, int screen_h,
                    float gamma)
{
    memset(dot, 0, sizeof(*dot));
    dot->cfg = *cfg;
    if (!(dot->cfg.move_ms >= 1.0f)) {
        dot->cfg.move_ms = 1.0f;
    }
    if (!(dot->cfg.breath_ms >= 1.0f)) {
        dot->cfg.breath_ms = 1.0f;
    }
    if (!(dot->cfg.blink_ms >= 1.0f)) {
        dot->cfg.blink_ms = 1.0f;
    }
    dot->screen_w = screen_w;
    dot->screen_h = screen_h;
    const float exponent = gamma > 0.0f ? 1.0f / gamma : 1.0f;
    for (int light = 0; light < 256; light++) {
        const float encoded = powf((float)light / 255.0f, exponent);
        dot->encode5[light] = (uint8_t)lroundf(31.0f * encoded);
        dot->encode6[light] = (uint8_t)lroundf(63.0f * encoded);
    }
    compose(dot);
}

void layer_dot_set(layer_dot_t *dot, bool shown, bool listening)
{
    dot->next.shown = shown;
    dot->next.listening = listening;
}

void layer_dot_blink(layer_dot_t *dot, bool blinking)
{
    if (blinking && !dot->blinking) {
        dot->blink_phase = 0.0f; /* lit first */
    }
    dot->blinking = blinking;
}

/* A phase moved on by the time elapsed, back in [0, 1). */
static float moved_on(float phase, float dt_ms, float period_ms)
{
    const float now = phase + dt_ms / period_ms;
    return now - floorf(now);
}

void layer_dot_update(layer_dot_t *dot, float dt_ms)
{
    if (!(dt_ms > 0.0f)) {
        return;
    }
    dot->since_move_ms += dt_ms;
    if (dot->since_move_ms >= dot->cfg.move_ms) {
        /* One move, whatever the delay: a frame that came late has nothing to catch up. */
        dot->place = (uint8_t)((dot->place + 1u) % WALK_LENGTH);
        dot->since_move_ms = fmodf(dot->since_move_ms, dot->cfg.move_ms);
    }
    dot->breath_phase = moved_on(dot->breath_phase, dt_ms, dot->cfg.breath_ms);
    dot->blink_phase = moved_on(dot->blink_phase, dt_ms, dot->cfg.blink_ms);
    compose(dot);
}

const layer_dot_look_t *layer_dot_look(const layer_dot_t *dot)
{
    return &dot->next;
}

static int reach_of(const layer_dot_t *dot)
{
    return (int)ceilf(dot->cfg.radius_px + 0.5f);
}

/* The pixels a look may light, on even coordinates, inside the screen. */
static eyes_rect_t box_of(const layer_dot_t *dot, const layer_dot_look_t *look)
{
    const int reach = reach_of(dot);
    int x0 = (look->cx - reach) & ~1;
    int y0 = (look->cy - reach) & ~1;
    int x1 = (look->cx + reach + 1) & ~1;
    int y1 = (look->cy + reach + 1) & ~1;
    x0 = x0 < 0 ? 0 : x0;
    y0 = y0 < 0 ? 0 : y0;
    x1 = x1 > dot->screen_w ? dot->screen_w & ~1 : x1;
    y1 = y1 > dot->screen_h ? dot->screen_h & ~1 : y1;
    return (eyes_rect_t){(int16_t)x0, (int16_t)y0, (int16_t)(x1 - x0), (int16_t)(y1 - y0)};
}

bool layer_dot_reach(const layer_dot_t *dot, eyes_rect_t *box)
{
    if (!dot->next.shown) {
        return false;
    }
    /* Its boxes at the two ends of its walk, together. */
    const int centre_x = centre_x_of(dot);
    const int centre_y = dot->cfg.margin_px;
    const layer_dot_look_t first = {.cx = (int16_t)(centre_x - dot->cfg.wander_px),
                                    .cy = (int16_t)(centre_y - dot->cfg.wander_px)};
    const layer_dot_look_t last = {.cx = (int16_t)(centre_x + dot->cfg.wander_px),
                                   .cy = (int16_t)(centre_y + dot->cfg.wander_px)};
    const eyes_rect_t from = box_of(dot, &first);
    const eyes_rect_t to = box_of(dot, &last);
    *box = (eyes_rect_t){from.x, from.y, (int16_t)(to.x + to.w - from.x),
                         (int16_t)(to.y + to.h - from.y)};
    return true;
}

int layer_dot_dirty(const layer_dot_t *dot, eyes_rect_t out[2])
{
    const layer_dot_look_t *was = &dot->presented;
    const layer_dot_look_t *is = &dot->next;
    if (!was->shown && !is->shown) {
        return 0;
    }
    const bool same_place = was->cx == is->cx && was->cy == is->cy;
    if (was->shown == is->shown && same_place && was->listening == is->listening &&
        was->level == is->level) {
        return 0;
    }
    int count = 0;
    if (was->shown) {
        out[count++] = box_of(dot, was);
    }
    if (is->shown && !(was->shown && same_place)) {
        out[count++] = box_of(dot, is);
    }
    return count;
}

void layer_dot_presented(layer_dot_t *dot)
{
    dot->presented = dot->next;
}

static uint16_t swap_bytes(uint16_t value)
{
    return (uint16_t)((value >> 8) | (value << 8));
}

void layer_dot_draw(const layer_dot_t *dot, const eyes_rect_t *band, uint16_t *pixels,
                    int stride)
{
    const layer_dot_look_t *look = &dot->next;
    if (!look->shown || look->level == 0) {
        return;
    }
    const float radius = dot->cfg.radius_px;
    const int reach = reach_of(dot);
    int x0 = look->cx - reach;
    int x1 = look->cx + reach;
    int y0 = look->cy - reach;
    int y1 = look->cy + reach;
    x0 = x0 < band->x ? band->x : x0;
    y0 = y0 < band->y ? band->y : y0;
    x1 = x1 > band->x + band->w ? band->x + band->w : x1;
    y1 = y1 > band->y + band->h ? band->y + band->h : y1;
    for (int y = y0; y < y1; y++) {
        const float dy = (float)y + 0.5f - (float)look->cy;
        uint16_t *row = pixels + (y - band->y) * stride;
        for (int x = x0; x < x1; x++) {
            const float dx = (float)x + 0.5f - (float)look->cx;
            const float cover = radius + 0.5f - sqrtf(dx * dx + dy * dy);
            if (cover <= 0.0f) {
                continue;
            }
            const int light = (int)lroundf((cover < 1.0f ? cover : 1.0f) * (float)look->level);
            /* Over what is there, channel by channel, never darker: behind an eye, it hides. */
            uint16_t *pixel = &row[x - band->x];
            unsigned value = swap_bytes(*pixel);
            if (look->listening) {
                const unsigned green = (value >> 5) & 63u;
                const unsigned dot_green = dot->encode6[light];
                value = (value & ~(63u << 5)) | ((green > dot_green ? green : dot_green) << 5);
            } else {
                const unsigned red = value >> 11;
                const unsigned dot_red = dot->encode5[light];
                value = (value & 0x07FFu) | ((red > dot_red ? red : dot_red) << 11);
            }
            *pixel = swap_bytes((uint16_t)value);
        }
    }
}

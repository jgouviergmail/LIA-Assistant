/* display_out - a notice (see layer_notice.h). */
#include "display_out/layer_notice.h"

#include <math.h>
#include <string.h>

#include "constants.h"

void layer_notice_config_default(layer_notice_config_t *cfg)
{
    *cfg = (layer_notice_config_t){
        .fade_in_ms = (float)DISPLAY_NOTICE_FADE_IN_MS,
        .hold_ms = (float)DISPLAY_NOTICE_HOLD_MS,
        .fade_out_ms = (float)DISPLAY_NOTICE_FADE_OUT_MS,
        .baseline_px = DISPLAY_NOTICE_BASELINE_PX,
        .margin_px = DISPLAY_NOTICE_MARGIN_PX,
    };
}

void layer_notice_config_round(layer_notice_config_t *cfg)
{
    cfg->baseline_px = DISPLAY_NOTICE_ROUND_BASELINE_PX;
    cfg->margin_px = DISPLAY_NOTICE_ROUND_MARGIN_PX;
    cfg->round = true;
}

/* The room a line has across: the screen's width, or on a round screen the disc's chord at the
 * lowest edge of its lowest row (the narrowest of its rows, under the disc's middle); less the
 * margins. */
static int room_across(const layer_notice_t *notice)
{
    const layer_notice_config_t *cfg = &notice->cfg;
    float across = (float)notice->screen_w;
    if (cfg->round) {
        const int side = notice->screen_w < notice->screen_h ? notice->screen_w : notice->screen_h;
        const float radius = 0.5f * (float)side;
        const float lowest = (float)(notice->screen_h - cfg->baseline_px + notice->font->descent) -
                             0.5f * (float)notice->screen_h;
        across = 2.0f * sqrtf(fmaxf(radius * radius - lowest * lowest, 0.0f));
    }
    return (int)across - 2 * cfg->margin_px;
}

void layer_notice_init(layer_notice_t *notice, const layer_notice_config_t *cfg,
                       const text_font_t *font, int screen_w, int screen_h)
{
    memset(notice, 0, sizeof(*notice));
    notice->cfg = *cfg;
    notice->cfg.fade_in_ms = fmaxf(notice->cfg.fade_in_ms, 1.0f);
    notice->cfg.fade_out_ms = fmaxf(notice->cfg.fade_out_ms, 1.0f);
    notice->cfg.hold_ms = fmaxf(notice->cfg.hold_ms, 0.0f);
    notice->font = font;
    notice->screen_w = screen_w;
    notice->screen_h = screen_h;
}

static float smooth(float t)
{
    t = fminf(fmaxf(t, 0.0f), 1.0f);
    return t * t * (3.0f - 2.0f * t);
}

/* The share of its light the line gives at an age. */
static float light_at(const layer_notice_t *notice, float age_ms)
{
    const layer_notice_config_t *cfg = &notice->cfg;
    if (age_ms < cfg->fade_in_ms) {
        return smooth(age_ms / cfg->fade_in_ms);
    }
    if (age_ms < cfg->fade_in_ms + cfg->hold_ms) {
        return 1.0f;
    }
    return 1.0f - smooth((age_ms - cfg->fade_in_ms - cfg->hold_ms) / cfg->fade_out_ms);
}

/* The point of the fade in that gives this light (the inverse of smooth()). */
static float fade_in_point(float light)
{
    float low = 0.0f;
    float high = 1.0f;
    for (int i = 0; i < 24; i++) {
        const float middle = 0.5f * (low + high);
        if (smooth(middle) < light) {
            low = middle;
        } else {
            high = middle;
        }
    }
    return 0.5f * (low + high);
}

static void compose(layer_notice_t *notice)
{
    notice->next.shown = notice->active;
    notice->next.alpha =
        notice->active ? (uint8_t)lroundf(255.0f * light_at(notice, notice->age_ms)) : 0;
    notice->next.serial = notice->serial;
}

void layer_notice_show(layer_notice_t *notice, const char *utf8)
{
    char line[LAYER_NOTICE_MAX_BYTES];
    text_fit(notice->font, utf8 != NULL ? utf8 : "", room_across(notice), line, sizeof(line));
    const layer_notice_config_t *cfg = &notice->cfg;
    if (notice->active && strcmp(line, notice->text) == 0) {
        /* The same line again: it stays longer, and comes back up if it was fading out. */
        if (notice->age_ms >= cfg->fade_in_ms + cfg->hold_ms) {
            notice->age_ms =
                cfg->fade_in_ms * fade_in_point(light_at(notice, notice->age_ms));
        } else if (notice->age_ms >= cfg->fade_in_ms) {
            notice->age_ms = cfg->fade_in_ms;
        }
        compose(notice);
        return;
    }
    memcpy(notice->text, line, sizeof(line));
    notice->serial++;
    notice->age_ms = 0.0f;
    notice->active = line[0] != '\0';
    /* Centred on its ink, its baseline at its height above the bottom of the screen. */
    const eyes_rect_t ink = text_ink(notice->font, line, 0, 0);
    notice->x = (notice->screen_w - ink.w) / 2 - ink.x;
    notice->baseline = notice->screen_h - cfg->baseline_px;
    const eyes_rect_t placed = text_ink(notice->font, line, notice->x, notice->baseline);
    int x0 = placed.x & ~1;
    int y0 = placed.y & ~1;
    int x1 = (placed.x + placed.w + 1) & ~1;
    int y1 = (placed.y + placed.h + 1) & ~1;
    x0 = x0 < 0 ? 0 : x0;
    y0 = y0 < 0 ? 0 : y0;
    x1 = x1 > notice->screen_w ? notice->screen_w & ~1 : x1;
    y1 = y1 > notice->screen_h ? notice->screen_h & ~1 : y1;
    notice->next.box = (eyes_rect_t){(int16_t)x0, (int16_t)y0, (int16_t)(x1 - x0),
                                     (int16_t)(y1 - y0)};
    notice->active = notice->active && x1 > x0 && y1 > y0;
    compose(notice);
}

void layer_notice_update(layer_notice_t *notice, float dt_ms)
{
    if (!notice->active || !(dt_ms > 0.0f)) {
        return;
    }
    const layer_notice_config_t *cfg = &notice->cfg;
    notice->age_ms += dt_ms;
    if (notice->age_ms >= cfg->fade_in_ms + cfg->hold_ms + cfg->fade_out_ms) {
        notice->active = false;
    }
    compose(notice);
}

bool layer_notice_active(const layer_notice_t *notice)
{
    return notice->active;
}

uint8_t layer_notice_alpha(const layer_notice_t *notice)
{
    return notice->next.alpha;
}

const char *layer_notice_text(const layer_notice_t *notice)
{
    return notice->active ? notice->text : "";
}

bool layer_notice_box(const layer_notice_t *notice, eyes_rect_t *box)
{
    if (!notice->next.shown) {
        return false;
    }
    *box = notice->next.box;
    return true;
}

int layer_notice_dirty(const layer_notice_t *notice, eyes_rect_t out[2])
{
    const layer_notice_frame_t *was = &notice->presented;
    const layer_notice_frame_t *is = &notice->next;
    if (!was->shown && !is->shown) {
        return 0;
    }
    const bool same_line = was->serial == is->serial;
    if (was->shown == is->shown && same_line && was->alpha == is->alpha) {
        return 0;
    }
    int count = 0;
    if (was->shown) {
        out[count++] = was->box;
    }
    if (is->shown && !(was->shown && same_line)) {
        out[count++] = is->box;
    }
    return count;
}

void layer_notice_presented(layer_notice_t *notice)
{
    notice->presented = notice->next;
}

void layer_notice_draw(const layer_notice_t *notice, const eyes_rect_t *band, uint8_t *coverage,
                       int stride)
{
    const layer_notice_frame_t *is = &notice->next;
    if (!is->shown || is->alpha == 0 || band->x >= is->box.x + is->box.w ||
        band->x + band->w <= is->box.x || band->y >= is->box.y + is->box.h ||
        band->y + band->h <= is->box.y) {
        return;
    }
    text_draw(notice->font, notice->text, notice->x, notice->baseline, is->alpha, band, coverage,
              stride);
}

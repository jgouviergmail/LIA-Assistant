/* display_out - the picture shown as the device starts (see layer_splash.h). */
#include "display_out/layer_splash.h"

#include <string.h>

#include "constants.h"

void layer_splash_config_default(layer_splash_config_t *cfg)
{
    *cfg = (layer_splash_config_t){
        .fade_in_ms = DISPLAY_SPLASH_FADE_IN_MS,
        .hold_ms = DISPLAY_SPLASH_HOLD_MS,
        .fade_out_ms = DISPLAY_SPLASH_FADE_OUT_MS,
    };
}

const layer_splash_picture_t *layer_splash_pick(const layer_splash_picture_t *pictures,
                                                size_t count, int screen_w, int screen_h)
{
    const layer_splash_picture_t *picked = NULL;
    for (size_t i = 0; i < count; i++) {
        const layer_splash_picture_t *picture = &pictures[i];
        const bool is_one = picture->bytes != NULL && picture->width > 0 && picture->height > 0;
        const bool fits = picture->width <= screen_w && picture->height <= screen_h;
        const bool larger = picked == NULL || (int)picture->width * picture->height >
                                                  (int)picked->width * picked->height;
        if (is_one && fits && larger) {
            picked = picture;
        }
    }
    return picked;
}

void layer_splash_init(layer_splash_t *splash, const layer_splash_config_t *cfg,
                       const layer_splash_picture_t *picture, int screen_w, int screen_h,
                       bool round)
{
    memset(splash, 0, sizeof(*splash));
    splash->cfg = *cfg;
    splash->picture = *picture;
    splash->screen_w = (int16_t)screen_w;
    splash->screen_h = (int16_t)screen_h;
    splash->left = (int16_t)((screen_w - picture->width) / 2);
    splash->top = (int16_t)((screen_h - picture->height) / 2);
    splash->round = round;
}

static int larger_of(int a, int b)
{
    return a > b ? a : b;
}

static int smaller_of(int a, int b)
{
    return a < b ? a : b;
}

/* How far a pixel's farthest edge is from the screen's middle along one way, in half pixels:
 * the whole of a pixel is on the disc when its farthest corner is. */
static int far_edge(int at, int across)
{
    const int from_middle = 2 * at + 1 - across;
    return (from_middle < 0 ? -from_middle : from_middle) + 1;
}

/* The first column of a row of the screen that the picture may light: the screen's first, or on
 * a round screen the first whose whole pixel is on the disc (the screen's width when the row
 * has none). Its last is as far from the other side. */
static int first_column(const layer_splash_t *splash, int row)
{
    if (!splash->round) {
        return 0;
    }
    const int side = smaller_of(splash->screen_w, splash->screen_h);
    const int down = far_edge(row, splash->screen_h);
    for (int column = 0; 2 * column < splash->screen_w; column++) {
        const int across = far_edge(column, splash->screen_w);
        if (across * across + down * down <= side * side) {
            return column;
        }
    }
    return splash->screen_w;
}

void layer_splash_draw(const layer_splash_t *splash, const eyes_rect_t *band, uint16_t *pixels,
                       int stride)
{
    const layer_splash_picture_t *picture = &splash->picture;
    for (int line = 0; line < band->h; line++) {
        uint16_t *out = &pixels[line * stride];
        memset(out, 0, (size_t)band->w * sizeof(*out));
        const int row = band->y + line;
        const int picture_row = row - splash->top;
        if (picture_row < 0 || picture_row >= picture->height) {
            continue;
        }
        /* What the row shows of the picture: where the screen may be lit, the picture lies and
         * the band reaches, all three. */
        const int lit_from = first_column(splash, row);
        const int from = larger_of(larger_of(lit_from, splash->left), band->x);
        const int to = smaller_of(smaller_of(splash->screen_w - lit_from,
                                             splash->left + picture->width),
                                  band->x + band->w);
        if (from >= to) {
            continue;
        }
        const size_t first = (size_t)picture_row * (size_t)picture->width +
                             (size_t)(from - splash->left);
        memcpy(&out[from - band->x], &picture->bytes[2u * first],
               (size_t)(to - from) * sizeof(*out));
    }
}

int layer_splash_light(const layer_splash_t *splash, int elapsed_ms)
{
    const layer_splash_config_t *cfg = &splash->cfg;
    if (elapsed_ms < 0) {
        return 0;
    }
    if (elapsed_ms < cfg->fade_in_ms) {
        return elapsed_ms * 100 / cfg->fade_in_ms;
    }
    const int fading_for = elapsed_ms - cfg->fade_in_ms - cfg->hold_ms;
    if (fading_for < 0) {
        return 100;
    }
    return fading_for < cfg->fade_out_ms ? 100 - fading_for * 100 / cfg->fade_out_ms : 0;
}

bool layer_splash_over(const layer_splash_t *splash, int elapsed_ms)
{
    const layer_splash_config_t *cfg = &splash->cfg;
    return elapsed_ms >= cfg->fade_in_ms + cfg->hold_ms + cfg->fade_out_ms;
}

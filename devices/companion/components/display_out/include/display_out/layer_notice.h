/*
 * display_out - a notice: one short line of text under the eyes (« Écoute activée ») that fades
 * in, stays a moment and fades out. Drawn into the face's coverage, white like the eyes. A
 * line too long for the screen (for the disc's chord where it sits, on a round screen) is cut,
 * and ends with an ellipsis. Portable C: it runs unchanged in the host tests.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "display_out/text.h"
#include "eyes/eyes_types.h"

#ifdef __cplusplus
extern "C" {
#endif

/** The longest text kept, its terminator included: a longer one is cut. */
#define LAYER_NOTICE_MAX_BYTES 96

typedef struct {
    float fade_in_ms;
    float hold_ms;
    float fade_out_ms;
    int baseline_px; /**< From the bottom of the screen up to the line's baseline. */
    int margin_px;   /**< Left free on each side (of the disc's chord, on a round screen). */
    bool round;      /**< The screen is the disc inscribed in it: the line fits the chord at its
                          lowest row. */
} layer_notice_config_t;

/* --- Private state: the caller allocates it, only layer_notice.c reads or writes it. ------- */
typedef struct {
    bool shown;
    uint8_t alpha;
    uint32_t serial;
    eyes_rect_t box;
} layer_notice_frame_t;

typedef struct {
    layer_notice_config_t cfg;
    const text_font_t *font;
    int screen_w;
    int screen_h;
    char text[LAYER_NOTICE_MAX_BYTES];
    int x;                          /* where the pen starts */
    int baseline;
    float age_ms;
    bool active;
    uint32_t serial;                /* which text: each new one is redrawn whole */
    layer_notice_frame_t next;      /* what the next frame shows */
    layer_notice_frame_t presented; /* what is on screen */
} layer_notice_t;

/** @brief Fill a configuration with the values of config/constants.h. */
void layer_notice_config_default(layer_notice_config_t *cfg);

/** @brief The notice on a round screen: higher, where the disc is wide enough for every line. */
void layer_notice_config_round(layer_notice_config_t *cfg);

/** @brief Start with nothing shown. */
void layer_notice_init(layer_notice_t *notice, const layer_notice_config_t *cfg,
                       const text_font_t *font, int screen_w, int screen_h);

/**
 * @brief Show a line. Another one in its place goes at once; the same one again stays longer
 *        (and comes back up if it was fading out).
 */
void layer_notice_show(layer_notice_t *notice, const char *utf8);

/** @brief Advance its fades by the time elapsed. */
void layer_notice_update(layer_notice_t *notice, float dt_ms);

/** @brief Whether a line is on screen or fading. */
bool layer_notice_active(const layer_notice_t *notice);

/** @brief How much of its light the line gives on the next frame, 0..255. */
uint8_t layer_notice_alpha(const layer_notice_t *notice);

/** @brief The line as it is drawn (cut to fit), "" when none. */
const char *layer_notice_text(const layer_notice_t *notice);

/**
 * @brief The pixels the line may light on the next frame.
 *
 * @return false, and nothing written, when no line shows.
 */
bool layer_notice_box(const layer_notice_t *notice, eyes_rect_t *box);

/**
 * @brief The rectangles to redraw: where the line was and where it is, when anything about it
 * changed since what is on screen. Even coordinates and sizes, inside the screen.
 *
 * @param[out] out Room for 2 rectangles.
 * @return How many were written: 0 when nothing changed.
 */
int layer_notice_dirty(const layer_notice_t *notice, eyes_rect_t out[2]);

/** @brief Say the frame was sent: what it showed is on screen. */
void layer_notice_presented(layer_notice_t *notice);

/** @brief Draw the line into a band of coverage, over what is there (never darker). */
void layer_notice_draw(const layer_notice_t *notice, const eyes_rect_t *band, uint8_t *coverage,
                       int stride);

#ifdef __cplusplus
}
#endif

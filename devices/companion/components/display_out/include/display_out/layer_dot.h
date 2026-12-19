/*
 * display_out - the listening dot: green while the companion listens, red otherwise.
 *
 * A small disc in the top right corner, dim, breathing slowly, that moves by a few pixels every
 * minute so that it never marks the panel. Drawn over the face, in panel pixels (RGB565, high
 * byte first), after the face's band has been turned into pixels. Portable C: it runs unchanged
 * in the host tests.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "eyes/eyes_types.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    float radius_px;   /**< Radius of the disc. */
    int margin_px;     /**< Its centre's distance from the top and the right edges. */
    int wander_px;     /**< How far it moves around that place. */
    float move_ms;     /**< A new place this often. */
    float breath_ms;   /**< One breath. */
    float level_low;   /**< The dimmest it gets, a share of the full colour. */
    float level_high;  /**< The brightest. */
} layer_dot_config_t;

/** What the dot looks like on one frame. */
typedef struct {
    int16_t cx;     /**< Centre, in screen pixels (the corner between four pixels). */
    int16_t cy;
    uint8_t level;  /**< Brightness, 0..255 of the full colour. */
    bool listening;
    bool shown;
} layer_dot_look_t;

/* --- Private state: the caller allocates it, only layer_dot.c reads or writes it. ---------- */
typedef struct {
    layer_dot_config_t cfg;
    int screen_w;
    int screen_h;
    float since_move_ms;
    float breath_phase;          /* [0, 1) */
    uint8_t place;               /* where it is in its walk */
    uint8_t encode5[256];        /* light (0..255) to a 5-bit panel level, gamma applied */
    uint8_t encode6[256];        /* the same, 6 bits */
    layer_dot_look_t next;       /* what the next frame shows */
    layer_dot_look_t presented;  /* what is on screen */
} layer_dot_t;

/** @brief Fill a configuration with the values of config/constants.h. */
void layer_dot_config_default(layer_dot_config_t *cfg);

/** @brief Start a dot, hidden, for a screen size and the panel's gamma. */
void layer_dot_init(layer_dot_t *dot, const layer_dot_config_t *cfg, int screen_w, int screen_h,
                    float gamma);

/** @brief Show or hide it, green (listening) or red. */
void layer_dot_set(layer_dot_t *dot, bool shown, bool listening);

/** @brief Advance its breath and its walk by the time elapsed. */
void layer_dot_update(layer_dot_t *dot, float dt_ms);

/** @brief What the next frame shows. */
const layer_dot_look_t *layer_dot_look(const layer_dot_t *dot);

/**
 * @brief The pixels the dot may light wherever its walk takes it: what else is drawn keeps out
 * of them once and for all, not minute by minute.
 *
 * @return false, and nothing written, while the dot is hidden.
 */
bool layer_dot_reach(const layer_dot_t *dot, eyes_rect_t *box);

/**
 * @brief The rectangles to redraw for the dot: where it was and where it is, when anything about
 * it changed since what is on screen. Even coordinates and sizes, inside the screen.
 *
 * @param[out] out Room for 2 rectangles.
 * @return How many were written: 0 when nothing changed.
 */
int layer_dot_dirty(const layer_dot_t *dot, eyes_rect_t out[2]);

/** @brief Say the frame was sent: what it showed is on screen. */
void layer_dot_presented(layer_dot_t *dot);

/**
 * @brief Draw the dot into a band of panel pixels, over what is there (never darker).
 *
 * @param band The band's rectangle, in screen pixels.
 * @param[in,out] pixels The band's pixels (RGB565, high byte first).
 * @param stride Pixels between the starts of two rows.
 */
void layer_dot_draw(const layer_dot_t *dot, const eyes_rect_t *band, uint16_t *pixels,
                    int stride);

#ifdef __cplusplus
}
#endif

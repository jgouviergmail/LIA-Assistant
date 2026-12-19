/*
 * display_out - what has a colour of its own on the face. The face is drawn as coverage and
 * turned into pixels with its ink (DISPLAY_INK_*, a bluish white); then, as the listening dot is
 * drawn: the hearts are made red, and the eyes and the hearts catch the light, a small disc of
 * the panel's white high on their right (the ink is a little less than white, so that it shows).
 *
 * Each is drawn only as much as the coverage lights it there: a lid, a blink passing or an edge
 * hide a highlight by themselves, and black stays black. Places come from the pose and the
 * shapes the band was drawn from, so band by band all of it is the same as on the whole screen,
 * and it changes only where the face does. Portable C: it runs unchanged in the host tests.
 */
#pragma once

#include <stdint.h>

#include "display_out/frame_plan.h"
#include "eyes/eyes_sprites.h"
#include "eyes/eyes_types.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    /* The eyes' highlight. */
    float across;        /**< Its column right of the eye's centre, a share of its half width; */
    float down;          /**< its centre below the eye's lit top there, a share of the lit height
                              (eyes_shape_column: a lid takes it down). */
    float radius;        /**< Its radius, a share of the smaller of the half width and the lit
                              half height, ... */
    float min_radius_px; /**< ... from this many pixels (also a heart's): a closed eye's line has
                              none. */
    /* The hearts. */
    frame_plan_ink_t heart_ink; /**< Their red. */
    float heart_across;  /**< Their highlight right of their centre, a share of the mask's side; */
    float heart_up;      /**< ... above it; both turned and grown with the heart. */
    float heart_radius;  /**< Its radius, a share of the mask's side, grown with the heart. */
} layer_colour_config_t;

/* --- Private state: the caller allocates it, only layer_colour.c reads or writes it. ------ */
typedef struct {
    layer_colour_config_t cfg;
    uint16_t white[FRAME_PLAN_PALETTE_SIZE]; /* a highlight at each coverage, as the panel reads */
    uint16_t red[FRAME_PLAN_PALETTE_SIZE];   /* a heart at each coverage */
} layer_colour_t;

/** @brief Fill a configuration with the values of config/constants.h. */
void layer_colour_config_default(layer_colour_config_t *cfg);

/** @brief Ready the colours for the panel's gamma. */
void layer_colour_init(layer_colour_t *colour, const layer_colour_config_t *cfg, float gamma);

/**
 * @brief Make the hearts among `shapes` red in a band already turned into pixels, each with its
 *        highlight. Other shapes keep the ink.
 *
 * @param shapes   The face's shapes (eyes_shapes()), `count` of them.
 * @param masks    Their baked masks, for how far each is lit; NULL (no shape is drawn without
 *                 them: eyes_config_t.sprites) colours nothing.
 * @param band     The band's place on the screen.
 * @param coverage The band's coverage, the one its pixels were turned from.
 * @param pixels   The band's pixels, RGB565 high byte first.
 * @param stride   Elements from one row to the next, in both buffers.
 */
void layer_colour_hearts(const layer_colour_t *colour, const eyes_sprite_instance_t *shapes,
                         int count, const eyes_sprites_t *masks, const eyes_rect_t *band,
                         const uint8_t *coverage, uint16_t *pixels, int stride);

/** @brief Draw the highlights of the eyes of `pose` into the band, as above. */
void layer_colour_eyes(const layer_colour_t *colour, const eyes_pose_t *pose,
                       const eyes_rect_t *band, const uint8_t *coverage, uint16_t *pixels,
                       int stride);

#ifdef __cplusplus
}
#endif

/*
 * eyes_core - shared types.
 *
 * eyes_core is portable C: no hardware, no operating system, no allocation. It runs unchanged
 * on the device, in the host tests and in the browser simulator. Single-precision floats only.
 * Coordinates are screen pixels, origin at the top left, y growing downwards.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/** An axis-aligned rectangle of whole pixels. */
typedef struct {
    int16_t x;
    int16_t y;
    int16_t w;
    int16_t h;
} eyes_rect_t;

/** Which eye, as the viewer sees the screen. */
typedef enum {
    EYES_LEFT = 0,
    EYES_RIGHT = 1,
    EYES_COUNT = 2,
} eyes_side_t;

/**
 * The geometry of one eye for one frame: a rounded rectangle, an upper lid that may tilt, a
 * lower lid that may arch (the smile), and a bend of the whole eye. The lids do not cut the eye
 * with sharp angles: every corner they make is rounded by `fillet`.
 */
typedef struct {
    float cx;               /**< Centre, x. */
    float cy;               /**< Centre, y. */
    float hw;               /**< Half width. */
    float hh;               /**< Half height. */
    float radius;           /**< Corner radius; clamped to the smaller half size. */
    float lid_top;          /**< 0 open .. 1 closed: how far down the lid's HIGHEST corner is. */
    float lid_top_tilt;     /**< Pixels the lid drops per pixel towards the nose (negative:
                                 towards the temple). A closed lid hides all, whatever its tilt. */
    float lid_top_arch;     /**< Pixels the two ends of the upper lid sit below its middle: its
                                 edge is an arc, as a real lid's is, not a ruler's. */
    float lid_bottom;       /**< 0 open .. 1: how high the lower lid rises at the middle of the
                                 eye, as a share of the eye's height. */
    float lid_bottom_curve; /**< 0: a flat lid. 1: an arch that comes down to the eye's bottom at
                                 its sides. Above 1: an arch narrower than the eye, which leaves
                                 the eye's lower corners untouched. Below 0, down to -1: curved
                                 the other way, higher towards the corners (a squint). */
    float bend;             /**< Pixels the middle of the eye moves down (up when negative) while
                                 its two ends stay: the eye becomes an arc. */
    float fillet;           /**< Radius, in pixels, that rounds every corner the lids make. */
} eyes_shape_t;

/** Both eyes for one frame. */
typedef struct {
    eyes_shape_t eye[EYES_COUNT];
    float softness; /**< Pixels over which an edge goes from lit to dark; 1 is a crisp edge. */
} eyes_pose_t;

#ifdef __cplusplus
}
#endif

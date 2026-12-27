/*
 * eyes_core - the outline of one eye, ready to be drawn.
 *
 * The shape is sampled across its width, then its corners are rounded: what is drawn is the
 * shape swept by a disc that stays inside it (a morphological opening), so no lid ever leaves a
 * point or a square corner.
 */
#pragma once

#include "eyes/eyes_types.h"

#ifdef __cplusplus
extern "C" {
#endif

/** Most points across one eye; an eye wider than this many pixels gets wider steps. */
#define EYES_OUTLINE_MAX_POINTS 192

typedef struct {
    int count;     /**< Points across the eye; 0 when it shows nothing. */
    float x_first; /**< Screen x of the first point: the eye's left side. */
    float step;    /**< Pixels between two points. */
    /** Where the light begins and ends across the screen: the eye's two sides, or where rounding
     *  stopped in a corner, between two points most often. */
    float x_from;
    float x_to;
    float top[EYES_OUTLINE_MAX_POINTS];    /**< Upper edge at each point. */
    /** Lower edge. At `top` where the eye comes to nothing, above it where nothing is lit. */
    float bottom[EYES_OUTLINE_MAX_POINTS];
    /** How far rounding moved each edge inwards at each point, in pixels (0 where it changed
     *  nothing): the shape's own column, less these, is the outline. Between two points the
     *  shape is better read from the shape itself, these added: they vary slowly, it may not. */
    float trim_top[EYES_OUTLINE_MAX_POINTS];
    float trim_bottom[EYES_OUTLINE_MAX_POINTS];
} eyes_outline_t;

/**
 * @brief Build the outline of an eye.
 *
 * @param shape The eye.
 * @param side Which eye.
 * @param[out] outline The outline; its count is 0 when the eye shows nothing.
 */
void eyes_outline_build(const eyes_shape_t *shape, eyes_side_t side, eyes_outline_t *outline);

/**
 * @brief The lit interval of an outline on the vertical line at `x`.
 *
 * @return false when nothing is lit on that column.
 */
bool eyes_outline_column(const eyes_outline_t *outline, float x, float *top, float *bottom);

#ifdef __cplusplus
}
#endif

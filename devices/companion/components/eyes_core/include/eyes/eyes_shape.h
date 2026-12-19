/* eyes_core - the shape of one eye, column by column, before its corners are rounded. */
#pragma once

#include "eyes/eyes_types.h"

#ifdef __cplusplus
extern "C" {
#endif

/**
 * @brief The lit interval of one eye on the vertical line at `x`.
 *
 * Every shape an eye takes has one lit interval per column, arches and bent eyes included; that
 * is why the eye is described by columns rather than by lines.
 *
 * @param shape The eye.
 * @param side Which eye: it decides the direction of the upper lid's tilt.
 * @param x Position of the column, in pixels (a sub-pixel position is allowed).
 * @param[out] top Upper end of the lit interval.
 * @param[out] bottom Lower end of the lit interval; greater than `top`.
 * @return false when nothing is lit on that column.
 */
bool eyes_shape_column(const eyes_shape_t *shape, eyes_side_t side, float x, float *top,
                       float *bottom);

#ifdef __cplusplus
}
#endif

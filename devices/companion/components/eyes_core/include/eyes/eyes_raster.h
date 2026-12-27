/* eyes_core - drawing a pose: soft-edged coverage, band by band, and what changed. */
#pragma once

#include "eyes/eyes_outline.h"
#include "eyes/eyes_types.h"

#ifdef __cplusplus
extern "C" {
#endif

/** Widest band the renderer accepts, in pixels. */
#define EYES_MAX_BAND_WIDTH 480

/** At most one changed rectangle per eye. */
#define EYES_MAX_DIRTY_RECTS EYES_COUNT

/** Most columns of pixels an eye spans: more than the screen is wide. */
#define EYES_MAX_COLUMNS 384

/** Most columns the blur reaches on each side of a pixel: enough for a softness of 12. */
#define EYES_MAX_REACH 6

/** One column of pixels of an eye's shape, worked out once a frame: its span of light. */
typedef struct {
    int32_t top_at;     /**< How far across the upper soft edge the screen's row 0 is, in
                             1/65536 of the edge: rows go further across it. */
    int32_t bottom_at;  /**< The same for the lower soft edge, which rows walk out of. */
    int16_t first;      /**< Rows it lights: [first, last). */
    int16_t last;
    int16_t whole_from; /**< Rows it lights whole: [whole_from, whole_to), maybe none. */
    int16_t whole_to;
    uint16_t share;     /**< How much of the column is inside the eye, 0..256: less at its ends. */
} eyes_cell_t;

/** One column of pixels as drawn: the cells under the blur, together. */
typedef struct {
    int16_t from;       /**< Rows any light reaches: [from, to). */
    int16_t to;
    int16_t flat_from;  /**< Rows where every cell under the blur is whole, which all get the */
    int16_t flat_to;    /**< same value: [flat_from, flat_to), maybe none. */
    uint8_t flat_value; /**< That value, 0 black .. 255 lit. */
    uint8_t alike;      /**< EYES_ALIKE_*: its soft rows are the column before's, pixel for pixel
                             (a straight edge, a lid cut flat): drawn once, then copied. */
} eyes_column_t;

/** A column's soft rows above its flat ones are those of the column before it. */
#define EYES_ALIKE_ABOVE 1u
/** ... and those below its flat ones. */
#define EYES_ALIKE_BELOW 2u

/** One eye, ready to be drawn. */
typedef struct {
    int16_t x_from;  /**< Screen column of the first cell. */
    int16_t cells;   /**< How many cells; 0 when the eye shows nothing. */
    int16_t y_from;  /**< Rows any light reaches: [y_from, y_to). */
    int16_t y_to;
    int32_t step;    /**< How much further across an edge each row is, in 1/65536. */
    uint16_t reach;  /**< Columns the blur reaches on each side. */
    uint16_t weight[2 * EYES_MAX_REACH + 1]; /**< The blur across columns, in 1/256: 256 in all. */
    eyes_cell_t cell[EYES_MAX_COLUMNS];
    eyes_column_t column[EYES_MAX_COLUMNS + 2 * EYES_MAX_REACH]; /**< From x_from - reach. */
} eyes_drawing_t;

/** A pose ready to be drawn: worked out once a frame, then drawn band by band in whole numbers. */
typedef struct {
    eyes_drawing_t eye[EYES_COUNT];
    eyes_outline_t outline; /**< Where an eye's outline is worked out, one eye at a time. */
} eyes_frame_t;

/** @brief Prepare a pose for drawing. */
void eyes_frame_build(const eyes_pose_t *pose, eyes_frame_t *frame);

/** @brief Prepare one eye for drawing; the other one is left as it was. */
void eyes_frame_build_eye(const eyes_shape_t *shape, eyes_side_t side, float softness,
                          eyes_frame_t *frame);

/**
 * @brief Draw one band of a frame.
 *
 * What is drawn is each eye's shape blurred over the pose's softness: the same soft edge all
 * around, sides, corners and lids alike, with no light added or lost. The result does not
 * depend on how the screen is cut into bands.
 *
 * @param frame The frame, from eyes_frame_build().
 * @param band The rectangle to draw, in screen pixels; at most EYES_MAX_BAND_WIDTH wide.
 * @param[out] coverage `band->h` rows of `band->w` bytes: 0 is black, 255 fully lit.
 * @param stride Bytes between the starts of two rows of `coverage`.
 */
void eyes_raster_band(const eyes_frame_t *frame, const eyes_rect_t *band, uint8_t *coverage,
                      int stride);

/**
 * @brief Blacken one band: what eyes_raster_band() draws where no eye reaches.
 *
 * @return false, and nothing written, for a band eyes_raster_band() would not draw either.
 */
bool eyes_raster_clear(const eyes_rect_t *band, uint8_t *coverage, int stride);

/**
 * @brief Whether a shape may light a pixel of a band, soft edge included.
 *
 * The same bound as eyes_pose_dirty_rects(), not held inside a screen: a band it does not reach
 * is black whatever the shape, and needs no outline.
 */
bool eyes_shape_reaches(const eyes_shape_t *shape, float softness, const eyes_rect_t *band);

/**
 * @brief Snap a pose to a grid so that motion too small to see costs no transfer.
 *
 * @param pose The pose, snapped in place.
 * @param quantum_px Grid step for positions and sizes, in pixels.
 */
void eyes_pose_quantize(eyes_pose_t *pose, float quantum_px);

/**
 * @brief The rectangles that differ between the pose on screen and the next one.
 *
 * Every pixel whose coverage differs lies inside a returned rectangle, soft edges included.
 * Rectangles start on even coordinates and have even sizes (a requirement of the display
 * controllers), and stay inside the screen. Two identical poses return none.
 *
 * @param presented The pose currently on screen.
 * @param next The pose about to be drawn.
 * @param screen_w Screen width, in pixels (even).
 * @param screen_h Screen height, in pixels (even).
 * @param[out] out Room for EYES_MAX_DIRTY_RECTS rectangles.
 * @return How many rectangles were written.
 */
int eyes_pose_dirty_rects(const eyes_pose_t *presented, const eyes_pose_t *next, int screen_w,
                          int screen_h, eyes_rect_t out[EYES_MAX_DIRTY_RECTS]);

/**
 * @brief How far the pose on screen is from the next one, in pixels: the largest move of an edge
 * of an eye, read at its two sides and at a few places across it.
 *
 * What the display holds a small change back on: a change nobody could see waits for the next,
 * and costs no transfer. Zero for two poses that are drawn alike, and only for them: what the
 * reading does not measure (the softness, a corner's rounding) still answers a little. An eye
 * that appears or goes is a whole change: its size.
 */
float eyes_pose_change_px(const eyes_pose_t *presented, const eyes_pose_t *next);

#ifdef __cplusplus
}
#endif

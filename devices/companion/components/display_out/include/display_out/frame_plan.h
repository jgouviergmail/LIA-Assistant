/*
 * display_out - what a frame sends to the panel: which rectangles, cut in which bands, with
 * which pixels. Portable C: it runs unchanged in the host tests.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "eyes/eyes_types.h"

#ifdef __cplusplus
extern "C" {
#endif

/** Entries of the table that turns a coverage (0 black .. 255 lit) into a panel pixel. */
#define FRAME_PLAN_PALETTE_SIZE 256

/** The colour of what is lit at full coverage: each colour a share (0 to 1) of the panel's
 *  full, in the panel's own code. */
typedef struct {
    float red;
    float green;
    float blue;
} frame_plan_ink_t;

/** The panel's white. */
#define FRAME_PLAN_WHITE ((frame_plan_ink_t){1.0f, 1.0f, 1.0f})

/**
 * @brief Build the table from coverage to pixel: the ink, RGB565, most significant byte first.
 *
 * A coverage is a share of light; a panel value is its gamma-encoded form, so a pixel half
 * covered emits half the light and an edge keeps its width. Each colour is that code times the
 * ink's share of it, at the five bits of the narrowest colour (green's sixth repeats its top
 * bit): with the white ink, a grey has no tint. A share outside 0..1 is brought into it; one
 * that is no number is the full.
 *
 * @param[out] palette FRAME_PLAN_PALETTE_SIZE pixels, in the byte order the panel reads.
 * @param gamma The panel's gamma (2.2 for this one).
 * @param ink The colour of what is fully lit.
 */
void frame_plan_build_palette(uint16_t palette[FRAME_PLAN_PALETTE_SIZE], float gamma,
                              frame_plan_ink_t ink);

/**
 * @brief Turn coverage into panel pixels: `pixels[i] = palette[coverage[i]]`, four at a time.
 *
 * Most of a face is black or white in long runs: those are written without looking each pixel
 * up, which is where a frame would otherwise spend its time.
 *
 * @param coverage `count` shares of light, 0 black .. 255 lit.
 * @param[out] pixels `count` pixels.
 * @param count How many.
 * @param palette The table built by frame_plan_build_palette().
 */
void frame_plan_convert(const uint8_t *coverage, uint16_t *pixels, int count,
                        const uint16_t palette[FRAME_PLAN_PALETTE_SIZE]);

/**
 * @brief Merge the rectangles that overlap, so no pixel is sent twice in a frame.
 *
 * @param[in,out] rects The rectangles; the merged ones come first.
 * @param count How many there are.
 * @return How many are left.
 */
int frame_plan_merge(eyes_rect_t *rects, int count);

/**
 * @brief Whether a rectangle of one list shares a pixel with a rectangle of the other.
 *
 * What tells that a layer is about to be sent over an eye whose change waits: the eye then goes
 * with it, so that a band never shows two poses at once.
 */
bool frame_plan_overlap_any(const eyes_rect_t *a, int a_count, const eyes_rect_t *b, int b_count);

/** The rows a frame's rectangles span, and the pixels they hold together. */
typedef struct {
    int top;    /**< The first row. */
    int bottom; /**< The last row; before `top` for no rectangle. */
    int pixels; /**< Pixels in all of them. */
} frame_plan_span_t;

/**
 * @brief Put a frame's rectangles in the order the panel's scan meets them: from the top, and
 * from the left among those that start on the same row.
 *
 * Sent in that order from the instant the scan has left the lowest of their rows
 * (scan_clock.h), each is started before the scan is back at it: the scan comes back from the
 * top.
 *
 * @param[in,out] rects The rectangles, put in order.
 * @param count How many there are.
 * @return The rows they span and the pixels they hold.
 */
frame_plan_span_t frame_plan_order(eyes_rect_t *rects, int count);

/**
 * @brief Lines of the next band of a rectangle: as many as one transfer holds.
 *
 * A band is rendered into one buffer and sent in one transfer. A narrow rectangle gets tall
 * bands, so an eye goes in a few transfers rather than one per sixteen lines.
 *
 * @param width Width of the rectangle, in pixels.
 * @param lines_left Lines of the rectangle not sent yet (even).
 * @param max_pixels Pixels one transfer holds; at least two lines of `width`.
 * @return An even number of lines, at least 2, at most `lines_left`.
 */
int frame_plan_band_lines(int width, int lines_left, int max_pixels);

#ifdef __cplusplus
}
#endif

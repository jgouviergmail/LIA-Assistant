/*
 * eyes_core - drawing a pose: soft-edged coverage, band by band, and what changed.
 *
 * What is drawn is each eye's shape blurred, as a lens a little out of focus shows it: the same
 * halo all around, on the sides as on the corners and along the lids. The blur is worked out
 * exactly down each column of pixels (the light between the outline's two edges, each edge
 * softened by the blur's own curve) and, across columns, as a weighted average of the
 * neighbouring columns with that same blur's weights. No light is added or lost.
 *
 * This runs for every pixel of every frame that moves, on a processor where a call into the
 * math library or a division costs more than a pixel. So each column is worked out once a frame
 * and the bands are drawn in whole numbers; the inside of an eye, most of it, is filled by
 * blocks, and the halo along a straight side by runs of one value. test_raster.c holds the plain
 * definition this must match.
 */
#include "eyes/eyes_raster.h"

#include <math.h>
#include <string.h>

#include "eyes/eyes_shape.h"

/* A measurement build times the parts of preparing and drawing an eye (eyes_profile.h); in use,
 * the marks are nothing. */
#include "eyes/eyes_profile.h" /* and constants.h, which says whether this is such a build */
#if EYES_PROFILE_SECTIONS
#define DRAWN_FROM() uint32_t drawn_at = eyes_profile_now()
#define DRAWN_AGAIN() drawn_at = eyes_profile_now()
#define DRAWN_MARK(part)                                                                 \
    do {                                                                                 \
        const uint32_t drawn_now = eyes_profile_now();                                   \
        eyes_profile_drawn(part, drawn_now - drawn_at);                                  \
        drawn_at = drawn_now;                                                            \
    } while (0)
#define DRAWN_PREPARED() eyes_profile_prepared()
#else
#define DRAWN_FROM() ((void)0)
#define DRAWN_AGAIN() ((void)0)
#define DRAWN_MARK(part) ((void)0)
#define DRAWN_PREPARED() ((void)0)
#endif

/** Progress across a soft edge is counted in 1/65536 of the edge. */
#define EDGE_ONE 65536
#define EDGE_ONE_F 65536.0f
/** Light, once eased, in 1/1024. */
#define LIT_BITS 10
#define LIT_ONE (1 << LIT_BITS)
/** A cell wholly inside the eye, and the blur's weights across columns added up. */
#define SHARE_ONE 256
#define WEIGHTS_ONE 256
/** Rows worked out stay in this range: wider than any screen, far inside 16 bits. */
#define ROW_LOWEST (-1024)
#define ROW_HIGHEST 4096
/** Progress across an edge at row 0 stays within this: no row can overflow it. */
#define PROGRESS_LIMIT 1.0e9f
/** Softness the renderer accepts, in pixels. */
#define SOFTNESS_MIN 1.0f
#define SOFTNESS_MAX 12.0f
/** Grids the parameters of a pose are snapped to. */
#define LID_QUANTUM (1.0f / 128.0f)
#define TILT_QUANTUM (1.0f / 64.0f)
#define SOFTNESS_QUANTUM 0.25f

static inline float clamp01(float value)
{
    return value < 0.0f ? 0.0f : (value > 1.0f ? 1.0f : value);
}

static inline float clampf(float value, float low, float high)
{
    return value < low ? low : (value > high ? high : value);
}

static inline int clamp_int(int value, int low, int high)
{
    return value < low ? low : (value > high ? high : value);
}

static inline int lower_int(int a, int b)
{
    return a < b ? a : b;
}

static inline int higher_int(int a, int b)
{
    return a > b ? a : b;
}

/* The whole number at or below, and at or above, without a call into the math library. */
static inline int floor_int(float value)
{
    const int whole = (int)value;
    return (float)whole > value ? whole - 1 : whole;
}

static inline int ceil_int(float value)
{
    const int whole = (int)value;
    return (float)whole < value ? whole + 1 : whole;
}

/* Divisions rounded down and up, for a divisor above zero. */
static inline int32_t floor_div(int32_t a, int32_t b)
{
    return a >= 0 ? a / b : -((-a + b - 1) / b);
}

static inline int32_t ceil_div(int32_t a, int32_t b)
{
    return -floor_div(-a, b);
}

/*
 * The blur's curve: how lit a place is from how far across a soft edge it lies (0 the dark end,
 * 1 the lit end). A gentle start and a gentle end, where a straight ramp would show its two ends
 * as lines; symmetric about the edge, so a soft edge moves light without adding any.
 */
static inline float ease(float share)
{
    const float t = clamp01(share);
    return t * t * (3.0f - 2.0f * t);
}

/* The same in whole numbers: a progress in 1/65536 in, 0..LIT_ONE out. */
static inline int32_t ease_fixed(int32_t progress)
{
    const int32_t t = progress >> (16 - LIT_BITS);
    if (t <= 0) {
        return 0;
    }
    if (t >= LIT_ONE) {
        return LIT_ONE;
    }
    return (t * t * (3 * LIT_ONE - 2 * t)) >> (2 * LIT_BITS);
}

/* A sum of weight x share x light (at most 2^26) as a coverage, 0..255. */
static inline int to_coverage(int32_t sum)
{
    return (int)(((sum >> 8) * 255 + (1 << 17)) >> 18);
}

/* --- Preparing a frame: what each column lights ------------------------------------------- */

/* The blur across columns: what a pixel takes from the columns around it. Returns its reach. */
static int blur_weights(float soft, uint16_t weight[2 * EYES_MAX_REACH + 1])
{
    const int reach = clamp_int(ceil_int(0.5f * soft + 0.5f) - 1, 0, EYES_MAX_REACH);
    int total = 0;
    for (int j = -reach; j <= reach; j++) {
        const float share = ease(((float)j + 0.5f) / soft + 0.5f) -
                            ease(((float)j - 0.5f) / soft + 0.5f);
        weight[j + reach] = (uint16_t)(share * (float)WEIGHTS_ONE + 0.5f);
        total += weight[j + reach];
    }
    /* What rounding left over goes to the middle: the weights add up to one exactly. */
    weight[reach] = (uint16_t)(weight[reach] + WEIGHTS_ONE - total);
    return reach;
}

/*
 * The eye at `x`: its two edges, and `share` made smaller where the light ends between two
 * points of the outline. False where nothing is lit.
 *
 * Between two points the edges are read from the shape itself, less what rounding took off
 * there: near the eye's ends the shape's edges turn vertical, and a straight line between two
 * points a pixel apart would be off by a pixel or two; what rounding takes off varies slowly.
 */
static bool cut(const eyes_shape_t *shape, eyes_side_t side, const eyes_outline_t *outline,
                float over_step, float x, float *share, float *top, float *bottom)
{
    /* Beyond a side, the side's own column. */
    float at = (x - outline->x_first) * over_step;
    at = at < 0.0f ? 0.0f : at;
    int i = (int)at;
    i = i > outline->count - 2 ? outline->count - 2 : i;
    const float along = clamp01(at - (float)i);
    const bool here = outline->bottom[i] >= outline->top[i];
    const bool next = outline->bottom[i + 1] >= outline->top[i + 1];
    if (here && next) {
        float plain_top;
        float plain_bottom;
        if (!eyes_shape_column(shape, side, x, &plain_top, &plain_bottom)) {
            return false;
        }
        *top = plain_top + outline->trim_top[i] +
               (outline->trim_top[i + 1] - outline->trim_top[i]) * along;
        *bottom = plain_bottom - outline->trim_bottom[i] -
                  (outline->trim_bottom[i + 1] - outline->trim_bottom[i]) * along;
        return *bottom > *top;
    }
    if (!here && !next) {
        return false;
    }
    /* The light ends between two points: the lit one's column, fading towards the other. */
    const int lit_point = here ? i : i + 1;
    *top = outline->top[lit_point];
    *bottom = outline->bottom[lit_point];
    *share *= here ? 1.0f - along : along;
    return true;
}

static int16_t row_of(int32_t row)
{
    return (int16_t)clamp_int((int)row, ROW_LOWEST, ROW_HIGHEST);
}

/*
 * Work a cell out: light between `top` and `bottom`, each edge softened over `1 / over_soft`
 * pixels. Its rows come from the same whole numbers the drawing walks, so that a row counted
 * whole here is whole there.
 */
static void work_out(eyes_cell_t *cell, float top, float bottom, float share, float over_soft,
                     int32_t step)
{
    cell->top_at = (int32_t)clampf(((0.5f - top) * over_soft + 0.5f) * EDGE_ONE_F,
                                   -PROGRESS_LIMIT, PROGRESS_LIMIT);
    cell->bottom_at = (int32_t)clampf(((bottom - 0.5f) * over_soft + 0.5f) * EDGE_ONE_F,
                                      -PROGRESS_LIMIT, PROGRESS_LIMIT);
    /* A row is lit once it is past the start of the upper edge and before the end of the lower
     * one; whole once it is past the whole of both. */
    const int32_t first = floor_div(-cell->top_at, step) + 1;
    const int32_t last = higher_int(ceil_div(cell->bottom_at, step), first);
    const int32_t whole_from = ceil_div(EDGE_ONE - cell->top_at, step);
    const int32_t whole_to = floor_div(cell->bottom_at - EDGE_ONE, step) + 1;
    cell->first = row_of(first);
    cell->last = row_of(last);
    if (whole_to > whole_from) {
        cell->whole_from = row_of(whole_from);
        cell->whole_to = row_of(whole_to);
    } else {
        cell->whole_from = cell->last; /* none */
        cell->whole_to = cell->last;
    }
    cell->share = (uint16_t)(share * (float)SHARE_ONE + 0.5f);
}

/* Each column of pixels: the cells under the blur, together. */
static void blur_columns(eyes_drawing_t *eye)
{
    const int reach = eye->reach;
    const int columns = eye->cells + 2 * reach;
    int y_from = ROW_HIGHEST;
    int y_to = ROW_LOWEST;
    int above_run = 0; /* cells in a row, up to this column's, whose upper edge is the one */
    int below_run = 0; /* before's; and their lower edge */
    for (int k = 0; k < columns; k++) {
        int32_t sum = 0;
        int from = ROW_HIGHEST;
        int to = ROW_LOWEST;
        int flat_from = ROW_LOWEST;
        int flat_to = ROW_HIGHEST;
        /* The cell that comes under the blur with this column (the column before's cells, moved
         * by one, are the others), against the cell before it, edge by edge. Once as many in a
         * row are their neighbour as the blur is wide, each cell under this column is the one
         * that was under the column before at the same place: the two columns light the same
         * rows by the same amounts (a straight edge, a lid cut flat), and one is drawn from the
         * other. */
        const bool here = k < eye->cells && eye->cell[k].share != 0;
        const bool before = k >= 1 && k <= eye->cells && eye->cell[k - 1].share != 0;
        bool above_same = here == before;
        bool below_same = here == before;
        if (here && before) {
            const eyes_cell_t *now = &eye->cell[k];
            const eyes_cell_t *was = &eye->cell[k - 1];
            const bool weighs = now->share == was->share;
            above_same = weighs && now->first == was->first &&
                         now->whole_from == was->whole_from && now->top_at == was->top_at;
            below_same = weighs && now->last == was->last && now->whole_to == was->whole_to &&
                         now->bottom_at == was->bottom_at;
        }
        above_run = above_same ? above_run + 1 : 0;
        below_run = below_same ? below_run + 1 : 0;
        const bool above_alike = above_run > 2 * reach;
        const bool below_alike = below_run > 2 * reach;
        for (int j = 0; j <= 2 * reach; j++) {
            const int c = k + j - 2 * reach;
            if (c < 0 || c >= eye->cells || eye->cell[c].share == 0) {
                continue;
            }
            const eyes_cell_t *cell = &eye->cell[c];
            sum += (int32_t)eye->weight[j] * cell->share * LIT_ONE;
            from = lower_int(from, cell->first);
            to = higher_int(to, cell->last);
            flat_from = higher_int(flat_from, cell->whole_from);
            flat_to = lower_int(flat_to, cell->whole_to);
        }
        eyes_column_t *column = &eye->column[k];
        if (to <= from) {
            *column = (eyes_column_t){0};
            continue;
        }
        const bool flat = flat_to > flat_from;
        if (!flat) {
            flat_from = from; /* none */
            flat_to = from;
        }
        /* Alike only between two columns that both have flat rows, at the same rows: a column
         * without is worked out both edges at once, every row. */
        uint8_t alike = 0;
        if (flat && k > 0 && eye->column[k - 1].flat_to > eye->column[k - 1].flat_from) {
            const eyes_column_t *previous = &eye->column[k - 1];
            if (above_alike && previous->from == from && previous->flat_from == flat_from) {
                alike |= EYES_ALIKE_ABOVE;
            }
            if (below_alike && previous->flat_to == flat_to && previous->to == to) {
                alike |= EYES_ALIKE_BELOW;
            }
        }
        *column = (eyes_column_t){
            .from = (int16_t)from,
            .to = (int16_t)to,
            .flat_from = (int16_t)flat_from,
            .flat_to = (int16_t)flat_to,
            .flat_value = (uint8_t)to_coverage(sum),
            .alike = alike,
        };
        y_from = lower_int(y_from, from);
        y_to = higher_int(y_to, to);
    }
    eye->y_from = (int16_t)(y_to > y_from ? y_from : 0);
    eye->y_to = (int16_t)(y_to > y_from ? y_to : 0);
}

void eyes_frame_build_eye(const eyes_shape_t *shape, eyes_side_t side, float softness,
                          eyes_frame_t *frame)
{
    eyes_drawing_t *eye = &frame->eye[side];
    eye->cells = 0;
    eye->y_from = 0;
    eye->y_to = 0;
    const float soft = softness >= SOFTNESS_MIN ? clampf(softness, SOFTNESS_MIN, SOFTNESS_MAX)
                                                : SOFTNESS_MIN; /* not a number: crisp */
    eye->reach = (uint16_t)blur_weights(soft, eye->weight);
    eye->step = (int32_t)(EDGE_ONE_F / soft + 0.5f);

    DRAWN_FROM();
    eyes_outline_t *outline = &frame->outline;
    eyes_outline_build(shape, side, outline);
    DRAWN_MARK(EYES_DRAWN_OUTLINE);
    if (outline->count < 2) {
        return;
    }
    const float x_from = outline->x_from;
    const float x_to = outline->x_to;
    const float over_step = 1.0f / outline->step;
    const float over_soft = 1.0f / soft;
    const int px_from = floor_int(x_from);
    const int cells = clamp_int(ceil_int(x_to) - px_from, 0, EYES_MAX_COLUMNS);
    eye->x_from = (int16_t)clamp_int(px_from, ROW_LOWEST, ROW_HIGHEST);
    eye->cells = (int16_t)cells;
    for (int c = 0; c < cells; c++) {
        /* The part of this column of pixels inside the eye, read at its middle. */
        const float from = (float)(px_from + c) > x_from ? (float)(px_from + c) : x_from;
        const float to = (float)(px_from + c + 1) < x_to ? (float)(px_from + c + 1) : x_to;
        float share = to - from;
        float top;
        float bottom;
        eyes_cell_t *cell = &eye->cell[c];
        if (!(share > 0.0f) ||
            !cut(shape, side, outline, over_step, 0.5f * (from + to), &share, &top, &bottom)) {
            *cell = (eyes_cell_t){0};
            continue;
        }
        work_out(cell, top, bottom, share, over_soft, eye->step);
    }
    DRAWN_MARK(EYES_DRAWN_CELLS);
    blur_columns(eye);
    DRAWN_MARK(EYES_DRAWN_BLUR);
    DRAWN_PREPARED();
}

void eyes_frame_build(const eyes_pose_t *pose, eyes_frame_t *frame)
{
    for (int side = 0; side < EYES_COUNT; side++) {
        eyes_frame_build_eye(&pose->eye[side], (eyes_side_t)side, pose->softness, frame);
    }
}

/* --- Drawing a band, in whole numbers ------------------------------------------------------ */

/* An eye writes each of its pixels once. Where the two meet, the more lit of them: two eyes come
 * together into one have that one's edge, not twice its light. */
static inline void light(uint8_t *pixel, int value)
{
    if (value > *pixel) {
        *pixel = (uint8_t)value;
    }
}

static void fill_block(uint8_t *pixel, int stride, int width, int rows)
{
    for (int row = 0; row < rows; row++, pixel += stride) {
        memset(pixel, 255, (size_t)width);
    }
}

/* The cells under the blur of one column of pixels, with what each weighs there. */
typedef struct {
    const eyes_cell_t *cell[2 * EYES_MAX_REACH + 1];
    int32_t weight[2 * EYES_MAX_REACH + 1]; /* the blur's weight times the cell's share */
    int count;
} under_blur_t;

static void gather(const eyes_drawing_t *eye, int k, under_blur_t *under)
{
    const int reach = eye->reach;
    under->count = 0;
    for (int j = 0; j <= 2 * reach; j++) {
        const int c = k + j - 2 * reach;
        if (c >= 0 && c < eye->cells && eye->cell[c].share > 0) {
            under->cell[under->count] = &eye->cell[c];
            under->weight[under->count] = (int32_t)eye->weight[j] * eye->cell[c].share;
            under->count++;
        }
    }
}

/*
 * Rows [from, to) of one column of pixels above its flat rows: there every cell under the blur
 * is either not lit yet, fading in across its upper edge, or whole - its lower edge is further
 * down for all of them. One edge to work out per cell, not two.
 */
static void add_upper(const under_blur_t *under, int32_t step, int from, int to, uint8_t *pixel,
                      int stride)
{
    for (int row = from; row < to; row++, pixel += stride) {
        const int32_t walked = row * step;
        int32_t sum = 0;
        for (int i = 0; i < under->count; i++) {
            const eyes_cell_t *cell = under->cell[i];
            if (row >= cell->first) {
                const int32_t lit =
                    row >= cell->whole_from ? LIT_ONE : ease_fixed(cell->top_at + walked);
                sum += under->weight[i] * lit;
            }
        }
        if (sum > 0) {
            light(pixel, to_coverage(sum));
        }
    }
}

/* The same below the flat rows, across the lower edges. */
static void add_lower(const under_blur_t *under, int32_t step, int from, int to, uint8_t *pixel,
                      int stride)
{
    for (int row = from; row < to; row++, pixel += stride) {
        const int32_t walked = row * step;
        int32_t sum = 0;
        for (int i = 0; i < under->count; i++) {
            const eyes_cell_t *cell = under->cell[i];
            if (row < cell->last) {
                const int32_t lit =
                    row < cell->whole_to ? LIT_ONE : ease_fixed(cell->bottom_at - walked);
                sum += under->weight[i] * lit;
            }
        }
        if (sum > 0) {
            light(pixel, to_coverage(sum));
        }
    }
}

/* Rows [from, to) of a column of pixels with no flat row: both edges, every row. */
static void add_varying(const under_blur_t *under, int32_t step, int from, int to, uint8_t *pixel,
                        int stride)
{
    for (int row = from; row < to; row++, pixel += stride) {
        const int32_t walked = row * step;
        int32_t sum = 0;
        for (int i = 0; i < under->count; i++) {
            const eyes_cell_t *cell = under->cell[i];
            if (row < cell->first || row >= cell->last) {
                continue;
            }
            int32_t lit = LIT_ONE;
            if (row < cell->whole_from || row >= cell->whole_to) {
                lit = ease_fixed(cell->top_at + walked) + ease_fixed(cell->bottom_at - walked) -
                      LIT_ONE;
                if (lit <= 0) {
                    continue;
                }
            }
            sum += under->weight[i] * lit;
        }
        if (sum > 0) {
            light(pixel, to_coverage(sum));
        }
    }
}

/* Which rows of a column: above its flat rows, below them, or a column that has none. */
typedef enum {
    RAMP_UPPER,
    RAMP_LOWER,
    RAMP_BOTH,
} ramp_part_t;

/** Soft rows of a column kept for the next one: an edge's rows are a few. */
#define RAMP_KEPT 16
/** No column's rows are kept. */
#define NO_COLUMN (-2)

/* What the last column drawn lit along its soft rows, above and below its flat ones: the next
 * column, when its rows are that column's (eyes_column_t.alike), is drawn from them. */
typedef struct {
    int column;     /* the column they are, or NO_COLUMN */
    int above_rows; /* how many are kept; -1: too many, none */
    int below_rows;
    uint8_t above[RAMP_KEPT];
    uint8_t below[RAMP_KEPT];
} kept_rows_t;

/* Rows [from, to) of one part of a column, worked out: straight into the picture, or, when
 * `kept` has room for them, there first (what each row is lit by, on black) and from there onto
 * the picture: the same sums, the same light. Returns how many rows were kept, -1 none. */
static int work_out_rows(const under_blur_t *under, int32_t step, ramp_part_t part, int from,
                         int to, uint8_t *pixel, int stride, uint8_t *kept)
{
    const int rows = to - from;
    const bool keep = kept != NULL && rows <= RAMP_KEPT;
    uint8_t *into = keep ? kept : pixel;
    const int into_stride = keep ? 1 : stride;
    if (keep) {
        memset(kept, 0, (size_t)rows);
    }
    if (part == RAMP_UPPER) {
        add_upper(under, step, from, to, into, into_stride);
    } else if (part == RAMP_LOWER) {
        add_lower(under, step, from, to, into, into_stride);
    } else {
        add_varying(under, step, from, to, into, into_stride);
    }
    if (!keep) {
        return -1;
    }
    for (int row = 0; row < rows; row++, pixel += stride) {
        if (kept[row] != 0) {
            light(pixel, kept[row]);
        }
    }
    return rows;
}

/* One column of pixels, rows [y0, y1); `pixel` is its pixel on row y0. `kept`: the soft rows of
 * the column drawn before, and where this one's are kept in turn. */
static void draw_column(const eyes_drawing_t *eye, int k, int y0, int y1, uint8_t *pixel,
                        int stride, kept_rows_t *kept)
{
    const eyes_column_t *column = &eye->column[k];
    const int from = higher_int(column->from, y0);
    const int to = lower_int(column->to, y1);
    if (from >= to) {
        return;
    }
    const int flat_from = clamp_int(column->flat_from, from, to);
    const int flat_to = clamp_int(column->flat_to, flat_from, to);
    DRAWN_FROM();
    uint8_t *upper = pixel + (from - y0) * stride;
    uint8_t *lower = pixel + (flat_to - y0) * stride;
    if (column->flat_to > column->flat_from) {
        /* Rows that are the column before's are laid from what it kept; the others are worked
         * out, and kept for the column after. */
        const int above_rows = flat_from - from;
        const int below_rows = to - flat_to;
        const bool follows = kept->column == k - 1;
        const bool above_kept = follows && (column->alike & EYES_ALIKE_ABOVE) != 0u &&
                                kept->above_rows == above_rows;
        const bool below_kept = follows && (column->alike & EYES_ALIKE_BELOW) != 0u &&
                                kept->below_rows == below_rows;
        const bool above_worked = above_rows > 0 && !above_kept;
        const bool below_worked = below_rows > 0 && !below_kept;
        under_blur_t under;
        if (above_worked || below_worked) {
            gather(eye, k, &under);
        }
        if (above_worked) {
            kept->above_rows = work_out_rows(&under, eye->step, RAMP_UPPER, from, flat_from,
                                             upper, stride, kept->above);
        } else if (above_kept) {
            for (int row = 0; row < above_rows; row++) {
                if (kept->above[row] != 0) {
                    light(upper + row * stride, kept->above[row]);
                }
            }
        } else {
            kept->above_rows = 0; /* none of its rows above in this band */
        }
        if (below_worked) {
            kept->below_rows = work_out_rows(&under, eye->step, RAMP_LOWER, flat_to, to, lower,
                                             stride, kept->below);
        } else if (below_kept) {
            for (int row = 0; row < below_rows; row++) {
                if (kept->below[row] != 0) {
                    light(lower + row * stride, kept->below[row]);
                }
            }
        } else {
            kept->below_rows = 0;
        }
        kept->column = k;
    } else {
        under_blur_t under;
        gather(eye, k, &under);
        work_out_rows(&under, eye->step, RAMP_BOTH, from, to, upper, stride, NULL);
        kept->column = NO_COLUMN;
    }
    DRAWN_MARK(EYES_DRAWN_RAMPS);
    uint8_t *flat = pixel + (flat_from - y0) * stride;
    if (column->flat_value == 255) {
        for (int row = flat_from; row < flat_to; row++, flat += stride) {
            *flat = 255;
        }
    } else if (column->flat_value > 0) {
        for (int row = flat_from; row < flat_to; row++, flat += stride) {
            light(flat, column->flat_value);
        }
    }
    DRAWN_MARK(EYES_DRAWN_FLATS);
}

static void draw_eye(const eyes_drawing_t *eye, const eyes_rect_t *band, uint8_t *coverage,
                     int stride)
{
    if (eye->cells <= 0) {
        return;
    }
    const int first_column = eye->x_from - eye->reach;
    const int x0 = higher_int(first_column, band->x);
    const int x1 = lower_int(first_column + eye->cells + 2 * eye->reach, band->x + band->w);
    const int y0 = higher_int(eye->y_from, band->y);
    const int y1 = lower_int(eye->y_to, band->y + band->h);
    if (x0 >= x1 || y0 >= y1) {
        return;
    }
    uint8_t *row_y0 = coverage + (y0 - band->y) * stride; /* the band's first column, row y0 */
    int block_from = x0; /* columns white over every row of the band, filled together */
    kept_rows_t kept = {.column = NO_COLUMN};
    DRAWN_FROM();
    for (int px = x0; px < x1; px++) {
        const int k = px - first_column;
        const eyes_column_t *column = &eye->column[k];
        if (column->flat_value == 255 && column->flat_from <= y0 && column->flat_to >= y1) {
            continue;
        }
        if (px > block_from) {
            fill_block(row_y0 + (block_from - band->x), stride, px - block_from, y1 - y0);
        }
        block_from = px + 1;
        DRAWN_MARK(EYES_DRAWN_BLOCKS);
        draw_column(eye, k, y0, y1, row_y0 + (px - band->x), stride, &kept);
        DRAWN_AGAIN();
    }
    if (x1 > block_from) {
        fill_block(row_y0 + (block_from - band->x), stride, x1 - block_from, y1 - y0);
    }
    DRAWN_MARK(EYES_DRAWN_BLOCKS);
}

bool eyes_raster_clear(const eyes_rect_t *band, uint8_t *coverage, int stride)
{
    if (band->w <= 0 || band->h <= 0 || band->w > EYES_MAX_BAND_WIDTH) {
        return false;
    }
    if (stride == band->w) {
        memset(coverage, 0, (size_t)band->w * (size_t)band->h);
    } else {
        for (int row = 0; row < band->h; row++) {
            memset(coverage + row * stride, 0, (size_t)band->w);
        }
    }
    return true;
}

void eyes_raster_band(const eyes_frame_t *frame, const eyes_rect_t *band, uint8_t *coverage,
                      int stride)
{
    DRAWN_FROM();
    if (!eyes_raster_clear(band, coverage, stride)) {
        return;
    }
    DRAWN_MARK(EYES_DRAWN_CLEAR);
    for (int side = 0; side < EYES_COUNT; side++) {
        draw_eye(&frame->eye[side], band, coverage, stride);
    }
}

/* --- What changed ------------------------------------------------------------------------- */

static float snap(float value, float quantum)
{
    return roundf(value / quantum) * quantum;
}

void eyes_pose_quantize(eyes_pose_t *pose, float quantum_px)
{
    if (!(quantum_px > 0.0f)) {
        return;
    }
    for (int side = 0; side < EYES_COUNT; side++) {
        eyes_shape_t *shape = &pose->eye[side];
        shape->cx = snap(shape->cx, quantum_px);
        shape->cy = snap(shape->cy, quantum_px);
        shape->hw = snap(shape->hw, quantum_px);
        shape->hh = snap(shape->hh, quantum_px);
        shape->radius = snap(shape->radius, quantum_px);
        shape->bend = snap(shape->bend, quantum_px);
        shape->lid_top_arch = snap(shape->lid_top_arch, quantum_px);
        shape->fillet = snap(shape->fillet, quantum_px);
        shape->lid_top = snap(shape->lid_top, LID_QUANTUM);
        shape->lid_bottom = snap(shape->lid_bottom, LID_QUANTUM);
        shape->lid_top_tilt = snap(shape->lid_top_tilt, TILT_QUANTUM);
        shape->lid_bottom_curve = snap(shape->lid_bottom_curve, TILT_QUANTUM);
    }
    pose->softness = snap(pose->softness, SOFTNESS_QUANTUM);
}

static bool same_shape(const eyes_shape_t *a, const eyes_shape_t *b)
{
    return a->cx == b->cx && a->cy == b->cy && a->hw == b->hw && a->hh == b->hh &&
           a->radius == b->radius && a->lid_top == b->lid_top &&
           a->lid_top_tilt == b->lid_top_tilt && a->lid_top_arch == b->lid_top_arch &&
           a->lid_bottom == b->lid_bottom && a->lid_bottom_curve == b->lid_bottom_curve &&
           a->bend == b->bend && a->fillet == b->fillet;
}

/* A shape that lights no pixel has no extent. */
static bool lights_something(const eyes_shape_t *shape)
{
    return shape->hw > 0.0f && shape->hh > 0.0f && shape->lid_top < 1.0f;
}

/** Where across an eye its edges are compared, as shares of its half width from its middle: the
 *  middle (a bend, a lid), half way, and inside the corners (a slant, a rounding). */
static const float k_compared_at[] = {-0.9f, -0.5f, 0.0f, 0.5f, 0.9f};
/** Two poses that differ where the comparison reads nothing are this far apart: a change, small. */
#define UNMEASURED_CHANGE_PX 0.05f

static inline float larger(float a, float b)
{
    return a > b ? a : b;
}

/* How far one eye's edges moved: its two sides, and its upper and lower edges at the same places
 * across it. */
static float shape_change(const eyes_shape_t *before, const eyes_shape_t *after, eyes_side_t side)
{
    const bool lit_before = lights_something(before);
    const bool lit_after = lights_something(after);
    if (!lit_before && !lit_after) {
        return 0.0f;
    }
    if (lit_before != lit_after) {
        const eyes_shape_t *lit = lit_before ? before : after;
        return 2.0f * larger(lit->hw, lit->hh);
    }
    float change = larger(fabsf((before->cx - before->hw) - (after->cx - after->hw)),
                          fabsf((before->cx + before->hw) - (after->cx + after->hw)));
    for (unsigned i = 0; i < sizeof(k_compared_at) / sizeof(k_compared_at[0]); i++) {
        float top_before;
        float bottom_before;
        float top_after;
        float bottom_after;
        const bool was = eyes_shape_column(before, side, before->cx + k_compared_at[i] * before->hw,
                                           &top_before, &bottom_before);
        const bool is = eyes_shape_column(after, side, after->cx + k_compared_at[i] * after->hw,
                                          &top_after, &bottom_after);
        if (was && is) {
            change = larger(change, fabsf(top_before - top_after));
            change = larger(change, fabsf(bottom_before - bottom_after));
        } else if (was) {
            change = larger(change, bottom_before - top_before); /* its light there went out */
        } else if (is) {
            change = larger(change, bottom_after - top_after);
        }
    }
    return change;
}

float eyes_pose_change_px(const eyes_pose_t *presented, const eyes_pose_t *next)
{
    /* The same reading of « drawn alike » as eyes_pose_dirty_rects(): no change here is no
     * rectangle there. */
    const bool softened = presented->softness != next->softness;
    bool differs = false;
    float change = 0.0f;
    for (int side = 0; side < EYES_COUNT; side++) {
        const eyes_shape_t *before = &presented->eye[side];
        const eyes_shape_t *after = &next->eye[side];
        const bool drawn = lights_something(before) || lights_something(after);
        if (!drawn || (!softened && same_shape(before, after))) {
            continue;
        }
        differs = true;
        change = larger(change, shape_change(before, after, (eyes_side_t)side));
    }
    if (!differs) {
        return 0.0f;
    }
    /* A softer edge spreads half its change on each side of the outline. */
    change = larger(change, 0.5f * fabsf(presented->softness - next->softness));
    return larger(change, UNMEASURED_CHANGE_PX);
}

typedef struct {
    float x0;
    float y0;
    float x1;
    float y1;
    bool any;
} extent_t;

/*
 * Where a shape may light a pixel: its box, the reach of its bend, and the blur's: half the
 * softness down a column, and across columns the blur's reach from the column of pixels an end
 * of the eye falls in, which is at most half the softness and one pixel.
 */
static void include(extent_t *extent, const eyes_shape_t *shape, float softness)
{
    if (!lights_something(shape)) {
        return;
    }
    const float soft = 0.5f * clampf(softness >= SOFTNESS_MIN ? softness : SOFTNESS_MIN,
                                     SOFTNESS_MIN, SOFTNESS_MAX);
    const float x0 = shape->cx - shape->hw - soft - 1.0f;
    const float x1 = shape->cx + shape->hw + soft + 1.0f;
    const float y0 = shape->cy - shape->hh - soft + (shape->bend < 0.0f ? shape->bend : 0.0f);
    const float y1 = shape->cy + shape->hh + soft + (shape->bend > 0.0f ? shape->bend : 0.0f);
    if (!extent->any) {
        *extent = (extent_t){x0, y0, x1, y1, true};
        return;
    }
    extent->x0 = x0 < extent->x0 ? x0 : extent->x0;
    extent->y0 = y0 < extent->y0 ? y0 : extent->y0;
    extent->x1 = x1 > extent->x1 ? x1 : extent->x1;
    extent->y1 = y1 > extent->y1 ? y1 : extent->y1;
}

/* The pixels an extent covers: whole ones, then outwards to even coordinates. */
typedef struct {
    int x0;
    int y0;
    int x1;
    int y1;
} pixels_t;

static pixels_t pixels_of(const extent_t *extent)
{
    return (pixels_t){
        .x0 = (int)floorf(extent->x0) & ~1,
        .y0 = (int)floorf(extent->y0) & ~1,
        .x1 = ((int)ceilf(extent->x1) + 1) & ~1,
        .y1 = ((int)ceilf(extent->y1) + 1) & ~1,
    };
}

bool eyes_shape_reaches(const eyes_shape_t *shape, float softness, const eyes_rect_t *band)
{
    extent_t extent = {0};
    include(&extent, shape, softness);
    if (!extent.any) {
        return false;
    }
    const pixels_t lit = pixels_of(&extent);
    return lit.x0 < band->x + band->w && lit.x1 > band->x && lit.y0 < band->y + band->h &&
           lit.y1 > band->y;
}

int eyes_pose_dirty_rects(const eyes_pose_t *presented, const eyes_pose_t *next, int screen_w,
                          int screen_h, eyes_rect_t out[EYES_MAX_DIRTY_RECTS])
{
    int count = 0;
    const bool same_softness = presented->softness == next->softness;
    for (int side = 0; side < EYES_COUNT; side++) {
        const eyes_shape_t *before = &presented->eye[side];
        const eyes_shape_t *after = &next->eye[side];
        if (same_softness && same_shape(before, after)) {
            continue;
        }
        extent_t extent = {0};
        include(&extent, before, presented->softness);
        include(&extent, after, next->softness);
        if (!extent.any) {
            continue;
        }
        /* Inside the screen. */
        const pixels_t lit = pixels_of(&extent);
        const int x0 = clamp_int(lit.x0, 0, screen_w);
        const int y0 = clamp_int(lit.y0, 0, screen_h);
        const int x1 = clamp_int(lit.x1, 0, screen_w);
        const int y1 = clamp_int(lit.y1, 0, screen_h);
        if (x1 > x0 && y1 > y0) {
            out[count++] = (eyes_rect_t){
                .x = (int16_t)x0,
                .y = (int16_t)y0,
                .w = (int16_t)(x1 - x0),
                .h = (int16_t)(y1 - y0),
            };
        }
    }
    return count;
}

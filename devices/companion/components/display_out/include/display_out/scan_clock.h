/*
 * display_out - the panel's scan: where the panel is in redrawing itself, and from when a frame
 * may be sent without being torn.
 *
 * The panel keeps the image in a memory of its own and redraws itself from it some sixty times a
 * second, row after row from the top, whatever is being written there meanwhile. Rows written
 * while that scan crosses them show, for one redraw, the new image on one side of the crossing
 * and the old one on the other: an eye that moved sideways is torn across (the owner saw it on
 * fast sideways motion, 2026-12-22). The panel says when a scan ends: its tearing signal, a short
 * level between two scans. From those instants the row being drawn is known at any time, and a
 * frame's rectangles are sent once the scan has left the lowest of their rows: every row then
 * shows the new image at the same redraw, the next one.
 *
 * The instants come from an interrupt that may be served late, or not at all for a while; each is
 * held to the rhythm of the ones before (one that comes off the beat moves nothing), and the
 * clock runs on by itself between them. A signal that is not a scan's (another rate, no short
 * level, noise) or that stops is not trusted: everything then answers « at once », and a frame
 * goes as it did without the signal.
 *
 * Whole numbers only: the drawing task asks at every band. Portable C: it runs unchanged in the
 * host tests.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    uint32_t period_us;      /**< What a redraw should last: the rate the frames are made at. */
    float period_tolerance;  /**< How far from it a panel's redraw may be and still be one, as a
                                  share of it. */
    float blank_max_share;   /**< The longest the short level between two scans may be, as a
                                  share of a redraw: longer, the signal is not a scan's. */
    int lock_after;          /**< Redraws in a row on the beat before the signal is trusted. */
    int lost_after;          /**< Redraws off the beat, or with no instant at all, after which it
                                  is no longer (32 at the most). */
    uint32_t late_us;        /**< How far from its beat an instant may come and still count. */
    uint32_t steady_us;      /**< How far the redraw's length may move before the one given out
                                  (scan_clock_period_us) follows. */
    int guard_rows;          /**< Rows kept between the scan and the rows a frame writes: what
                                  the instants and the waits are not sure of (the panel's rows
                                  at the most). */
} scan_clock_config_t;

typedef struct {
    scan_clock_config_t cfg;
    int rows;              /**< The panel's rows, drawn one after the other. */
    uint32_t period_min_us; /**< The bounds of a redraw's length, from the configuration. */
    uint32_t period_max_us;
    uint32_t blank_max_q16; /**< The short level's longest share of a redraw, times 65536. */
    /* The signal as it came. */
    bool seen;             /**< An edge has come. */
    bool last_high;        /**< The level after the last edge ... */
    int64_t last_at_us;    /**< ... and when it came. */
    uint32_t held_us[2];   /**< How long the signal last stayed low [0] and high [1]; 0: not
                                known. */
    /* The scan, followed. */
    bool tracking;         /**< A rhythm is being followed. */
    bool locked;           /**< ... and trusted. */
    bool blank_high;       /**< The short level, between two scans, is the high one. */
    bool blank_due;        /**< The last edge was a scan's end on the beat: the next one says
                                how long the time between two scans is. */
    int on_beat;           /**< Redraws in a row on the beat, up to the lock. */
    int off_beat;          /**< Scans' ends in a row off the beat. */
    int64_t end_q8;        /**< The last scan's end, on the beat: microseconds times 256. */
    int32_t period_q8;     /**< A redraw's length, followed: microseconds times 256. */
    uint32_t blank_us;     /**< The time between a scan's end and the next one's first row. */
    uint32_t line_q16;     /**< A row's time: microseconds times 65536. */
    int64_t beat_at_us;    /**< When the last instant on the beat came. */
    uint32_t steady_period_us; /**< The redraw's length given out. */
    int unsteady;          /**< Redraws in a row it has been apart from the one followed. */
    uint32_t scans;        /**< Scans ended since the start. */
} scan_clock_t;

/** @brief Fill a configuration with the values of config/constants.h. */
void scan_clock_config_default(scan_clock_config_t *cfg);

/**
 * @brief Start with nothing known. Settings that make no sense are put right (a rate, a count or
 * a number of rows that is not positive, a share that is not a number, a hold or a guard beyond
 * its bound).
 */
void scan_clock_init(scan_clock_t *clock, const scan_clock_config_t *cfg, int rows);

/**
 * @brief The signal changed level: when, and to which. In the order they came; one that goes
 * back in time is ignored.
 */
void scan_clock_edge(scan_clock_t *clock, int64_t at_us, bool high);

/** @brief Whether the scan is known at an instant: a rhythm trusted, heard not long before. */
bool scan_clock_locked(const scan_clock_t *clock, int64_t now_us);

/**
 * @brief A redraw's length, in microseconds: the panel's once its rhythm is trusted, the
 * configuration's before. Steady: it follows the panel only once the rhythm has stayed more than
 * the configuration's `steady_us` away for half a second (the face is given whole steps of it,
 * cadence.h).
 */
uint32_t scan_clock_period_us(const scan_clock_t *clock);

/** @brief The time between a scan's end and the next one's first row; 0 while nothing is known. */
uint32_t scan_clock_blank_us(const scan_clock_t *clock);

/** @brief The row being drawn at an instant; -1 between two scans, or while nothing is known. */
int scan_clock_row(const scan_clock_t *clock, int64_t at_us);

/**
 * @brief The first instant, from `from_us` on, at which the scan has left a row, the guard
 * included: from when a frame whose last row it is may be sent. `from_us` itself while nothing
 * is known.
 */
int64_t scan_clock_leaves_us(const scan_clock_t *clock, int row, int64_t from_us);

/**
 * @brief The last instant, up to `at_us`, at which the scan left a row, the guard included: when
 * the time a frame may go in opened. The gate itself for a frame that waited for it
 * (scan_clock_gate_us), the scan's leaving before for one that went at once: what the next
 * frame is timed from. `at_us` itself while nothing is known.
 */
int64_t scan_clock_left_us(const scan_clock_t *clock, int row, int64_t at_us);

/** No frame has been sent yet: nothing for the next one to come after (scan_clock_gate_us). */
#define SCAN_CLOCK_NO_FRAME INT32_MIN

/**
 * @brief From when a frame may be sent.
 *
 * At once when the scan has left its last row and its sending fits before the scan is back at
 * its first; else when the scan next leaves its last row: the whole time before it is back. And
 * never for the redraw the last frame was sent for: one sent on top of it before the scan came
 * back would take its place unseen, or leave the panel a mix of the two. Never further than two
 * redraws away, and `now_us` itself while nothing is known. A frame that fits nowhere (as tall
 * as the screen, or too long to send) goes at the start of that time, where it is torn the
 * least.
 *
 * @param top The frame's first row, `bottom` its last; outside the panel, or swapped, they are
 *        put right.
 * @param send_us How long its sending should take.
 * @param after What scan_clock_passes() gave for the last frame sent (its last row, its gate):
 *        this one goes with a later count. SCAN_CLOCK_NO_FRAME: there is none.
 */
int64_t scan_clock_gate_us(const scan_clock_t *clock, int64_t now_us, int top, int bottom,
                           uint32_t send_us, int32_t after);

/**
 * @brief How many scans have drawn a row by an instant. Rows written with the same count show
 * their new image at the same redraw; a rectangle whose rows were written with two is torn. To
 * compare two values of the same clock, for being the same or not: the count wraps as any
 * counter does (after some 420 days of redraws), and only scan_clock_gate_us() says which of two
 * came first. 0 while nothing is known.
 */
int32_t scan_clock_passes(const scan_clock_t *clock, int row, int64_t at_us);

#ifdef __cplusplus
}
#endif

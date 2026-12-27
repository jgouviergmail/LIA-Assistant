/*
 * display_out - the panel's scan (scan_clock.h).
 *
 * The scan's ends are followed as a rhythm: each one that comes on the beat moves the beat by a
 * share of how far it came from it, and the redraw's length by a smaller one (critically damped:
 * a panel whose rate drifts is followed without swinging); between them, and through the ones
 * that are missed or come off the beat, the clock runs on by itself.
 */
#include "display_out/scan_clock.h"

#include <string.h>

#include "constants.h"

/* Microseconds are kept times 256 where they add up redraw after redraw. */
#define Q8 256
/* A row's time is kept times 65536. */
#define Q16 65536

/* An instant on the beat moves the beat by a quarter of how far it came from it, and the
 * redraw's length by a sixty-fourth: the pair that neither swings nor lags. */
#define BEAT_GIVES_WAY 4
#define LENGTH_GIVES_WAY 64
/* The time between two scans follows what is measured by an eighth: a property of the panel,
 * measured against the beat, where an interrupt served late only ever lengthens it. */
#define BLANK_GIVES_WAY 8

/* The redraw's length given out follows the panel's once the two have stayed apart this many
 * redraws in a row: four times what the rhythm takes to settle, so that it moves once, to where
 * the rhythm has settled, and never with the instants' own unsteadiness. */
#define STEADY_AFTER_REDRAWS 32

/* No display redraws itself less than ten times a second, and no rhythm is held longer than this
 * many redraws without an instant: beyond, a setting is not one. The two bound what the clock
 * works out in 32 bits, microseconds times 256 between an instant and the beat: the longest
 * redraw at the far side of the widest tolerance (twice PERIOD_MAX_US), over the hold and the
 * two redraws a row's own time may add. */
#define PERIOD_MAX_US 100000u
#define LOST_AFTER_MAX 32
_Static_assert((int64_t)2 * PERIOD_MAX_US * (LOST_AFTER_MAX + 2) * Q8 < INT32_MAX,
               "an instant held to the end of the widest settings fits the clock's arithmetic");

void scan_clock_config_default(scan_clock_config_t *cfg)
{
    *cfg = (scan_clock_config_t){
        .period_us = 1000000u / DISPLAY_FRAME_RATE_HZ,
        .period_tolerance = DISPLAY_SCAN_PERIOD_TOLERANCE,
        .blank_max_share = DISPLAY_SCAN_BLANK_MAX_SHARE,
        .lock_after = DISPLAY_SCAN_LOCK_AFTER,
        .lost_after = DISPLAY_SCAN_LOST_AFTER,
        .late_us = DISPLAY_SCAN_LATE_US,
        .steady_us = DISPLAY_SCAN_STEADY_US,
        .guard_rows = DISPLAY_SCAN_GUARD_ROWS,
    };
}

void scan_clock_init(scan_clock_t *clock, const scan_clock_config_t *cfg, int rows)
{
    scan_clock_config_t defaults;
    scan_clock_config_default(&defaults);
    memset(clock, 0, sizeof(*clock));
    clock->cfg = *cfg;
    scan_clock_config_t *set = &clock->cfg;
    if (set->period_us == 0u || set->period_us > PERIOD_MAX_US) {
        set->period_us = defaults.period_us;
    }
    if (!(set->period_tolerance > 0.0f && set->period_tolerance < 1.0f)) {
        set->period_tolerance = defaults.period_tolerance;
    }
    if (!(set->blank_max_share > 0.0f && set->blank_max_share <= 0.5f)) {
        set->blank_max_share = defaults.blank_max_share;
    }
    set->lock_after = set->lock_after < 1 ? 1 : set->lock_after;
    set->lost_after = set->lost_after < 1                ? 1
                      : set->lost_after > LOST_AFTER_MAX ? LOST_AFTER_MAX
                                                         : set->lost_after;
    clock->rows = rows < 1 ? 1 : rows;
    set->guard_rows = set->guard_rows < 0             ? 0
                      : set->guard_rows > clock->rows ? clock->rows
                                                      : set->guard_rows;
    const float period_us = (float)set->period_us;
    clock->period_min_us = (uint32_t)(period_us * (1.0f - set->period_tolerance));
    clock->period_max_us = (uint32_t)(period_us * (1.0f + set->period_tolerance));
    clock->blank_max_q16 = (uint32_t)(set->blank_max_share * (float)Q16);
}

/* The largest whole number not above a quotient (C's own rounds towards zero). */
static int32_t floor_div(int32_t value, int32_t by)
{
    const int32_t quotient = value / by;
    return (value % by != 0 && (value < 0) != (by < 0)) ? quotient - 1 : quotient;
}

static uint32_t period_us_of(const scan_clock_t *clock)
{
    return (uint32_t)((clock->period_q8 + Q8 / 2) / Q8);
}

/* Whether a short level this long, in a redraw that long, can be the time between two scans. */
static bool is_a_blank(const scan_clock_t *clock, uint32_t blank_us, uint32_t period_us)
{
    return (uint64_t)blank_us * Q16 <= (uint64_t)period_us * clock->blank_max_q16;
}

/* A row's time, from the redraw's length and the time between two scans. */
static void set_line(scan_clock_t *clock)
{
    const int64_t scan_q8 = (int64_t)clock->period_q8 - (int64_t)clock->blank_us * Q8;
    clock->line_q16 = scan_q8 > 0 ? (uint32_t)((scan_q8 * (Q16 / Q8)) / clock->rows) : 0u;
}

/* How long after a scan's end the next scan gets to a row (one past the last: has drawn them
 * all; before the first: the guard above the panel). */
static int32_t row_offset_us(const scan_clock_t *clock, int row)
{
    return (int32_t)clock->blank_us + (int32_t)(((int64_t)row * (int64_t)clock->line_q16) / Q16);
}

static void forget(scan_clock_t *clock)
{
    clock->tracking = false;
    clock->locked = false;
    clock->blank_due = false;
    clock->on_beat = 0;
    clock->off_beat = 0;
    clock->unsteady = 0;
}

static void on_the_beat(scan_clock_t *clock, int64_t at_us)
{
    clock->off_beat = 0;
    clock->beat_at_us = at_us;
    clock->blank_due = true;
    if (!clock->locked && ++clock->on_beat >= clock->cfg.lock_after) {
        clock->locked = true;
        clock->steady_period_us = period_us_of(clock);
    }
    if (clock->locked) {
        const uint32_t followed_us = period_us_of(clock);
        const uint32_t apart_us = followed_us > clock->steady_period_us
                                      ? followed_us - clock->steady_period_us
                                      : clock->steady_period_us - followed_us;
        if (apart_us <= clock->cfg.steady_us) {
            clock->unsteady = 0;
        } else if (++clock->unsteady >= STEADY_AFTER_REDRAWS) {
            clock->steady_period_us = followed_us;
            clock->unsteady = 0;
        }
    }
}

/* With no rhythm followed: one starts at a scan's end once the two levels before it make a
 * redraw of the panel's rate, one of them short. */
static void acquire(scan_clock_t *clock, int64_t at_us, bool high)
{
    const uint32_t low_us = clock->held_us[0];
    const uint32_t high_us = clock->held_us[1];
    if (low_us == 0u || high_us == 0u || low_us > clock->period_max_us ||
        high_us > clock->period_max_us) {
        return;
    }
    const uint32_t period_us = low_us + high_us;
    const bool blank_high = high_us < low_us;
    const uint32_t blank_us = blank_high ? high_us : low_us;
    if (period_us < clock->period_min_us || period_us > clock->period_max_us ||
        !is_a_blank(clock, blank_us, period_us) || high != blank_high) {
        return;
    }
    clock->tracking = true;
    clock->blank_high = blank_high;
    clock->end_q8 = at_us * Q8;
    clock->period_q8 = (int32_t)(period_us * Q8);
    clock->blank_us = blank_us;
    clock->scans++;
    set_line(clock);
    on_the_beat(clock, at_us);
}

/* A scan ended, by the signal (it went to `high`, the short level): on the beat it moves the
 * clock, off it nothing. */
static void scan_ended(scan_clock_t *clock, int64_t at_us, bool high)
{
    const int64_t since_q8 = at_us * Q8 - clock->end_q8;
    /* The whole number of redraws since the last one on the beat, to the nearest. */
    const int64_t redraws = (since_q8 + clock->period_q8 / 2) / clock->period_q8;
    if (redraws > clock->cfg.lost_after) {
        /* Too long ago for the rhythm to have held: it starts again. */
        forget(clock);
        acquire(clock, at_us, high);
        return;
    }
    const int64_t apart_q8 = since_q8 - redraws * clock->period_q8;
    const int64_t late_q8 = (int64_t)clock->cfg.late_us * Q8;
    /* No redraw away is off the beat too: a bounce as a scan ends, or one that comes before a
     * beat an early end has just pulled a little after itself. */
    if (redraws < 1 || apart_q8 > late_q8 || apart_q8 < -late_q8) {
        clock->blank_due = false;
        clock->off_beat++;
        if (!clock->locked || clock->off_beat >= clock->cfg.lost_after) {
            forget(clock);
            acquire(clock, at_us, high);
        }
        return;
    }
    clock->end_q8 += redraws * clock->period_q8 + apart_q8 / BEAT_GIVES_WAY;
    clock->period_q8 += (int32_t)(apart_q8 / (LENGTH_GIVES_WAY * redraws));
    const uint32_t period_us = period_us_of(clock);
    if (period_us < clock->period_min_us || period_us > clock->period_max_us) {
        forget(clock);
        return;
    }
    clock->scans += (uint32_t)redraws;
    set_line(clock);
    on_the_beat(clock, at_us);
}

/* The next scan started, by the signal: how long after the beat says the time between two. */
static void scan_started(scan_clock_t *clock, int64_t at_us)
{
    if (!clock->blank_due) {
        return; /* its scan's end was not on the beat, or an edge came in between */
    }
    clock->blank_due = false;
    const int64_t blank_us = at_us - clock->end_q8 / Q8;
    if (blank_us <= 0 || blank_us > PERIOD_MAX_US ||
        !is_a_blank(clock, (uint32_t)blank_us, period_us_of(clock))) {
        return;
    }
    /* By a microsecond at least while the two differ: it gets there. */
    const int32_t apart_us = (int32_t)blank_us - (int32_t)clock->blank_us;
    const int32_t least_us = apart_us > 0 ? 1 : apart_us < 0 ? -1 : 0;
    const int32_t step_us = apart_us / BLANK_GIVES_WAY;
    clock->blank_us = (uint32_t)((int32_t)clock->blank_us + (step_us != 0 ? step_us : least_us));
    set_line(clock);
}

void scan_clock_edge(scan_clock_t *clock, int64_t at_us, bool high)
{
    if (clock->seen && at_us <= clock->last_at_us) {
        return;
    }
    if (clock->seen) {
        if (high == clock->last_high) {
            /* An edge between the two was never seen: how long the levels lasted is not known. */
            clock->held_us[0] = 0;
            clock->held_us[1] = 0;
            clock->blank_due = false;
        } else {
            const int64_t held_us = at_us - clock->last_at_us;
            clock->held_us[clock->last_high ? 1 : 0] =
                held_us > (int64_t)UINT32_MAX ? 0u : (uint32_t)held_us;
        }
    }
    clock->seen = true;
    clock->last_high = high;
    clock->last_at_us = at_us;
    if (!clock->tracking) {
        acquire(clock, at_us, high);
    } else if (high == clock->blank_high) {
        scan_ended(clock, at_us, high);
    } else {
        scan_started(clock, at_us);
    }
}

bool scan_clock_locked(const scan_clock_t *clock, int64_t now_us)
{
    /* Within the redraws a rhythm is held without an instant, either side of the last one. */
    const int64_t held_us = (int64_t)clock->cfg.lost_after * (int64_t)period_us_of(clock);
    const int64_t since_us = now_us - clock->beat_at_us;
    return clock->locked && since_us <= held_us && since_us >= -held_us;
}

uint32_t scan_clock_period_us(const scan_clock_t *clock)
{
    return clock->locked ? clock->steady_period_us : clock->cfg.period_us;
}

uint32_t scan_clock_blank_us(const scan_clock_t *clock)
{
    return clock->tracking ? clock->blank_us : 0u;
}

/* An instant against the beat: whole redraws since the last scan's end on the beat (negative
 * before it), and how far into the redraw it is, microseconds times 256. Only while the scan is
 * known there: the instant is then within a few redraws of the beat. */
typedef struct {
    int32_t redraws;
    int32_t into_q8;
} scan_phase_t;

static scan_phase_t phase_of(const scan_clock_t *clock, int64_t since_us)
{
    const int32_t since_q8 = (int32_t)since_us * Q8;
    const int32_t redraws = floor_div(since_q8, clock->period_q8);
    return (scan_phase_t){redraws, since_q8 - redraws * clock->period_q8};
}

static int clamp_row(const scan_clock_t *clock, int row)
{
    return row < 0 ? 0 : row >= clock->rows ? clock->rows - 1 : row;
}

int scan_clock_row(const scan_clock_t *clock, int64_t at_us)
{
    if (!scan_clock_locked(clock, at_us) || clock->line_q16 == 0u) {
        return -1;
    }
    const scan_phase_t phase = phase_of(clock, at_us - clock->end_q8 / Q8);
    const int32_t into_us = phase.into_q8 / Q8;
    if (into_us < (int32_t)clock->blank_us) {
        return -1;
    }
    const uint64_t row = ((uint64_t)(uint32_t)(into_us - (int32_t)clock->blank_us) * Q16) /
                         clock->line_q16;
    return row >= (uint64_t)clock->rows ? -1 : (int)row;
}

/* What whole redraws last, in microseconds: the fraction dropped downwards whatever the sign, so
 * that the instants of a row are the same ones whichever side they are reached from. */
static int64_t redraws_us(const scan_clock_t *clock, int32_t redraws)
{
    const int64_t q8 = (int64_t)redraws * clock->period_q8;
    return q8 >= 0 ? q8 / Q8 : -((-q8 + Q8 - 1) / Q8);
}

/* The first instant from `from_us` on at which the scan is `offset_us` past a scan's end. */
static int64_t next_at_offset(const scan_clock_t *clock, int32_t offset_us, int64_t from_us)
{
    const int64_t first_us = clock->end_q8 / Q8 + offset_us;
    /* The fewest whole redraws that reach `from_us`. */
    const int32_t redraws = -floor_div((int32_t)(first_us - from_us) * Q8, clock->period_q8);
    return first_us + redraws_us(clock, redraws);
}

/* The last such instant up to `at_us`. */
static int64_t last_at_offset(const scan_clock_t *clock, int32_t offset_us, int64_t at_us)
{
    const int64_t first_us = clock->end_q8 / Q8 + offset_us;
    /* The most whole redraws that do not pass `at_us`: their time, its fraction dropped, is at
     * most the time to it. */
    const int32_t redraws =
        floor_div((int32_t)(at_us - first_us + 1) * Q8 - 1, clock->period_q8);
    return first_us + redraws_us(clock, redraws);
}

int64_t scan_clock_leaves_us(const scan_clock_t *clock, int row, int64_t from_us)
{
    if (!scan_clock_locked(clock, from_us)) {
        return from_us;
    }
    const int past = clamp_row(clock, row) + 1 + clock->cfg.guard_rows;
    return next_at_offset(clock, row_offset_us(clock, past), from_us);
}

int64_t scan_clock_left_us(const scan_clock_t *clock, int row, int64_t at_us)
{
    if (!scan_clock_locked(clock, at_us)) {
        return at_us;
    }
    const int past = clamp_row(clock, row) + 1 + clock->cfg.guard_rows;
    return last_at_offset(clock, row_offset_us(clock, past), at_us);
}

int64_t scan_clock_gate_us(const scan_clock_t *clock, int64_t now_us, int top, int bottom,
                           uint32_t send_us, int32_t after)
{
    if (!scan_clock_locked(clock, now_us)) {
        return now_us;
    }
    int first = clamp_row(clock, top);
    int last = clamp_row(clock, bottom);
    if (first > last) {
        const int swapped = first;
        first = last;
        last = swapped;
    }
    /* When the scan next leaves the frame's rows; in that same scan it got to them, the guard
     * above counted, the rows' time earlier: until then the frame may still go. */
    const int64_t leaves_us = scan_clock_leaves_us(clock, last, now_us);
    const int rows = last - first + 1 + 2 * clock->cfg.guard_rows;
    const int64_t back_us = leaves_us - ((int64_t)rows * (int64_t)clock->line_q16) / Q16;
    const int64_t go_us = now_us + (int64_t)send_us <= back_us ? now_us : leaves_us;
    /* Not for the redraw the last frame went for: no scan has drawn these rows since, and the
     * frame waits for the next to have. One passage at the most: a count the clock never gave
     * holds nothing back. The two counts are compared by how far apart they are, as counters
     * that wrap are: after some 420 days of redraws the count starts again from the other end. */
    if (after != SCAN_CLOCK_NO_FRAME) {
        const uint32_t ahead = (uint32_t)scan_clock_passes(clock, last, go_us) - (uint32_t)after;
        if (ahead == 0u || ahead > (uint32_t)INT32_MAX) {
            return scan_clock_leaves_us(clock, last, go_us + 1);
        }
    }
    return go_us;
}

int32_t scan_clock_passes(const scan_clock_t *clock, int row, int64_t at_us)
{
    if (!scan_clock_locked(clock, at_us)) {
        return 0;
    }
    /* The scan after the last end on the beat has drawn the row once it is one row further.
     * Counted as a counter that wraps: only how far two counts are apart is ever read. */
    const int64_t drawn_us = clock->end_q8 / Q8 + row_offset_us(clock, clamp_row(clock, row) + 1);
    const uint32_t redraws = (uint32_t)phase_of(clock, at_us - drawn_us).redraws;
    return (int32_t)(clock->scans + redraws + 1u);
}

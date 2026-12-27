/* sources: components/display_out/src components/eyes_core/src components/texts/src */
/* The panel's scan: where it is, and from when a frame may be sent without being torn. */
#include "display_out/scan_clock.h"

#include <math.h>
#include <stdlib.h>

#include "constants.h"
#include "test.h"

/* A panel a little off the frames' sixty a second, as a real one is: its redraw, the time between
 * a scan's end and the next one's first row, and which level that time is. */
typedef struct {
    double period_us;
    double blank_us;
    bool blank_high;
} panel_t;

/* Doubles by their type: the build reads a constant with a point as a float. */
#define PERIOD_US ((double)16600)
#define BLANK_US ((double)900)
#define ORIGIN_US 5000000LL

static const panel_t k_panel = {PERIOD_US, BLANK_US, true};

static scan_clock_config_t s_cfg;
static scan_clock_t s_clock;
static int s_rows = 448;
static int s_fed; /* redraws whose edges were given: the next one's number */

static void start(void)
{
    scan_clock_config_default(&s_cfg);
    scan_clock_init(&s_clock, &s_cfg, s_rows);
    s_fed = 0;
}

/* When the scan numbered `cycle` ends. */
static int64_t scan_end(const panel_t *panel, int cycle)
{
    return ORIGIN_US + (int64_t)llround(cycle * panel->period_us);
}

/* When the scan that follows that end is `row` rows down the panel (200.5: half way through
 * row 200). */
static int64_t row_time(const panel_t *panel, int cycle, double row)
{
    const double line_us = (panel->period_us - panel->blank_us) / s_rows;
    return ORIGIN_US + (int64_t)llround(cycle * panel->period_us + panel->blank_us + row * line_us);
}

/* When that scan has left a row, the guard included: from when a frame ending there may go. */
static int64_t left_time(const panel_t *panel, int cycle, int row)
{
    return row_time(panel, cycle, row + 1 + s_cfg.guard_rows);
}

/* The two edges of a redraw: its scan's end, then the next scan's start. */
static void redraw(const panel_t *panel, int cycle)
{
    const int64_t end_us = scan_end(panel, cycle);
    scan_clock_edge(&s_clock, end_us, panel->blank_high);
    scan_clock_edge(&s_clock, end_us + (int64_t)llround(panel->blank_us), !panel->blank_high);
}

/* The redraws up to `to` (excluded), from the first not given yet. */
static void redraws_to(const panel_t *panel, int to)
{
    for (; s_fed < to; s_fed++) {
        redraw(panel, s_fed);
    }
}

/* A clock that trusts the panel, with a few redraws more; returns the number of the last scan's
 * end it was given. */
static int start_trusted(const panel_t *panel)
{
    start();
    redraws_to(panel, s_cfg.lock_after + 5);
    return s_fed - 1;
}

static bool near(int64_t value, int64_t wanted, int64_t within)
{
    return value - wanted <= within && wanted - value <= within;
}

/* From when a frame may go, none having been sent before it. */
static int64_t first_gate_us(int64_t now_us, int top, int bottom, uint32_t send_us)
{
    return scan_clock_gate_us(&s_clock, now_us, top, bottom, send_us, SCAN_CLOCK_NO_FRAME);
}

static void before_any_signal_nothing_is_known(void)
{
    start();
    const int64_t now = ORIGIN_US;
    CHECK(!scan_clock_locked(&s_clock, now));
    CHECK(scan_clock_row(&s_clock, now) == -1);
    CHECK(first_gate_us(now, 130, 330, 5000) == now);
    CHECK(scan_clock_leaves_us(&s_clock, 330, now) == now);
    CHECK(scan_clock_passes(&s_clock, 130, now) == 0);
    CHECK(scan_clock_period_us(&s_clock) == 1000000u / DISPLAY_FRAME_RATE_HZ);
    CHECK(scan_clock_blank_us(&s_clock) == 0);
}

/* The first redraw that can be measured counts as the first on the beat. */
static void it_trusts_a_steady_signal_after_enough_redraws(void)
{
    start();
    redraws_to(&k_panel, s_cfg.lock_after);
    CHECK(!scan_clock_locked(&s_clock, scan_end(&k_panel, s_fed - 1) + 100));
    redraws_to(&k_panel, s_cfg.lock_after + 1);
    CHECK(scan_clock_locked(&s_clock, scan_end(&k_panel, s_fed - 1) + 100));
    CHECK(near(scan_clock_period_us(&s_clock), (int64_t)PERIOD_US, 1));
    CHECK(near(scan_clock_blank_us(&s_clock), (int64_t)BLANK_US, 1));
}

static void rows_are_the_panel_s(const panel_t *panel, int cycle)
{
    CHECK(scan_clock_row(&s_clock, row_time(panel, cycle, 0.5)) == 0);
    CHECK(scan_clock_row(&s_clock, row_time(panel, cycle, 224.5)) == 224);
    CHECK(scan_clock_row(&s_clock, row_time(panel, cycle, s_rows - 0.5)) == s_rows - 1);
    /* Between two scans: none. */
    CHECK(scan_clock_row(&s_clock, scan_end(panel, cycle) + (int64_t)(panel->blank_us / 2)) == -1);
}

static void it_knows_the_row_being_drawn(void)
{
    const int last = start_trusted(&k_panel);
    rows_are_the_panel_s(&k_panel, last);
    /* And in the redraws to come, with nothing more heard: it runs on by itself. */
    rows_are_the_panel_s(&k_panel, last + 3);
    /* The row before an instant given too, and the scans before. */
    rows_are_the_panel_s(&k_panel, last - 2);
}

static void a_panel_of_other_rows_is_followed_the_same(void)
{
    s_rows = 466;
    const int last = start_trusted(&k_panel);
    rows_are_the_panel_s(&k_panel, last);
    CHECK(scan_clock_row(&s_clock, row_time(&k_panel, last, 465.5)) == 465);
    s_rows = 448;
}

static void the_signal_s_polarity_does_not_matter(void)
{
    const panel_t low = {PERIOD_US, BLANK_US, false};
    const int last = start_trusted(&low);
    CHECK(scan_clock_locked(&s_clock, scan_end(&low, last) + 100));
    rows_are_the_panel_s(&low, last);
    CHECK(near(scan_clock_blank_us(&s_clock), (int64_t)BLANK_US, 1));
}

/* An interrupt served late stamps its instant late: within the beat's width it moves the clock a
 * little, further it moves nothing. */
static void an_instant_served_late_hardly_moves_it(void)
{
    int last = start_trusted(&k_panel);
    const int late = ++last;
    scan_clock_edge(&s_clock, scan_end(&k_panel, late) + 300, true);
    scan_clock_edge(&s_clock, scan_end(&k_panel, late) + (int64_t)BLANK_US, false);
    s_fed = late + 1;
    /* 300 µs are eight rows and a half: the clock gave way by a third of it at the most. */
    const int row = scan_clock_row(&s_clock, row_time(&k_panel, late, 200.5));
    CHECK(row >= 197 && row < 200);
    CHECK(scan_clock_locked(&s_clock, scan_end(&k_panel, late) + 1000));
    /* The redraws that follow, on time, bring it back, the time between two scans with it. */
    redraws_to(&k_panel, late + 60);
    rows_are_the_panel_s(&k_panel, s_fed - 1);
    CHECK(near(scan_clock_blank_us(&s_clock), (int64_t)BLANK_US, 1));
}

static void an_instant_off_the_beat_moves_nothing(void)
{
    int last = start_trusted(&k_panel);
    const uint32_t period_before = scan_clock_period_us(&s_clock);
    /* Three milliseconds late, as if the whole short level had been: nothing a scan does. */
    const int late = ++last;
    scan_clock_edge(&s_clock, scan_end(&k_panel, late) + 3000, true);
    scan_clock_edge(&s_clock, scan_end(&k_panel, late) + 3000 + (int64_t)BLANK_US, false);
    s_fed = late + 1;
    CHECK(scan_clock_locked(&s_clock, scan_end(&k_panel, late) + 4000));
    rows_are_the_panel_s(&k_panel, late);
    CHECK(scan_clock_period_us(&s_clock) == period_before);
    /* Just past the beat's width as well, and just within it is taken. */
    const int past = late + 1;
    scan_clock_edge(&s_clock, scan_end(&k_panel, past) + (int64_t)s_cfg.late_us + 2, true);
    scan_clock_edge(&s_clock, scan_end(&k_panel, past) + (int64_t)BLANK_US, false);
    rows_are_the_panel_s(&k_panel, past);
    const int within = past + 1;
    scan_clock_edge(&s_clock, scan_end(&k_panel, within) + (int64_t)s_cfg.late_us - 2, true);
    scan_clock_edge(&s_clock, scan_end(&k_panel, within) + (int64_t)BLANK_US, false);
    CHECK(scan_clock_row(&s_clock, row_time(&k_panel, within, 200.5)) < 200);
}

/* Nothing a scan does comes before its beat either. */
static void an_instant_long_before_its_beat_moves_nothing(void)
{
    const int last = start_trusted(&k_panel);
    const int64_t next_us = scan_end(&k_panel, last + 1);
    scan_clock_edge(&s_clock, next_us - 3000, true);
    scan_clock_edge(&s_clock, next_us - 2700, false);
    CHECK(scan_clock_locked(&s_clock, next_us - 2000));
    rows_are_the_panel_s(&k_panel, last);
    s_fed = last + 1;
    redraws_to(&k_panel, last + 4);
    rows_are_the_panel_s(&k_panel, s_fed - 1);
    CHECK(near(scan_clock_blank_us(&s_clock), (int64_t)BLANK_US, 1));
}

/* A line that bounces as a scan ends gives a second « end » a moment after the first, within the
 * beat's width: no redraw has gone by, and it is not one. */
static void a_bounce_as_a_scan_ends_is_not_a_second_end(void)
{
    int last = start_trusted(&k_panel);
    const int cycle = ++last;
    const int64_t end_us = scan_end(&k_panel, cycle);
    scan_clock_edge(&s_clock, end_us, true);
    scan_clock_edge(&s_clock, end_us + 150, false);
    scan_clock_edge(&s_clock, end_us + 300, true);
    scan_clock_edge(&s_clock, end_us + (int64_t)BLANK_US, false);
    s_fed = cycle + 1;
    CHECK(scan_clock_locked(&s_clock, end_us + 1000));
    CHECK(scan_clock_period_us(&s_clock) == (uint32_t)PERIOD_US);
    /* The beat has not moved; the time between two scans took an eighth of the bounce (the
     * first way out of the short level is read as its end) and gets back with the redraws. */
    const int row = scan_clock_row(&s_clock, row_time(&k_panel, cycle, 224.5));
    CHECK(row >= 222 && row <= 227);
    redraws_to(&k_panel, cycle + 120);
    rows_are_the_panel_s(&k_panel, s_fed - 1);
    CHECK(near(scan_clock_blank_us(&s_clock), (int64_t)BLANK_US, 1));
}

/* An end served early pulls the beat to a little after it. A bounce that looks like a second end
 * just behind it then comes BEFORE the beat: off the beat, as any instant that is no redraw away,
 * and a rhythm that was trusted is kept (it was let go at once: some nine redraws of frames sent
 * as they came, until it was found again). */
static void a_bounce_behind_an_early_end_does_not_lose_the_rhythm(void)
{
    int last = start_trusted(&k_panel);
    const int cycle = ++last;
    const int64_t early_us = scan_end(&k_panel, cycle) - 300; /* early, and still on the beat */
    scan_clock_edge(&s_clock, early_us, true);
    scan_clock_edge(&s_clock, early_us + 60, false);
    scan_clock_edge(&s_clock, early_us + 120, true);
    scan_clock_edge(&s_clock, scan_end(&k_panel, cycle) + (int64_t)BLANK_US, false);
    s_fed = cycle + 1;
    CHECK(scan_clock_locked(&s_clock, early_us + 2000));
    redraws_to(&k_panel, cycle + 120);
    CHECK(scan_clock_locked(&s_clock, scan_end(&k_panel, s_fed - 1) + 100));
    rows_are_the_panel_s(&k_panel, s_fed - 1);
}

/* A pulse of the line while a scan runs is neither a scan's end nor the start of one. */
static void a_pulse_during_a_scan_changes_nothing(void)
{
    int last = start_trusted(&k_panel);
    const int cycle = ++last;
    const int64_t end_us = scan_end(&k_panel, cycle);
    scan_clock_edge(&s_clock, end_us, true);
    scan_clock_edge(&s_clock, end_us + (int64_t)BLANK_US, false);
    scan_clock_edge(&s_clock, end_us + 1500, true);
    scan_clock_edge(&s_clock, end_us + 2000, false);
    s_fed = cycle + 1;
    CHECK(scan_clock_locked(&s_clock, end_us + 2100));
    CHECK(near(scan_clock_blank_us(&s_clock), (int64_t)BLANK_US, 1));
    rows_are_the_panel_s(&k_panel, cycle);
    redraws_to(&k_panel, cycle + 4);
    rows_are_the_panel_s(&k_panel, s_fed - 1);
    CHECK(scan_clock_period_us(&s_clock) == (uint32_t)PERIOD_US);
}

/* Two interrupts that waited together come as one: the level the signal ended at, a second time
 * in a row. */
static void an_edge_that_was_never_seen_changes_nothing(void)
{
    int last = start_trusted(&k_panel);
    const int merged = ++last;
    scan_clock_edge(&s_clock, scan_end(&k_panel, merged) + 2500, false);
    s_fed = merged + 1;
    rows_are_the_panel_s(&k_panel, merged);
    redraws_to(&k_panel, merged + 4);
    CHECK(scan_clock_locked(&s_clock, scan_end(&k_panel, s_fed - 1) + 100));
    rows_are_the_panel_s(&k_panel, s_fed - 1);
    CHECK(near(scan_clock_blank_us(&s_clock), (int64_t)BLANK_US, 1));
}

static void an_edge_that_goes_back_in_time_is_ignored(void)
{
    const int last = start_trusted(&k_panel);
    scan_clock_edge(&s_clock, scan_end(&k_panel, last) - 5000, true);
    scan_clock_edge(&s_clock, scan_end(&k_panel, last) - 4000, false);
    rows_are_the_panel_s(&k_panel, last);
    redraws_to(&k_panel, last + 4);
    rows_are_the_panel_s(&k_panel, s_fed - 1);
    /* While the rhythm is still being found as well: how long the levels lasted stays the
     * signal's own, and the panel is trusted after as many redraws as without those edges. */
    start();
    redraw(&k_panel, 0);
    scan_clock_edge(&s_clock, scan_end(&k_panel, 0) - 5000, true);
    scan_clock_edge(&s_clock, scan_end(&k_panel, 0) - 4000, false);
    s_fed = 1;
    redraws_to(&k_panel, s_cfg.lock_after);
    CHECK(!scan_clock_locked(&s_clock, scan_end(&k_panel, s_fed - 1) + 100));
    redraws_to(&k_panel, s_cfg.lock_after + 1);
    CHECK(scan_clock_locked(&s_clock, scan_end(&k_panel, s_fed - 1) + 100));
    rows_are_the_panel_s(&k_panel, s_fed - 1);
}

static void it_follows_a_panel_a_little_off_its_rate(void)
{
    const double periods_us[] = {16529.3, 16807.6, 16666.67, 15100.0, 18300.0};
    for (unsigned i = 0; i < sizeof(periods_us) / sizeof(periods_us[0]); i++) {
        const panel_t panel = {periods_us[i], 700.0, true};
        start();
        redraws_to(&panel, 400);
        const int last = s_fed - 1;
        CHECK(scan_clock_locked(&s_clock, scan_end(&panel, last) + 100));
        CHECK(near(scan_clock_period_us(&s_clock), (int64_t)llround(periods_us[i]), 1));
        rows_are_the_panel_s(&panel, last);
        /* Two redraws on with nothing heard, it is still the panel's row. */
        rows_are_the_panel_s(&panel, last + 2);
    }
}

/* The drawing task takes the instants once a frame; a long frame, or an interrupt's room that
 * ran out, loses some. */
static void redraws_whose_instants_were_lost_change_nothing(void)
{
    const int last = start_trusted(&k_panel);
    const int32_t drawn = scan_clock_passes(&s_clock, 100, row_time(&k_panel, last, 150.5));
    s_fed = last + 4; /* three redraws never heard */
    redraws_to(&k_panel, last + 7);
    CHECK(scan_clock_locked(&s_clock, scan_end(&k_panel, s_fed - 1) + 100));
    rows_are_the_panel_s(&k_panel, s_fed - 1);
    CHECK(scan_clock_period_us(&s_clock) == (uint32_t)PERIOD_US);
    /* The scans not heard were scans all the same: each drew the row once. */
    CHECK(scan_clock_passes(&s_clock, 100, row_time(&k_panel, last + 6, 150.5)) == drawn + 6);
}

static void a_signal_that_stops_is_no_longer_trusted(void)
{
    const int last = start_trusted(&k_panel);
    const int64_t heard = scan_end(&k_panel, last);
    const int64_t silence = (int64_t)s_cfg.lost_after * (int64_t)PERIOD_US;
    CHECK(scan_clock_locked(&s_clock, heard + silence - 200));
    CHECK(!scan_clock_locked(&s_clock, heard + silence + 200));
    /* As far before the last instant heard, and no further: the scan is not known there. */
    CHECK(scan_clock_locked(&s_clock, heard - silence + 200));
    CHECK(!scan_clock_locked(&s_clock, heard - silence - 200));
    CHECK(scan_clock_row(&s_clock, heard - silence - 200) == -1);
    /* Everything then answers « at once »: a frame goes as it did without the signal. */
    const int64_t now = heard + silence + 5000;
    CHECK(first_gate_us(now, 130, 330, 5000) == now);
    CHECK(scan_clock_leaves_us(&s_clock, 330, now) == now);
    CHECK(scan_clock_row(&s_clock, now) == -1);
    CHECK(scan_clock_passes(&s_clock, 130, now) == 0);
}

static void it_comes_back_once_the_signal_does(void)
{
    const int last = start_trusted(&k_panel);
    s_fed = last + 200; /* three seconds of nothing */
    const int back = s_fed;
    redraws_to(&k_panel, back + s_cfg.lock_after + 2);
    CHECK(scan_clock_locked(&s_clock, scan_end(&k_panel, s_fed - 1) + 100));
    rows_are_the_panel_s(&k_panel, s_fed - 1);
}

/* A panel that was restarted scans at instants of its own: the old rhythm is let go at once, and
 * the new one trusted as fast as the first was. */
static void a_panel_that_comes_back_at_other_instants_is_followed_anew(void)
{
    const int last = start_trusted(&k_panel);
    const int64_t shift_us = 5000;
    const int back = last + 200;
    int cycle = back;
    for (; cycle < back + s_cfg.lock_after + 2; cycle++) {
        const int64_t end_us = scan_end(&k_panel, cycle) + shift_us;
        scan_clock_edge(&s_clock, end_us, true);
        scan_clock_edge(&s_clock, end_us + (int64_t)BLANK_US, false);
    }
    CHECK(scan_clock_locked(&s_clock, scan_end(&k_panel, cycle - 1) + shift_us + 100));
    CHECK(scan_clock_row(&s_clock, row_time(&k_panel, cycle - 1, 224.5) + shift_us) == 224);
    CHECK(scan_clock_row(&s_clock, row_time(&k_panel, cycle - 1, 0.5) + shift_us) == 0);
}

/* A rhythm that slides out of a panel's rate, redraw after redraw, is no longer one. */
static void a_rhythm_that_drifts_out_of_a_panel_s_rate_is_let_go(void)
{
    start();
    int64_t end_us = ORIGIN_US;
    int64_t period_us = (int64_t)PERIOD_US;
    bool trusted_on_the_way = false;
    for (int cycle = 0; cycle < 700; cycle++) {
        scan_clock_edge(&s_clock, end_us, true);
        scan_clock_edge(&s_clock, end_us + (int64_t)BLANK_US, false);
        trusted_on_the_way = trusted_on_the_way || scan_clock_locked(&s_clock, end_us + 100);
        end_us += period_us;
        period_us += 3; /* a panel's redraw does not grow by a tenth in ten seconds */
    }
    CHECK(trusted_on_the_way);
    CHECK(period_us > (int64_t)s_clock.period_max_us + 200);
    CHECK(!scan_clock_locked(&s_clock, end_us - period_us + 100));
}

static bool ever_trusted(const panel_t *panel, int redraws)
{
    start();
    for (; s_fed < redraws; s_fed++) {
        redraw(panel, s_fed);
        if (scan_clock_locked(&s_clock, scan_end(panel, s_fed) + 100)) {
            return true;
        }
    }
    return false;
}

static void a_signal_at_another_rate_is_not_a_scan_s(void)
{
    const double nominal_us = (double)1000000 / DISPLAY_FRAME_RATE_HZ;
    const double tolerance_us = nominal_us * (double)DISPLAY_SCAN_PERIOD_TOLERANCE;
    const panel_t twice = {nominal_us / 2, 500.0, true};
    const panel_t half = {nominal_us * 2, 900.0, true};
    const panel_t too_fast = {nominal_us - tolerance_us - 20, 900.0, true};
    const panel_t too_slow = {nominal_us + tolerance_us + 20, 900.0, true};
    const panel_t fast = {nominal_us - tolerance_us + 20, 900.0, true};
    const panel_t slow = {nominal_us + tolerance_us - 20, 900.0, true};
    CHECK(!ever_trusted(&twice, 200));
    CHECK(!ever_trusted(&half, 200));
    CHECK(!ever_trusted(&too_fast, 200));
    CHECK(!ever_trusted(&too_slow, 200));
    CHECK(ever_trusted(&fast, 200));
    CHECK(ever_trusted(&slow, 200));
}

static void a_signal_with_no_short_level_is_not_a_scan_s(void)
{
    const double longest_us = PERIOD_US * (double)DISPLAY_SCAN_BLANK_MAX_SHARE;
    const panel_t square = {PERIOD_US, PERIOD_US / 2, true};
    const panel_t too_long = {PERIOD_US, longest_us + 20, true};
    const panel_t long_enough = {PERIOD_US, longest_us - 20, true};
    CHECK(!ever_trusted(&square, 200));
    CHECK(!ever_trusted(&too_long, 200));
    CHECK(ever_trusted(&long_enough, 200));
}

static void noise_is_not_a_scan(void)
{
    /* A line left to itself: edges at any time, none sixty times a second. */
    static const int gaps_us[] = {1300, 7900, 400, 22100, 3300, 16600, 950, 12000, 60, 31000, 5200};
    start();
    int64_t at_us = ORIGIN_US;
    bool high = false;
    for (int i = 0; i < 2000; i++) {
        at_us += gaps_us[i % (int)(sizeof(gaps_us) / sizeof(gaps_us[0]))];
        high = !high;
        scan_clock_edge(&s_clock, at_us, high);
        CHECK(!scan_clock_locked(&s_clock, at_us + 10));
    }
}

static void a_frame_waits_for_the_scan_to_leave_its_last_row(void)
{
    const int last = start_trusted(&k_panel);
    /* The scan is in the frame's rows. */
    int64_t now = row_time(&k_panel, last, 200.5);
    CHECK(near(first_gate_us(now, 130, 330, 5000), left_time(&k_panel, last, 330), 2));
    /* Or about to be: the sending would not be done before it gets there. */
    now = row_time(&k_panel, last, 100.5);
    CHECK(near(first_gate_us(now, 130, 330, 5000), left_time(&k_panel, last, 330), 2));
    /* Or within the guard past its last row. */
    now = row_time(&k_panel, last, 331.0 + s_cfg.guard_rows - 3.0);
    CHECK(near(first_gate_us(now, 130, 330, 5000), left_time(&k_panel, last, 330), 2));
    CHECK(near(scan_clock_leaves_us(&s_clock, 330, now), left_time(&k_panel, last, 330), 2));
}

static void a_frame_goes_at_once_only_with_the_time_to_send_it(void)
{
    const int last = start_trusted(&k_panel);
    /* The scan has left the frame's rows: it is back at them, the guard counted, in `room`. */
    const int64_t now = row_time(&k_panel, last, 400.5);
    const int64_t room = row_time(&k_panel, last + 1, 130.0 - s_cfg.guard_rows) - now;
    CHECK(first_gate_us(now, 130, 330, (uint32_t)room - 3) == now);
    CHECK(near(first_gate_us(now, 130, 330, (uint32_t)room + 3),
               left_time(&k_panel, last + 1, 330), 2));
    /* Between two scans as well. */
    const int64_t between = scan_end(&k_panel, last + 1) + 300;
    CHECK(first_gate_us(between, 130, 330, 4000) == between);
    CHECK(near(first_gate_us(between, 130, 330, 5000),
               left_time(&k_panel, last + 1, 330), 2));
    /* And at the very instant the scan has left: nothing to wait for. */
    const int64_t left = scan_clock_leaves_us(&s_clock, 330, row_time(&k_panel, last + 1, 200.5));
    CHECK(first_gate_us(left, 130, 330, 5000) == left);
    CHECK(scan_clock_leaves_us(&s_clock, 330, left) == left);
}

/* What the next frame is timed from: when the time this one went in opened. */
static void the_scan_last_left_a_row_at_an_instant_or_before(void)
{
    const double periods_us[] = {16600.0, 16946.7, 16529.3};
    for (unsigned i = 0; i < sizeof(periods_us) / sizeof(periods_us[0]); i++) {
        const panel_t panel = {periods_us[i], 620.0, true};
        start();
        redraws_to(&panel, 300);
        const int last = s_fed - 1;
        const int64_t in_the_rows = row_time(&panel, last, 200.5);
        const int64_t leaves = scan_clock_leaves_us(&s_clock, 330, in_the_rows);
        CHECK(near(leaves, left_time(&panel, last, 330), 2));
        /* At that very instant, and any time until the scan leaves the row again. */
        CHECK(scan_clock_left_us(&s_clock, 330, leaves) == leaves);
        CHECK(scan_clock_left_us(&s_clock, 330, leaves + 1) == leaves);
        CHECK(scan_clock_left_us(&s_clock, 330, leaves + 9000) == leaves);
        const int64_t again = scan_clock_leaves_us(&s_clock, 330, leaves + 1);
        CHECK(near(again - leaves, (int64_t)llround(periods_us[i]), 1));
        CHECK(scan_clock_left_us(&s_clock, 330, again - 1) == leaves);
        CHECK(scan_clock_left_us(&s_clock, 330, again) == again);
        /* A hair before it, the one of the redraw before. */
        const int64_t before = scan_clock_left_us(&s_clock, 330, leaves - 1);
        CHECK(near(leaves - before, (int64_t)llround(periods_us[i]), 1));
        CHECK(scan_clock_leaves_us(&s_clock, 330, before) == before);
        /* The gate of a frame that waited is that instant; one that went at once went in the
         * time the scan's leaving before had opened. */
        CHECK(scan_clock_left_us(&s_clock, 330,
                                 first_gate_us(in_the_rows, 130, 330, 5000)) ==
              leaves);
        const int64_t late = row_time(&panel, last, 420.5);
        CHECK(first_gate_us(late, 130, 330, 4000) == late);
        CHECK(scan_clock_left_us(&s_clock, 330, late) == leaves);
        /* Rows off the panel are put right as everywhere. */
        CHECK(scan_clock_left_us(&s_clock, 9999, late) ==
              scan_clock_left_us(&s_clock, s_rows - 1, late));
        CHECK(scan_clock_left_us(&s_clock, -3, late) == scan_clock_left_us(&s_clock, 0, late));
    }
    /* While nothing is known: the instant itself. */
    start();
    CHECK(scan_clock_left_us(&s_clock, 330, ORIGIN_US) == ORIGIN_US);
}

/* A small frame ready while the scan is still away would fit at once, on top of the frame just
 * sent: it waits for the scan to have shown that one. */
static void two_frames_are_never_sent_for_the_same_redraw(void)
{
    const int last = start_trusted(&k_panel);
    const int64_t first = first_gate_us(row_time(&k_panel, last, 200.5), 130, 330,
                                             5000);
    const int32_t went = scan_clock_passes(&s_clock, 330, first);
    /* Three milliseconds on, a few rows of it again: the scan is not back before long. */
    const int64_t soon = first + 3000;
    CHECK(first_gate_us(soon, 300, 330, 800) == soon);
    const int64_t second = scan_clock_gate_us(&s_clock, soon, 300, 330, 800, went);
    CHECK(near(second, left_time(&k_panel, last + 1, 330), 2));
    CHECK(scan_clock_passes(&s_clock, 330, second) == went + 1);
    /* Rows elsewhere on the panel are held to the same: the scan that shows the first frame has
     * not drawn them either. */
    const int64_t dot = scan_clock_gate_us(&s_clock, soon, 30, 46, 800, went);
    CHECK(near(dot, left_time(&k_panel, last + 1, 46), 2));
    CHECK(scan_clock_passes(&s_clock, 46, dot) == went + 1);
    /* Once the scan has passed, a frame goes at once again; and one that already waits for the
     * scan's next passage waits no longer for it. */
    const int64_t later = second + 3000;
    CHECK(scan_clock_gate_us(&s_clock, later, 300, 330, 800, went) == later);
    const int64_t in_the_rows = row_time(&k_panel, last + 1, 200.5);
    CHECK(scan_clock_gate_us(&s_clock, in_the_rows, 130, 330, 5000, went) ==
          first_gate_us(in_the_rows, 130, 330, 5000));
    /* A count that is not this clock's (far ahead of its scans) holds a frame back one passage
     * of the scan, no more. */
    const int64_t gate = scan_clock_gate_us(&s_clock, soon, 300, 330, 800, went + 1000);
    CHECK(gate >= soon && gate - soon <= 2 * (int64_t)PERIOD_US + 1);
    const int64_t held = scan_clock_gate_us(&s_clock, in_the_rows, 130, 330, 5000, went + 1000);
    CHECK(near(held - first_gate_us(in_the_rows, 130, 330, 5000), (int64_t)PERIOD_US, 1));
}

static void the_wait_is_never_longer_than_a_redraw(void)
{
    const int last = start_trusted(&k_panel);
    static const int extents[][2] = {{0, 447}, {130, 330}, {0, 40}, {400, 447}, {200, 200}};
    static const uint32_t sends_us[] = {0, 5000, 20000};
    for (int64_t now = scan_end(&k_panel, last); now < scan_end(&k_panel, last + 2); now += 137) {
        for (unsigned e = 0; e < sizeof(extents) / sizeof(extents[0]); e++) {
            for (unsigned s = 0; s < sizeof(sends_us) / sizeof(sends_us[0]); s++) {
                const int64_t gate = first_gate_us(now, extents[e][0],
                                                        extents[e][1], sends_us[s]);
                CHECK(gate >= now && gate - now <= (int64_t)PERIOD_US + 1);
            }
        }
    }
}

/* Whether rows written from `from_us`, top to bottom at a steady pace over `send_us`, were all
 * written between the same two scans. */
static bool written_whole(int top, int bottom, int64_t from_us, int64_t send_us)
{
    const int32_t first = scan_clock_passes(&s_clock, top, from_us);
    for (int row = top; row <= bottom; row++) {
        const int64_t at_us = from_us + send_us * (row - top) / (bottom - top + 1);
        if (scan_clock_passes(&s_clock, row, at_us) != first) {
            return false;
        }
    }
    return true;
}

/* What the gate is for: sent from it, a frame is whole wherever the scan was; sent as it comes,
 * it is torn whenever the scan is in its rows. */
static void a_frame_sent_from_its_gate_is_whole(void)
{
    const int last = start_trusted(&k_panel);
    int torn_without = 0;
    int frames = 0;
    for (int64_t now = scan_end(&k_panel, last); now < scan_end(&k_panel, last + 1); now += 211) {
        const int64_t gate = first_gate_us(now, 130, 330, 5000);
        CHECK(written_whole(130, 330, gate, 5000));
        torn_without += written_whole(130, 330, now, 5000) ? 0 : 1;
        frames++;
    }
    /* Torn when the scan is in the rows' upper part as the sending starts, where the sending,
     * faster, overtakes it: an eighth of a redraw here. */
    CHECK(torn_without * 100 > frames * 8);
    CHECK(torn_without * 100 < frames * 20);
}

static void a_frame_as_tall_as_the_screen_goes_when_a_scan_ends(void)
{
    const int last = start_trusted(&k_panel);
    const int64_t now = row_time(&k_panel, last, 200.5);
    const int64_t gate = first_gate_us(now, 0, s_rows - 1, 5000);
    CHECK(near(gate, left_time(&k_panel, last, s_rows - 1), 2));
    CHECK(scan_clock_row(&s_clock, gate) == -1);
}

static void an_extent_that_makes_no_sense_is_put_right(void)
{
    const int last = start_trusted(&k_panel);
    const int64_t now = row_time(&k_panel, last, 200.5);
    const int64_t gate = first_gate_us(now, 130, 330, 5000);
    CHECK(first_gate_us(now, 330, 130, 5000) == gate);
    CHECK(first_gate_us(now, -50, 2000, 5000) ==
          first_gate_us(now, 0, s_rows - 1, 5000));
    CHECK(first_gate_us(now, 2000, 2100, 5000) ==
          first_gate_us(now, s_rows - 1, s_rows - 1, 5000));
    CHECK(scan_clock_leaves_us(&s_clock, -5, now) == scan_clock_leaves_us(&s_clock, 0, now));
    CHECK(scan_clock_leaves_us(&s_clock, 9999, now) ==
          scan_clock_leaves_us(&s_clock, s_rows - 1, now));
    CHECK(scan_clock_passes(&s_clock, -5, now) == scan_clock_passes(&s_clock, 0, now));
    CHECK(scan_clock_passes(&s_clock, 9999, now) == scan_clock_passes(&s_clock, s_rows - 1, now));
}

static void rows_written_between_the_same_two_scans_count_the_same(void)
{
    const int last = start_trusted(&k_panel);
    /* The scan has drawn rows 100 and 300; the next one has not reached row 100 yet. */
    const int64_t after = row_time(&k_panel, last, 320.5);
    const int64_t before_the_next = row_time(&k_panel, last + 1, 80.5);
    const int32_t count = scan_clock_passes(&s_clock, 100, after);
    CHECK(scan_clock_passes(&s_clock, 300, after) == count);
    CHECK(scan_clock_passes(&s_clock, 100, before_the_next) == count);
    CHECK(scan_clock_passes(&s_clock, 300, before_the_next) == count);
    /* Once the next scan has drawn a row, it counts one more; the row below, not yet. */
    const int64_t next_in = row_time(&k_panel, last + 1, 150.5);
    CHECK(scan_clock_passes(&s_clock, 100, next_in) == count + 1);
    CHECK(scan_clock_passes(&s_clock, 300, next_in) == count);
    /* A row is drawn once the scan has done with it, not as it gets there. */
    CHECK(scan_clock_passes(&s_clock, 100, row_time(&k_panel, last + 1, 100.5)) == count);
    CHECK(scan_clock_passes(&s_clock, 100, row_time(&k_panel, last + 1, 101.1)) == count + 1);
    /* The count goes on as instants come. */
    redraws_to(&k_panel, last + 3);
    CHECK(scan_clock_passes(&s_clock, 100, row_time(&k_panel, last + 2, 150.5)) == count + 2);
}

/* The face is given whole steps of the length given out: it must not change with every instant
 * that comes a little late. */
static void the_length_it_gives_out_is_steady(void)
{
    start();
    srand(20261222);
    uint32_t given = 0;
    for (int cycle = 0; cycle < 900; cycle++) {
        const int64_t end_us = scan_end(&k_panel, cycle);
        scan_clock_edge(&s_clock, end_us + rand() % 60, true);
        scan_clock_edge(&s_clock, end_us + (int64_t)BLANK_US + rand() % 60, false);
        if (cycle == 100) {
            CHECK(scan_clock_locked(&s_clock, end_us + 100));
            given = scan_clock_period_us(&s_clock);
            CHECK(near(given, (int64_t)PERIOD_US, (int64_t)s_cfg.steady_us));
            CHECK(near(scan_clock_blank_us(&s_clock), (int64_t)BLANK_US, 40));
        }
        if (cycle > 100) {
            CHECK(scan_clock_period_us(&s_clock) == given);
        }
    }
}

/* A few instants served late in a row push the redraw's length the clock follows by more than
 * the length given out may be off; it comes back before the one given out has moved. */
static void a_few_instants_served_late_do_not_move_the_length_given_out(void)
{
    int last = start_trusted(&k_panel);
    for (int i = 0; i < 3; i++) {
        const int64_t end_us = scan_end(&k_panel, ++last);
        scan_clock_edge(&s_clock, end_us + 350, true);
        scan_clock_edge(&s_clock, end_us + (int64_t)BLANK_US, false);
        CHECK(scan_clock_period_us(&s_clock) == (uint32_t)PERIOD_US);
    }
    /* The length followed did move: by more than the one given out is allowed to be off. */
    CHECK(s_clock.period_q8 > ((int32_t)PERIOD_US + (int32_t)s_cfg.steady_us) * 256);
    for (int i = 0; i < 60; i++) {
        redraw(&k_panel, ++last);
        CHECK(scan_clock_period_us(&s_clock) == (uint32_t)PERIOD_US);
    }
    s_fed = last + 1;
    rows_are_the_panel_s(&k_panel, last);
}

static void the_length_it_gives_out_follows_a_rhythm_that_moved(void)
{
    start();
    redraws_to(&k_panel, 100);
    CHECK(scan_clock_period_us(&s_clock) == (uint32_t)PERIOD_US);
    /* The panel warms up: its redraw is 30 µs longer from here on. */
    const int64_t from_us = scan_end(&k_panel, 100);
    const int64_t longer_us = (int64_t)PERIOD_US + 30;
    for (int cycle = 0; cycle < 400; cycle++) {
        scan_clock_edge(&s_clock, from_us + cycle * longer_us, true);
        scan_clock_edge(&s_clock, from_us + cycle * longer_us + (int64_t)BLANK_US, false);
    }
    CHECK(scan_clock_locked(&s_clock, from_us + 399 * longer_us + 100));
    CHECK(near(scan_clock_period_us(&s_clock), longer_us, (int64_t)s_cfg.steady_us));
}

static void settings_that_make_no_sense_are_put_right(void)
{
    scan_clock_config_t defaults;
    scan_clock_config_default(&defaults);
    scan_clock_config_t cfg = {
        .period_us = 0,
        .period_tolerance = NAN,
        .blank_max_share = -1.0f,
        .lock_after = 0,
        .lost_after = -3,
        .late_us = defaults.late_us,
        .steady_us = defaults.steady_us,
        .guard_rows = -4,
    };
    scan_clock_init(&s_clock, &cfg, 0);
    CHECK(s_clock.cfg.period_us == defaults.period_us);
    CHECK(s_clock.cfg.period_tolerance == defaults.period_tolerance);
    CHECK(s_clock.cfg.blank_max_share == defaults.blank_max_share);
    CHECK(s_clock.cfg.lock_after == 1);
    CHECK(s_clock.cfg.lost_after == 1);
    CHECK(s_clock.cfg.guard_rows == 0);
    CHECK(s_clock.rows == 1);
    /* Shares out of their range as well: a tolerance of the whole period, a short level longer
     * than half a redraw. */
    cfg.period_tolerance = 1.0f;
    cfg.blank_max_share = 0.6f;
    scan_clock_init(&s_clock, &cfg, 448);
    CHECK(s_clock.cfg.period_tolerance == defaults.period_tolerance);
    CHECK(s_clock.cfg.blank_max_share == defaults.blank_max_share);
    CHECK(s_clock.rows == 448);
    /* A guard taller than the panel is the panel's height; a hold longer than a rhythm keeps
     * is the longest one. */
    cfg.guard_rows = 100000;
    cfg.lost_after = 100000;
    scan_clock_init(&s_clock, &cfg, 448);
    CHECK(s_clock.cfg.guard_rows == 448);
    CHECK(s_clock.cfg.lost_after == 32);
    cfg.guard_rows = -4;
    cfg.lost_after = -3;
    scan_clock_init(&s_clock, &cfg, 448);
    /* And it still follows a panel. */
    s_cfg = s_clock.cfg;
    s_fed = 0;
    redraws_to(&k_panel, 20);
    CHECK(scan_clock_locked(&s_clock, scan_end(&k_panel, 19) + 100));
    rows_are_the_panel_s(&k_panel, 19);
}

/* The longest redraw a setting may ask for, at the far side of the widest tolerance, held as
 * long as a setting may ask: at the very end of that hold the instants are still worked out
 * right (they were beyond what the clock's whole numbers hold: the build stops on it). */
static void the_widest_settings_are_followed_to_the_end_of_their_hold(void)
{
    scan_clock_config_t cfg;
    scan_clock_config_default(&cfg);
    cfg.period_us = 100000;
    cfg.period_tolerance = 0.95f;
    cfg.lost_after = 1000;
    scan_clock_init(&s_clock, &cfg, s_rows);
    s_cfg = s_clock.cfg;
    s_fed = 0;
    const int64_t slow_us = 190000;
    const panel_t slow = {(double)slow_us, (double)9000, true};
    redraws_to(&slow, s_cfg.lock_after + 5);
    const int last = s_fed - 1;
    const int64_t far_us = scan_end(&slow, last) + (int64_t)s_cfg.lost_after * slow_us - 1000;
    CHECK(scan_clock_locked(&s_clock, far_us));
    const int64_t leaves_us = scan_clock_leaves_us(&s_clock, 330, far_us);
    CHECK(leaves_us >= far_us && leaves_us - far_us <= slow_us + 100);
    const int64_t left_us = scan_clock_left_us(&s_clock, 330, far_us);
    CHECK(left_us <= far_us && far_us - left_us <= slow_us + 100);
    CHECK(leaves_us - left_us >= slow_us - 100 && leaves_us - left_us <= slow_us + 100);
    CHECK(scan_clock_passes(&s_clock, 330, far_us) > 0);
    const int row = scan_clock_row(&s_clock, far_us);
    CHECK(row >= -1 && row < s_rows);
    const int64_t gate_us = first_gate_us(far_us, 130, 330, 5000);
    CHECK(gate_us >= far_us && gate_us - far_us <= slow_us + 100);
}

/* More than a year of redraws without a restart: the count of scans wraps as any counter does,
 * and a frame sent just before is no reason to hold the next one back, nor to let two go for
 * the same redraw. */
static void the_count_of_scans_wraps_without_holding_a_frame_back(void)
{
    const int last = start_trusted(&k_panel);
    s_clock.scans = (uint32_t)INT32_MAX - 1u; /* some 420 days of redraws later */
    const int64_t period_us = (int64_t)PERIOD_US;
    const int64_t first_us = left_time(&k_panel, last, 330) + 10;
    const int64_t second_us = first_us + period_us;
    const int64_t third_us = second_us + period_us;
    const int32_t first = scan_clock_passes(&s_clock, 330, first_us);
    const int32_t second = scan_clock_passes(&s_clock, 330, second_us);
    const int32_t third = scan_clock_passes(&s_clock, 330, third_us);
    CHECK(second != first && third != second && third != first);
    /* Each a redraw after the one before: its frame goes at once, the scan having just left. */
    CHECK(scan_clock_gate_us(&s_clock, second_us, 130, 330, 2000, first) == second_us);
    CHECK(scan_clock_gate_us(&s_clock, third_us, 130, 330, 2000, second) == third_us);
    /* And a second frame for the same redraw still waits for the next. */
    const int64_t again_us = scan_clock_gate_us(&s_clock, third_us, 130, 330, 2000, third);
    CHECK(again_us > third_us && again_us - third_us <= period_us + 100);
}

int main(void)
{
    RUN(before_any_signal_nothing_is_known);
    RUN(it_trusts_a_steady_signal_after_enough_redraws);
    RUN(it_knows_the_row_being_drawn);
    RUN(a_panel_of_other_rows_is_followed_the_same);
    RUN(the_signal_s_polarity_does_not_matter);
    RUN(an_instant_served_late_hardly_moves_it);
    RUN(an_instant_off_the_beat_moves_nothing);
    RUN(an_instant_long_before_its_beat_moves_nothing);
    RUN(a_bounce_as_a_scan_ends_is_not_a_second_end);
    RUN(a_bounce_behind_an_early_end_does_not_lose_the_rhythm);
    RUN(a_pulse_during_a_scan_changes_nothing);
    RUN(an_edge_that_was_never_seen_changes_nothing);
    RUN(an_edge_that_goes_back_in_time_is_ignored);
    RUN(it_follows_a_panel_a_little_off_its_rate);
    RUN(redraws_whose_instants_were_lost_change_nothing);
    RUN(a_signal_that_stops_is_no_longer_trusted);
    RUN(it_comes_back_once_the_signal_does);
    RUN(a_panel_that_comes_back_at_other_instants_is_followed_anew);
    RUN(a_rhythm_that_drifts_out_of_a_panel_s_rate_is_let_go);
    RUN(a_signal_at_another_rate_is_not_a_scan_s);
    RUN(a_signal_with_no_short_level_is_not_a_scan_s);
    RUN(noise_is_not_a_scan);
    RUN(a_frame_waits_for_the_scan_to_leave_its_last_row);
    RUN(a_frame_goes_at_once_only_with_the_time_to_send_it);
    RUN(the_scan_last_left_a_row_at_an_instant_or_before);
    RUN(two_frames_are_never_sent_for_the_same_redraw);
    RUN(the_wait_is_never_longer_than_a_redraw);
    RUN(a_frame_sent_from_its_gate_is_whole);
    RUN(a_frame_as_tall_as_the_screen_goes_when_a_scan_ends);
    RUN(an_extent_that_makes_no_sense_is_put_right);
    RUN(rows_written_between_the_same_two_scans_count_the_same);
    RUN(the_length_it_gives_out_is_steady);
    RUN(a_few_instants_served_late_do_not_move_the_length_given_out);
    RUN(the_length_it_gives_out_follows_a_rhythm_that_moved);
    RUN(settings_that_make_no_sense_are_put_right);
    RUN(the_widest_settings_are_followed_to_the_end_of_their_hold);
    RUN(the_count_of_scans_wraps_without_holding_a_frame_back);
    return test_summary("test_scan_clock");
}

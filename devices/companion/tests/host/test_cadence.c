/* sources: components/display_out/src components/eyes_core/src components/texts/src */
/* The cadence: the face is drawn more slowly while its core is short of time, and comes back. */
#include "display_out/cadence.h"

#include <math.h>

#include "constants.h"
#include "test.h"

#define WINDOW_MS 500

static cadence_config_t s_cfg;
static cadence_t s_cadence;

static void start(void)
{
    cadence_config_default(&s_cfg);
    cadence_init(&s_cadence, &s_cfg);
}

static void start_at(int full_rate_hz, int slow_rate_hz, float full_above)
{
    cadence_config_default(&s_cfg);
    s_cfg.full_rate_hz = full_rate_hz;
    s_cfg.slow_rate_hz = slow_rate_hz;
    s_cfg.full_above = full_above;
    cadence_init(&s_cadence, &s_cfg);
}

static uint32_t period_of(int rate_hz)
{
    return 1000000u / (uint32_t)rate_hz;
}

/* A core left without time for as long as it takes the face to slow down (once at least: a
 * configuration that asks for no wait slows at the first reading). */
static void slow_down(void)
{
    uint32_t short_ms = 0;
    do {
        cadence_update(&s_cadence, WINDOW_MS, 0.04f, 0.43f);
        short_ms += WINDOW_MS;
    } while (short_ms < s_cfg.slow_after_ms);
}

/* Slowed by a core left without time, then held there as long as it must stay slow. */
static void slow_down_and_wait(float idle_share, float drawing_share)
{
    slow_down();
    for (uint32_t waited = 0; waited < s_cfg.slow_at_least_ms; waited += WINDOW_MS) {
        cadence_update(&s_cadence, WINDOW_MS, idle_share, drawing_share);
    }
}

/* Measured in a conversation (17/12): the drawing 43 % of its core, the voice's encoder 33 %,
 * 22 % left. The face keeps its full rate. */
static void a_core_with_room_keeps_the_full_rate(void)
{
    start();
    CHECK(cadence_period_us(&s_cadence) == period_of(DISPLAY_FRAME_RATE_HZ));
    for (int i = 0; i < 20; i++) {
        cadence_update(&s_cadence, WINDOW_MS, 0.22f, 0.43f);
    }
    CHECK(!s_cadence.slow);
    CHECK(cadence_period_us(&s_cadence) == period_of(DISPLAY_FRAME_RATE_HZ));
    CHECK(s_cadence.changes == 0);
}

/* A voice encoded without a pause takes nearly all that was left: the face slows down once the
 * core has been short of time for a while, not at the first reading that says so. */
static void a_core_short_of_time_for_a_while_slows_the_face(void)
{
    start();
    CHECK(s_cfg.slow_after_ms == DISPLAY_CADENCE_SLOW_AFTER_MS && s_cfg.slow_after_ms > WINDOW_MS);
    uint32_t short_ms = WINDOW_MS;
    for (; short_ms < s_cfg.slow_after_ms; short_ms += WINDOW_MS) {
        cadence_update(&s_cadence, WINDOW_MS, 0.04f, 0.43f);
        CHECK(!s_cadence.slow && s_cadence.tight);
        CHECK(cadence_period_us(&s_cadence) == period_of(DISPLAY_FRAME_RATE_HZ));
        CHECK(s_cadence.changes == 0);
    }
    cadence_update(&s_cadence, WINDOW_MS, 0.04f, 0.43f);
    CHECK(s_cadence.slow);
    CHECK(cadence_period_us(&s_cadence) == period_of(DISPLAY_SLOW_FRAME_RATE_HZ));
    CHECK(s_cadence.changes == 1);
}

/* Measured in seven conversations (2026-12-18): every fall to the slow rate came from ONE window
 * of half a second where a change of face made the drawing take 36 to 46 % of the core, 11 to
 * 15 % left; the next one had 47 % and more. A burst passes at the full rate. */
static void a_burst_passes_at_the_full_rate(void)
{
    start();
    for (int i = 0; i < 20; i++) {
        cadence_update(&s_cadence, WINDOW_MS, 0.35f, 0.31f); /* LIA speaks */
    }
    cadence_update(&s_cadence, WINDOW_MS, 0.14f, 0.46f); /* her first words after a lookup */
    CHECK(!s_cadence.slow && s_cadence.tight);
    cadence_update(&s_cadence, WINDOW_MS, 0.51f, 0.21f);
    CHECK(!s_cadence.slow && !s_cadence.tight);
    CHECK(cadence_period_us(&s_cadence) == period_of(DISPLAY_FRAME_RATE_HZ));
    CHECK(s_cadence.changes == 0);
}

/* Bursts apart do not add up: the time short of room is counted in a row. */
static void bursts_apart_do_not_add_up(void)
{
    start();
    for (int i = 0; i < 40; i++) {
        cadence_update(&s_cadence, WINDOW_MS, 0.11f, 0.41f);
        CHECK(!s_cadence.slow);
        /* Room again, be it just at the bound: the count starts over. */
        cadence_update(&s_cadence, WINDOW_MS, DISPLAY_CADENCE_SLOW_BELOW, 0.30f);
        CHECK(!s_cadence.slow);
    }
    CHECK(s_cadence.changes == 0);
}

/* The wait is a length of time, whatever the windows it is read over. */
static void the_wait_is_a_length_of_time(void)
{
    /* Shorter windows: as many as fill it. */
    start();
    const uint32_t quarter_ms = s_cfg.slow_after_ms / 4;
    for (int i = 0; i < 3; i++) {
        cadence_update(&s_cadence, quarter_ms, 0.04f, 0.43f);
        CHECK(!s_cadence.slow);
    }
    cadence_update(&s_cadence, quarter_ms, 0.04f, 0.43f);
    CHECK(s_cadence.slow);
    /* One window as long as the wait: at once. */
    start();
    cadence_update(&s_cadence, s_cfg.slow_after_ms, 0.04f, 0.43f);
    CHECK(s_cadence.slow);
    /* A millisecond short of it, then that millisecond. */
    start();
    cadence_update(&s_cadence, s_cfg.slow_after_ms - 1, 0.04f, 0.43f);
    CHECK(!s_cadence.slow);
    cadence_update(&s_cadence, 1, 0.04f, 0.43f);
    CHECK(s_cadence.slow);
    /* No wait asked: at the first reading, as before 2026-12-18. */
    cadence_config_default(&s_cfg);
    s_cfg.slow_after_ms = 0;
    cadence_init(&s_cadence, &s_cfg);
    cadence_update(&s_cadence, WINDOW_MS, 0.04f, 0.43f);
    CHECK(s_cadence.slow && s_cadence.changes == 1);
    /* The longest wait there is: reached, never wrapped round to nothing. */
    cadence_config_default(&s_cfg);
    s_cfg.slow_after_ms = UINT32_MAX;
    cadence_init(&s_cadence, &s_cfg);
    cadence_update(&s_cadence, 0xC0000000u, 0.04f, 0.43f);
    CHECK(!s_cadence.slow);
    cadence_update(&s_cadence, 0xC0000000u, 0.04f, 0.43f);
    CHECK(s_cadence.slow);
}

/* Back at the full rate, the wait starts again: the time short of room before the slow rate is
 * not owed to the next shortage. */
static void back_at_the_full_rate_the_wait_starts_again(void)
{
    start();
    slow_down_and_wait(0.90f, 0.05f);
    CHECK(!s_cadence.slow && s_cadence.changes == 2);
    uint32_t short_ms = WINDOW_MS;
    for (; short_ms < s_cfg.slow_after_ms; short_ms += WINDOW_MS) {
        cadence_update(&s_cadence, WINDOW_MS, 0.04f, 0.43f);
        CHECK(!s_cadence.slow);
    }
    cadence_update(&s_cadence, WINDOW_MS, 0.04f, 0.43f);
    CHECK(s_cadence.slow && s_cadence.changes == 3);
    /* ... and slowed again, it stays so its while again, whatever room is back at once. */
    cadence_update(&s_cadence, WINDOW_MS, 0.90f, 0.05f);
    CHECK(s_cadence.slow && s_cadence.changes == 3);
}

/* It slows down under its bound, not at it. */
static void it_slows_down_under_its_bound(void)
{
    cadence_config_default(&s_cfg);
    s_cfg.slow_below = 0.125f; /* exact in binary: the bound itself is tried */
    cadence_init(&s_cadence, &s_cfg);
    for (uint32_t at_ms = 0; at_ms < 4 * s_cfg.slow_after_ms; at_ms += WINDOW_MS) {
        cadence_update(&s_cadence, WINDOW_MS, 0.125f, 0.43f);
        CHECK(!s_cadence.slow);
    }
    for (uint32_t at_ms = 0; at_ms < s_cfg.slow_after_ms; at_ms += WINDOW_MS) {
        cadence_update(&s_cadence, WINDOW_MS, 0.0625f, 0.43f);
    }
    CHECK(s_cadence.slow);
}

/* Slowed, it stays so a while whatever room comes back: a pause between two sentences does not
 * make it change rate twice a second. */
static void slowed_it_stays_so_a_while(void)
{
    start();
    slow_down();
    CHECK(s_cadence.slow);
    uint32_t waited = WINDOW_MS;
    for (; waited < s_cfg.slow_at_least_ms; waited += WINDOW_MS) {
        cadence_update(&s_cadence, WINDOW_MS, 0.90f, 0.05f);
        CHECK(s_cadence.slow);
    }
    cadence_update(&s_cadence, WINDOW_MS, 0.90f, 0.05f);
    CHECK(!s_cadence.slow);
    CHECK(cadence_period_us(&s_cadence) == period_of(DISPLAY_FRAME_RATE_HZ));
    CHECK(s_cadence.changes == 2);
}

/* It goes back only if the full rate would leave the core room: at twice the rate, the drawing
 * takes as much again. Slowed in that conversation, the drawing would take 21 %. */
static void it_goes_back_only_if_the_full_rate_would_leave_room(void)
{
    start();
    slow_down_and_wait(0.30f, 0.21f); /* 30 % - 21 %: 9 % at the full rate, too little */
    CHECK(s_cadence.slow);
    cadence_update(&s_cadence, WINDOW_MS, 0.45f, 0.21f); /* 45 % - 21 %: 24 %, room */
    CHECK(!s_cadence.slow);
}

/* The room it would leave is reckoned from the two rates: at 40 frames a second, a drawing of
 * 30 % takes 15 % more at 60. */
static void the_room_is_reckoned_from_the_two_rates(void)
{
    start_at(60, 40, 0.25f);
    slow_down_and_wait(0.375f, 0.25f); /* 37.5 % - 12.5 % = 25 %: exactly the bound */
    CHECK(!s_cadence.slow);
    start_at(60, 40, 0.25f);
    slow_down_and_wait(0.3125f, 0.25f); /* 31.25 % - 12.5 % = 18.75 %: under it */
    CHECK(s_cadence.slow);
    CHECK(cadence_period_us(&s_cadence) == period_of(40));
}

/* A reading that makes no sense (an empty window, a share that is not a number) changes nothing:
 * neither the rate nor the time it has been slow. */
static void a_reading_that_makes_no_sense_changes_nothing(void)
{
    start();
    cadence_update(&s_cadence, 0, 0.04f, 0.43f);
    CHECK(!s_cadence.slow);
    cadence_update(&s_cadence, WINDOW_MS, -INFINITY, 0.43f);
    CHECK(!s_cadence.slow);
    cadence_update(&s_cadence, WINDOW_MS, NAN, 0.43f);
    CHECK(!s_cadence.slow);
    /* ... nor the time it has been short of room: neither counted, nor forgotten. */
    for (uint32_t at_ms = 0; at_ms < 4 * s_cfg.slow_after_ms; at_ms += WINDOW_MS) {
        cadence_update(&s_cadence, WINDOW_MS, -INFINITY, 0.43f);
        cadence_update(&s_cadence, WINDOW_MS, 0.04f, NAN);
        cadence_update(&s_cadence, 0, 0.04f, 0.43f);
    }
    CHECK(!s_cadence.slow && s_cadence.changes == 0);
    start();
    cadence_update(&s_cadence, s_cfg.slow_after_ms - 1, 0.04f, 0.43f);
    cadence_update(&s_cadence, WINDOW_MS, NAN, 0.43f);
    cadence_update(&s_cadence, WINDOW_MS, 0.90f, NAN);
    cadence_update(&s_cadence, 0, 0.90f, 0.05f);
    CHECK(!s_cadence.slow);
    cadence_update(&s_cadence, 1, 0.04f, 0.43f);
    CHECK(s_cadence.slow);
    start();
    slow_down_and_wait(0.30f, 0.21f);
    const uint32_t slow_ms = s_cadence.slow_ms;
    cadence_update(&s_cadence, WINDOW_MS, 0.30f, -INFINITY);
    CHECK(s_cadence.slow);
    cadence_update(&s_cadence, WINDOW_MS, 0.90f, NAN);
    CHECK(s_cadence.slow);
    CHECK(s_cadence.slow_ms == slow_ms);
    CHECK(s_cadence.changes == 1);
}

/* Before the rate falls, the display lets larger changes wait (present.h): fast motion keeps
 * its sixty frames a second, slow motion pays. */
static void short_of_room_it_tightens_before_it_slows(void)
{
    start();
    CHECK(!s_cadence.tight);
    const float short_of_room = 0.5f * (DISPLAY_CADENCE_SLOW_BELOW + DISPLAY_CADENCE_TIGHT_BELOW);
    cadence_update(&s_cadence, WINDOW_MS, short_of_room, 0.30f);
    CHECK(s_cadence.tight);
    CHECK(!s_cadence.slow);
    CHECK(cadence_period_us(&s_cadence) == period_of(DISPLAY_FRAME_RATE_HZ));
}

/* Tightened, it eases only once clearly more room is back: not at the bound it tightened at. */
static void it_eases_once_room_is_back(void)
{
    start();
    cadence_update(&s_cadence, WINDOW_MS, DISPLAY_CADENCE_TIGHT_BELOW - 0.02f, 0.30f);
    CHECK(s_cadence.tight);
    cadence_update(&s_cadence, WINDOW_MS,
                   0.5f * (DISPLAY_CADENCE_TIGHT_BELOW + DISPLAY_CADENCE_EASE_ABOVE), 0.25f);
    CHECK(s_cadence.tight);
    cadence_update(&s_cadence, WINDOW_MS, DISPLAY_CADENCE_EASE_ABOVE, 0.25f);
    CHECK(!s_cadence.tight);
}

/* Slowed, it stays tight whatever room the slower rate leaves: easing would take it back. */
static void slowed_it_stays_tight(void)
{
    start();
    slow_down();
    CHECK(s_cadence.slow && s_cadence.tight);
    cadence_update(&s_cadence, WINDOW_MS, 0.90f, 0.05f);
    CHECK(s_cadence.slow && s_cadence.tight);
    /* Back at the full rate with room to spare: eased at the next reading that says so. */
    slow_down_and_wait(0.90f, 0.05f);
    CHECK(!s_cadence.slow);
    cadence_update(&s_cadence, WINDOW_MS, 0.90f, 0.05f);
    CHECK(!s_cadence.tight);
}

/* Whatever its bounds are set to, a face slowed for want of time lets larger changes wait too:
 * the second answer to a busy core never comes without the first. */
static void slowing_always_tightens(void)
{
    cadence_config_default(&s_cfg);
    s_cfg.tight_below = 0.05f; /* bounds that would slow before they tighten */
    s_cfg.ease_above = 0.08f;
    cadence_init(&s_cadence, &s_cfg);
    uint32_t short_ms = WINDOW_MS;
    for (; short_ms < s_cfg.slow_after_ms; short_ms += WINDOW_MS) {
        cadence_update(&s_cadence, WINDOW_MS, 0.10f, 0.43f);
        CHECK(!s_cadence.slow && !s_cadence.tight); /* above these bounds' tight one */
    }
    cadence_update(&s_cadence, WINDOW_MS, 0.10f, 0.43f);
    CHECK(s_cadence.slow);
    CHECK(s_cadence.tight);
}

/* A conversation whose microphone stays open through an echo canceller needs the core for it
 * (the owner, 2026-12-22: the eyes at the slow rate for the whole conversation): held, the face
 * is drawn at the slow rate whatever room the core has, and larger changes do not wait for it. */
static void held_the_face_is_drawn_at_the_slow_rate_whatever_room_the_core_has(void)
{
    start();
    CHECK(!cadence_slowed(&s_cadence));
    cadence_hold(&s_cadence, true);
    CHECK(cadence_slowed(&s_cadence));
    CHECK(cadence_period_us(&s_cadence) == period_of(DISPLAY_SLOW_FRAME_RATE_HZ));
    CHECK(s_cadence.changes == 1); /* a change of rate, as any other */
    for (int i = 0; i < 40; i++) {
        cadence_update(&s_cadence, WINDOW_MS, 0.60f, 0.20f);
        CHECK(cadence_period_us(&s_cadence) == period_of(DISPLAY_SLOW_FRAME_RATE_HZ));
    }
    CHECK(!s_cadence.slow);  /* the core is not short of time ... */
    CHECK(!s_cadence.tight); /* ... so nothing of the face waits */
    CHECK(s_cadence.changes == 1);
}

/* Let go, the rate is the core's own again, at once: the full one when it has room. */
static void let_go_the_face_goes_back_to_what_the_core_allows(void)
{
    start();
    cadence_hold(&s_cadence, true);
    for (int i = 0; i < 6; i++) {
        cadence_update(&s_cadence, WINDOW_MS, 0.60f, 0.20f);
    }
    cadence_hold(&s_cadence, false);
    CHECK(!cadence_slowed(&s_cadence));
    CHECK(cadence_period_us(&s_cadence) == period_of(DISPLAY_FRAME_RATE_HZ));
    CHECK(s_cadence.changes == 2);
}

/* What the core's room says goes on being followed underneath: short of time even at the slow
 * rate, larger changes wait, and the face stays slow once let go, until the core has room. */
static void held_a_core_short_of_time_is_still_followed(void)
{
    start();
    cadence_hold(&s_cadence, true);
    cadence_update(&s_cadence, WINDOW_MS, 0.04f, 0.30f);
    CHECK(s_cadence.tight); /* the first answer to a busy core, held or not */
    cadence_update(&s_cadence, WINDOW_MS, 0.90f, 0.10f);
    CHECK(!s_cadence.tight);
    slow_down();
    CHECK(s_cadence.slow && s_cadence.tight);
    CHECK(s_cadence.changes == 1); /* the rate drawn at did not change: it was held already */
    cadence_hold(&s_cadence, false);
    CHECK(cadence_slowed(&s_cadence)); /* the core's own verdict stands */
    CHECK(cadence_period_us(&s_cadence) == period_of(DISPLAY_SLOW_FRAME_RATE_HZ));
    CHECK(s_cadence.changes == 1);
    for (uint32_t waited = 0; waited < s_cfg.slow_at_least_ms; waited += WINDOW_MS) {
        cadence_update(&s_cadence, WINDOW_MS, 0.90f, 0.05f);
    }
    CHECK(!cadence_slowed(&s_cadence));
    CHECK(s_cadence.changes == 2);
}

/* Slowed for want of time and held as well, the core finding room again changes no rate: the
 * hold keeps it, and nothing is counted. */
static void held_the_way_back_waits_for_the_hold_to_end(void)
{
    start();
    slow_down();
    CHECK(s_cadence.changes == 1);
    cadence_hold(&s_cadence, true);
    CHECK(s_cadence.changes == 1); /* slow already */
    for (uint32_t waited = 0; waited < s_cfg.slow_at_least_ms; waited += WINDOW_MS) {
        cadence_update(&s_cadence, WINDOW_MS, 0.90f, 0.05f);
    }
    CHECK(!s_cadence.slow);            /* the core has room again ... */
    CHECK(cadence_slowed(&s_cadence)); /* ... and the face is held all the same */
    CHECK(cadence_period_us(&s_cadence) == period_of(DISPLAY_SLOW_FRAME_RATE_HZ));
    CHECK(s_cadence.changes == 1);
    cadence_hold(&s_cadence, false);
    CHECK(cadence_period_us(&s_cadence) == period_of(DISPLAY_FRAME_RATE_HZ));
    CHECK(s_cadence.changes == 2);
}

static void holding_twice_or_letting_go_twice_changes_nothing(void)
{
    start();
    cadence_hold(&s_cadence, false);
    CHECK(!cadence_slowed(&s_cadence) && s_cadence.changes == 0);
    cadence_hold(&s_cadence, true);
    cadence_hold(&s_cadence, true);
    CHECK(cadence_slowed(&s_cadence) && s_cadence.changes == 1);
    cadence_hold(&s_cadence, false);
    cadence_hold(&s_cadence, false);
    CHECK(!cadence_slowed(&s_cadence) && s_cadence.changes == 2);
}

static void a_reading_that_makes_no_sense_neither_tightens_nor_eases(void)
{
    start();
    cadence_update(&s_cadence, WINDOW_MS, NAN, 0.30f);
    CHECK(!s_cadence.tight);
    cadence_update(&s_cadence, WINDOW_MS, DISPLAY_CADENCE_TIGHT_BELOW - 0.02f, 0.30f);
    cadence_update(&s_cadence, 0, 0.90f, 0.05f);
    cadence_update(&s_cadence, WINDOW_MS, 0.90f, NAN);
    CHECK(s_cadence.tight);
}

/* The step the face is given: a whole number of periods for a frame that came within the slack
 * of one (a task woken on the millisecond comes a little early or late), so that its time between
 * frames is the same frame after frame; the time measured for any other frame. */
/* The step of a first frame (nothing owed yet) that came `elapsed_us` after the last. */
static uint32_t first_step(uint32_t elapsed_us, uint32_t period_us)
{
    start();
    return cadence_step_us(&s_cadence, elapsed_us, period_us);
}

static void a_frame_on_its_time_gives_the_face_a_whole_step(void)
{
    const uint32_t period = 16667u;
    const uint32_t slack = DISPLAY_CADENCE_STEP_SLACK_US;
    CHECK(first_step(16000u, period) == period);
    CHECK(first_step(17000u, period) == period);
    CHECK(first_step(period - slack, period) == period);
    CHECK(first_step(period + slack, period) == period);
    /* Two periods, a frame that was skipped: two whole steps. */
    CHECK(first_step(33000u, period) == 2u * period);
    CHECK(first_step(2u * period + slack, period) == 2u * period);
    /* Off its time: the time measured. */
    CHECK(first_step(period - slack - 1u, period) == period - slack - 1u);
    CHECK(first_step(period + slack + 1u, period) == period + slack + 1u);
    CHECK(first_step(25000u, period) == 25000u);
    /* Less than half a period is no period: never a step of nothing for a frame that took time. */
    CHECK(first_step(5000u, period) == 5000u);
    CHECK(first_step(600u, period) == 600u);
    CHECK(first_step(0u, period) == 0u);
    /* No period: the time measured. */
    CHECK(first_step(16000u, 0u) == 16000u);
    /* The slow rate's period, alike. */
    CHECK(first_step(33000u, 33333u) == 33333u);
    CHECK(first_step(34000u, 33333u) == 33333u);
    /* A time no frame takes: given as it is. */
    CHECK(first_step(UINT32_MAX, period) == UINT32_MAX);
}

/* What a whole step took or left of the time measured is owed to the next: the face's clock is
 * the frames' own, to the slack, however long it runs and however late its frames come. */
static void the_face_s_time_is_the_frames_own(void)
{
    start();
    const uint32_t period = cadence_period_us(&s_cadence);
    const int64_t slack = DISPLAY_CADENCE_STEP_SLACK_US;
    /* Frames woken on the millisecond, 16 or 17 ms apart: a whole step but for the frame, every
     * twenty seconds or so, that takes back what a period in whole microseconds let slip; and no
     * time lost. */
    int64_t given = 0;
    int64_t real = 0;
    int whole = 0;
    for (int i = 0; i < 3000; i++) {
        const uint32_t elapsed = i % 3 == 0 ? 16000u : 17000u;
        const uint32_t step = cadence_step_us(&s_cadence, elapsed, period);
        whole += step == period ? 1 : 0;
        given += step;
        real += elapsed;
        CHECK(given - real <= slack && real - given <= slack);
    }
    CHECK(whole >= 2990);
    /* Every frame late by the same little (a core short of time): a step that only rounded would
     * run the face slow by that much at every frame, for ever. Here what was left is given back. */
    start();
    given = 0;
    real = 0;
    whole = 0;
    for (int i = 0; i < 3000; i++) {
        const uint32_t step = cadence_step_us(&s_cadence, 17500u, period);
        whole += step == period ? 1 : 0;
        given += step;
        real += 17500;
        CHECK(given - real <= slack && real - given <= slack);
    }
    CHECK(whole >= 1000); /* and still a whole step as often as the time allows */
    /* Every frame early by the same little, alike. */
    start();
    given = 0;
    real = 0;
    for (int i = 0; i < 3000; i++) {
        given += cadence_step_us(&s_cadence, 16000u, period);
        real += 16000;
        CHECK(given - real <= slack && real - given <= slack);
    }
    /* A frame off its time takes what was owed with it: from there the two clocks are one. */
    start();
    given = cadence_step_us(&s_cadence, 16000u, period); /* given ahead of its time */
    given += cadence_step_us(&s_cadence, 25000u, period);
    CHECK(given == 16000 + 25000);
    /* A frame that comes at once after one given ahead: its own time, never less than nothing
     * (which a step, a time without a sign, would read as an hour). */
    start();
    cadence_step_us(&s_cadence, 16000u, period);
    CHECK(cadence_step_us(&s_cadence, 300u, period) == 300u);
    CHECK(cadence_step_us(&s_cadence, 16000u, period) == period);
}

int main(void)
{
    RUN(a_frame_on_its_time_gives_the_face_a_whole_step);
    RUN(the_face_s_time_is_the_frames_own);
    RUN(short_of_room_it_tightens_before_it_slows);
    RUN(it_eases_once_room_is_back);
    RUN(slowed_it_stays_tight);
    RUN(slowing_always_tightens);
    RUN(a_reading_that_makes_no_sense_neither_tightens_nor_eases);
    RUN(held_the_face_is_drawn_at_the_slow_rate_whatever_room_the_core_has);
    RUN(let_go_the_face_goes_back_to_what_the_core_allows);
    RUN(held_a_core_short_of_time_is_still_followed);
    RUN(held_the_way_back_waits_for_the_hold_to_end);
    RUN(holding_twice_or_letting_go_twice_changes_nothing);
    RUN(a_core_with_room_keeps_the_full_rate);
    RUN(a_core_short_of_time_for_a_while_slows_the_face);
    RUN(a_burst_passes_at_the_full_rate);
    RUN(bursts_apart_do_not_add_up);
    RUN(the_wait_is_a_length_of_time);
    RUN(back_at_the_full_rate_the_wait_starts_again);
    RUN(it_slows_down_under_its_bound);
    RUN(slowed_it_stays_so_a_while);
    RUN(it_goes_back_only_if_the_full_rate_would_leave_room);
    RUN(the_room_is_reckoned_from_the_two_rates);
    RUN(a_reading_that_makes_no_sense_changes_nothing);
    return test_summary("test_cadence");
}

/* sources: components/inputs/src */
/*
 * A knock: a double tap on a screen left alone, the touch that opens a conversation. Play is no
 * knock: a double tap among other touches, a second one right after the first, two taps after a
 * finger that had stayed.
 */
#include <math.h>
#include <stdbool.h>
#include <stdint.h>

#include "constants.h"
#include "inputs/knock.h"
#include "test.h"

#define MS 1000ULL
#define CALM ((uint64_t)INPUTS_KNOCK_CALM_MS)

static knock_t k;

/* A finger on the glass from `at_ms` for `held_ms`. */
static void touch(uint64_t at_ms, uint64_t held_ms)
{
    knock_finger(&k, at_ms * MS, true);
    knock_finger(&k, (at_ms + held_ms) * MS, false);
}

/* Two taps, the first landing at `at_ms`: what the recognizer calls a double tap, asked as it is
 * said, when the second tap lifts. */
static bool double_tap(uint64_t at_ms)
{
    touch(at_ms, 60);
    touch(at_ms + 200, 60);
    return knock_is(&k);
}

static void a_double_tap_on_a_screen_never_touched_is_a_knock(void)
{
    /* Right after the start: no calm has had the time to pass, and none is asked of a screen
     * nobody touched yet. */
    knock_init(&k, INPUTS_KNOCK_CALM_MS);
    CHECK(!knock_is(&k)); /* no tap yet */
    touch(100, 60);
    CHECK(!knock_is(&k)); /* one tap is not two */
    touch(300, 60);
    CHECK(knock_is(&k));
    /* ... and hours after it. */
    knock_init(&k, INPUTS_KNOCK_CALM_MS);
    CHECK(double_tap(4 * 3600 * 1000ULL));
}

static void the_screen_is_left_alone_from_the_moment_the_finger_leaves_it(void)
{
    /* One millisecond short of the calm, counted from the lift, not from the landing. */
    knock_init(&k, INPUTS_KNOCK_CALM_MS);
    touch(1000, 500); /* lifted at 1500 */
    CHECK(!double_tap(1500 + CALM - 1));
    knock_init(&k, INPUTS_KNOCK_CALM_MS);
    touch(1000, 500);
    CHECK(double_tap(1500 + CALM));
    /* Counted from the landing it would have passed: it does not. */
    knock_init(&k, INPUTS_KNOCK_CALM_MS);
    touch(1000, 500);
    CHECK(!double_tap(1000 + CALM));
}

static void a_double_tap_in_the_middle_of_play_is_no_knock(void)
{
    knock_init(&k, INPUTS_KNOCK_CALM_MS);
    touch(5000, 60); /* a poke */
    CHECK(!double_tap(5800));
    /* ... and play goes on: each touch keeps the next double tap from being one. */
    touch(6500, 900); /* a caress */
    CHECK(!double_tap(8000));
    /* Left alone long enough, a double tap is a knock again. */
    CHECK(double_tap(8260 + CALM));
}

static void a_second_double_tap_right_after_a_knock_is_none(void)
{
    knock_init(&k, INPUTS_KNOCK_CALM_MS);
    CHECK(double_tap(10000));
    CHECK(!double_tap(10400));
    CHECK(!double_tap(10800));
}

static void two_taps_after_a_finger_that_stayed_are_no_knock(void)
{
    /* A finger held four seconds, or scrubbing: the gestures it makes were said long before it
     * lifts. The glass is left alone from the lift. */
    knock_init(&k, INPUTS_KNOCK_CALM_MS);
    touch(1000, 4000 + CALM); /* lifted at 5000 + CALM: its gestures are older than the calm */
    CHECK(!double_tap(5000 + CALM + 300));
}

static void a_finger_that_moves_lands_once(void)
{
    /* The port says the finger at every move: one landing, not as many as its positions. */
    knock_init(&k, INPUTS_KNOCK_CALM_MS);
    knock_finger(&k, 10000 * MS, true);
    knock_finger(&k, 10010 * MS, true);
    knock_finger(&k, 10020 * MS, true);
    knock_finger(&k, 10060 * MS, false);
    knock_finger(&k, 10060 * MS, false); /* said twice: lifted once */
    knock_finger(&k, 10260 * MS, true);
    knock_finger(&k, 10270 * MS, true);
    knock_finger(&k, 10320 * MS, false);
    CHECK(knock_is(&k));
}

static void the_knock_is_told_whichever_comes_first_the_lift_or_the_double_tap(void)
{
    /* The recognizer says the double tap as the second tap lifts; the port may ask before the
     * lift is said to this module, or after. */
    knock_init(&k, INPUTS_KNOCK_CALM_MS);
    touch(10000, 60);
    knock_finger(&k, 10200 * MS, true);
    CHECK(knock_is(&k)); /* asked before the lift */
    knock_finger(&k, 10260 * MS, false);
    CHECK(knock_is(&k)); /* and after it */
}

static void a_clock_that_goes_back_leaves_no_calm(void)
{
    knock_init(&k, INPUTS_KNOCK_CALM_MS);
    touch(900000, 60); /* lifted at 900 060 */
    CHECK(!double_tap(1000)); /* "before" the lift: no time is known to have passed */
}

static void the_calm_is_the_one_asked_for(void)
{
    /* None asked: any double tap is a knock. */
    knock_init(&k, 0.0f);
    touch(1000, 60);
    CHECK(double_tap(1100));
    /* A longer one. */
    knock_init(&k, 10000.0f);
    touch(1000, 60);
    CHECK(!double_tap(1060 + 9999));
    knock_init(&k, 10000.0f);
    touch(1000, 60);
    CHECK(double_tap(1060 + 10000));
    /* A calm that is no time at all (not a number, negative) is no calm: nothing is a knock but
     * on a screen never touched. */
    knock_init(&k, NAN);
    CHECK(double_tap(1000));
    CHECK(!double_tap(900000));
    knock_init(&k, -1.0f);
    CHECK(double_tap(1000));
    CHECK(!double_tap(900000));
}

int main(void)
{
    RUN(a_double_tap_on_a_screen_never_touched_is_a_knock);
    RUN(the_screen_is_left_alone_from_the_moment_the_finger_leaves_it);
    RUN(a_double_tap_in_the_middle_of_play_is_no_knock);
    RUN(a_second_double_tap_right_after_a_knock_is_none);
    RUN(two_taps_after_a_finger_that_stayed_are_no_knock);
    RUN(a_finger_that_moves_lands_once);
    RUN(the_knock_is_told_whichever_comes_first_the_lift_or_the_double_tap);
    RUN(a_clock_that_goes_back_leaves_no_calm);
    RUN(the_calm_is_the_one_asked_for);
    return test_summary("test_knock");
}

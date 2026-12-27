/* sources: components/net/src */
/* Which Wi-Fi network to join, when to try again, when to leave the one in use for a stronger. */
#include <stdbool.h>
#include <stdint.h>

#include "constants.h"
#include "net/wifi_policy.h"
#include "test.h"

static wifi_policy_config_t s_cfg;

/* What a scan leaves for a network it did not see. */
#define UNSEEN 0

/* The three networks configured, each seen with this signal. A scan that began long after any
 * failure of these tests, unless one says otherwise. */
static wifi_view_t seen(int8_t first, int8_t second, int8_t third)
{
    const int8_t rssi[WIFI_POLICY_NETWORKS] = {first, second, third};
    wifi_view_t view = {.began_ms = INT64_MAX};
    for (int n = 0; n < WIFI_POLICY_NETWORKS; n++) {
        view.configured[n] = true;
        view.visible[n] = rssi[n] != UNSEEN;
        view.rssi[n] = rssi[n];
    }
    return view;
}

static wifi_backoff_t no_failure(void)
{
    wifi_policy_config_default(&s_cfg);
    wifi_backoff_t backoff;
    wifi_backoff_reset(&backoff);
    return backoff;
}

static int choose(const wifi_view_t *view)
{
    const wifi_backoff_t backoff = no_failure();
    return wifi_policy_choose(view, &backoff, 0);
}

static void the_strongest_visible_network_is_chosen(void)
{
    wifi_view_t v = seen(-70, -50, -60);
    CHECK(choose(&v) == 1);
    v = seen(-80, -79, -78);
    CHECK(choose(&v) == 2);
    v = seen(-50, -70, -60);
    CHECK(choose(&v) == 0);
    /* As strong: the order of the settings. */
    v = seen(-60, -60, -60);
    CHECK(choose(&v) == 0);
    v = seen(-70, -60, -60);
    CHECK(choose(&v) == 1);
}

static void the_only_one_in_reach_is_chosen_however_weak(void)
{
    wifi_view_t v = seen(-90, UNSEEN, UNSEEN);
    CHECK(choose(&v) == 0);
    v = seen(UNSEEN, -90, UNSEEN);
    CHECK(choose(&v) == 1);
    v = seen(UNSEEN, UNSEEN, -90);
    CHECK(choose(&v) == 2);
    v = seen(UNSEEN, UNSEEN, UNSEEN);
    CHECK(choose(&v) == -1);
    /* Seen but not configured (an empty name never matches): never chosen, however strong. */
    v = seen(-30, -90, UNSEEN);
    v.configured[0] = false;
    CHECK(choose(&v) == 1);
    v.configured[1] = false;
    CHECK(choose(&v) == -1);
}

static void a_network_that_failed_waits_longer_each_time(void)
{
    wifi_backoff_t backoff = no_failure();
    const wifi_view_t only_first = seen(-50, UNSEEN, UNSEEN);
    wifi_view_t v = only_first;
    int64_t now = 1000000;
    int64_t expected = NET_WIFI_RETRY_BASE_MS;
    int wrong = 0;
    for (int failure = 0; failure < 12; failure++) {
        wifi_backoff_failed(&s_cfg, &backoff, 0, now);
        v.began_ms = now;
        /* Not before its wait, then again. */
        wrong += wifi_policy_choose(&v, &backoff, now + expected - 1) != -1 ? 1 : 0;
        wrong += wifi_policy_choose(&v, &backoff, now + expected) != 0 ? 1 : 0;
        wrong += wifi_policy_next_try_ms(&v, &backoff, now) != now + expected ? 1 : 0;
        now += expected;
        expected = expected * 2 < NET_WIFI_RETRY_MAX_MS ? expected * 2 : NET_WIFI_RETRY_MAX_MS;
    }
    CHECK(wrong == 0);
    /* Many more failures: the wait stays at the longest, the count does not wrap. */
    for (int failure = 0; failure < 600; failure++) {
        wifi_backoff_failed(&s_cfg, &backoff, 0, now);
    }
    CHECK(wifi_policy_next_try_ms(&only_first, &backoff, now) == now + NET_WIFI_RETRY_MAX_MS);
    /* Joined: forgotten. */
    wifi_backoff_joined(&backoff, 0);
    CHECK(wifi_policy_choose(&only_first, &backoff, now) == 0);
    wifi_backoff_failed(&s_cfg, &backoff, 0, now);
    CHECK(wifi_policy_next_try_ms(&only_first, &backoff, now) == now + NET_WIFI_RETRY_BASE_MS);
}

/* From the strongest to the weakest, one join after the other: a scan begins as a join fails, and
 * may last longer than the first wait. */
static void one_that_fails_lets_the_next_strongest_have_its_turn(void)
{
    wifi_backoff_t backoff = no_failure();
    wifi_view_t v = seen(-70, -50, -60);
    const int64_t long_scan = NET_WIFI_RETRY_BASE_MS + 500;
    int64_t now = 1000000;
    CHECK(wifi_policy_choose(&v, &backoff, now) == 1);
    wifi_backoff_failed(&s_cfg, &backoff, 1, now);
    v.began_ms = now;
    CHECK(wifi_policy_choose(&v, &backoff, now + long_scan) == 2);
    now += long_scan;
    wifi_backoff_failed(&s_cfg, &backoff, 2, now);
    v.began_ms = now;
    /* The first to fail had its wait over before this scan: the strongest again. */
    CHECK(wifi_policy_choose(&v, &backoff, now + long_scan) == 1);
    /* Alone in reach, it is tried again as soon as its wait is over. */
    wifi_backoff_reset(&backoff);
    v = seen(UNSEEN, -50, UNSEEN);
    wifi_backoff_failed(&s_cfg, &backoff, 1, now);
    v.began_ms = now;
    CHECK(wifi_policy_choose(&v, &backoff, now + NET_WIFI_RETRY_BASE_MS - 1) == -1);
    CHECK(wifi_policy_choose(&v, &backoff, now + NET_WIFI_RETRY_BASE_MS) == 1);
}

static void while_all_wait_the_first_wait_to_end_is_told(void)
{
    wifi_backoff_t backoff = no_failure();
    wifi_view_t all = seen(-50, -60, -70);
    wifi_backoff_failed(&s_cfg, &backoff, 0, 0);
    wifi_backoff_failed(&s_cfg, &backoff, 1, 10);
    wifi_backoff_failed(&s_cfg, &backoff, 2, 20);
    all.began_ms = 20;
    CHECK(wifi_policy_choose(&all, &backoff, 30) == -1);
    CHECK(wifi_policy_next_try_ms(&all, &backoff, 30) == NET_WIFI_RETRY_BASE_MS);
    CHECK(wifi_policy_choose(&all, &backoff, NET_WIFI_RETRY_BASE_MS) == 0);
    CHECK(wifi_policy_next_try_ms(&all, &backoff, 1000000) == 1000000);
    /* Nothing visible: no wait helps, a scan does. */
    const wifi_view_t none = seen(UNSEEN, UNSEEN, UNSEEN);
    CHECK(wifi_policy_next_try_ms(&none, &backoff, 30) == -1);
}

/* Where to go from `current`, heard at `rssi`, at rest. */
static int move_from(int current, int8_t rssi, const wifi_view_t *view)
{
    const wifi_backoff_t backoff = no_failure();
    return wifi_policy_move_to(&s_cfg, view, &backoff, current, rssi, true, 0);
}

static void the_one_in_use_is_left_only_for_one_clearly_stronger(void)
{
    const int8_t weak = -80;
    const int8_t enough = weak + NET_WIFI_MOVE_GAIN_DB;
    /* Whatever the order of the settings. */
    wifi_view_t v = seen(weak, enough, UNSEEN);
    CHECK(move_from(0, weak, &v) == 1);
    v = seen(enough, weak, UNSEEN);
    CHECK(move_from(1, weak, &v) == 0);
    /* A little stronger is not worth it: two readings of one signal differ by as much. */
    v = seen(weak, enough - 1, UNSEEN);
    CHECK(move_from(0, weak, &v) == -1);
    v = seen(enough - 1, weak, UNSEEN);
    CHECK(move_from(1, weak, &v) == -1);
    /* Two are: the stronger of them. */
    v = seen(weak, enough, enough + 1);
    CHECK(move_from(0, weak, &v) == 2);
    v = seen(enough + 1, enough, weak);
    CHECK(move_from(2, weak, &v) == 0);
    /* Judged on what the device hears of it now, never moved from a network to itself. */
    v = seen(-50, enough, UNSEEN);
    CHECK(move_from(0, weak, &v) == 1);
    v = seen(-50, enough - 1, UNSEEN);
    CHECK(move_from(0, weak, &v) == -1);
    /* A signal that could not be read (0) is no reason to leave. */
    v = seen(-80, -30, UNSEEN);
    CHECK(move_from(0, 0, &v) == -1);
}

static void no_move_from_a_conversation_nor_to_what_cannot_be_joined(void)
{
    const wifi_backoff_t backoff = no_failure();
    wifi_view_t v = seen(-80, -40, UNSEEN);
    CHECK(wifi_policy_move_to(&s_cfg, &v, &backoff, 0, -80, true, 0) == 1);
    CHECK(wifi_policy_move_to(&s_cfg, &v, &backoff, 0, -80, false, 0) == -1);
    v.configured[1] = false;
    CHECK(move_from(0, -80, &v) == -1);
    v = seen(-80, UNSEEN, UNSEEN);
    CHECK(move_from(0, -80, &v) == -1);
    v = seen(-40, -40, -40);
    CHECK(move_from(-1, -80, &v) == -1);
    CHECK(move_from(WIFI_POLICY_NETWORKS, -80, &v) == -1);
}

/* A stronger network that cannot be joined (another password) would cost the device its
 * connection at every look: it is tried less and less often. */
static void a_stronger_one_that_fails_is_worth_leaving_for_less_and_less_often(void)
{
    wifi_backoff_t backoff = no_failure();
    const wifi_view_t v = seen(-80, -40, UNSEEN);
    int64_t now = 1000000;
    int64_t expected = NET_WIFI_LOOK_EVERY_MS;
    int wrong = 0;
    for (int failure = 0; failure < 12; failure++) {
        wifi_backoff_failed(&s_cfg, &backoff, 1, now);
        wrong += wifi_policy_move_to(&s_cfg, &v, &backoff, 0, -80, true, now + expected - 1) != -1;
        wrong += wifi_policy_move_to(&s_cfg, &v, &backoff, 0, -80, true, now + expected) != 1;
        now += expected;
        expected = expected * 2 < NET_WIFI_MOVE_RETRY_MAX_MS ? expected * 2
                                                             : NET_WIFI_MOVE_RETRY_MAX_MS;
    }
    CHECK(wrong == 0);
    /* With none in use it is tried as soon as before: nothing is lost by trying. */
    CHECK(wifi_policy_next_try_ms(&v, &backoff, now) == now);
    wifi_backoff_failed(&s_cfg, &backoff, 1, now);
    CHECK(backoff.retry_at_ms[1] == now + NET_WIFI_RETRY_MAX_MS);
    /* Joined: forgotten. */
    wifi_backoff_joined(&backoff, 1);
    CHECK(wifi_policy_move_to(&s_cfg, &v, &backoff, 0, -80, true, now) == 1);
}

/* Whichever way a network takes the device, it is joined within so many tries, however many failed
 * before; and never with the 802.11b rates at first: a radio that has them may stay slow. */
static void the_old_rates_are_for_a_network_that_keeps_refusing(void)
{
    wifi_backoff_t backoff = no_failure();
    CHECK(!wifi_policy_old_rates(&backoff, 0));
    wifi_backoff_failed(&s_cfg, &backoff, 0, 0);
    CHECK(!wifi_policy_old_rates(&backoff, 0));
    int wrong = 0;
    int since_with = 0;
    int since_without = 0;
    for (int failure = 1; failure < 600; failure++) {
        const bool old_rates = wifi_policy_old_rates(&backoff, 0);
        since_with = old_rates ? 0 : since_with + 1;
        since_without = old_rates ? since_without + 1 : 0;
        wrong += since_with >= NET_WIFI_OLD_RATES_TRY ? 1 : 0;
        wrong += since_without >= NET_WIFI_OLD_RATES_TRY ? 1 : 0;
        wifi_backoff_failed(&s_cfg, &backoff, 0, 0);
    }
    CHECK(wrong == 0);
    /* Its failures alone say so, and are forgotten once it is joined. */
    wifi_backoff_reset(&backoff);
    while (!wifi_policy_old_rates(&backoff, 1)) {
        CHECK(!wifi_policy_old_rates(&backoff, 0));
        wifi_backoff_failed(&s_cfg, &backoff, 1, 0);
    }
    CHECK(!wifi_policy_old_rates(&backoff, 0));
    CHECK(!wifi_policy_old_rates(&backoff, 2));
    wifi_backoff_joined(&backoff, 1);
    CHECK(!wifi_policy_old_rates(&backoff, 1));
    CHECK(!wifi_policy_old_rates(&backoff, -1));
    CHECK(!wifi_policy_old_rates(&backoff, WIFI_POLICY_NETWORKS));
}

static void an_index_out_of_range_changes_nothing(void)
{
    wifi_backoff_t backoff = no_failure();
    wifi_backoff_failed(&s_cfg, &backoff, -1, 0);
    wifi_backoff_failed(&s_cfg, &backoff, WIFI_POLICY_NETWORKS, 0);
    wifi_backoff_joined(&backoff, 99);
    const wifi_view_t all = seen(-50, -50, -50);
    CHECK(wifi_policy_choose(&all, &backoff, 0) == 0);
}

/* A session never waits for the radio, nor does a join (napping through joins gave some up on
 * the device); joined at rest, it sleeps. */
static void the_radio_sleeps_only_at_rest_once_joined(void)
{
    CHECK(wifi_policy_sleep(true, true) == WIFI_SLEEP_REST);
    CHECK(wifi_policy_sleep(true, false) == WIFI_SLEEP_NEVER);
    CHECK(wifi_policy_sleep(false, true) == WIFI_SLEEP_NEVER);
    CHECK(wifi_policy_sleep(false, false) == WIFI_SLEEP_NEVER);
}

int main(void)
{
    RUN(the_strongest_visible_network_is_chosen);
    RUN(the_only_one_in_reach_is_chosen_however_weak);
    RUN(a_network_that_failed_waits_longer_each_time);
    RUN(one_that_fails_lets_the_next_strongest_have_its_turn);
    RUN(while_all_wait_the_first_wait_to_end_is_told);
    RUN(the_one_in_use_is_left_only_for_one_clearly_stronger);
    RUN(no_move_from_a_conversation_nor_to_what_cannot_be_joined);
    RUN(a_stronger_one_that_fails_is_worth_leaving_for_less_and_less_often);
    RUN(the_old_rates_are_for_a_network_that_keeps_refusing);
    RUN(the_radio_sleeps_only_at_rest_once_joined);
    RUN(an_index_out_of_range_changes_nothing);
    return test_summary("test_wifi_policy");
}

/* sources: components/net/src */
/* Which Wi-Fi network to join, when to try again, when to move back to the preferred one. */
#include <stdbool.h>
#include <stdint.h>

#include "constants.h"
#include "net/wifi_policy.h"
#include "test.h"

static wifi_policy_config_t s_cfg;

static wifi_view_t view(bool c0, bool c1, bool c2, bool v0, bool v1, bool v2)
{
    return (wifi_view_t){.configured = {c0, c1, c2}, .visible = {v0, v1, v2},
                         .rssi = {-50, -50, -50}};
}

static void the_preferred_visible_network_is_chosen(void)
{
    wifi_backoff_t backoff;
    wifi_backoff_reset(&backoff);
    wifi_view_t v = view(true, true, true, true, true, true);
    CHECK(wifi_policy_choose(&v, &backoff, 0) == 0);
    v = view(true, true, true, false, true, true);
    CHECK(wifi_policy_choose(&v, &backoff, 0) == 1);
    v = view(true, true, true, false, false, true);
    CHECK(wifi_policy_choose(&v, &backoff, 0) == 2);
    /* Seen but not configured (an empty name never matches): never chosen. */
    v = view(false, true, false, true, false, false);
    CHECK(wifi_policy_choose(&v, &backoff, 0) == -1);
    v = view(false, false, false, true, true, true);
    CHECK(wifi_policy_choose(&v, &backoff, 0) == -1);
    v = view(true, true, true, false, false, false);
    CHECK(wifi_policy_choose(&v, &backoff, 0) == -1);
}

static void a_network_that_failed_waits_longer_each_time(void)
{
    wifi_policy_config_default(&s_cfg);
    wifi_backoff_t backoff;
    wifi_backoff_reset(&backoff);
    const wifi_view_t only_first = view(true, true, true, true, false, false);
    int64_t now = 1000000;
    int64_t expected = NET_WIFI_RETRY_BASE_MS;
    int wrong = 0;
    for (int failure = 0; failure < 12; failure++) {
        wifi_backoff_failed(&s_cfg, &backoff, 0, now);
        /* Not before its wait, then again. */
        wrong += wifi_policy_choose(&only_first, &backoff, now + expected - 1) != -1 ? 1 : 0;
        wrong += wifi_policy_choose(&only_first, &backoff, now + expected) != 0 ? 1 : 0;
        wrong += wifi_policy_next_try_ms(&only_first, &backoff, now) != now + expected ? 1 : 0;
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

static void while_one_waits_the_next_is_tried(void)
{
    wifi_policy_config_default(&s_cfg);
    wifi_backoff_t backoff;
    wifi_backoff_reset(&backoff);
    const wifi_view_t all = view(true, true, true, true, true, true);
    wifi_backoff_failed(&s_cfg, &backoff, 0, 0);
    CHECK(wifi_policy_choose(&all, &backoff, 10) == 1);
    wifi_backoff_failed(&s_cfg, &backoff, 1, 10);
    CHECK(wifi_policy_choose(&all, &backoff, 20) == 2);
    wifi_backoff_failed(&s_cfg, &backoff, 2, 20);
    CHECK(wifi_policy_choose(&all, &backoff, 30) == -1);
    /* The first wait to end is the first one's. */
    CHECK(wifi_policy_next_try_ms(&all, &backoff, 30) == NET_WIFI_RETRY_BASE_MS);
    CHECK(wifi_policy_choose(&all, &backoff, NET_WIFI_RETRY_BASE_MS) == 0);
    /* Nothing visible: no wait helps, a scan does. */
    const wifi_view_t none = view(true, true, true, false, false, false);
    CHECK(wifi_policy_next_try_ms(&none, &backoff, 30) == -1);
    CHECK(wifi_policy_next_try_ms(&all, &backoff, 1000000) == 1000000);
}

static void the_preferred_network_is_rejoined_at_rest_only_and_strong(void)
{
    wifi_policy_config_default(&s_cfg);
    wifi_backoff_t backoff;
    wifi_backoff_reset(&backoff);
    wifi_view_t v = view(true, true, true, true, true, true);
    v.rssi[0] = (int8_t)(NET_WIFI_MOVE_MIN_RSSI_DBM + 5);
    int better = -1;
    CHECK(wifi_policy_should_move(&s_cfg, &v, &backoff, 2, true, 0, &better) && better == 0);
    /* Busy (a conversation): it stays. */
    CHECK(!wifi_policy_should_move(&s_cfg, &v, &backoff, 2, false, 0, &better));
    /* Already on the preferred one. */
    CHECK(!wifi_policy_should_move(&s_cfg, &v, &backoff, 0, true, 0, &better));
    /* Too weak: it would be lost again at once. The second one, strong, is better still. */
    v.rssi[0] = (int8_t)(NET_WIFI_MOVE_MIN_RSSI_DBM - 1);
    CHECK(wifi_policy_should_move(&s_cfg, &v, &backoff, 2, true, 0, &better) && better == 1);
    v.rssi[1] = (int8_t)(NET_WIFI_MOVE_MIN_RSSI_DBM - 1);
    CHECK(!wifi_policy_should_move(&s_cfg, &v, &backoff, 2, true, 0, &better));
    /* Waiting after a failure: not yet. */
    v.rssi[0] = -40;
    wifi_backoff_failed(&s_cfg, &backoff, 0, 0);
    CHECK(!wifi_policy_should_move(&s_cfg, &v, &backoff, 1, true, 10, &better));
    CHECK(wifi_policy_should_move(&s_cfg, &v, &backoff, 1, true, NET_WIFI_RETRY_BASE_MS,
                                  &better) && better == 0);
    /* Not visible, not configured, or an index out of range: no move. */
    v = view(true, true, true, false, true, true);
    CHECK(!wifi_policy_should_move(&s_cfg, &v, &backoff, 1, true, 0, &better));
    v = view(false, true, true, true, true, true);
    CHECK(!wifi_policy_should_move(&s_cfg, &v, &backoff, 1, true, 0, &better));
    CHECK(!wifi_policy_should_move(&s_cfg, &v, &backoff, -1, true, 0, &better));
    CHECK(!wifi_policy_should_move(&s_cfg, &v, &backoff, 7, true, 0, &better));
}

static void an_index_out_of_range_changes_nothing(void)
{
    wifi_policy_config_default(&s_cfg);
    wifi_backoff_t backoff;
    wifi_backoff_reset(&backoff);
    wifi_backoff_failed(&s_cfg, &backoff, -1, 0);
    wifi_backoff_failed(&s_cfg, &backoff, WIFI_POLICY_NETWORKS, 0);
    wifi_backoff_joined(&backoff, 99);
    const wifi_view_t all = view(true, true, true, true, true, true);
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
    RUN(the_preferred_visible_network_is_chosen);
    RUN(a_network_that_failed_waits_longer_each_time);
    RUN(while_one_waits_the_next_is_tried);
    RUN(the_preferred_network_is_rejoined_at_rest_only_and_strong);
    RUN(the_radio_sleeps_only_at_rest_once_joined);
    RUN(an_index_out_of_range_changes_nothing);
    return test_summary("test_wifi_policy");
}

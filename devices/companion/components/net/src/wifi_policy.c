/* net - which Wi-Fi network to join (see wifi_policy.h). */
#include "net/wifi_policy.h"

#include <string.h>

#include "constants.h"

void wifi_policy_config_default(wifi_policy_config_t *cfg)
{
    *cfg = (wifi_policy_config_t){
        .retry_base_ms = NET_WIFI_RETRY_BASE_MS,
        .retry_max_ms = NET_WIFI_RETRY_MAX_MS,
        .move_base_ms = NET_WIFI_LOOK_EVERY_MS,
        .move_max_ms = NET_WIFI_MOVE_RETRY_MAX_MS,
        .move_gain_db = NET_WIFI_MOVE_GAIN_DB,
    };
}

void wifi_backoff_reset(wifi_backoff_t *backoff)
{
    memset(backoff, 0, sizeof(*backoff));
}

static bool known(int network)
{
    return network >= 0 && network < WIFI_POLICY_NETWORKS;
}

/* The strongest of the networks configured and seen, each from its own time on (`from_ms`), the
 * first of the settings when two are as strong; `but` is left out (-1: none is). */
static int strongest(const wifi_view_t *view, const int64_t from_ms[WIFI_POLICY_NETWORKS],
                     int64_t at_ms, int but)
{
    int best = -1;
    for (int network = 0; network < WIFI_POLICY_NETWORKS; network++) {
        if (network != but && view->configured[network] && view->visible[network] &&
            at_ms >= from_ms[network] &&
            (best < 0 || view->rssi[network] > view->rssi[best])) {
            best = network;
        }
    }
    return best;
}

int wifi_policy_choose(const wifi_view_t *view, const wifi_backoff_t *backoff, int64_t now_ms)
{
    const int rested = strongest(view, backoff->retry_at_ms, view->began_ms, -1);
    return rested >= 0 ? rested : strongest(view, backoff->retry_at_ms, now_ms, -1);
}

int wifi_policy_move_to(const wifi_policy_config_t *cfg, const wifi_view_t *view,
                        const wifi_backoff_t *backoff, int current, int8_t rssi, bool idle,
                        int64_t now_ms)
{
    if (!idle || !known(current)) {
        return -1;
    }
    const int other = strongest(view, backoff->move_at_ms, now_ms, current);
    return other >= 0 && view->rssi[other] >= rssi + cfg->move_gain_db ? other : -1;
}

/* A wait doubled with each failure after the first, up to the longest. */
static int64_t doubled(int64_t first_ms, uint32_t failures, int64_t longest_ms)
{
    int64_t wait_ms = first_ms;
    for (uint32_t i = 1; i < failures && wait_ms < longest_ms; i++) {
        wait_ms *= 2;
    }
    return wait_ms < longest_ms ? wait_ms : longest_ms;
}

void wifi_backoff_failed(const wifi_policy_config_t *cfg, wifi_backoff_t *backoff, int network,
                         int64_t now_ms)
{
    if (!known(network)) {
        return;
    }
    const uint32_t failures = ++backoff->failures[network];
    backoff->retry_at_ms[network] =
        now_ms + doubled(cfg->retry_base_ms, failures, cfg->retry_max_ms);
    backoff->move_at_ms[network] = now_ms + doubled(cfg->move_base_ms, failures, cfg->move_max_ms);
}

void wifi_backoff_joined(wifi_backoff_t *backoff, int network)
{
    if (known(network)) {
        backoff->failures[network] = 0;
        backoff->retry_at_ms[network] = 0;
        backoff->move_at_ms[network] = 0;
    }
}

int64_t wifi_policy_next_try_ms(const wifi_view_t *view, const wifi_backoff_t *backoff,
                                int64_t now_ms)
{
    int64_t earliest = -1;
    for (int network = 0; network < WIFI_POLICY_NETWORKS; network++) {
        if (view->configured[network] && view->visible[network]) {
            const int64_t at = backoff->retry_at_ms[network] > now_ms
                                   ? backoff->retry_at_ms[network]
                                   : now_ms;
            earliest = earliest < 0 || at < earliest ? at : earliest;
        }
    }
    return earliest;
}

bool wifi_policy_old_rates(const wifi_backoff_t *backoff, int network)
{
    return known(network) &&
           backoff->failures[network] % NET_WIFI_OLD_RATES_TRY == NET_WIFI_OLD_RATES_TRY - 1;
}

wifi_sleep_t wifi_policy_sleep(bool idle, bool joined)
{
    return idle && joined ? WIFI_SLEEP_REST : WIFI_SLEEP_NEVER;
}

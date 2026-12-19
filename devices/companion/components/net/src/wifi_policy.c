/* net - which Wi-Fi network to join (see wifi_policy.h). */
#include "net/wifi_policy.h"

#include <string.h>

#include "constants.h"

void wifi_policy_config_default(wifi_policy_config_t *cfg)
{
    *cfg = (wifi_policy_config_t){
        .retry_base_ms = NET_WIFI_RETRY_BASE_MS,
        .retry_max_ms = NET_WIFI_RETRY_MAX_MS,
        .move_min_rssi_dbm = NET_WIFI_MOVE_MIN_RSSI_DBM,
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

/* Configured, seen, and its wait over. */
static bool ready(const wifi_view_t *view, const wifi_backoff_t *backoff, int network,
                  int64_t now_ms)
{
    return view->configured[network] && view->visible[network] &&
           now_ms >= backoff->retry_at_ms[network];
}

int wifi_policy_choose(const wifi_view_t *view, const wifi_backoff_t *backoff, int64_t now_ms)
{
    for (int network = 0; network < WIFI_POLICY_NETWORKS; network++) {
        if (ready(view, backoff, network, now_ms)) {
            return network;
        }
    }
    return -1;
}

bool wifi_policy_should_move(const wifi_policy_config_t *cfg, const wifi_view_t *view,
                             const wifi_backoff_t *backoff, int current, bool idle,
                             int64_t now_ms, int *better)
{
    if (!idle || !known(current)) {
        return false;
    }
    for (int network = 0; network < current; network++) {
        if (ready(view, backoff, network, now_ms) &&
            view->rssi[network] >= cfg->move_min_rssi_dbm) {
            *better = network;
            return true;
        }
    }
    return false;
}

void wifi_backoff_failed(const wifi_policy_config_t *cfg, wifi_backoff_t *backoff, int network,
                         int64_t now_ms)
{
    if (!known(network)) {
        return;
    }
    if (backoff->failures[network] < UINT8_MAX) {
        backoff->failures[network]++;
    }
    int64_t wait_ms = cfg->retry_base_ms;
    for (int i = 1; i < backoff->failures[network] && wait_ms < cfg->retry_max_ms; i++) {
        wait_ms *= 2;
    }
    backoff->retry_at_ms[network] = now_ms + (wait_ms < cfg->retry_max_ms ? wait_ms
                                                                          : cfg->retry_max_ms);
}

void wifi_backoff_joined(wifi_backoff_t *backoff, int network)
{
    if (known(network)) {
        backoff->failures[network] = 0;
        backoff->retry_at_ms[network] = 0;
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

wifi_sleep_t wifi_policy_sleep(bool idle, bool joined)
{
    return idle && joined ? WIFI_SLEEP_REST : WIFI_SLEEP_NEVER;
}

/*
 * net - which Wi-Fi network to join: the configured network of highest priority that the last
 * scan saw and that is not waiting after a failure; a preferred network is rejoined only at
 * rest, and only when it is strong enough not to be lost again at once. And when the radio may
 * sleep. Portable C: it runs unchanged in the host tests.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/** Networks in the configuration, the first preferred. */
#define WIFI_POLICY_NETWORKS 3

/** What the configuration and the last scan say of each network. */
typedef struct {
    bool configured[WIFI_POLICY_NETWORKS]; /**< A name is set for it. */
    bool visible[WIFI_POLICY_NETWORKS];    /**< The last scan saw it. */
    int8_t rssi[WIFI_POLICY_NETWORKS];     /**< Its strongest signal then, in dBm. */
} wifi_view_t;

typedef struct {
    int32_t retry_base_ms;    /**< The wait after a first failure; it doubles with each one. */
    int32_t retry_max_ms;     /**< The longest wait. */
    int8_t move_min_rssi_dbm; /**< A preferred network is rejoined only this strong. */
} wifi_policy_config_t;

/** Failures so far, network by network, and when each may be tried again. */
typedef struct {
    uint8_t failures[WIFI_POLICY_NETWORKS];
    int64_t retry_at_ms[WIFI_POLICY_NETWORKS];
} wifi_backoff_t;

/** @brief Fill a configuration with the values of config/constants.h. */
void wifi_policy_config_default(wifi_policy_config_t *cfg);

/** @brief No failure anywhere. */
void wifi_backoff_reset(wifi_backoff_t *backoff);

/**
 * @brief The network to join now: the configured, visible one of highest priority whose wait is
 * over.
 *
 * @return Its index, or -1 when there is none.
 */
int wifi_policy_choose(const wifi_view_t *view, const wifi_backoff_t *backoff, int64_t now_ms);

/**
 * @brief Whether to leave the network in use for a preferred one: at rest only, to a configured
 * network of higher priority that is visible, strong enough and not waiting.
 *
 * @param current The network in use.
 * @param idle Nothing is going on (no conversation): a move would cut nothing.
 * @param[out] better The network to move to, when the answer is yes.
 */
bool wifi_policy_should_move(const wifi_policy_config_t *cfg, const wifi_view_t *view,
                             const wifi_backoff_t *backoff, int current, bool idle,
                             int64_t now_ms, int *better);

/** @brief A network failed to join, or dropped soon after: it waits longer before the next try. */
void wifi_backoff_failed(const wifi_policy_config_t *cfg, wifi_backoff_t *backoff, int network,
                         int64_t now_ms);

/** @brief A network was joined: its failures are forgotten. */
void wifi_backoff_joined(wifi_backoff_t *backoff, int network);

/**
 * @brief When the first visible, configured network may be tried: `now_ms` when one may be
 * now, -1 when none is visible (a new scan is needed, not a wait).
 */
int64_t wifi_policy_next_try_ms(const wifi_view_t *view, const wifi_backoff_t *backoff,
                                int64_t now_ms);

/** How the radio sleeps between the access point's beacons. */
typedef enum {
    WIFI_SLEEP_NEVER, /**< Awake throughout: what arrives is heard at once. */
    WIFI_SLEEP_REST,  /**< Asleep between beacons: what arrives waits for the next wake. */
} wifi_sleep_t;

/**
 * @brief How the radio sleeps: only joined and at rest. Never during a session (a voice cannot
 * wait for a wake), never while joining: napping through a join, with the processor's speed
 * managed, gave up 4 joins in 10 after 15 s without an address, none in 6 awake (on the device,
 * 2026-12-19; why is not known).
 *
 * @param idle Nothing is going on (no conversation).
 * @param joined A network is joined and the device has its address.
 */
wifi_sleep_t wifi_policy_sleep(bool idle, bool joined);

#ifdef __cplusplus
}
#endif

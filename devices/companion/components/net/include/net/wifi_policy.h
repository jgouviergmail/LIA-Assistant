/*
 * net - which Wi-Fi network to join: of the configured networks the last scan saw, the strongest
 * that is not waiting after a failure, the first of the settings when two are as strong. The one
 * in use is left at rest only, for one clearly stronger. And with which rates a join is tried,
 * and when the radio may sleep. Portable C: it runs unchanged in the host tests.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/** Networks in the configuration; their order decides between two as strong. */
#define WIFI_POLICY_NETWORKS 3

/** What the configuration and the last scan say of each network. */
typedef struct {
    bool configured[WIFI_POLICY_NETWORKS]; /**< A name is set for it. */
    bool visible[WIFI_POLICY_NETWORKS];    /**< The last scan saw it. */
    int8_t rssi[WIFI_POLICY_NETWORKS];     /**< Its strongest signal then, in dBm. */
    int64_t began_ms;                      /**< When that scan began. */
} wifi_view_t;

typedef struct {
    int32_t retry_base_ms; /**< The wait after a first failure; it doubles with each one. */
    int32_t retry_max_ms;  /**< The longest wait. */
    int32_t move_base_ms;  /**< The same two for leaving a network in use, which costs the */
    int32_t move_max_ms;   /**< device its connection for a while: far longer. */
    int8_t move_gain_db;   /**< The one in use is left only for one this much stronger. */
} wifi_policy_config_t;

/** Failures so far, network by network, and when each may be tried again. */
typedef struct {
    uint32_t failures[WIFI_POLICY_NETWORKS];
    int64_t retry_at_ms[WIFI_POLICY_NETWORKS]; /**< When none is in use. */
    int64_t move_at_ms[WIFI_POLICY_NETWORKS];  /**< When one in use may be left for it. */
} wifi_backoff_t;

/** @brief Fill a configuration with the values of config/constants.h. */
void wifi_policy_config_default(wifi_policy_config_t *cfg);

/** @brief No failure anywhere. */
void wifi_backoff_reset(wifi_backoff_t *backoff);

/**
 * @brief The network to join now: the strongest of those configured and visible whose wait is
 * over. One that failed just before the scan lets the next have its turn, when there is one,
 * however long the scan lasted.
 *
 * @return Its index, or -1 when there is none.
 */
int wifi_policy_choose(const wifi_view_t *view, const wifi_backoff_t *backoff, int64_t now_ms);

/**
 * @brief The network to leave the one in use for: at rest only, the strongest of the others, when
 * it is clearly stronger than what the device has now and is not waiting.
 *
 * @param current The network in use.
 * @param rssi Its signal now, in dBm, as the connection itself reads it.
 * @param idle Nothing is going on (no conversation): a move would cut nothing.
 * @return Its index, or -1 to stay.
 */
int wifi_policy_move_to(const wifi_policy_config_t *cfg, const wifi_view_t *view,
                        const wifi_backoff_t *backoff, int current, int8_t rssi, bool idle,
                        int64_t now_ms);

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

/**
 * @brief Whether the next join of a network is tried with the 802.11b rates, the oldest and the
 * slowest.
 *
 * The device does without. With them, once its network had failed for a moment, it carried too
 * little for a voice until it joined again, at the same signal; without them it was back within
 * seconds (measured on the device, COMPANION_QUALITY.md, R50). But an access point may take no
 * device without them: one that keeps refusing is tried with them now and then.
 */
bool wifi_policy_old_rates(const wifi_backoff_t *backoff, int network);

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

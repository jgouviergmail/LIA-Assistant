/*
 * net - the device's connection: Wi-Fi with the person's three networks, and the time (the
 * board's clock at start, then a time server, written back to the board's clock).
 *
 * One task owns the Wi-Fi: it scans, joins the network the policy chooses (wifi_policy.h), waits
 * longer after each failure, moves to a clearly stronger network at rest, and asks the one in use
 * what it carries (link_watch.h). The other tasks read its status. Its log names networks by their
 * rank (1 to 3), never by their name.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "esp_err.h"
#include "net/link_watch.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    NET_UNCONFIGURED, /**< No network in the person's settings. */
    NET_SEARCHING,    /**< Scanning, or waiting before the next try. */
    NET_JOINING,
    NET_CONNECTED,
    NET_BROKEN,       /**< The Wi-Fi could not start. */
} net_phase_t;

typedef struct {
    net_phase_t phase;
    int network;      /**< The network in use, 0..2 (its rank minus one); -1 for none. */
    char ssid[33];    /**< Its name, for the status card. */
    int8_t rssi;      /**< Its signal when connected, in dBm. */
    int32_t carries;  /**< What it carries, in bytes per second each way; or LINK_UNKNOWN. */
    uint32_t answers; /**< How many times a network said it since the device started. */
    bool clock_set;   /**< The time is known: from the board's clock, or from the server. */
    bool clock_from_server; /**< The server gave it since the device started. */
    uint32_t joins;   /**< Networks joined since the device started. */
} net_status_t;

/**
 * @brief Set the time zone, take the time from the board's clock, and start the Wi-Fi if the
 * settings name a network. Once.
 *
 * @return ESP_OK; the device lives on without network otherwise.
 */
esp_err_t net_start(void);

/** @brief What the connection is doing now. */
void net_get_status(net_status_t *out);

/**
 * @brief Whether nothing is going on (no conversation): only then may the network change, and
 *        only then may the radio sleep, between the access point's beacons
 *        (NET_REST_LISTEN_BEACONS; a voice cannot wait for its wakes). The device starts at rest.
 */
void net_set_idle(bool idle);

/**
 * @brief Whether the network is too weak for a voice (link_too_weak()); never when the settings
 *        name none, or the Wi-Fi could not start: that is no network's weakness. From any task.
 *
 * @param need What the voice asks, in bytes per second each way.
 */
bool net_too_weak(uint32_t need);

/** @brief Have the network in use asked again, as soon as it can be, what it carries. */
void net_ask_link(void);

#ifdef __cplusplus
}
#endif

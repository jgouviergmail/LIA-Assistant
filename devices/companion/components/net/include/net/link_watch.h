/*
 * net - when to ask the network in use what it carries (link_probe.h), which of its answers to
 * believe, and what they mean for a voice.
 *
 * It is asked at rest only: soon after a join or a conversation, then now and then, and at once
 * when the signal has moved the way that may change the answer, or when a press was held back.
 * One that carries plenty for any voice is asked once; under that, twice, and the better of the
 * two is kept: a moment's trouble is not the network's.
 *
 * The echoes are sent back by the access point's own side, which may answer them slowly on
 * purpose, or not at all: that says nothing of the network, and a device that took it for a weak
 * network would never listen there. So one that never answered is not known; and what it answers
 * close by, on a strong signal, is taken for its own pace: only well under it is the network slow.
 *
 * Portable C with an injected clock (milliseconds).
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "net/wifi_policy.h"

#ifdef __cplusplus
extern "C" {
#endif

/** What a network carries when nobody knows. */
#define LINK_UNKNOWN (-1)

typedef struct {
    struct {
        bool answered;  /**< Its access point has answered since the device started. */
        int32_t own;    /**< The most it answered close by, in bytes per second; 0: never heard
                             from there. */
    } points[WIFI_POLICY_NETWORKS];
    int network;        /**< The one in use. */
    int64_t due_ms;     /**< When it is asked next. */
    bool again;         /**< The second time of an asking. */
    int32_t first;      /**< What the first time said. */
    int32_t last;       /**< What came of the last asking; LINK_UNKNOWN before any. */
    int8_t rssi;        /**< The signal then, in dBm. */
} link_watch_t;

void link_watch_init(link_watch_t *watch);

/** @brief The network `network` (0..2) was just joined. */
void link_watch_joined(link_watch_t *watch, int network, int64_t now_ms);

/** @brief A conversation is under way: told again and again while it lasts. */
void link_watch_busy(link_watch_t *watch, int64_t now_ms);

/** @brief Have it asked now. */
void link_watch_ask(link_watch_t *watch, int64_t now_ms);

/** @brief Whether to send a burst now. @param rssi The signal in dBm; 0 when it is not known. */
bool link_watch_due(const link_watch_t *watch, int8_t rssi, int64_t now_ms);

/**
 * @brief What a burst said.
 *
 * @param carried link_burst_carried() at its end.
 * @param rssi The signal it went on, in dBm.
 * @param[out] carries What the network carries, in bytes per second each way, or LINK_UNKNOWN;
 *        written only when it is settled.
 * @return false when it is to be asked once more first.
 */
bool link_watch_heard(link_watch_t *watch, int32_t carried, int8_t rssi, int64_t now_ms,
                      int32_t *carries);

/**
 * @brief Whether the network is too weak for a voice.
 *
 * @param joined A network is joined.
 * @param carries What it carries, in bytes per second each way; LINK_UNKNOWN is no reason to
 *        refuse it.
 * @param unjoined_ms For how long none has been joined (not read when one is).
 * @param need What the voice asks of it, likewise.
 */
bool link_too_weak(bool joined, int32_t carries, int64_t unjoined_ms, uint32_t need);

#ifdef __cplusplus
}
#endif

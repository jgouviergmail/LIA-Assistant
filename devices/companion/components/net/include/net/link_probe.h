/*
 * net - what the network in use carries, found out by a short burst of echoes (« ping ») to the
 * access point's own side: how many bytes per second go there and come back. The signal does not
 * tell it: at one same signal a conversation went whole and another lost half of its words
 * (2026-12-26). The echoes go a few at a time, as many as the network stack keeps answers. They
 * come back in the order they went: one overtaken by a later one is lost, and another goes in its
 * place at once. When nothing comes back at all, those on their way are given up after a while.
 *
 * Portable C: the messages and the counting run unchanged in the host tests; the socket is
 * port/net.c's.
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "constants.h"

#ifdef __cplusplus
extern "C" {
#endif

/** An echo's header, then what it carries. */
#define LINK_ECHO_HEADER_BYTES 8
#define LINK_ECHO_BYTES (LINK_ECHO_HEADER_BYTES + NET_LINK_ECHO_PAYLOAD_BYTES)

/** @brief Write the echo request `number` of the asker `id` (RFC 792), whole. */
void link_echo_write(uint8_t out[LINK_ECHO_BYTES], uint16_t id, uint16_t number);

/**
 * @brief Read a packet as the stack hands it (its IPv4 header first): the answer to one of ours?
 *
 * @param packet Its first bytes: the two headers are enough.
 * @param len How many there are.
 * @param[out] number Which echo it answers; written only when it is one.
 */
bool link_echo_read(const uint8_t *packet, size_t len, uint16_t id, uint16_t *number);

/** One burst under way. */
typedef struct {
    struct {
        bool flying;
        uint16_t number;
        int64_t sent_ms;
    } way[NET_LINK_WINDOW]; /**< The echoes on their way. */
    uint16_t next;          /**< The next one's number. */
    int answered;
    int lost;
    int64_t began_ms;
} link_burst_t;

/** @brief A burst begins; its first echo is numbered `first`. */
void link_burst_start(link_burst_t *burst, uint16_t first, int64_t now_ms);

/**
 * @brief The echo to send now, if there is room on the way for one more.
 *
 * @param[out] number Its number: it counts as sent from now.
 * @return false when as many as allowed are on their way.
 */
bool link_burst_next(link_burst_t *burst, int64_t now_ms, uint16_t *number);

/** @brief The echo `number` came back: those that went before it are lost. One this burst does not
 *  wait for changes nothing. */
void link_burst_answered(link_burst_t *burst, uint16_t number);

/** @brief Enough came back, or the burst has lasted long enough. */
bool link_burst_over(const link_burst_t *burst, int64_t now_ms);

/** @brief What a voice would get through since the burst began, in bytes per second, each way:
 *  what came back, each loss counted for the time it costs a voice (NET_LINK_LOSS_COST_MS). */
int32_t link_burst_carried(const link_burst_t *burst, int64_t now_ms);

#ifdef __cplusplus
}
#endif

/*
 * net - one burst of echoes (net/link_probe.h) to the access point's own side: the gateway of the
 * network in use.
 */
#pragma once

#include <stdbool.h>

#include "net/link_probe.h"

/**
 * @brief Send a burst and read its answers, on the caller's task, NET_LINK_BURST_MAX_MS at most.
 *
 * @param[out] burst What came of it.
 * @param go_on Asked again and again while it lasts: false gives it up.
 * @return false when it was given up, or could not be sent at all: it says nothing then.
 */
bool link_echo_burst(link_burst_t *burst, bool (*go_on)(void));

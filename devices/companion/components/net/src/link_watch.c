/* net - when to ask what the network carries, and what is believed of it (see link_watch.h). */
#include "net/link_watch.h"

#include <string.h>

#include "constants.h"

void link_watch_init(link_watch_t *watch)
{
    memset(watch, 0, sizeof(*watch));
    watch->last = LINK_UNKNOWN;
}

/* The next asking starts over, soon: nothing said before it counts any more. */
static void start_over(link_watch_t *watch, int64_t now_ms)
{
    watch->due_ms = now_ms + NET_LINK_FIRST_MS;
    watch->again = false;
    watch->rssi = 0;
}

void link_watch_joined(link_watch_t *watch, int network, int64_t now_ms)
{
    watch->network = network;
    watch->last = LINK_UNKNOWN;
    start_over(watch, now_ms);
}

void link_watch_busy(link_watch_t *watch, int64_t now_ms)
{
    start_over(watch, now_ms);
}

void link_watch_ask(link_watch_t *watch, int64_t now_ms)
{
    watch->due_ms = now_ms;
}

static bool is_low(int32_t carries)
{
    return carries != LINK_UNKNOWN && carries < NET_LINK_PLENTY_BYTES_PER_S;
}

bool link_watch_due(const link_watch_t *watch, int8_t rssi, int64_t now_ms)
{
    if (now_ms >= watch->due_ms) {
        return true;
    }
    if (watch->again || rssi == 0 || watch->rssi == 0) {
        return false;
    }
    /* Only a better signal may lift a low answer, only a worse one may lower the others. */
    const int moved = rssi - watch->rssi;
    return is_low(watch->last) ? moved >= NET_LINK_SIGNAL_STEP_DB
                               : moved <= -NET_LINK_SIGNAL_STEP_DB;
}

/* What the network in use carries, as far as its access point's answers tell it. */
static int32_t believed(link_watch_t *watch, int32_t carried, int8_t rssi)
{
    const int point = watch->network;
    const bool close_by = rssi != 0 && rssi >= NET_LINK_STRONG_DBM;
    watch->points[point].answered = watch->points[point].answered || carried > 0;
    if (close_by && carried > watch->points[point].own) {
        watch->points[point].own = carried;
    }
    if (!is_low(carried)) {
        return carried;
    }
    if (close_by || !watch->points[point].answered) {
        return LINK_UNKNOWN;
    }
    const int32_t own = watch->points[point].own;
    return own > 0 && carried >= own / 2 ? LINK_UNKNOWN : carried;
}

bool link_watch_heard(link_watch_t *watch, int32_t carried, int8_t rssi, int64_t now_ms,
                      int32_t *carries)
{
    if (is_low(carried) && !watch->again) {
        watch->again = true;
        watch->first = carried;
        watch->due_ms = now_ms + NET_LINK_AGAIN_MS;
        return false;
    }
    const int32_t best = watch->again && watch->first > carried ? watch->first : carried;
    watch->again = false;
    watch->due_ms = now_ms + NET_LINK_EVERY_MS;
    watch->rssi = rssi;
    watch->last = believed(watch, best, rssi);
    *carries = watch->last;
    return true;
}

bool link_too_weak(bool joined, int32_t carries, int64_t unjoined_ms, uint32_t need)
{
    if (!joined) {
        return unjoined_ms >= NET_LINK_GRACE_MS;
    }
    return carries != LINK_UNKNOWN && carries < (int64_t)need;
}

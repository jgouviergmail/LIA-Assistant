/*
 * display_out - the cadence: how often the face is redrawn, from how busy its core is.
 *
 * The face is drawn on the core that also encodes the person's voice. While they speak at length,
 * the two may leave the core no time of its own, and its watchdog restarts the device (seen
 * 17/12). Short of time, the face first lets larger changes wait (`tight`, present.h: slow motion
 * pays, fast motion keeps its rate); shorter still for a while in a row (a change of face takes
 * the core there for half a second, and passes), it is drawn at a slower rate, which takes the
 * drawing's share down as much, and goes back to the full rate once that rate would leave the
 * core room again, and not before a while. The face moves the same at any rate (its time is
 * measured): only its smoothness changes. Portable C: it runs unchanged in the host tests.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    int full_rate_hz;          /**< Frames per second with room to spare ... */
    int slow_rate_hz;          /**< ... and while the core is short of time. */
    float tight_below;         /**< The core's idle share under which larger changes of the face
                                    wait (present.h): the first answer to a busy core. */
    float ease_above;          /**< The idle share from which they no longer do. */
    float slow_below;          /**< The core's idle share under which the face slows down ... */
    uint32_t slow_after_ms;    /**< ... once it has stayed under it this long in a row: a burst
                                    (a change of face) passes at the full rate. */
    float full_above;          /**< The idle share the full rate would leave (the drawing taking
                                    more as the rate grows), from which it goes back to it. */
    uint32_t slow_at_least_ms; /**< Slowed, it stays so at least this long. */
} cadence_config_t;

typedef struct {
    cadence_config_t cfg;
    bool tight;        /**< Short of time: larger changes wait. Always so while slow. */
    bool slow;         /**< At the slow rate. */
    uint32_t short_ms; /**< At the full rate: for how long in a row the core has been under the
                            idle share that slows the face. */
    uint32_t slow_ms;  /**< At the slow rate: for this long. */
    uint32_t changes;  /**< Changes of rate so far, for the log. */
} cadence_t;

/** @brief Fill a configuration with the values of config/constants.h. */
void cadence_config_default(cadence_config_t *cfg);

/** @brief Start at the full rate. */
void cadence_init(cadence_t *cadence, const cadence_config_t *cfg);

/**
 * @brief What the core did over the last `window_ms`: the share of it no task used, and the share
 * the drawing used (0 to 1). A reading that makes no sense (an empty window, a share that is not
 * a number) changes nothing.
 */
void cadence_update(cadence_t *cadence, uint32_t window_ms, float idle_share,
                    float drawing_share);

/** @brief How long a frame lasts at the present rate, in microseconds. */
uint32_t cadence_period_us(const cadence_t *cadence);

#ifdef __cplusplus
}
#endif

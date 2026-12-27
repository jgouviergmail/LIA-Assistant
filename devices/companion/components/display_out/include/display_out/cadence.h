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
    bool slow;         /**< Slowed for want of time: at the slow rate until the core has room. */
    bool held;         /**< Held at the slow rate whatever room the core has (cadence_hold). */
    uint32_t short_ms; /**< At the full rate: for how long in a row the core has been under the
                            idle share that slows the face. */
    uint32_t slow_ms;  /**< At the slow rate: for this long. */
    uint32_t changes;  /**< Changes of rate so far, for the log. */
    int32_t owed_us;   /**< The time measured the face has not been given yet (cadence_step_us);
                            negative: given ahead. Within the step's slack. */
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

/**
 * @brief Hold the slow rate, or let it go: for a moment that needs the core for something else
 * than the face (a conversation whose microphone stays open through an echo canceller).
 *
 * Held, the face is drawn at the slow rate whatever room the core has. What the core's room
 * says goes on being followed underneath (larger changes wait only while it is short of time),
 * and is what the rate goes back to, at once, when the hold is let go.
 */
void cadence_hold(cadence_t *cadence, bool held);

/** @brief Whether the face is drawn at the slow rate now: for want of time, or held there. */
bool cadence_slowed(const cadence_t *cadence);

/** @brief How long a frame lasts at the present rate, in microseconds. */
uint32_t cadence_period_us(const cadence_t *cadence);

/**
 * @brief The step the face is given for a frame that came `elapsed_us` after the last one.
 *
 * A whole number of periods when the frame came within DISPLAY_CADENCE_STEP_SLACK_US of one (a
 * task woken on the millisecond comes a little early or late): the face's time between frames is
 * then the same frame after frame, and what it works out for a step is kept (eyes.h,
 * eyes_steps_worked_out). What a whole step took or left of the time measured is owed to the
 * next frame: the face's clock stays the frames' own, to that slack, even when every frame comes
 * late. Any other frame is given the time owed as it is; never a step of nothing for a frame
 * that took time.
 */
uint32_t cadence_step_us(cadence_t *cadence, uint32_t elapsed_us, uint32_t period_us);

#ifdef __cplusplus
}
#endif

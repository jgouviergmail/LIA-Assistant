/*
 * inputs - the task that senses: the touch screen, the motion sensor, the buttons (ESP-IDF side).
 *
 * One round every 1/INPUTS_MOTION_HZ: the touch controller if it signalled or a finger is on it,
 * the motion sensor, and every few rounds the buttons. A round that starts late starts a new
 * schedule rather than catching up: a burst of stale readings is worth nothing. The task is
 * watched: if it stalls, the device restarts rather than stop answering to the person.
 */
#include "inputs/sense.h"

#include <math.h>
#include <string.h>

#include "board/board.h"
#include "constants.h"
#include "esp_log.h"
#include "esp_task_wdt.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "inputs/buttons.h"
#include "inputs/gesture.h"
#include "inputs/jolt.h"
#include "inputs/motion.h"
#include "inputs/rotation.h"

#define ROUND_MS (1000 / INPUTS_MOTION_HZ)
#define BUTTON_EVERY_US (1000000 / INPUTS_BUTTON_HZ)
#define GRAVITY_EVERY_US (1000000 / INPUTS_GRAVITY_HZ)

_Static_assert(pdMS_TO_TICKS(ROUND_MS) >= 1, "a round lasts at least one tick");

static const board_button_t k_board_button[INPUTS_BUTTON_COUNT] = {
    [INPUTS_BUTTON_BOOT] = BOARD_BUTTON_BOOT,
    [INPUTS_BUTTON_PWR] = BOARD_BUTTON_PWR,
};

static sense_sink_t s_sink;
static TaskHandle_t s_task;
static gesture_t s_gesture;
static motion_t s_motion;
static rotation_t s_rotation;
static jolt_trace_t s_jolts;
static button_t s_buttons[INPUTS_BUTTON_COUNT];

/* The figures of the round, added to the shared ones at its end. */
static sense_stats_t s_round;
static portMUX_TYPE s_lock = portMUX_INITIALIZER_UNLOCKED;
static sense_stats_t s_stats;

/* What the sink was last told. */
static bool s_told_down;
static float s_told_x;
static float s_told_y;
static bool s_posture_known;
static int64_t s_posture_told_us;
static float s_up[3];

/* Bring-up: one touch as the controller reported it (INPUTS_LOG_TOUCHES). */
static const char *TAG = "sense";
static struct {
    bool on;
    int64_t from_us;
    int64_t last_us;
    uint32_t samples;
    uint32_t longest_gap_us;
    float min_x;
    float max_x;
    float min_y;
    float max_y;
    float x;
    float y;
    float path;
} s_trace;

static void trace_end(const char *how)
{
    if (INPUTS_LOG_TOUCHES && s_trace.on) {
        ESP_LOGI(TAG,
                 "touch %s: %u ms, %u samples, longest gap %u ms, box %dx%d at (%d,%d), "
                 "path %d px, %d turns back",
                 how, (unsigned)((s_trace.last_us - s_trace.from_us) / 1000),
                 (unsigned)s_trace.samples, (unsigned)(s_trace.longest_gap_us / 1000),
                 (int)(s_trace.max_x - s_trace.min_x), (int)(s_trace.max_y - s_trace.min_y),
                 (int)s_trace.min_x, (int)s_trace.min_y, (int)s_trace.path, s_gesture.reversals);
    }
    s_trace.on = false;
}

static void trace_sample(int64_t now_us, const board_touch_t *touch)
{
    if (!touch->down) {
        trace_end("lifted");
        return;
    }
    const float x = (float)touch->x;
    const float y = (float)touch->y;
    if (!s_trace.on) {
        memset(&s_trace, 0, sizeof(s_trace));
        s_trace.on = true;
        s_trace.from_us = now_us;
        s_trace.last_us = now_us;
        s_trace.min_x = s_trace.max_x = s_trace.x = x;
        s_trace.min_y = s_trace.max_y = s_trace.y = y;
    }
    const uint32_t gap_us = (uint32_t)(now_us - s_trace.last_us);
    s_trace.longest_gap_us = gap_us > s_trace.longest_gap_us ? gap_us : s_trace.longest_gap_us;
    s_trace.path += hypotf(x - s_trace.x, y - s_trace.y);
    s_trace.min_x = x < s_trace.min_x ? x : s_trace.min_x;
    s_trace.max_x = x > s_trace.max_x ? x : s_trace.max_x;
    s_trace.min_y = y < s_trace.min_y ? y : s_trace.min_y;
    s_trace.max_y = y > s_trace.max_y ? y : s_trace.max_y;
    s_trace.x = x;
    s_trace.y = y;
    s_trace.last_us = now_us;
    s_trace.samples++;
}

static void deliver(const inputs_event_t *events, int count)
{
    for (int i = 0; i < count; i++) {
        if ((unsigned)events[i].kind < INPUTS_KIND_COUNT) {
            s_round.events[events[i].kind]++;
        }
        if (s_sink.event != NULL) {
            s_sink.event(&events[i], s_sink.ctx);
        }
    }
}

static void sense_touch(int64_t now_us)
{
    inputs_event_t events[INPUTS_MAX_EVENTS];
    float x;
    float y;
    const bool signalled = board_touch_signalled();
    if (signalled || gesture_finger(&s_gesture, &x, &y)) {
        board_touch_t touch;
        s_round.touch_reads++;
        const esp_err_t err = board_touch_read(&touch);
        if (err == ESP_OK) {
            trace_sample(now_us, &touch);
            deliver(events, gesture_feed(&s_gesture, (uint64_t)now_us, touch.down, (float)touch.x,
                                         (float)touch.y, events));
        } else if (err != ESP_ERR_NOT_FOUND) {
            /* No report is no failure: the 1.75C's controller has one every 30 ms or so. */
            s_round.touch_failures++;
        }
    }
    deliver(events, gesture_tick(&s_gesture, (uint64_t)now_us, events));
    const bool down = gesture_finger(&s_gesture, &x, &y);
    if (!down && s_trace.on) {
        trace_end("lost"); /* the controller went silent and the finger was taken as lifted */
    }
    if (down != s_told_down || (down && (x != s_told_x || y != s_told_y))) {
        s_told_down = down;
        s_told_x = x;
        s_told_y = y;
        if (s_sink.finger != NULL) {
            s_sink.finger(down, x, y, s_sink.ctx);
        }
    }
}

/* The turns: the gyroscope's offset learned while the accelerometer finds the device still, the
 * rates told, the fastest of the round kept for the log. */
static void sense_turns(int64_t now_us, const board_motion_t *motion)
{
    inputs_event_t events[INPUTS_MAX_EVENTS];
    const float read[3] = {motion->tip_dps, motion->turn_dps, motion->spin_dps};
    deliver(events, rotation_feed(&s_rotation, (uint64_t)now_us, read, motion_still(&s_motion),
                                  events));
    float rates[3];
    rotation_rates(&s_rotation, rates);
    for (int axis = 0; axis < 3; axis++) {
        if (fabsf(rates[axis]) > fabsf(s_round.turn_peak_dps[axis])) {
            s_round.turn_peak_dps[axis] = rates[axis];
        }
    }
    s_round.turning_known = rotation_ready(&s_rotation);
    if (s_sink.turning != NULL) {
        s_sink.turning(rates[0], rates[1], rates[2], s_sink.ctx);
    }
}

static void sense_motion(int64_t now_us)
{
    inputs_event_t events[INPUTS_MAX_EVENTS];
    board_motion_t motion;
    const esp_err_t err = board_motion_read(&motion);
    if (err == ESP_OK) {
        s_round.motion_samples++;
        const float *accel = motion.accel_g;
        if (INPUTS_LOG_JOLTS) {
            /* Bring-up: what a knock and a set-down read on this device (jolt.h). Figures only. */
            float up[3];
            motion_gravity(&s_motion, &up[0], &up[1], &up[2]);
            const float moved[3] = {accel[0] - up[0], accel[1] - up[1], accel[2] - up[2]};
            jolt_t jolt;
            if (jolt_feed(&s_jolts, (uint64_t)now_us, moved, motion_still(&s_motion), &jolt)) {
                ESP_LOGI(TAG, "jolt: peak %d mg on %c, %d ms, %s", (int)(jolt.peak_g * 1000.0f),
                         "xyz"[jolt.axis], (int)jolt.duration_ms,
                         jolt.rested ? "from rest" : "while moved");
            }
        }
        deliver(events, motion_feed(&s_motion, (uint64_t)now_us, accel[0], accel[1], accel[2],
                                    events));
        sense_turns(now_us, &motion);
        s_posture_known = true;
        if (s_sink.posture != NULL) {
            float now[3];
            motion_posture(&s_motion, &now[0], &now[1], &now[2]);
            s_sink.posture(now[0], now[1], now[2], s_sink.ctx);
        }
    } else if (err != ESP_ERR_NOT_FINISHED) {
        s_round.motion_failures++;
    }
    if (s_posture_known && (s_posture_told_us == 0 ||
                            now_us - s_posture_told_us >= (int64_t)GRAVITY_EVERY_US)) {
        s_posture_told_us = now_us;
        motion_gravity(&s_motion, &s_up[0], &s_up[1], &s_up[2]);
        if (s_sink.gravity != NULL) {
            s_sink.gravity(s_up[0], s_up[1], s_up[2], s_sink.ctx);
        }
    }
}

static void sense_buttons(int64_t now_us)
{
    for (int b = 0; b < INPUTS_BUTTON_COUNT; b++) {
        inputs_event_t event;
        const bool pressed = board_button_pressed(k_board_button[b]);
        if (button_feed(&s_buttons[b], (uint64_t)now_us, pressed, &event) == 1) {
            deliver(&event, 1);
        }
    }
}

/* Add the round's figures to the shared ones. */
static void publish_round(void)
{
    taskENTER_CRITICAL(&s_lock);
    s_stats.loops += s_round.loops;
    s_stats.late_loops += s_round.late_loops;
    s_stats.touch_reads += s_round.touch_reads;
    s_stats.touch_failures += s_round.touch_failures;
    s_stats.motion_samples += s_round.motion_samples;
    s_stats.motion_failures += s_round.motion_failures;
    for (int k = 0; k < INPUTS_KIND_COUNT; k++) {
        s_stats.events[k] += s_round.events[k];
    }
    memcpy(s_stats.up, s_up, sizeof(s_stats.up));
    s_stats.turning_known = s_round.turning_known;
    for (int axis = 0; axis < 3; axis++) {
        if (fabsf(s_round.turn_peak_dps[axis]) > fabsf(s_stats.turn_peak_dps[axis])) {
            s_stats.turn_peak_dps[axis] = s_round.turn_peak_dps[axis];
        }
    }
    taskEXIT_CRITICAL(&s_lock);
    const bool turning_known = s_round.turning_known;
    memset(&s_round, 0, sizeof(s_round));
    s_round.turning_known = turning_known; /* a round without a sample says nothing new */
}

static void sense_task(void *arg)
{
    (void)arg;
    esp_task_wdt_add(NULL);
    const board_caps_t *caps = board_caps();
    TickType_t wake = xTaskGetTickCount();
    int64_t buttons_us = 0;
    for (;;) {
        if (xTaskDelayUntil(&wake, pdMS_TO_TICKS(ROUND_MS)) == pdFALSE) {
            s_round.late_loops++;
            wake = xTaskGetTickCount(); /* a new schedule, no burst to catch up */
        }
        const int64_t now_us = esp_timer_get_time();
        s_round.loops++;
        if (caps->touch) {
            sense_touch(now_us);
        }
        if (caps->imu) {
            sense_motion(now_us);
        }
        if (now_us - buttons_us >= (int64_t)BUTTON_EVERY_US) {
            buttons_us = now_us;
            sense_buttons(now_us);
        }
        publish_round();
        esp_task_wdt_reset();
    }
}

esp_err_t sense_start(const sense_sink_t *sink)
{
    if (s_task != NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    s_sink = sink != NULL ? *sink : (sense_sink_t){0};
    gesture_config_t gesture_cfg;
    gesture_config_default(&gesture_cfg);
    /* The gestures were tuned on the 1.8's pixels: another panel's are read as the same motion. */
    gesture_config_scale(&gesture_cfg, board_display_touch_scale());
    gesture_init(&s_gesture, &gesture_cfg);
    motion_config_t motion_cfg;
    motion_config_default(&motion_cfg);
    motion_init(&s_motion, &motion_cfg);
    rotation_config_t rotation_cfg;
    rotation_config_default(&rotation_cfg);
    rotation_init(&s_rotation, &rotation_cfg);
    jolt_config_t jolt_cfg;
    jolt_config_default(&jolt_cfg);
    jolt_init(&s_jolts, &jolt_cfg);
    for (int b = 0; b < INPUTS_BUTTON_COUNT; b++) {
        button_config_t button_cfg;
        button_config_default(&button_cfg, (inputs_button_t)b);
        button_init(&s_buttons[b], (inputs_button_t)b, &button_cfg);
    }
    if (xTaskCreatePinnedToCore(sense_task, "sense", INPUTS_TASK_STACK_BYTES, NULL,
                                INPUTS_TASK_PRIORITY, &s_task, INPUTS_TASK_CORE) != pdPASS) {
        s_task = NULL;
        return ESP_ERR_NO_MEM;
    }
    return ESP_OK;
}

void sense_take_stats(sense_stats_t *out)
{
    taskENTER_CRITICAL(&s_lock);
    *out = s_stats;
    s_stats = (sense_stats_t){0};
    taskEXIT_CRITICAL(&s_lock);
    /* In bytes on this port: what the deepest round so far left of the task's stack. */
    out->stack_left = s_task != NULL ? (uint32_t)uxTaskGetStackHighWaterMark(s_task) : 0u;
}

/*
 * Board interface: everything the firmware asks of the hardware it runs on.
 *
 * One binary for every board the firmware knows: board_init() recognises the board from what
 * answers on its I2C bus (board_models.h) and reads its profile once; no pin but that bus's is
 * driven before. No other component names a pin.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>
#include <time.h>

#include "board/board_models.h"
#include "board/touch_report.h"
#include "driver/i2c_master.h"
#include "esp_err.h"
#include "esp_lcd_types.h"

#ifdef __cplusplus
extern "C" {
#endif

/** What the board is, and what answered at boot. A missing peripheral is a fact, not a fault. */
typedef struct {
    board_model_t model; /**< BOARD_MODEL_UNKNOWN: nothing but the I2C bus was driven. */
    bool expander;
    bool pmu;
    bool display;
    bool touch;
    bool imu;
    bool rtc;
    bool codec;
} board_caps_t;

/** The buttons of the board. */
typedef enum {
    BOARD_BUTTON_BOOT = 0, /**< The listening button. */
    BOARD_BUTTON_PWR,      /**< The second button. */
    BOARD_BUTTON_COUNT,
} board_button_t;

/**
 * @brief Bring the board up: the I2C bus, what answers on it (the board), the power rails, the
 *        resets, the touch controller, the sensors, the display.
 *
 * Never aborts on a peripheral that does not answer: the capability is reported absent and the
 * boot goes on. On a board the firmware does not know, no pin but the I2C bus's is driven (an
 * AXP2101 on it has had its audio rail set, as on every known board).
 *
 * @param[out] caps What answered. May be NULL.
 * @return ESP_OK when the display is usable; ESP_ERR_NOT_FOUND on an unknown board; another
 *         error code otherwise.
 */
esp_err_t board_init(board_caps_t *caps);

/** @brief The capabilities found by board_init(). */
const board_caps_t *board_caps(void);

/** @brief Visible width of the display, in pixels; 0 on an unknown board. */
uint16_t board_display_width(void);

/** @brief Visible height of the display, in pixels; 0 on an unknown board. */
uint16_t board_display_height(void);

/** @brief Whether the display's visible area is the disc inscribed in its square (the 1.75C). */
bool board_display_round(void);

/**
 * @brief This panel's pixels for one pixel of the 1.8's, on which the gestures were tuned: a
 *        finger's motion in pixels, read alike on both (1 on the 1.8).
 */
float board_display_touch_scale(void);

/** @brief The display panel, or NULL when the display is absent. */
esp_lcd_panel_handle_t board_panel(void);

/** @brief The display's IO handle (transfer-done events), or NULL. */
esp_lcd_panel_io_handle_t board_panel_io(void);

/**
 * @brief Set the display brightness.
 *
 * @param percent 0 (dark) to 100 (the panel's maximum).
 * @return ESP_OK, or ESP_ERR_INVALID_STATE without a display.
 */
esp_err_t board_display_set_brightness(uint8_t percent);

/** An edge of the panel's tearing signal: when its line changed, and to which level. */
typedef struct {
    int64_t at_us; /**< By the clock of esp_timer_get_time(); late when the interrupt waited. */
    bool high;
} board_display_sync_edge_t;

/**
 * @brief Take the edges of the panel's tearing signal seen since the last call, oldest first.
 *
 * The panel changes that line between two scans of its own memory: from its edges the scan's
 * row is known at any time (display_out/scan_clock.h). For one task only. A few are kept
 * (BOARD_SYNC_EDGES_KEPT): a caller that comes late finds the oldest, the later ones lost. A
 * line that changes more often than a panel's is left alone for good.
 *
 * @param[out] out Room for `max` edges.
 * @return How many were taken; 0 on a board without the signal, or once the line is left alone.
 */
int board_display_sync_take(board_display_sync_edge_t *out, int max);

/** @brief The shared I2C bus, or NULL when it could not be created. */
i2c_master_bus_handle_t board_i2c(void);

/**
 * @brief True once after the touch controller signalled something: a finger landed or moved.
 *
 * A controller that sleeps between touches answers only then, and while a finger stays on it.
 */
bool board_touch_signalled(void);

/**
 * @brief Read the first finger on the screen, in display pixels.
 *
 * @return ESP_OK, ESP_ERR_INVALID_STATE without a touch controller, ESP_ERR_NOT_FOUND when the
 *         controller had no report (the CST9217 between its own), or the bus error of a
 *         controller that did not answer (asleep, most of the time).
 */
esp_err_t board_touch_read(board_touch_t *out);

/**
 * @brief The latest sample of the motion sensor, in the screen's words (board_models.h). The rates
 * are as the gyroscope reads them: its offset at rest is the reader's to take away
 * (inputs/rotation.h).
 *
 * @return ESP_OK, ESP_ERR_NOT_FINISHED when no sample has been measured since the last read,
 *         ESP_ERR_INVALID_STATE without a motion sensor, or a bus error.
 */
esp_err_t board_motion_read(board_motion_t *out);

/** @brief Whether a button is held down now; false for a button that cannot be read. */
bool board_button_pressed(board_button_t button);

/** What powers the device. */
typedef struct {
    bool external;          /**< A supply is plugged in. */
    bool battery;           /**< A battery is connected. */
    bool charging;          /**< And it is charging. */
    bool charged;           /**< And it is full. */
    int8_t battery_percent; /**< Its charge, 0..100; -1 when unknown. */
    int16_t battery_mv;     /**< Its voltage; 0 when unknown. */
    float temperature_c;    /**< What the board's sensor by the power manager reads; NAN without
                                 one or without a battery. */
} board_power_t;

/**
 * @brief Read what powers the device (a few reads on the shared bus: not from the drawing task).
 *
 * @return ESP_OK, ESP_ERR_NOT_SUPPORTED on a board that cannot tell, or a bus error.
 */
esp_err_t board_power_read(board_power_t *out);

/**
 * @brief Set the power manager for the board and its battery: the rails the board does not use
 *        off, the charge for a cell of `battery_mah` (half of it, axp2101.h; 0: not said, a slow
 *        charge), the power key's times and the power-off voltage (config/constants.h).
 *
 * @return ESP_OK, ESP_ERR_NOT_SUPPORTED on a board without a power manager, or a bus error.
 */
esp_err_t board_power_configure(int battery_mah);

/**
 * @brief Turn the device off: the power key, or a supply plugged in, turns it on again. Returns
 *        only when it could not (ESP_ERR_NOT_SUPPORTED without a power manager, or a bus error).
 */
esp_err_t board_power_off(void);

/**
 * @brief The date the board's clock keeps (UTC), across restarts and, if it is fed, power cuts.
 *
 * @return ESP_OK; ESP_ERR_INVALID_STATE when it lost the time (or was never set);
 *         ESP_ERR_NOT_SUPPORTED on a board without a clock (the 1.75C); a bus error otherwise.
 */
esp_err_t board_clock_read(struct tm *utc);

/** @brief Set the board's clock (UTC). ESP_ERR_NOT_SUPPORTED on a board without one. */
esp_err_t board_clock_write(const struct tm *utc);

#ifdef __cplusplus
}
#endif

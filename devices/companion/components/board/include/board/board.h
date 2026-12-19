/*
 * Board interface: everything the firmware asks of the hardware it runs on.
 *
 * One implementation per board lives under boards/<name>/ and is selected at build time by
 * LIA_COMPANION_BOARD (see the project's CMakeLists.txt). No other component names a pin.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>
#include <time.h>

#include "driver/i2c_master.h"
#include "esp_err.h"
#include "esp_lcd_types.h"

#ifdef __cplusplus
extern "C" {
#endif

/** Hardware revision of the board, detected at boot. */
typedef enum {
    BOARD_REVISION_UNKNOWN = 0,
    BOARD_REVISION_V1, /**< SH8601 display driver, FT3168 touch controller. */
    BOARD_REVISION_V2, /**< CO5300 display driver, CST820 touch controller. */
} board_revision_t;

/** What the board has, and what answered at boot. A missing peripheral is a fact, not a fault. */
typedef struct {
    board_revision_t revision;
    bool expander;
    bool pmu;
    bool display;
    bool touch;
    bool imu;
    bool rtc;
    bool codec;
} board_caps_t;

/** One reading of the touch screen, in display pixels. */
typedef struct {
    bool down; /**< A finger is on the screen. */
    uint16_t x;
    uint16_t y;
} board_touch_t;

/** The buttons of the board. */
typedef enum {
    BOARD_BUTTON_BOOT = 0, /**< The listening button. */
    BOARD_BUTTON_PWR,      /**< The second button. */
    BOARD_BUTTON_COUNT,
} board_button_t;

/**
 * @brief Bring the board up: power rails, I2C bus, resets, revision, display.
 *
 * Never aborts on a peripheral that does not answer: the capability is reported absent and the
 * boot goes on.
 *
 * @param[out] caps What answered. May be NULL.
 * @return ESP_OK when the display is usable, an error code otherwise.
 */
esp_err_t board_init(board_caps_t *caps);

/** @brief The capabilities found by board_init(). */
const board_caps_t *board_caps(void);

/** @brief A short name for a revision, for logs. */
const char *board_revision_name(board_revision_t revision);

/** @brief Visible width of the display, in pixels. */
uint16_t board_display_width(void);

/** @brief Visible height of the display, in pixels. */
uint16_t board_display_height(void);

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

/** @brief The shared I2C bus, or NULL when it could not be created. */
i2c_master_bus_handle_t board_i2c(void);

/**
 * @brief True once after the touch controller signalled something: a finger landed or moved.
 *
 * A controller that sleeps between touches answers only then, and while a finger stays on it.
 */
bool board_touch_signalled(void);

/**
 * @brief Read the first finger on the screen.
 *
 * @return ESP_OK, ESP_ERR_INVALID_STATE without a touch controller, or the bus error of a
 *         controller that did not answer (asleep, most of the time).
 */
esp_err_t board_touch_read(board_touch_t *out);

/** What the motion sensor measures, in the screen's words. */
typedef struct {
    float accel_g[3]; /**< The acceleration, in g, along the screen's axes: x to the right, y
                           down, z out of the screen. At rest it points up, away from the ground. */
    float tip_dps;    /**< Turning, degrees a second; positive, the face turns up (its top edge
                           going away from the person). */
    float turn_dps;   /**< Positive, the face turns towards its right edge. */
    float spin_dps;   /**< Positive, the screen turns clockwise as the person sees it. */
} board_motion_t;

/**
 * @brief The latest sample of the motion sensor. The rates are as the gyroscope reads them: its
 * offset at rest is the reader's to take away (inputs/rotation.h).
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
    int8_t battery_percent; /**< Its charge, 0..100; -1 when unknown. */
} board_power_t;

/**
 * @brief Read what powers the device (a few reads on the shared bus: not from the drawing task).
 *
 * @return ESP_OK, ESP_ERR_NOT_SUPPORTED on a board that cannot tell, or a bus error.
 */
esp_err_t board_power_read(board_power_t *out);

/**
 * @brief The date the board's clock keeps (UTC), across restarts and, if it is fed, power cuts.
 *
 * @return ESP_OK; ESP_ERR_INVALID_STATE when it lost the time (or was never set);
 *         ESP_ERR_NOT_SUPPORTED on a board without a clock; a bus error otherwise.
 */
esp_err_t board_clock_read(struct tm *utc);

/** @brief Set the board's clock (UTC). ESP_ERR_NOT_SUPPORTED on a board without one. */
esp_err_t board_clock_write(const struct tm *utc);

#ifdef __cplusplus
}
#endif

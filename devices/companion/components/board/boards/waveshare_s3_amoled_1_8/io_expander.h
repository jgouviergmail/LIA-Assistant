/* TCA9554 IO expander of the Waveshare board: resets, display power, the PWR button. */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "driver/i2c_master.h"
#include "esp_err.h"

/** @brief Attach the expander and configure its output lines. */
esp_err_t io_expander_init(i2c_master_bus_handle_t bus);

/**
 * @brief Pulse the display and touch resets and switch the display power on.
 *
 * Blocks for the settle time the controllers need (about 170 ms).
 */
esp_err_t io_expander_reset_peripherals(void);

/** @brief Read one input line; false when the expander cannot be read. */
bool io_expander_read_line(uint8_t line);

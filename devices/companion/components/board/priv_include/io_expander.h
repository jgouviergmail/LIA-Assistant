/* TCA9554 IO expander of the 1.8: its resets, its display's power, its PWR button. The 1.75C has
 * none (its board profile says where each of those is). */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "driver/i2c_master.h"
#include "esp_err.h"

/** The expander's I2C address: what tells the 1.8's family (board_models.h). */
#define IO_EXPANDER_ADDRESS 0x20

/** Its lines on the 1.8. */
#define IO_EXPANDER_LCD_RESET 0
#define IO_EXPANDER_LCD_POWER 1
#define IO_EXPANDER_TOUCH_RESET 2
#define IO_EXPANDER_BUTTON_PWR 4 /* high while pressed */
#define IO_EXPANDER_PMU_IRQ 5
#define IO_EXPANDER_SD_CS 7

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

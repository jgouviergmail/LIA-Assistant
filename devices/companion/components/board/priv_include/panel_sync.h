/* The panel's tearing signal: the line it changes between two scans of its own memory (LCD_TE on
 * both boards' schematics). Its edges are stamped as they come and kept for the drawing task
 * (board.h, board_display_sync_take()). */
#pragma once

#include "driver/gpio.h"
#include "esp_err.h"

/**
 * @brief Listen to the line. The panel must have been told to drive it (its start does).
 *
 * @param line The GPIO; GPIO_NUM_NC for a board without the signal: nothing is listened to.
 * @return ESP_OK; ESP_ERR_NOT_SUPPORTED without a line; the GPIO driver's error otherwise.
 */
esp_err_t panel_sync_start(gpio_num_t line);

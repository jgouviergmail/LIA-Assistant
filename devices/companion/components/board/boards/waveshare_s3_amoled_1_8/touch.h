/* Touch controller of the Waveshare board: CST820 on V2, FT3168 on V1, read by their registers. */
#pragma once

#include <stdbool.h>

#include "board/board.h"
#include "driver/i2c_master.h"
#include "esp_err.h"

/** @brief Attach the controller of this revision and listen to its interrupt line. */
esp_err_t touch_init(i2c_master_bus_handle_t bus, board_revision_t revision);

/** @brief True once after each signal of the controller's interrupt line. */
bool touch_signalled(void);

/**
 * @brief Read the first finger.
 *
 * Asleep between touches, the CST820 does not answer: a failed read then is not a fault.
 */
esp_err_t touch_read(board_touch_t *out);

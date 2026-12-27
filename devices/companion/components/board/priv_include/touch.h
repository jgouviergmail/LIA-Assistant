/* The touch controller, by its registers: the 1.8's CST820 or FT3168, the 1.75C's CST9217
 * (board_models.h for which, touch_report.h for what their bytes say). */
#pragma once

#include <stdbool.h>

#include "board/board_models.h"
#include "board/touch_report.h"
#include "board_profile.h"
#include "driver/i2c_master.h"
#include "esp_err.h"

/**
 * @brief Reset the controller when its reset is a GPIO (the 1.8's expander has already reset
 *        it), attach it and listen to its interrupt line.
 *
 * @return ESP_OK; the bus error of a controller that does not answer.
 */
esp_err_t touch_init(i2c_master_bus_handle_t bus, const board_profile_t *profile,
                     const board_model_facts_t *facts);

/** @brief True once after each signal of the controller's interrupt line. */
bool touch_signalled(void);

/**
 * @brief Read the first finger.
 *
 * Asleep between touches, the CST820 does not answer: a failed read then is not a fault. Between
 * its reports the CST9217 answers with none: ESP_ERR_NOT_FOUND.
 *
 * @return ESP_OK; ESP_ERR_NOT_FOUND without a report; ESP_ERR_INVALID_RESPONSE for a misread;
 *         ESP_ERR_INVALID_STATE without a controller; a bus error otherwise.
 */
esp_err_t touch_read(board_touch_t *out);

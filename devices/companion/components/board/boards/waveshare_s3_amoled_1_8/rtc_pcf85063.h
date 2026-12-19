/* PCF85063 real-time clock: the date it keeps, in UTC, and whether it kept it. */
#pragma once

#include <time.h>

#include "driver/i2c_master.h"
#include "esp_err.h"

/** @brief Attach the clock and make sure it runs. */
esp_err_t rtc_pcf85063_init(i2c_master_bus_handle_t bus);

/**
 * @brief The date the clock holds (UTC).
 *
 * @return ESP_OK; ESP_ERR_INVALID_STATE when it lost its time (it stopped, or was never set) or
 *         holds no date; a bus error otherwise.
 */
esp_err_t rtc_pcf85063_read(struct tm *utc);

/** @brief Set the clock (UTC, years 2000 to 2099); this also clears its "stopped" mark. */
esp_err_t rtc_pcf85063_write(const struct tm *utc);

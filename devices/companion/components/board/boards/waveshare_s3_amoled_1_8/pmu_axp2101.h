/* AXP2101 power management unit: the rail the audio path needs, and what powers the device. */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "driver/i2c_master.h"
#include "esp_err.h"

/** What powers the device, as the PMU reports it. */
typedef struct {
    bool vbus;        /**< A supply on the USB connector. */
    bool battery;     /**< A battery connected. */
    bool charging;    /**< Current going into the battery. */
    int8_t percent;   /**< The fuel gauge's estimate, 0..100; -1 without a battery. */
    uint8_t status_1; /**< The two status registers as read, for the bring-up log. */
    uint8_t status_2;
} pmu_axp2101_power_t;

/**
 * @brief Attach the PMU, check its identity and enable the 3.3 V rail of the audio path.
 *
 * No other rail is touched: the board's defaults keep the display and the processor powered.
 *
 * @return ESP_OK, ESP_ERR_NOT_FOUND when the chip does not identify as an AXP2101, or a bus error.
 */
esp_err_t pmu_axp2101_init(i2c_master_bus_handle_t bus);

/**
 * @brief Read what powers the device: a few register reads on the shared bus.
 *
 * @return ESP_OK, ESP_ERR_INVALID_STATE before pmu_axp2101_init(), or a bus error.
 */
esp_err_t pmu_axp2101_read_power(pmu_axp2101_power_t *out);

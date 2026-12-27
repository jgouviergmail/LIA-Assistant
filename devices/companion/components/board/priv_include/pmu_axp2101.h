/* AXP2101 power management unit: the rails, the battery's charger and gauge, the power key, and
 * what powers the device. What its registers mean is board/axp2101.h's, held by the host tests. */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "board/axp2101.h"
#include "driver/i2c_master.h"
#include "esp_err.h"

/** What powers the device, as the PMU reports it. */
typedef struct {
    bool vbus;              /**< A supply on the USB connector. */
    bool battery;           /**< A battery connected. */
    axp2101_charge_t charge; /**< What the charger does. */
    int8_t percent;         /**< The fuel gauge's estimate, 0..100; -1 without a battery. */
    int16_t battery_mv;     /**< The cell's voltage; 0 without a battery. */
    float temperature_c;    /**< What the board's sensor on TS reads; NAN without one. */
    uint8_t status_1;       /**< The two status registers as read, for the bring-up log. */
    uint8_t status_2;
} pmu_axp2101_power_t;

/** How the board and its cell want the power manager. */
typedef struct {
    uint8_t dcdc_on;  /**< REG80H's rails the board uses (DCDC1 always: the board's 3.3 V). */
    uint8_t ldo_on;   /**< REG90H's. */
    bool dldo2_on;    /**< REG91H's. */
    int charge_ma;    /**< The cell's charge current (axp2101_charge_ma_for). */
    int cutoff_mv;    /**< The power-off voltage. */
    int key_on_ms;    /**< The power key held this long turns the device on ... */
    int key_cut_ms;   /**< ... this long cuts it, whatever the firmware does. */
} pmu_axp2101_config_t;

/**
 * @brief Attach the PMU, check its identity and enable the 3.3 V rail of the audio path.
 *
 * No other rail is touched: the board is not known yet (board.h).
 *
 * @return ESP_OK, ESP_ERR_NOT_FOUND when the chip does not identify as an AXP2101, or a bus error.
 */
esp_err_t pmu_axp2101_init(i2c_master_bus_handle_t bus);

/**
 * @brief Set the power manager for the board and its cell: only the rails the board uses on, the
 *        charger (the cell's current, 4.2 V, 50 mA pre-charge, 25 mA end), the battery's
 *        detection and gauge, its voltage and TS read, the board's sensor on TS guarding the
 *        charge when it reads as one, no charge light (none is wired), the power key's times, the
 *        power-off voltage, and the battery cut from the board while it is off.
 *
 * @return ESP_OK, ESP_ERR_INVALID_STATE before pmu_axp2101_init(), or the first bus error.
 */
esp_err_t pmu_axp2101_configure(const pmu_axp2101_config_t *cfg);

/**
 * @brief Read what powers the device: a few register reads on the shared bus.
 *
 * @return ESP_OK, ESP_ERR_INVALID_STATE before pmu_axp2101_init(), or a bus error.
 */
esp_err_t pmu_axp2101_read_power(pmu_axp2101_power_t *out);

/**
 * @brief Turn the device off (REG10H[0]): every rail off but the power manager's own; the power
 *        key, or a supply plugged in, turns it on again. Returns only if the write failed.
 */
esp_err_t pmu_axp2101_power_off(void);

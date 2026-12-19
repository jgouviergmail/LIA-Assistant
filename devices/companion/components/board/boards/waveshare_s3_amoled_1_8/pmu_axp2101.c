/* AXP2101 power management unit: the rail the audio path needs, later the battery state. */
#include "pmu_axp2101.h"

#include "board_pins.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "i2c_reg.h"

/* AXP2101 registers (X-Powers datasheet). */
#define REG_STATUS_1 0x00        /* bit 5: a supply on VBUS; bit 3: a battery connected */
#define REG_STATUS_2 0x01        /* bits 6..5: the battery's current, 01 into it, 10 out of it */
#define REG_CHIP_ID 0x03
#define REG_LDO_ENABLE 0x90      /* bit 0: ALDO1 */
#define REG_ALDO1_VOLTAGE 0x92   /* value = (mV - 500) / 100 */
#define REG_BATTERY_PERCENT 0xA4 /* the fuel gauge's estimate, 0..100 */

#define VBUS_GOOD_BIT 0x20
#define BATTERY_PRESENT_BIT 0x08
#define CURRENT_SHIFT 5
#define CURRENT_MASK 0x03
#define CURRENT_INTO_BATTERY 0x01

#define CHIP_ID_AXP2101 0x4A
#define ALDO1_ENABLE_BIT 0x01
#define ALDO1_3V3 ((3300 - 500) / 100)
/** Time the rail takes to settle before a codec may be addressed. */
#define RAIL_SETTLE_MS 20

static i2c_master_dev_handle_t s_dev;

esp_err_t pmu_axp2101_init(i2c_master_bus_handle_t bus)
{
    esp_err_t err = i2c_reg_attach(bus, BOARD_I2C_ADDR_PMU, BOARD_I2C_SPEED_HZ, &s_dev);
    if (err != ESP_OK) {
        s_dev = NULL;
        return err;
    }
    uint8_t chip_id = 0;
    err = i2c_reg_read_u8(s_dev, REG_CHIP_ID, &chip_id);
    if (err != ESP_OK) {
        return err;
    }
    if (chip_id != CHIP_ID_AXP2101) {
        return ESP_ERR_NOT_FOUND;
    }
    err = i2c_reg_write_u8(s_dev, REG_ALDO1_VOLTAGE, ALDO1_3V3);
    if (err != ESP_OK) {
        return err;
    }
    uint8_t enabled = 0;
    err = i2c_reg_read_u8(s_dev, REG_LDO_ENABLE, &enabled);
    if (err != ESP_OK) {
        return err;
    }
    err = i2c_reg_write_u8(s_dev, REG_LDO_ENABLE, enabled | ALDO1_ENABLE_BIT);
    vTaskDelay(pdMS_TO_TICKS(RAIL_SETTLE_MS));
    return err;
}

esp_err_t pmu_axp2101_read_power(pmu_axp2101_power_t *out)
{
    if (s_dev == NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    uint8_t status[2] = {0};
    esp_err_t err = i2c_reg_read(s_dev, REG_STATUS_1, status, sizeof(status));
    if (err != ESP_OK) {
        return err;
    }
    out->status_1 = status[0];
    out->status_2 = status[1];
    out->vbus = (status[0] & VBUS_GOOD_BIT) != 0;
    out->battery = (status[0] & BATTERY_PRESENT_BIT) != 0;
    out->charging = out->battery &&
                    ((status[1] >> CURRENT_SHIFT) & CURRENT_MASK) == CURRENT_INTO_BATTERY;
    out->percent = -1;
    if (out->battery) {
        uint8_t percent = 0;
        if (i2c_reg_read_u8(s_dev, REG_BATTERY_PERCENT, &percent) == ESP_OK && percent <= 100) {
            out->percent = (int8_t)percent;
        }
    }
    return ESP_OK;
}

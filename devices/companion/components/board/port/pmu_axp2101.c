/*
 * AXP2101 power management unit (pmu_axp2101.h): the rails, the battery's charger and gauge, the
 * power key, and what powers the device. Registers: X-Powers AXP2101 datasheet V1.0, § 6.13.
 */
#include "pmu_axp2101.h"

#include <math.h>

#include "board_bus.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "i2c_reg.h"

static const char *TAG = "pmu";

/* Status, identity, power-off, charger and gauge registers. */
#define REG_STATUS_1 0x00        /* bit 5: a supply on VBUS; bit 3: a battery connected */
#define REG_STATUS_2 0x01        /* bits 6-5: the battery's current; 2-0: the charger's phase */
#define REG_CHIP_ID 0x03
#define REG_COMMON 0x10          /* bit 0: soft power-off */
#define REG_BATFET 0x12          /* bit 3: the battery kept on the board while it is off */
#define REG_CHARGE_GAUGE 0x18    /* bit 3: the gauge; bit 1: the cell's charge */
#define REG_POWER_OFF_EN 0x22    /* bit 1: the key held past its time cuts; bit 0: cut, not restart */
#define REG_CUTOFF 0x24          /* bits 2-0: the power-off voltage */
#define REG_POWER_KEY 0x27
#define REG_ADC_ENABLE 0x30      /* bit 0: the battery's voltage; bit 1: TS */
#define REG_VBAT_H 0x34          /* 0x34-0x35: the battery's voltage, 1 mV; 0x36-0x37: TS, 0.5 mV */
#define REG_TS_CONTROL 0x50      /* bit 4: TS does not guard the charge; 3-2: its source; 1-0: 50 µA */
#define REG_JEITA 0x58           /* bit 0: the JEITA profile (its default comes from the chip's eFuse) */
#define REG_PRECHARGE 0x61
#define REG_CHARGE_CURRENT 0x62
#define REG_TERMINATION 0x63     /* bit 4: the end of charge on a current; 3-0: that current */
#define REG_CHARGE_VOLTAGE 0x64
#define REG_BATTERY_DETECT 0x68  /* bit 0 */
#define REG_CHGLED 0x69          /* bit 0: the charge light's pin */
#define REG_DCDC_ENABLE 0x80
#define REG_LDO_ENABLE_0 0x90    /* bit 0: ALDO1 */
#define REG_LDO_ENABLE_1 0x91    /* bit 0: DLDO2 */
#define REG_ALDO1_VOLTAGE 0x92   /* value = (mV - 500) / 100 */
#define REG_BATTERY_PERCENT 0xA4

#define VBUS_GOOD_BIT 0x20
#define BATTERY_PRESENT_BIT 0x08
#define CHIP_ID_AXP2101 0x4A
#define ALDO1_3V3 ((3300 - 500) / 100)
#define DCDC_MASK 0x0F
#define DCDC1_BIT 0x01
#define PRECHARGE_50_MA 0x02
#define TERMINATION_ENABLE 0x10
#define TERMINATION_25_MA 0x01
#define CHARGE_4V2 0x03
#define TS_FREE_OF_CHARGE 0x10      /* bit 4: TS read only, the charge not guarded by it */
#define TS_SOURCE_WITH_ADC 0x04     /* bits 3-2: 01, the source on while TS is read */
#define TS_50_UA 0x02
#define TS_MV_PER_STEP 0.5f
/** Time the rail takes to settle before a codec may be addressed. */
#define RAIL_SETTLE_MS 20
/** Time for the ADC to read TS once its source is on. */
#define TS_SETTLE_MS 50

static i2c_master_dev_handle_t s_dev;
static bool s_ts_sensor; /* the board's sensor answered on TS: its temperature is read */

/* A read, then a write of the bits under `mask` only. */
static esp_err_t update(uint8_t reg, uint8_t mask, uint8_t value)
{
    uint8_t now = 0;
    esp_err_t err = i2c_reg_read_u8(s_dev, reg, &now);
    if (err == ESP_OK) {
        err = i2c_reg_write_u8(s_dev, reg, (uint8_t)((now & ~mask) | (value & mask)));
    }
    return err;
}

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
    if (err == ESP_OK) {
        err = update(REG_LDO_ENABLE_0, 0x01, 0x01);
    }
    vTaskDelay(pdMS_TO_TICKS(RAIL_SETTLE_MS));
    return err;
}

/* TS's voltage, millivolts; NAN when it could not be read. */
static float read_ts_mv(void)
{
    uint8_t ts[2] = {0};
    if (i2c_reg_read(s_dev, REG_VBAT_H + 2, ts, sizeof(ts)) != ESP_OK) {
        return NAN;
    }
    return (float)axp2101_adc14(ts[0], ts[1]) * TS_MV_PER_STEP;
}

/* The board's sensor on TS, when it reads as one, guards the charge with the JEITA profile, at the
 * datasheet's default thresholds: no charge under about 0 °C or over about 55 °C, half the current
 * under about 10 °C, one step lower in voltage (4.1 V) over about 45 °C. Otherwise TS is left out
 * of the charge, which an open pin would stop, and the profile with it, having nothing to read. */
static esp_err_t meet_the_sensor(void)
{
    esp_err_t err = update(REG_TS_CONTROL, 0x1F, TS_FREE_OF_CHARGE | TS_SOURCE_WITH_ADC | TS_50_UA);
    if (err != ESP_OK) {
        return err;
    }
    vTaskDelay(pdMS_TO_TICKS(TS_SETTLE_MS));
    const float mv = read_ts_mv();
    s_ts_sensor = axp2101_ts_has_sensor(mv);
    err = update(REG_TS_CONTROL, TS_FREE_OF_CHARGE, s_ts_sensor ? 0 : TS_FREE_OF_CHARGE);
    err = err != ESP_OK ? err : update(REG_JEITA, 0x01, s_ts_sensor ? 0x01 : 0x00);
    uint8_t jeita = 0;
    err = err != ESP_OK ? err : i2c_reg_read_u8(s_dev, REG_JEITA, &jeita);
    if (err != ESP_OK) {
        return err;
    }
    if (s_ts_sensor) {
        ESP_LOGI(TAG, "sensor on TS: %.0f mV, %.1f C: it guards the charge (JEITA %s)", (double)mv,
                 (double)axp2101_ts_celsius(mv), (jeita & 0x01) ? "on" : "NOT on");
    } else {
        ESP_LOGW(TAG, "no sensor on TS (%.0f mV): left out of the charge (JEITA %s)", (double)mv,
                 (jeita & 0x01) ? "still on" : "off");
    }
    return ESP_OK;
}

esp_err_t pmu_axp2101_configure(const pmu_axp2101_config_t *cfg)
{
    if (s_dev == NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    /* The rails: only those the board uses; DCDC1 is the board's own 3.3 V, never off. */
    esp_err_t err = update(REG_DCDC_ENABLE, DCDC_MASK, (uint8_t)(cfg->dcdc_on | DCDC1_BIT));
    err = err != ESP_OK ? err : i2c_reg_write_u8(s_dev, REG_LDO_ENABLE_0, cfg->ldo_on);
    err = err != ESP_OK ? err : update(REG_LDO_ENABLE_1, 0x01, cfg->dldo2_on ? 0x01 : 0x00);
    /* The charger, for the cell. */
    err = err != ESP_OK ? err : update(REG_PRECHARGE, 0x0F, PRECHARGE_50_MA);
    err = err != ESP_OK ? err
                        : update(REG_CHARGE_CURRENT, 0x1F, axp2101_charge_code(cfg->charge_ma));
    err = err != ESP_OK ? err
                        : update(REG_TERMINATION, 0x1F, TERMINATION_ENABLE | TERMINATION_25_MA);
    err = err != ESP_OK ? err : update(REG_CHARGE_VOLTAGE, 0x07, CHARGE_4V2);
    err = err != ESP_OK ? err : update(REG_BATTERY_DETECT, 0x01, 0x01);
    err = err != ESP_OK ? err : update(REG_CHARGE_GAUGE, 0x0A, 0x0A);
    err = err != ESP_OK ? err : update(REG_ADC_ENABLE, 0x03, 0x03);
    err = err != ESP_OK ? err : update(REG_CHGLED, 0x01, 0x00);
    /* The power key and the floor: held past its time the key cuts (a cut, not a restart). */
    err = err != ESP_OK ? err
                        : i2c_reg_write_u8(s_dev, REG_POWER_KEY,
                                           axp2101_power_key_byte(cfg->key_on_ms, cfg->key_cut_ms));
    err = err != ESP_OK ? err : update(REG_POWER_OFF_EN, 0x03, 0x02);
    err = err != ESP_OK ? err : update(REG_CUTOFF, 0x07, axp2101_cutoff_code(cfg->cutoff_mv));
    /* Off, the battery is cut from the board: the power manager's own draw alone (< 40 µA). */
    err = err != ESP_OK ? err : update(REG_BATFET, 0x08, 0x00);
    err = err != ESP_OK ? err : meet_the_sensor();
    if (err == ESP_OK) {
        ESP_LOGI(TAG, "rails dcdc=0x%02x ldo=0x%02x, charge %d mA to 4.2 V, cut at %d mV, key on %d ms, "
                      "cut %d ms",
                 cfg->dcdc_on | DCDC1_BIT, cfg->ldo_on, cfg->charge_ma, cfg->cutoff_mv,
                 cfg->key_on_ms, cfg->key_cut_ms);
    } else {
        ESP_LOGE(TAG, "not configured: %s", esp_err_to_name(err));
    }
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
    *out = (pmu_axp2101_power_t){
        .vbus = (status[0] & VBUS_GOOD_BIT) != 0,
        .battery = (status[0] & BATTERY_PRESENT_BIT) != 0,
        .charge = axp2101_charge_of(status[1]),
        .percent = -1,
        .battery_mv = 0,
        .temperature_c = NAN,
        .status_1 = status[0],
        .status_2 = status[1],
    };
    if (!out->battery) {
        out->charge = AXP2101_CHARGE_NONE;
    } else {
        uint8_t adc[4] = {0};
        if (i2c_reg_read(s_dev, REG_VBAT_H, adc, sizeof(adc)) == ESP_OK) {
            out->battery_mv = (int16_t)axp2101_adc14(adc[0], adc[1]);
            if (s_ts_sensor) {
                out->temperature_c =
                    axp2101_ts_celsius((float)axp2101_adc14(adc[2], adc[3]) * TS_MV_PER_STEP);
            }
        }
        uint8_t percent = 0;
        if (i2c_reg_read_u8(s_dev, REG_BATTERY_PERCENT, &percent) == ESP_OK && percent <= 100) {
            out->percent = (int8_t)percent;
        }
    }
    return ESP_OK;
}

esp_err_t pmu_axp2101_power_off(void)
{
    if (s_dev == NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    return update(REG_COMMON, 0x01, 0x01);
}

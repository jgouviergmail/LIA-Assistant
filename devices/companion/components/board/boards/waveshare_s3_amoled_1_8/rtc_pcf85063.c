/* PCF85063 real-time clock (NXP datasheet): seven registers of binary-coded decimal, from the
 * seconds to the year, and a flag that says the oscillator stopped since the time was set. */
#include "rtc_pcf85063.h"

#include "board_pins.h"
#include "i2c_reg.h"

#define REG_CONTROL_1 0x00 /* bit 5: the clock is stopped */
#define REG_SECONDS 0x04   /* bit 7: the oscillator stopped (OS); then minutes .. years */
#define DATE_BYTES 7

#define STOP_BIT 0x20
#define OSCILLATOR_STOPPED_BIT 0x80

static i2c_master_dev_handle_t s_dev;

static int from_bcd(uint8_t value)
{
    return (value >> 4) * 10 + (value & 0x0F);
}

static uint8_t to_bcd(int value)
{
    return (uint8_t)(((value / 10) << 4) | (value % 10));
}

esp_err_t rtc_pcf85063_init(i2c_master_bus_handle_t bus)
{
    esp_err_t err = i2c_reg_attach(bus, BOARD_I2C_ADDR_RTC, BOARD_I2C_SPEED_HZ, &s_dev);
    if (err != ESP_OK) {
        s_dev = NULL;
        return err;
    }
    uint8_t control = 0;
    err = i2c_reg_read_u8(s_dev, REG_CONTROL_1, &control);
    if (err == ESP_OK && (control & STOP_BIT) != 0) {
        err = i2c_reg_write_u8(s_dev, REG_CONTROL_1, (uint8_t)(control & ~STOP_BIT));
    }
    return err;
}

esp_err_t rtc_pcf85063_read(struct tm *utc)
{
    if (s_dev == NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    uint8_t date[DATE_BYTES];
    const esp_err_t err = i2c_reg_read(s_dev, REG_SECONDS, date, sizeof(date));
    if (err != ESP_OK) {
        return err;
    }
    if ((date[0] & OSCILLATOR_STOPPED_BIT) != 0) {
        return ESP_ERR_INVALID_STATE;
    }
    const struct tm read = {
        .tm_sec = from_bcd(date[0] & 0x7F),
        .tm_min = from_bcd(date[1] & 0x7F),
        .tm_hour = from_bcd(date[2] & 0x3F),
        .tm_mday = from_bcd(date[3] & 0x3F),
        .tm_wday = date[4] & 0x07,
        .tm_mon = from_bcd(date[5] & 0x1F) - 1,
        .tm_year = 100 + from_bcd(date[6]),
    };
    if (read.tm_sec > 59 || read.tm_min > 59 || read.tm_hour > 23 || read.tm_mday < 1 ||
        read.tm_mday > 31 || read.tm_mon < 0 || read.tm_mon > 11 || read.tm_year > 199) {
        return ESP_ERR_INVALID_STATE;
    }
    *utc = read;
    return ESP_OK;
}

esp_err_t rtc_pcf85063_write(const struct tm *utc)
{
    if (s_dev == NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    if (utc->tm_year < 100 || utc->tm_year > 199 || utc->tm_mon < 0 || utc->tm_mon > 11 ||
        utc->tm_mday < 1 || utc->tm_mday > 31 || utc->tm_hour < 0 || utc->tm_hour > 23 ||
        utc->tm_min < 0 || utc->tm_min > 59 || utc->tm_sec < 0 || utc->tm_sec > 59) {
        return ESP_ERR_INVALID_ARG;
    }
    const uint8_t date[DATE_BYTES] = {
        to_bcd(utc->tm_sec), /* the "stopped" mark cleared with it */
        to_bcd(utc->tm_min),
        to_bcd(utc->tm_hour),
        to_bcd(utc->tm_mday),
        (uint8_t)(utc->tm_wday & 0x07),
        to_bcd(utc->tm_mon + 1),
        to_bcd(utc->tm_year - 100),
    };
    return i2c_reg_write(s_dev, REG_SECONDS, date, sizeof(date));
}

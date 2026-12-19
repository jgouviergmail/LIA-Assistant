/*
 * QMI8658 motion sensor of the Waveshare board: the accelerometer and the gyroscope, by their
 * registers.
 *
 * Register map and reset sequence from the QMI8658 driver Waveshare ships for this board (Lewis
 * He's SensorLib, MIT): identity 0x05 in register 0x00, soft reset by 0xB0 into 0x60 then 0x80 in
 * 0x4D once done, CTRL1 bit 6 for consecutive reads, CTRL2 for the accelerometer's range and rate,
 * CTRL3 for the gyroscope's (range in bits 6:4, rate in bits 3:0, the same codes), CTRL7 bit 0 to
 * enable the accelerometer and bit 1 the gyroscope, STATUS0 bit 0 for a new sample, samples
 * little-endian, the accelerometer's from 0x35, the gyroscope's from 0x3B (ESPHome's qmi8658
 * driver, checked 2026-12-17). Both run at the gyroscope's rate together.
 */
#include "imu_qmi8658.h"

#include "board_pins.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "i2c_reg.h"

#define REG_WHO_AM_I 0x00
#define REG_CTRL1 0x02
#define REG_CTRL2 0x03
#define REG_CTRL3 0x04
#define REG_CTRL7 0x08
#define REG_STATUS0 0x2E
#define REG_RESET_RESULT 0x4D
#define REG_RESET 0x60

#define WHO_AM_I 0x05
#define RESET_COMMAND 0xB0
#define RESET_DONE 0x80
/** Consecutive registers read in one transaction; little-endian samples; oscillator on. */
#define CTRL1_VALUE 0x40
/** Accelerometer: plus or minus 4 g (01 in bits 6:4), 125 samples per second (0110). */
#define CTRL2_VALUE ((0x1 << 4) | 0x6)
#define ACCEL_G_PER_COUNT (4.0f / 32768.0f)
/** Gyroscope: plus or minus 1024 degrees a second (110 in bits 6:4: a hand twirling the device
 *  stays inside, and a count is still a thirtieth of a degree a second), 125 samples a second. */
#define CTRL3_VALUE ((0x6 << 4) | 0x6)
#define GYRO_DPS_PER_COUNT (1024.0f / 32768.0f)
/** Accelerometer and gyroscope on. */
#define CTRL7_VALUE 0x03
#define STATUS0_ACCEL_READY 0x01
/** First and last registers read in one transaction: the status, then the samples. */
#define REG_ACCEL_FIRST 0x35
#define REG_GYRO_FIRST 0x3B
#define REG_LAST 0x40

#define RESET_POLL_MS 5
#define RESET_TRIES 10

static i2c_master_dev_handle_t s_dev;

static esp_err_t attach_at(i2c_master_bus_handle_t bus, uint8_t address)
{
    esp_err_t err = i2c_reg_attach(bus, address, BOARD_I2C_SPEED_HZ, &s_dev);
    if (err != ESP_OK) {
        return err;
    }
    uint8_t identity = 0;
    err = i2c_reg_read_u8(s_dev, REG_WHO_AM_I, &identity);
    if (err == ESP_OK && identity != WHO_AM_I) {
        err = ESP_ERR_NOT_FOUND;
    }
    if (err != ESP_OK) {
        i2c_master_bus_rm_device(s_dev);
        s_dev = NULL;
    }
    return err;
}

esp_err_t imu_qmi8658_init(i2c_master_bus_handle_t bus)
{
    esp_err_t err = attach_at(bus, BOARD_I2C_ADDR_IMU_A);
    if (err != ESP_OK) {
        err = attach_at(bus, BOARD_I2C_ADDR_IMU_B);
    }
    if (err != ESP_OK) {
        return err;
    }
    err = i2c_reg_write_u8(s_dev, REG_RESET, RESET_COMMAND);
    uint8_t result = 0;
    for (int i = 0; err == ESP_OK && i < RESET_TRIES && result != RESET_DONE; i++) {
        vTaskDelay(pdMS_TO_TICKS(RESET_POLL_MS));
        if (i2c_reg_read_u8(s_dev, REG_RESET_RESULT, &result) != ESP_OK) {
            result = 0; /* still busy */
        }
    }
    if (err == ESP_OK && result != RESET_DONE) {
        err = ESP_ERR_TIMEOUT;
    }
    if (err == ESP_OK) {
        err = i2c_reg_write_u8(s_dev, REG_CTRL1, CTRL1_VALUE);
    }
    if (err == ESP_OK) {
        err = i2c_reg_write_u8(s_dev, REG_CTRL2, CTRL2_VALUE);
    }
    if (err == ESP_OK) {
        err = i2c_reg_write_u8(s_dev, REG_CTRL3, CTRL3_VALUE);
    }
    if (err == ESP_OK) {
        err = i2c_reg_write_u8(s_dev, REG_CTRL7, CTRL7_VALUE);
    }
    if (err != ESP_OK) {
        s_dev = NULL;
    }
    return err;
}

/* Three little-endian samples, scaled. */
static void samples_of(const uint8_t *bytes, float scale, float out[3])
{
    for (int axis = 0; axis < 3; axis++) {
        const int16_t counts =
            (int16_t)((uint16_t)bytes[2 * axis] | ((uint16_t)bytes[2 * axis + 1] << 8));
        out[axis] = (float)counts * scale;
    }
}

esp_err_t imu_qmi8658_read(float accel_g[3], float gyro_dps[3])
{
    if (s_dev == NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    /* STATUS0 to the last gyroscope register in one transaction: 0x2E .. 0x40. */
    uint8_t data[REG_LAST - REG_STATUS0 + 1];
    const esp_err_t err = i2c_reg_read(s_dev, REG_STATUS0, data, sizeof(data));
    if (err != ESP_OK) {
        return err;
    }
    if ((data[0] & STATUS0_ACCEL_READY) == 0) {
        return ESP_ERR_NOT_FINISHED;
    }
    samples_of(&data[REG_ACCEL_FIRST - REG_STATUS0], ACCEL_G_PER_COUNT, accel_g);
    samples_of(&data[REG_GYRO_FIRST - REG_STATUS0], GYRO_DPS_PER_COUNT, gyro_dps);
    return ESP_OK;
}

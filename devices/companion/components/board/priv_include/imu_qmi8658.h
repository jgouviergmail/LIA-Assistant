/* QMI8658 motion sensor of the Waveshare board: the accelerometer and the gyroscope, by their
 * registers. */
#pragma once

#include "driver/i2c_master.h"
#include "esp_err.h"

/**
 * @brief Attach the sensor at one of its two addresses, check its identity, reset it and start
 * its accelerometer and its gyroscope.
 *
 * @return ESP_OK, ESP_ERR_NOT_FOUND when nothing identifying as a QMI8658 answers, or a bus error.
 */
esp_err_t imu_qmi8658_init(i2c_master_bus_handle_t bus);

/**
 * @brief The latest sample, in the sensor's own axes: the acceleration, in g, and the rates of
 * turn, in degrees per second (right-handed, as the accelerometer's axes).
 *
 * @return ESP_OK, ESP_ERR_NOT_FINISHED when no sample has been measured since the last read.
 */
esp_err_t imu_qmi8658_read(float accel_g[3], float gyro_dps[3]);

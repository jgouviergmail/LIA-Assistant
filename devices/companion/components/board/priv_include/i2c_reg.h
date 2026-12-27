/* Register-level helpers for the small I2C devices of a board. */
#pragma once

#include <stddef.h>
#include <stdint.h>

#include "driver/i2c_master.h"
#include "esp_err.h"

/** @brief Attach a 7-bit device to the bus at the board's speed. */
esp_err_t i2c_reg_attach(i2c_master_bus_handle_t bus, uint8_t address, uint32_t speed_hz,
                         i2c_master_dev_handle_t *out_dev);

/** The most bytes written in one go after the register (a clock's whole date fits). */
#define I2C_REG_WRITE_MAX 15

/** @brief Write one register. */
esp_err_t i2c_reg_write_u8(i2c_master_dev_handle_t dev, uint8_t reg, uint8_t value);

/** @brief Write `len` bytes (I2C_REG_WRITE_MAX at most) starting at a register. */
esp_err_t i2c_reg_write(i2c_master_dev_handle_t dev, uint8_t reg, const uint8_t *data, size_t len);

/** @brief Read `len` bytes starting at a register. */
esp_err_t i2c_reg_read(i2c_master_dev_handle_t dev, uint8_t reg, uint8_t *data, size_t len);

/** @brief Read one register. */
esp_err_t i2c_reg_read_u8(i2c_master_dev_handle_t dev, uint8_t reg, uint8_t *value);

/** @brief Read `len` bytes from a sixteen-bit register (high byte first), in one transaction. */
esp_err_t i2c_reg_read16(i2c_master_dev_handle_t dev, uint16_t reg, uint8_t *data, size_t len);

/** @brief Write bytes as they are: a command rather than a register. */
esp_err_t i2c_reg_send(i2c_master_dev_handle_t dev, const uint8_t *data, size_t len);

/* Register-level helpers for the small I2C devices of a board. */
#include "i2c_reg.h"

#include <string.h>

/** A transaction that takes longer than this is a device that left the bus. */
#define I2C_REG_TIMEOUT_MS 50

esp_err_t i2c_reg_attach(i2c_master_bus_handle_t bus, uint8_t address, uint32_t speed_hz,
                         i2c_master_dev_handle_t *out_dev)
{
    const i2c_device_config_t config = {
        .dev_addr_length = I2C_ADDR_BIT_LEN_7,
        .device_address = address,
        .scl_speed_hz = speed_hz,
    };
    return i2c_master_bus_add_device(bus, &config, out_dev);
}

esp_err_t i2c_reg_write_u8(i2c_master_dev_handle_t dev, uint8_t reg, uint8_t value)
{
    const uint8_t frame[2] = {reg, value};
    return i2c_master_transmit(dev, frame, sizeof(frame), I2C_REG_TIMEOUT_MS);
}

esp_err_t i2c_reg_write(i2c_master_dev_handle_t dev, uint8_t reg, const uint8_t *data, size_t len)
{
    uint8_t frame[1 + I2C_REG_WRITE_MAX];
    if (len > I2C_REG_WRITE_MAX) {
        return ESP_ERR_INVALID_SIZE;
    }
    frame[0] = reg;
    memcpy(frame + 1, data, len);
    return i2c_master_transmit(dev, frame, 1 + len, I2C_REG_TIMEOUT_MS);
}

esp_err_t i2c_reg_read(i2c_master_dev_handle_t dev, uint8_t reg, uint8_t *data, size_t len)
{
    return i2c_master_transmit_receive(dev, &reg, 1, data, len, I2C_REG_TIMEOUT_MS);
}

esp_err_t i2c_reg_read_u8(i2c_master_dev_handle_t dev, uint8_t reg, uint8_t *value)
{
    return i2c_reg_read(dev, reg, value, 1);
}

esp_err_t i2c_reg_read16(i2c_master_dev_handle_t dev, uint16_t reg, uint8_t *data, size_t len)
{
    const uint8_t address[2] = {(uint8_t)(reg >> 8), (uint8_t)(reg & 0xFFu)};
    return i2c_master_transmit_receive(dev, address, sizeof(address), data, len,
                                       I2C_REG_TIMEOUT_MS);
}

esp_err_t i2c_reg_send(i2c_master_dev_handle_t dev, const uint8_t *data, size_t len)
{
    return i2c_master_transmit(dev, data, len, I2C_REG_TIMEOUT_MS);
}

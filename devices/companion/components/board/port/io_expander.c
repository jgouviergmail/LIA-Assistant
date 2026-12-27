/* TCA9554 IO expander of the 1.8: resets, display power, the PWR button (io_expander.h). */
#include "io_expander.h"

#include "board_bus.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "i2c_reg.h"

/* TCA9554 registers. */
#define REG_INPUT 0x00
#define REG_OUTPUT 0x01
#define REG_CONFIG 0x03 /* 1 = input, 0 = output */

#define LINE(n) ((uint8_t)(1U << (n)))
#define OUTPUT_LINES \
    (LINE(IO_EXPANDER_LCD_RESET) | LINE(IO_EXPANDER_LCD_POWER) | LINE(IO_EXPANDER_TOUCH_RESET) | \
     LINE(IO_EXPANDER_SD_CS))

/** How long the reset lines are held low, then how long the controllers take to come back. */
#define RESET_LOW_MS 20
#define RESET_SETTLE_MS 150

static i2c_master_dev_handle_t s_dev;

esp_err_t io_expander_init(i2c_master_bus_handle_t bus)
{
    esp_err_t err = i2c_reg_attach(bus, IO_EXPANDER_ADDRESS, BOARD_I2C_SPEED_HZ, &s_dev);
    if (err != ESP_OK) {
        s_dev = NULL;
        return err;
    }
    /* Every line that is not an output stays an input (the button, the PMU interrupt). */
    err = i2c_reg_write_u8(s_dev, REG_CONFIG, (uint8_t)~OUTPUT_LINES);
    if (err != ESP_OK) {
        s_dev = NULL;
    }
    return err;
}

esp_err_t io_expander_reset_peripherals(void)
{
    if (s_dev == NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    /* Resets and display power low, the SD chip select kept high (deselected). */
    esp_err_t err = i2c_reg_write_u8(s_dev, REG_OUTPUT, LINE(IO_EXPANDER_SD_CS));
    if (err != ESP_OK) {
        return err;
    }
    vTaskDelay(pdMS_TO_TICKS(RESET_LOW_MS));
    err = i2c_reg_write_u8(s_dev, REG_OUTPUT, OUTPUT_LINES);
    vTaskDelay(pdMS_TO_TICKS(RESET_SETTLE_MS));
    return err;
}

bool io_expander_read_line(uint8_t line)
{
    uint8_t inputs = 0;
    if (s_dev == NULL || i2c_reg_read_u8(s_dev, REG_INPUT, &inputs) != ESP_OK) {
        return false;
    }
    return (inputs & LINE(line)) != 0;
}

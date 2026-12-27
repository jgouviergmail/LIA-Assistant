/*
 * board - the I2C bus every board the firmware knows shares: the same pins, read before the board
 * is known (board_models.h), and the chips found at the same address on each; and the GPIO
 * interrupt service its lines share.
 */
#pragma once

#include "driver/gpio.h"
#include "driver/i2c_master.h"
#include "esp_err.h"

/**
 * @brief The GPIO interrupt service the board's lines share (the touch controller's, the
 *        panel's tearing signal): installed at the first call, and only then (the driver logs
 *        an error at a second installation).
 *
 * @return ESP_OK, also when another part of the firmware had installed it; the driver's error.
 */
esp_err_t board_isr_service(void);

#define BOARD_I2C_PORT I2C_NUM_0
#define BOARD_I2C_PIN_SDA GPIO_NUM_15
#define BOARD_I2C_PIN_SCL GPIO_NUM_14
#define BOARD_I2C_SPEED_HZ 400000

#define BOARD_I2C_ADDR_PMU 0x34   /* AXP2101 */
#define BOARD_I2C_ADDR_RTC 0x51   /* PCF85063: on the 1.8; the 1.75C keeps no time */
#define BOARD_I2C_ADDR_IMU_A 0x6B /* QMI8658, SA0 high */
#define BOARD_I2C_ADDR_IMU_B 0x6A /* QMI8658, SA0 low */
#define BOARD_I2C_ADDR_CODEC 0x18 /* ES8311 */

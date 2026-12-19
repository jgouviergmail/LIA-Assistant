/*
 * Waveshare ESP32-S3-Touch-AMOLED-1.8 - pin map and bus addresses.
 *
 * Source: Waveshare's documentation, examples and board support package (2.0.3).
 * Two revisions share this map: V1 (SH8601 display, FT3168 touch) and V2 (CO5300 display,
 * CST820 touch). The revision is detected at boot from the touch controller's I2C address.
 */
#pragma once

#include "driver/gpio.h"

/* --- Display: 368 x 448 AMOLED over QSPI --------------------------------------------------- */
#define BOARD_LCD_H_RES 368
#define BOARD_LCD_V_RES 448
#define BOARD_LCD_SPI_HOST SPI2_HOST
#define BOARD_LCD_PIN_CS GPIO_NUM_12
#define BOARD_LCD_PIN_CLK GPIO_NUM_11
#define BOARD_LCD_PIN_D0 GPIO_NUM_4
#define BOARD_LCD_PIN_D1 GPIO_NUM_5
#define BOARD_LCD_PIN_D2 GPIO_NUM_6
#define BOARD_LCD_PIN_D3 GPIO_NUM_7
/** Horizontal offset of the visible area on the V2 panel, in pixels. */
#define BOARD_LCD_V2_X_GAP 16

/* --- I2C bus shared by touch, IMU, RTC, PMU, codec and the IO expander -------------------- */
#define BOARD_I2C_PORT I2C_NUM_0
#define BOARD_I2C_PIN_SDA GPIO_NUM_15
#define BOARD_I2C_PIN_SCL GPIO_NUM_14
#define BOARD_I2C_SPEED_HZ 400000

#define BOARD_I2C_ADDR_EXPANDER 0x20  /* TCA9554 */
#define BOARD_I2C_ADDR_TOUCH_V2 0x15  /* CST820 */
#define BOARD_I2C_ADDR_TOUCH_V1 0x38  /* FT3168 */
#define BOARD_I2C_ADDR_PMU 0x34       /* AXP2101 */
#define BOARD_I2C_ADDR_RTC 0x51       /* PCF85063 */
#define BOARD_I2C_ADDR_IMU_A 0x6B     /* QMI8658, SA0 high */
#define BOARD_I2C_ADDR_IMU_B 0x6A     /* QMI8658, SA0 low */
#define BOARD_I2C_ADDR_CODEC 0x18     /* ES8311 */

/* --- IO expander lines ---------------------------------------------------------------------- */
#define BOARD_EXIO_LCD_RESET 0
#define BOARD_EXIO_LCD_POWER 1
#define BOARD_EXIO_TOUCH_RESET 2
#define BOARD_EXIO_BUTTON_PWR 4  /* high while pressed */
#define BOARD_EXIO_PMU_IRQ 5
#define BOARD_EXIO_SD_CS 7

/* --- Touch ---------------------------------------------------------------------------------- */
#define BOARD_TOUCH_PIN_INT GPIO_NUM_21

/* --- Motion sensor --------------------------------------------------------------------------- */
/*
 * How the QMI8658 sits under the screen: each of the screen's axes (x to the right, y down, z out
 * of the screen) is one of the sensor's axes, with a sign. Measured on the device (plan journal,
 * T5): the sensor's +x points to the top of the screen (as in Waveshare's rotation example), its
 * +z out of the back of the board (held in the hand to be looked at, the screen tilted towards
 * the sky, it read -0.8 g on z), so, its axes being right-handed, its +y to the screen's right.
 */
#define BOARD_IMU_SCREEN_X_AXIS 1
#define BOARD_IMU_SCREEN_X_SIGN (1.0f)
#define BOARD_IMU_SCREEN_Y_AXIS 0
#define BOARD_IMU_SCREEN_Y_SIGN (-1.0f)
#define BOARD_IMU_SCREEN_Z_AXIS 2
#define BOARD_IMU_SCREEN_Z_SIGN (-1.0f)
/*
 * The gyroscope turns about the same axes, right-handed (the sensor's own). In the screen's
 * words (board.h, board_motion_t): the face tipping up, its top edge going away, is a turn about
 * the screen's horizontal axis pointing left, the sensor's -y; turning towards its right edge,
 * a turn about the axis pointing to the top of the screen, its +x; turning clockwise as the
 * person sees it, a turn about the axis pointing behind the screen, its +z. Derived from the
 * accelerometer's measured axes (above); to check on the device (the log's peak_dps).
 */
#define BOARD_GYRO_TIP_AXIS 1
#define BOARD_GYRO_TIP_SIGN (-1.0f)
#define BOARD_GYRO_TURN_AXIS 0
#define BOARD_GYRO_TURN_SIGN (1.0f)
#define BOARD_GYRO_SPIN_AXIS 2
#define BOARD_GYRO_SPIN_SIGN (1.0f)

/* --- Buttons -------------------------------------------------------------------------------- */
#define BOARD_BUTTON_BOOT_PIN GPIO_NUM_0  /* low while pressed */

/* --- Audio: ES8311 codec over I2S ---------------------------------------------------------- */
#define BOARD_I2S_PIN_MCLK GPIO_NUM_16
#define BOARD_I2S_PIN_BCLK GPIO_NUM_9
#define BOARD_I2S_PIN_WS GPIO_NUM_45
#define BOARD_I2S_PIN_DOUT GPIO_NUM_8
#define BOARD_I2S_PIN_DIN GPIO_NUM_10
#define BOARD_AMP_PIN_ENABLE GPIO_NUM_46

/* --- microSD over SDMMC, one data line ------------------------------------------------------ */
#define BOARD_SD_PIN_CLK GPIO_NUM_2
#define BOARD_SD_PIN_CMD GPIO_NUM_1
#define BOARD_SD_PIN_D0 GPIO_NUM_3

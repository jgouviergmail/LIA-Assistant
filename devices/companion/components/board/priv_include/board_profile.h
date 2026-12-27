/*
 * board - what the port needs of each board beyond its facts (board_models.h): its pins, how its
 * panel starts, where its resets and its PWR button are, how its audio is wired and how much its
 * microphones are raised. One table per board, under boards/; read once, at start.
 */
#pragma once

#include <stdint.h>

#include "board/axp2101.h"
#include "board/board_models.h"
#include "board/record_format.h"
#include "driver/gpio.h"
#include "esp_lcd_co5300.h"

typedef struct {
    /* The panel, over QSPI. */
    gpio_num_t lcd_clk;
    gpio_num_t lcd_cs;
    gpio_num_t lcd_d0;
    gpio_num_t lcd_d1;
    gpio_num_t lcd_d2;
    gpio_num_t lcd_d3;
    gpio_num_t lcd_reset; /**< GPIO_NUM_NC: the IO expander resets it (io_expander.h). */
    gpio_num_t lcd_te;    /**< The panel's tearing signal: the line it changes between two scans
                               of its memory (panel_sync.h); GPIO_NUM_NC: the board has none. */
    const co5300_lcd_init_cmd_t *lcd_init;
    uint16_t lcd_init_count;
    /* Touch. */
    gpio_num_t touch_int;
    gpio_num_t touch_reset; /**< GPIO_NUM_NC: the IO expander resets it. */
    /* Buttons. */
    gpio_num_t boot_gpio; /**< Low while pressed. */
    gpio_num_t pwr_gpio;  /**< High while pressed; GPIO_NUM_NC: read through the IO expander. */
    /* Audio: one I2S port, both ways. */
    gpio_num_t i2s_mclk;
    gpio_num_t i2s_bclk;
    gpio_num_t i2s_ws;
    gpio_num_t i2s_dout;
    gpio_num_t i2s_din;
    gpio_num_t amp_enable;
    board_record_t record;
    bool echo_reference; /**< The speaker's own signal may be asked for beside the microphones,
                              for an echo canceller (board_audio.h): the 1.75C, whose ES7210
                              takes it on its third input. The 1.8's ES8311 carries it too and
                              is not asked: its conversation stays half duplex (its processor's
                              share measured too short, 2026-12-17; the owner, 2026-12-21). */
    int mic_preamp_db; /**< The ES8311's analog preamplifier, put back after each opening of the
                            microphone (its driver sets 30 dB there); -1: nothing to put back. */
    float mic_gain_db; /**< The microphone device's gain: the ES8311's digital one, or the
                            ES7210's amplifier. */
    /* The power manager's rails the board uses (board/axp2101.h): every other is turned off. */
    uint8_t pmu_dcdc_on;
    uint8_t pmu_ldo_on;
} board_profile_t;

extern const board_profile_t board_profile_amoled_1_8;
extern const board_profile_t board_profile_amoled_1_75c;

/** @brief A known model's profile; NULL for an unknown one. */
const board_profile_t *board_profile(board_model_t model);

/** @brief The profile of the board board_init() recognised; NULL before, or on an unknown board. */
const board_profile_t *board_active_profile(void);

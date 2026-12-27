/*
 * Waveshare ESP32-S3-Touch-AMOLED-1.8: its pins, how its panel starts, its audio wiring.
 *
 * Source: Waveshare's documentation, examples and board support package (2.0.3). Its two
 * revisions share this table: V1 (SH8601 display, FT3168 touch) and V2 (CO5300 display, CST820
 * touch); what differs between them (the display's offset, the touch controller) is in their
 * facts (src/board_models.c). Its resets, its display's power and its PWR button are lines of
 * its IO expander (io_expander.h).
 */
#include "board_profile.h"
#include "constants.h"

/*
 * Panel initialisation, from Waveshare's board support package, with two differences. The pixel
 * format (0x3A) is left to the driver, which derives it from the bits per pixel. Brightness
 * (0x51) starts at zero: the first frame is drawn before anything is lit, so no stale image
 * ever flashes.
 */
static const co5300_lcd_init_cmd_t k_lcd_init[] = {
    {0xFE, (uint8_t[]){0x00}, 1, 0},
    {0xC4, (uint8_t[]){0x80}, 1, 0},
    {0x35, (uint8_t[]){0x00}, 1, 0},
    {0x53, (uint8_t[]){0x20}, 1, 0},
    {0x51, (uint8_t[]){0x00}, 1, 0},
    {0x63, (uint8_t[]){0xFF}, 1, 0},
    {0x2A, (uint8_t[]){0x00, 0x00, 0x01, 0x6F}, 4, 0},
    {0x2B, (uint8_t[]){0x00, 0x00, 0x01, 0xBF}, 4, 0},
    {0x11, NULL, 0, 100},
    {0x29, NULL, 0, 0},
};

const board_profile_t board_profile_amoled_1_8 = {
    .lcd_clk = GPIO_NUM_11,
    .lcd_cs = GPIO_NUM_12,
    .lcd_d0 = GPIO_NUM_4,
    .lcd_d1 = GPIO_NUM_5,
    .lcd_d2 = GPIO_NUM_6,
    .lcd_d3 = GPIO_NUM_7,
    .lcd_reset = GPIO_NUM_NC,
    .lcd_te = GPIO_NUM_13, /* LCD_TE on its schematic; its panel's start turns it on (0x35) */
    .lcd_init = k_lcd_init,
    .lcd_init_count = sizeof(k_lcd_init) / sizeof(k_lcd_init[0]),
    .touch_int = GPIO_NUM_21,
    .touch_reset = GPIO_NUM_NC,
    .boot_gpio = GPIO_NUM_0,
    .pwr_gpio = GPIO_NUM_NC,
    .i2s_mclk = GPIO_NUM_16,
    .i2s_bclk = GPIO_NUM_9,
    .i2s_ws = GPIO_NUM_45,
    .i2s_dout = GPIO_NUM_8,
    .i2s_din = GPIO_NUM_10,
    .amp_enable = GPIO_NUM_46,
    .record = BOARD_RECORD_ES8311,
    .echo_reference = false, /* carried on its second channel, and left unused: half duplex */
    .mic_preamp_db = AUDIO_1_8_MIC_PREAMP_DB,
    .mic_gain_db = AUDIO_1_8_MIC_GAIN_DB,
    /* Its schematic (2024-11-20): DCDC1 the board's 3.3 V, ALDO1 the codec's and the
     * microphone's; DCDC2-4, ALDO2-4, BLDO1-2, CPUSLDO and DLDO1-2 wired to nothing. */
    .pmu_dcdc_on = AXP2101_RAIL_DCDC1,
    .pmu_ldo_on = AXP2101_RAIL_ALDO1,
};

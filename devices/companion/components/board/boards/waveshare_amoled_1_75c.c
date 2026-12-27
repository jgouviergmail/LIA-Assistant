/*
 * Waveshare ESP32-S3-Touch-AMOLED-1.75C: its pins, how its panel starts, its audio wiring.
 *
 * Sources: Waveshare's board support package (waveshare/esp32_s3_touch_amoled_1_75c 3.0.1), its
 * schematic and its Arduino pin_config.h; every line below was run on the owner's board on the
 * bench of 2026-12-21 (docs/superpowers/plans/2026-12-21-companion-amoled-175c-plan.md). No IO
 * expander: the panel's and the touch controller's resets are GPIOs, and the PWR button, which
 * the power unit also reads (held 4 s, it cuts the power), comes back inverted on GPIO 3.
 */
#include "board_profile.h"
#include "constants.h"

/*
 * Panel initialisation, from Waveshare's board support package (two settings of its page 0x20
 * first, the waits after the rows and the sleep out as it has them), with the same differences as
 * the 1.8's: the pixel format is the driver's, and brightness starts at zero.
 */
static const co5300_lcd_init_cmd_t k_lcd_init[] = {
    {0xFE, (uint8_t[]){0x20}, 1, 0},
    {0x19, (uint8_t[]){0x10}, 1, 0},
    {0x1C, (uint8_t[]){0xA0}, 1, 0},
    {0xFE, (uint8_t[]){0x00}, 1, 0},
    {0xC4, (uint8_t[]){0x80}, 1, 0},
    {0x35, (uint8_t[]){0x00}, 1, 0},
    {0x53, (uint8_t[]){0x20}, 1, 0},
    {0x51, (uint8_t[]){0x00}, 1, 0},
    {0x63, (uint8_t[]){0xFF}, 1, 0},
    {0x2A, (uint8_t[]){0x00, 0x06, 0x01, 0xD7}, 4, 0},
    {0x2B, (uint8_t[]){0x00, 0x00, 0x01, 0xD1}, 4, 600},
    {0x11, NULL, 0, 600},
    {0x29, NULL, 0, 0},
};

const board_profile_t board_profile_amoled_1_75c = {
    .lcd_clk = GPIO_NUM_38,
    .lcd_cs = GPIO_NUM_12,
    .lcd_d0 = GPIO_NUM_4,
    .lcd_d1 = GPIO_NUM_5,
    .lcd_d2 = GPIO_NUM_6,
    .lcd_d3 = GPIO_NUM_7,
    .lcd_reset = GPIO_NUM_1,
    .lcd_te = GPIO_NUM_13, /* LCD_TE on its schematic; its panel's start turns it on (0x35) */
    .lcd_init = k_lcd_init,
    .lcd_init_count = sizeof(k_lcd_init) / sizeof(k_lcd_init[0]),
    .touch_int = GPIO_NUM_11,
    .touch_reset = GPIO_NUM_2,
    .boot_gpio = GPIO_NUM_0,
    .pwr_gpio = GPIO_NUM_3,
    .i2s_mclk = GPIO_NUM_16,
    .i2s_bclk = GPIO_NUM_9,
    .i2s_ws = GPIO_NUM_45,
    .i2s_dout = GPIO_NUM_8,
    .i2s_din = GPIO_NUM_10,
    .amp_enable = GPIO_NUM_46,
    .record = BOARD_RECORD_ES7210,
    .echo_reference = true, /* the ES8311's output, before the amplifier, on the ES7210's MIC3 */
    .mic_preamp_db = -1,
    .mic_gain_db = AUDIO_1_75C_MIC_GAIN_DB,
    /* Its schematic: DCDC1 the board's 3.3 V, ALDO1 the codecs' (A3V3); every other rail wired to
     * nothing. */
    .pmu_dcdc_on = AXP2101_RAIL_DCDC1,
    .pmu_ldo_on = AXP2101_RAIL_ALDO1,
};

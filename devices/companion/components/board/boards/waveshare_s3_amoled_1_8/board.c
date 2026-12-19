/*
 * Waveshare ESP32-S3-Touch-AMOLED-1.8: bring-up of the board.
 *
 * Order matters: the I2C bus first (everything else is reached through it), then the power rail
 * of the audio path, the resets, the revision (it decides the display's horizontal offset and
 * the touch controller), the sensors, and the display last. A peripheral that does not answer is
 * reported absent; the boot goes on.
 */
#include "board/board.h"

#include "board_pins.h"
#include "constants.h"
#include "driver/gpio.h"
#include "driver/spi_master.h"
#include "esp_lcd_co5300.h"
#include "esp_lcd_panel_io.h"
#include "esp_lcd_panel_ops.h"
#include "esp_log.h"
#include "imu_qmi8658.h"
#include "io_expander.h"
#include "pmu_axp2101.h"
#include "rtc_pcf85063.h"
#include "touch.h"

static const char *TAG = "board";

/** How long a device may take to acknowledge its address during the boot probe. */
#define PROBE_TIMEOUT_MS 50
#define LCD_BITS_PER_PIXEL 16

/*
 * Panel initialisation, from Waveshare's board support package, with two differences. The pixel
 * format (0x3A) is left to the driver, which derives it from the bits per pixel. Brightness
 * (0x51) starts at zero: the first frame is drawn before anything is lit, so no stale image
 * ever flashes.
 */
static const co5300_lcd_init_cmd_t k_lcd_init_cmds[] = {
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

static const co5300_vendor_config_t k_lcd_vendor_config = {
    .init_cmds = k_lcd_init_cmds,
    .init_cmds_size = sizeof(k_lcd_init_cmds) / sizeof(k_lcd_init_cmds[0]),
    .flags.use_qspi_interface = 1,
};

static board_caps_t s_caps;
static i2c_master_bus_handle_t s_i2c;
static esp_lcd_panel_io_handle_t s_panel_io;
static esp_lcd_panel_handle_t s_panel;

static bool answers(uint8_t address)
{
    return i2c_master_probe(s_i2c, address, PROBE_TIMEOUT_MS) == ESP_OK;
}

static esp_err_t init_i2c(void)
{
    const i2c_master_bus_config_t config = {
        .i2c_port = BOARD_I2C_PORT,
        .sda_io_num = BOARD_I2C_PIN_SDA,
        .scl_io_num = BOARD_I2C_PIN_SCL,
        .clk_source = I2C_CLK_SRC_DEFAULT,
        .glitch_ignore_cnt = 7,
        .flags.enable_internal_pullup = true,
    };
    return i2c_new_master_bus(&config, &s_i2c);
}

static board_revision_t detect_revision(void)
{
    if (answers(BOARD_I2C_ADDR_TOUCH_V2)) {
        return BOARD_REVISION_V2;
    }
    if (answers(BOARD_I2C_ADDR_TOUCH_V1)) {
        return BOARD_REVISION_V1;
    }
    return BOARD_REVISION_UNKNOWN;
}

/* The BOOT button is a plain input; the PWR button is read through the IO expander. */
static esp_err_t init_boot_button(void)
{
    const gpio_config_t config = {
        .pin_bit_mask = 1ULL << BOARD_BUTTON_BOOT_PIN,
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_ENABLE,
    };
    return gpio_config(&config);
}

static esp_err_t init_display(board_revision_t revision)
{
    const spi_bus_config_t bus_config = CO5300_PANEL_BUS_QSPI_CONFIG(
        BOARD_LCD_PIN_CLK, BOARD_LCD_PIN_D0, BOARD_LCD_PIN_D1, BOARD_LCD_PIN_D2, BOARD_LCD_PIN_D3,
        BOARD_LCD_H_RES * DISPLAY_BAND_LINES * (LCD_BITS_PER_PIXEL / 8));
    esp_err_t err = spi_bus_initialize(BOARD_LCD_SPI_HOST, &bus_config, SPI_DMA_CH_AUTO);
    if (err != ESP_OK) {
        return err;
    }
    const esp_lcd_panel_io_spi_config_t io_config =
        CO5300_PANEL_IO_QSPI_CONFIG(BOARD_LCD_PIN_CS, NULL, NULL);
    err = esp_lcd_new_panel_io_spi((esp_lcd_spi_bus_handle_t)BOARD_LCD_SPI_HOST, &io_config,
                                   &s_panel_io);
    if (err != ESP_OK) {
        return err;
    }
    const esp_lcd_panel_dev_config_t panel_config = {
        .reset_gpio_num = GPIO_NUM_NC, /* the reset line is on the IO expander */
        .rgb_ele_order = LCD_RGB_ELEMENT_ORDER_RGB,
        .bits_per_pixel = LCD_BITS_PER_PIXEL,
        .vendor_config = (void *)&k_lcd_vendor_config,
    };
    err = esp_lcd_new_panel_co5300(s_panel_io, &panel_config, &s_panel);
    if (err != ESP_OK) {
        return err;
    }
    /* The driver writes a line for every brightness it is given, and the brightness fades one
     * step a frame: only its warnings and errors are kept. */
    esp_log_level_set("co5300_spi", ESP_LOG_WARN);
    err = esp_lcd_panel_reset(s_panel);
    if (err == ESP_OK) {
        err = esp_lcd_panel_init(s_panel);
    }
    if (err == ESP_OK) {
        /* An unknown revision is treated as the one in production (V2). */
        const int x_gap = revision == BOARD_REVISION_V1 ? 0 : BOARD_LCD_V2_X_GAP;
        err = esp_lcd_panel_set_gap(s_panel, x_gap, 0);
    }
    if (err == ESP_OK) {
        err = esp_lcd_panel_disp_on_off(s_panel, true);
    }
    if (err != ESP_OK) {
        s_panel = NULL;
    }
    return err;
}

esp_err_t board_init(board_caps_t *caps)
{
    s_caps = (board_caps_t){0};
    esp_err_t err = init_i2c();
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "i2c bus unavailable: %s", esp_err_to_name(err));
        s_i2c = NULL;
    }
    if (s_i2c != NULL) {
        s_caps.pmu = pmu_axp2101_init(s_i2c) == ESP_OK;
        s_caps.expander = io_expander_init(s_i2c) == ESP_OK;
        if (s_caps.expander && io_expander_reset_peripherals() != ESP_OK) {
            ESP_LOGW(TAG, "peripheral reset not acknowledged");
        }
        s_caps.revision = detect_revision();
        s_caps.touch = s_caps.revision != BOARD_REVISION_UNKNOWN &&
                       touch_init(s_i2c, s_caps.revision) == ESP_OK;
        s_caps.imu = imu_qmi8658_init(s_i2c) == ESP_OK;
        s_caps.rtc = rtc_pcf85063_init(s_i2c) == ESP_OK;
        s_caps.codec = answers(BOARD_I2C_ADDR_CODEC);
    }
    if (init_boot_button() != ESP_OK) {
        ESP_LOGW(TAG, "boot button unavailable");
    }
    err = init_display(s_caps.revision);
    s_caps.display = err == ESP_OK;
    if (!s_caps.display) {
        ESP_LOGE(TAG, "display unavailable: %s", esp_err_to_name(err));
    }
    ESP_LOGI(TAG,
             "revision=%s expander=%d pmu=%d display=%d touch=%d imu=%d rtc=%d codec=%d",
             board_revision_name(s_caps.revision), s_caps.expander, s_caps.pmu, s_caps.display,
             s_caps.touch, s_caps.imu, s_caps.rtc, s_caps.codec);
    pmu_axp2101_power_t power;
    if (s_caps.pmu && pmu_axp2101_read_power(&power) == ESP_OK) {
        ESP_LOGI(TAG, "power: vbus=%d battery=%d charging=%d percent=%d (status 0x%02x 0x%02x)",
                 power.vbus, power.battery, power.charging, power.percent, power.status_1,
                 power.status_2);
    }
    if (caps != NULL) {
        *caps = s_caps;
    }
    return err;
}

const board_caps_t *board_caps(void)
{
    return &s_caps;
}

const char *board_revision_name(board_revision_t revision)
{
    switch (revision) {
    case BOARD_REVISION_V1:
        return "v1";
    case BOARD_REVISION_V2:
        return "v2";
    default:
        return "unknown";
    }
}

uint16_t board_display_width(void)
{
    return BOARD_LCD_H_RES;
}

uint16_t board_display_height(void)
{
    return BOARD_LCD_V_RES;
}

esp_lcd_panel_handle_t board_panel(void)
{
    return s_panel;
}

esp_lcd_panel_io_handle_t board_panel_io(void)
{
    return s_panel != NULL ? s_panel_io : NULL;
}

esp_err_t board_display_set_brightness(uint8_t percent)
{
    if (s_panel == NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    return esp_lcd_panel_co5300_set_brightness(s_panel, percent > 100 ? 100 : percent);
}

i2c_master_bus_handle_t board_i2c(void)
{
    return s_i2c;
}

bool board_touch_signalled(void)
{
    return s_caps.touch && touch_signalled();
}

esp_err_t board_touch_read(board_touch_t *out)
{
    return s_caps.touch ? touch_read(out) : ESP_ERR_INVALID_STATE;
}

esp_err_t board_motion_read(board_motion_t *out)
{
    if (!s_caps.imu) {
        return ESP_ERR_INVALID_STATE;
    }
    float accel[3];
    float gyro[3];
    const esp_err_t err = imu_qmi8658_read(accel, gyro);
    if (err == ESP_OK) {
        out->accel_g[0] = BOARD_IMU_SCREEN_X_SIGN * accel[BOARD_IMU_SCREEN_X_AXIS];
        out->accel_g[1] = BOARD_IMU_SCREEN_Y_SIGN * accel[BOARD_IMU_SCREEN_Y_AXIS];
        out->accel_g[2] = BOARD_IMU_SCREEN_Z_SIGN * accel[BOARD_IMU_SCREEN_Z_AXIS];
        out->tip_dps = BOARD_GYRO_TIP_SIGN * gyro[BOARD_GYRO_TIP_AXIS];
        out->turn_dps = BOARD_GYRO_TURN_SIGN * gyro[BOARD_GYRO_TURN_AXIS];
        out->spin_dps = BOARD_GYRO_SPIN_SIGN * gyro[BOARD_GYRO_SPIN_AXIS];
    }
    return err;
}

bool board_button_pressed(board_button_t button)
{
    switch (button) {
    case BOARD_BUTTON_BOOT:
        return gpio_get_level(BOARD_BUTTON_BOOT_PIN) == 0;
    case BOARD_BUTTON_PWR:
        return s_caps.expander && io_expander_read_line(BOARD_EXIO_BUTTON_PWR);
    default:
        return false;
    }
}

esp_err_t board_power_read(board_power_t *out)
{
    if (!s_caps.pmu) {
        return ESP_ERR_NOT_SUPPORTED;
    }
    pmu_axp2101_power_t power;
    const esp_err_t err = pmu_axp2101_read_power(&power);
    if (err != ESP_OK) {
        return err;
    }
    ESP_LOGD(TAG, "power: status 0x%02x 0x%02x", power.status_1, power.status_2);
    *out = (board_power_t){
        .external = power.vbus,
        .battery = power.battery,
        .charging = power.charging,
        .battery_percent = power.percent,
    };
    return ESP_OK;
}

esp_err_t board_clock_read(struct tm *utc)
{
    return s_caps.rtc ? rtc_pcf85063_read(utc) : ESP_ERR_NOT_SUPPORTED;
}

esp_err_t board_clock_write(const struct tm *utc)
{
    return s_caps.rtc ? rtc_pcf85063_write(utc) : ESP_ERR_NOT_SUPPORTED;
}

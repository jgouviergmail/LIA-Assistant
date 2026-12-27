/*
 * board - bring-up of whichever board this is (board.h, board_models.h).
 *
 * Order matters. The I2C bus first, on the pins every board the firmware knows shares, freed of
 * a chip that a restart left in the middle of an exchange (i2c_bus_clear.h), and the
 * power rail of the audio path (an AXP2101's ALDO1 on each, set once the chip has said it is one:
 * the 1.75C's microphones' converter answers on the bus with it). Then what answers on the bus:
 * the board's family is known before any other pin is driven, so that nothing drives a line that
 * is another chip's output on another board. Then the family's resets, the model (the 1.8's
 * revision decides its display's offset and its touch controller), the pads the board leaves
 * unused made no inputs (board_pads.h), the sensors, and the display last. A peripheral that
 * does not answer is reported absent; the boot goes on. On a board the firmware does not know,
 * no other pin than the bus's is driven.
 */
#include "board/board.h"

#include "board/board_pads.h"
#include "board/i2c_bus_clear.h"
#include "board_bus.h"
#include "board_profile.h"
#include "constants.h"
#include "driver/gpio.h"
#include "driver/spi_master.h"
#include "esp_lcd_co5300.h"
#include "esp_lcd_panel_io.h"
#include "esp_lcd_panel_ops.h"
#include "esp_log.h"
#include "esp_rom_sys.h"
#include "i2c_reg.h"
#include "imu_qmi8658.h"
#include "io_expander.h"
#include "panel_sync.h"
#include "pmu_axp2101.h"
#include "rtc_pcf85063.h"
#include "touch.h"

static const char *TAG = "board";

/** How long a device may take to acknowledge its address during the boot probe. */
#define PROBE_TIMEOUT_MS 50
/** Half a clock of the bus clear: slow enough for any chip, and for the lines to rise. */
#define BUS_CLEAR_HALF_CLOCK_US 10
#define LCD_BITS_PER_PIXEL 16

static board_caps_t s_caps;
static const board_profile_t *s_profile;
static const board_model_facts_t *s_facts;
static i2c_master_bus_handle_t s_i2c;
static esp_lcd_panel_io_handle_t s_panel_io;
static esp_lcd_panel_handle_t s_panel;

const board_profile_t *board_profile(board_model_t model)
{
    switch (model) {
    case BOARD_MODEL_AMOLED_1_8_V1:
    case BOARD_MODEL_AMOLED_1_8_V2:
        return &board_profile_amoled_1_8;
    case BOARD_MODEL_AMOLED_1_75C:
        return &board_profile_amoled_1_75c;
    case BOARD_MODEL_UNKNOWN:
    case BOARD_MODEL_COUNT:
        break;
    }
    return NULL;
}

const board_profile_t *board_active_profile(void)
{
    return s_profile;
}

static bool answers(uint8_t address)
{
    return i2c_master_probe(s_i2c, address, PROBE_TIMEOUT_MS) == ESP_OK;
}

static void wire_set_clock(void *pins, bool high)
{
    (void)pins;
    gpio_set_level(BOARD_I2C_PIN_SCL, high ? 1 : 0);
}

static void wire_set_data(void *pins, bool high)
{
    (void)pins;
    gpio_set_level(BOARD_I2C_PIN_SDA, high ? 1 : 0);
}

static bool wire_data_is_high(void *pins)
{
    (void)pins;
    return gpio_get_level(BOARD_I2C_PIN_SDA) != 0;
}

static void wire_wait(void *pins)
{
    (void)pins;
    esp_rom_delay_us(BUS_CLEAR_HALF_CLOCK_US);
}

/* Frees the bus before its driver takes the pins (board/i2c_bus_clear.h): a restart that cut a
 * reading leaves its chip holding the data line, and the first exchange of the start, the power
 * manager's, is lost on it. The two pins are plain open-drain lines for that long. */
static void free_i2c_bus(void)
{
    static const i2c_wires_t k_wires = {
        .set_clock = wire_set_clock,
        .set_data = wire_set_data,
        .data_is_high = wire_data_is_high,
        .wait = wire_wait,
    };
    const gpio_config_t lines = {
        .pin_bit_mask = (1ULL << BOARD_I2C_PIN_SDA) | (1ULL << BOARD_I2C_PIN_SCL),
        .mode = GPIO_MODE_INPUT_OUTPUT_OD,
        .pull_up_en = GPIO_PULLUP_ENABLE,
    };
    /* Let go of before they are outputs: no edge of ours on a bus nobody holds. */
    gpio_set_level(BOARD_I2C_PIN_SDA, 1);
    gpio_set_level(BOARD_I2C_PIN_SCL, 1);
    if (gpio_config(&lines) != ESP_OK) {
        ESP_LOGW(TAG, "i2c: the lines could not be read before the bus starts");
        return;
    }
    wire_wait(NULL);
    int clocks = 0;
    switch (i2c_bus_clear(&k_wires, &clocks)) {
    case I2C_BUS_FREED:
        ESP_LOGW(TAG,
                 "i2c: a chip held the data line (a restart cut its exchange): freed in %d clocks",
                 clocks);
        break;
    case I2C_BUS_HELD:
        ESP_LOGE(TAG, "i2c: the data line stays low after %d clocks: no chip will answer", clocks);
        break;
    case I2C_BUS_WAS_FREE:
        break;
    }
}

static esp_err_t init_i2c(void)
{
    free_i2c_bus();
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

#if APP_BUS_CUT_PROBE
/* The bench of a restart that cuts an exchange (tools/restart_cut.py): this start says whether it
 * found its power manager, then reads every chip that answers, in turn and without a pause, for
 * good. The restart the bench sends then falls in the middle of a reading. Nothing else of the
 * board is started: the panel stays dark. */
static void read_the_bus_for_good(void)
{
    static const uint8_t k_chips[] = {
        BOARD_I2C_ADDR_PMU,          BOARD_I2C_ADDR_CODEC,          BOARD_I2C_ADDR_IMU_A,
        BOARD_I2C_ADDR_IMU_B,        BOARD_I2C_ADDR_RTC,            BOARD_SIGNATURE_ADDR_EXPANDER,
        BOARD_SIGNATURE_ADDR_ES7210, BOARD_SIGNATURE_ADDR_CST9217,
    };
    static i2c_master_dev_handle_t chip[sizeof k_chips];
    static uint8_t block[64];
    size_t found = 0;
    ESP_LOGI(TAG, "probe: pmu=%d", s_caps.pmu);
    for (size_t i = 0; i < sizeof k_chips; i++) {
        if (answers(k_chips[i]) &&
            i2c_reg_attach(s_i2c, k_chips[i], BOARD_I2C_SPEED_HZ, &chip[found]) == ESP_OK) {
            ESP_LOGI(TAG, "probe: reads 0x%02x", k_chips[i]);
            found++;
        }
    }
    for (size_t turn = 0; found > 0; turn++) {
        (void)i2c_reg_read(chip[turn % found], 0x00, block, sizeof block);
    }
}
#endif

/* What answers before any reset tells the family (board_models.h). */
static board_family_t read_family(void)
{
    const board_signature_t seen = {
        .expander = answers(BOARD_SIGNATURE_ADDR_EXPANDER),
        .es7210 = answers(BOARD_SIGNATURE_ADDR_ES7210),
        .cst9217 = answers(BOARD_SIGNATURE_ADDR_CST9217),
    };
    ESP_LOGI(TAG, "signature: expander=%d es7210=%d cst9217=%d", seen.expander, seen.es7210,
             seen.cst9217);
    return board_family_of(&seen);
}

/* The model, once the family's resets are done: the 1.8's expander resets its touch controller,
 * which answers then (asleep between touches later), and tells its revision. */
static board_model_t read_model(board_family_t family)
{
    bool cst820 = false;
    bool ft3168 = false;
    if (family == BOARD_FAMILY_AMOLED_1_8) {
        s_caps.expander = io_expander_init(s_i2c) == ESP_OK;
        if (s_caps.expander && io_expander_reset_peripherals() != ESP_OK) {
            ESP_LOGW(TAG, "peripheral reset not acknowledged");
        }
        cst820 = answers(board_model_facts(BOARD_MODEL_AMOLED_1_8_V2)->touch_address);
        ft3168 = answers(board_model_facts(BOARD_MODEL_AMOLED_1_8_V1)->touch_address);
        /* Neither answered: no touch, the display as on the revision in production. */
        s_caps.touch = cst820 || ft3168;
    } else {
        s_caps.touch = family == BOARD_FAMILY_AMOLED_1_75C;
    }
    return board_model_of(family, cst820, ft3168);
}

/* The GPIO interrupt service has one owner: the touch line and the panel's tearing line both ask
 * for it, and a second installation is an error the driver logs (board_bus.h). */
esp_err_t board_isr_service(void)
{
    static bool s_installed;
    if (s_installed) {
        return ESP_OK;
    }
    const esp_err_t err = gpio_install_isr_service(0);
    s_installed = err == ESP_OK || err == ESP_ERR_INVALID_STATE;
    return s_installed ? ESP_OK : err;
}

/* BOOT is a plain input; PWR is a GPIO high while pressed, or a line of the 1.8's expander. */
static esp_err_t init_buttons(void)
{
    gpio_config_t config = {
        .pin_bit_mask = 1ULL << s_profile->boot_gpio,
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_ENABLE,
    };
    esp_err_t err = gpio_config(&config);
    if (err == ESP_OK && s_profile->pwr_gpio != GPIO_NUM_NC) {
        /* The board pulls it up and a transistor brings it low at rest: no pull of ours. */
        config = (gpio_config_t){.pin_bit_mask = 1ULL << s_profile->pwr_gpio,
                                 .mode = GPIO_MODE_INPUT};
        err = gpio_config(&config);
    }
    return err;
}

static esp_err_t init_display(void)
{
    const spi_bus_config_t bus_config = CO5300_PANEL_BUS_QSPI_CONFIG(
        s_profile->lcd_clk, s_profile->lcd_d0, s_profile->lcd_d1, s_profile->lcd_d2,
        s_profile->lcd_d3, DISPLAY_BAND_PIXELS * (LCD_BITS_PER_PIXEL / 8));
    esp_err_t err = spi_bus_initialize(SPI2_HOST, &bus_config, SPI_DMA_CH_AUTO);
    if (err != ESP_OK) {
        return err;
    }
    const esp_lcd_panel_io_spi_config_t io_config =
        CO5300_PANEL_IO_QSPI_CONFIG(s_profile->lcd_cs, NULL, NULL);
    err = esp_lcd_new_panel_io_spi((esp_lcd_spi_bus_handle_t)SPI2_HOST, &io_config, &s_panel_io);
    if (err != ESP_OK) {
        return err;
    }
    const co5300_vendor_config_t vendor_config = {
        .init_cmds = s_profile->lcd_init,
        .init_cmds_size = s_profile->lcd_init_count,
        .flags.use_qspi_interface = 1,
    };
    const esp_lcd_panel_dev_config_t panel_config = {
        /* GPIO_NUM_NC on the 1.8: its expander has reset the panel. */
        .reset_gpio_num = s_profile->lcd_reset,
        .rgb_ele_order = LCD_RGB_ELEMENT_ORDER_RGB,
        .bits_per_pixel = LCD_BITS_PER_PIXEL,
        .vendor_config = (void *)&vendor_config,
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
        err = esp_lcd_panel_set_gap(s_panel, s_facts->x_gap, 0);
    }
    if (err == ESP_OK) {
        err = esp_lcd_panel_disp_on_off(s_panel, true);
    }
    if (err != ESP_OK) {
        s_panel = NULL;
        return err;
    }
    /* The panel's start has turned its tearing signal on: without the line the face is drawn
     * all the same, its frames sent whenever they are ready. */
    const esp_err_t sync = panel_sync_start(s_profile->lcd_te);
    if (sync != ESP_OK) {
        ESP_LOGW(TAG, "panel's tearing signal not listened to: %s", esp_err_to_name(sync));
    }
    return ESP_OK;
}

/* The pads this board leaves unused: their inputs off, for good (board/board_pads.h). Once the
 * board is known: a pad one board leaves is a line of the other. A pad that could not be
 * switched off is said and left as it was. */
static void switch_off_the_unused_pads(void)
{
    const board_profile_t *p = s_profile;
    const int8_t used[] = {
        (int8_t)BOARD_I2C_PIN_SDA, (int8_t)BOARD_I2C_PIN_SCL, (int8_t)p->lcd_clk,
        (int8_t)p->lcd_cs,         (int8_t)p->lcd_d0,         (int8_t)p->lcd_d1,
        (int8_t)p->lcd_d2,         (int8_t)p->lcd_d3,         (int8_t)p->lcd_reset,
        (int8_t)p->lcd_te,         (int8_t)p->touch_int,      (int8_t)p->touch_reset,
        (int8_t)p->boot_gpio,      (int8_t)p->pwr_gpio,       (int8_t)p->i2s_mclk,
        (int8_t)p->i2s_bclk,       (int8_t)p->i2s_ws,         (int8_t)p->i2s_dout,
        (int8_t)p->i2s_din,        (int8_t)p->amp_enable,
    };
    const uint64_t unused = board_pads_unused(used, sizeof(used) / sizeof(used[0]));
    int count = 0;
    int refused = 0;
    for (int pad = 0; pad < BOARD_PADS; pad++) {
        if ((unused >> pad & 1u) == 0u) {
            continue;
        }
        count++;
        refused += gpio_set_direction((gpio_num_t)pad, GPIO_MODE_DISABLE) == ESP_OK ? 0 : 1;
    }
    ESP_LOGI(TAG, "pads: the %d unused are no inputs (0x%04x%08x)%s", count,
             (unsigned)(unused >> 32), (unsigned)(unused & 0xffffffffu),
             refused > 0 ? ", some refused" : "");
}

esp_err_t board_init(board_caps_t *caps)
{
    s_caps = (board_caps_t){0};
    s_profile = NULL;
    s_facts = NULL;
    esp_err_t err = init_i2c();
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "i2c bus unavailable: %s", esp_err_to_name(err));
        s_i2c = NULL;
    }
    if (s_i2c != NULL) {
        const esp_err_t pmu = pmu_axp2101_init(s_i2c);
        s_caps.pmu = pmu == ESP_OK;
        if (!s_caps.pmu) {
            /* Every board the firmware knows carries one: without it the session has neither
             * battery nor power key, and says why. */
            ESP_LOGW(TAG, "power manager not started: %s", esp_err_to_name(pmu));
        }
#if APP_BUS_CUT_PROBE
        read_the_bus_for_good();
#endif
        s_caps.model = read_model(read_family());
        s_profile = board_profile(s_caps.model);
        s_facts = board_model_facts(s_caps.model);
    }
    if (s_profile != NULL) {
        switch_off_the_unused_pads();
        s_caps.touch = s_caps.touch && touch_init(s_i2c, s_profile, s_facts) == ESP_OK;
        s_caps.imu = imu_qmi8658_init(s_i2c) == ESP_OK;
        s_caps.rtc = rtc_pcf85063_init(s_i2c) == ESP_OK;
        s_caps.codec = answers(BOARD_I2C_ADDR_CODEC) &&
                       (s_profile->record != BOARD_RECORD_ES7210 ||
                        answers(BOARD_SIGNATURE_ADDR_ES7210));
        if (init_buttons() != ESP_OK) {
            ESP_LOGW(TAG, "buttons unavailable");
        }
        err = init_display();
        s_caps.display = err == ESP_OK;
        if (!s_caps.display) {
            ESP_LOGE(TAG, "display unavailable: %s", esp_err_to_name(err));
        }
    } else {
        s_caps.touch = false;
        err = ESP_ERR_NOT_FOUND;
        ESP_LOGE(TAG, "board not recognised: nothing but the I2C bus is driven");
    }
    ESP_LOGI(TAG, "model=%s expander=%d pmu=%d display=%d touch=%d imu=%d rtc=%d codec=%d",
             board_model_name(s_caps.model), s_caps.expander, s_caps.pmu, s_caps.display,
             s_caps.touch, s_caps.imu, s_caps.rtc, s_caps.codec);
    pmu_axp2101_power_t power;
    if (s_caps.pmu && pmu_axp2101_read_power(&power) == ESP_OK) {
        ESP_LOGI(TAG, "power: vbus=%d battery=%d charge=%d percent=%d mv=%d (status 0x%02x 0x%02x)",
                 power.vbus, power.battery, (int)power.charge, power.percent, power.battery_mv,
                 power.status_1, power.status_2);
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

uint16_t board_display_width(void)
{
    return s_facts != NULL ? s_facts->width : 0;
}

uint16_t board_display_height(void)
{
    return s_facts != NULL ? s_facts->height : 0;
}

bool board_display_round(void)
{
    return s_facts != NULL && s_facts->round;
}

float board_display_touch_scale(void)
{
    return s_facts != NULL ? s_facts->touch_scale : 1.0f;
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
    if (!s_caps.imu || s_facts == NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    float accel[3];
    float gyro[3];
    const esp_err_t err = imu_qmi8658_read(accel, gyro);
    if (err == ESP_OK) {
        board_axes_apply(&s_facts->axes, accel, gyro, out);
    }
    return err;
}

bool board_button_pressed(board_button_t button)
{
    if (s_profile == NULL) {
        return false;
    }
    switch (button) {
    case BOARD_BUTTON_BOOT:
        return gpio_get_level(s_profile->boot_gpio) == 0;
    case BOARD_BUTTON_PWR:
        if (s_profile->pwr_gpio != GPIO_NUM_NC) {
            return gpio_get_level(s_profile->pwr_gpio) == 1;
        }
        return s_caps.expander && io_expander_read_line(IO_EXPANDER_BUTTON_PWR);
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
        .charging = power.charge == AXP2101_CHARGE_ON,
        .charged = power.charge == AXP2101_CHARGE_DONE,
        .battery_percent = power.percent,
        .battery_mv = power.battery_mv,
        .temperature_c = power.temperature_c,
    };
    return ESP_OK;
}

esp_err_t board_power_configure(int battery_mah)
{
    if (!s_caps.pmu || s_profile == NULL) {
        return ESP_ERR_NOT_SUPPORTED;
    }
    const pmu_axp2101_config_t config = {
        .dcdc_on = s_profile->pmu_dcdc_on,
        .ldo_on = s_profile->pmu_ldo_on,
        .dldo2_on = false,
        .charge_ma = axp2101_charge_ma_for(battery_mah),
        .cutoff_mv = BATTERY_CUTOFF_MV,
        .key_on_ms = BATTERY_POWER_ON_PRESS_MS,
        .key_cut_ms = BATTERY_POWER_CUT_PRESS_MS,
    };
    return pmu_axp2101_configure(&config);
}

esp_err_t board_power_off(void)
{
    return s_caps.pmu ? pmu_axp2101_power_off() : ESP_ERR_NOT_SUPPORTED;
}

esp_err_t board_clock_read(struct tm *utc)
{
    return s_caps.rtc ? rtc_pcf85063_read(utc) : ESP_ERR_NOT_SUPPORTED;
}

esp_err_t board_clock_write(const struct tm *utc)
{
    return s_caps.rtc ? rtc_pcf85063_write(utc) : ESP_ERR_NOT_SUPPORTED;
}

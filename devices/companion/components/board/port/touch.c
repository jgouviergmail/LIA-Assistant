/*
 * Touch controller, read by its registers (touch.h): the 1.8's CST820 or FT3168, the 1.75C's
 * CST9217. What their bytes say is touch_report.c's, held by its host tests.
 *
 * Each pulls its interrupt line low when it has something to say. The line is watched, so the
 * controller is read once it has spoken (and, by the caller, as long as a finger stays on it).
 * The CST820 sleeps between touches and does not answer then; the CST9217 answers with no report
 * between its own, about every 30 ms during a contact (its bench, 2026-12-21).
 *
 * The processor may be asleep when a finger comes (sys/power.h), and a sleeping processor sees
 * no edge: the line's low level wakes it, and the interrupt is that level's, silenced by its own
 * handler until the controller is asked again (a level lasts, an edge does not: left alone it
 * would call without end).
 */
#include "touch.h"

#include <stdatomic.h>

#include "board_bus.h"
#include "driver/gpio.h"
#include "esp_attr.h"
#include "esp_log.h"
#include "esp_sleep.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "i2c_reg.h"

static const char *TAG = "touch";

/** The CST9217's reset: held low this long, then this long to come back (Waveshare's driver, and
 *  the bench). */
#define CST9217_RESET_LOW_MS 10
#define CST9217_RESET_SETTLE_MS 60
/** Its information mode: the command, then its chip's identity (bytes 2-3: 0x9217). */
#define CST9217_INFO_MODE_FIRST 0xD1
#define CST9217_INFO_MODE_SECOND 0x01
#define CST9217_INFO_WAIT_MS 10
#define CST9217_REGISTER_IDENTITY 0xD204

static i2c_master_dev_handle_t s_dev;
static atomic_bool s_signalled;
static board_touch_kind_t s_kind;
static touch_geometry_t s_geometry;

/* The interrupt's line, and whether the last waking read was the line's (touch_signalled). */
static gpio_num_t s_line = GPIO_NUM_NC;
static bool s_woken_by_line;

static void IRAM_ATTR on_interrupt(void *arg)
{
    (void)arg;
    gpio_intr_disable(s_line); /* a level: quiet until the controller is asked again */
    atomic_store_explicit(&s_signalled, true, memory_order_relaxed);
}

static esp_err_t listen_to_interrupt(gpio_num_t line)
{
    /* The level's interrupt is only let through once its handler is there: a line found low
     * with no handler to silence it would call without end. */
    const gpio_config_t config = {
        .pin_bit_mask = 1ULL << line,
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_ENABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    esp_err_t err = gpio_config(&config);
    if (err == ESP_OK) {
        err = board_isr_service();
    }
    if (err == ESP_OK) {
        err = gpio_set_intr_type(line, GPIO_INTR_LOW_LEVEL);
    }
    if (err == ESP_OK) {
        s_line = line;
        err = gpio_isr_handler_add(line, on_interrupt, NULL);
    }
    if (err == ESP_OK) {
        err = gpio_wakeup_enable(line, GPIO_INTR_LOW_LEVEL);
    }
    if (err == ESP_OK) {
        err = esp_sleep_enable_gpio_wakeup();
    }
    return err;
}

static void pulse_reset(gpio_num_t line)
{
    gpio_set_level(line, 0);
    vTaskDelay(pdMS_TO_TICKS(CST9217_RESET_LOW_MS));
    gpio_set_level(line, 1);
    vTaskDelay(pdMS_TO_TICKS(CST9217_RESET_SETTLE_MS));
}

/* The CST9217 says who it is in its information mode, then is reset back to reporting, as it
 * starts (the sequence its bench ran). Its answer proves it is there. */
static esp_err_t meet_cst9217(gpio_num_t reset)
{
    const uint8_t info_mode[2] = {CST9217_INFO_MODE_FIRST, CST9217_INFO_MODE_SECOND};
    esp_err_t err = i2c_reg_send(s_dev, info_mode, sizeof(info_mode));
    vTaskDelay(pdMS_TO_TICKS(CST9217_INFO_WAIT_MS));
    uint8_t identity[4] = {0};
    if (err == ESP_OK) {
        err = i2c_reg_read16(s_dev, CST9217_REGISTER_IDENTITY, identity, sizeof(identity));
    }
    if (err == ESP_OK) {
        ESP_LOGI(TAG, "cst9217: chip 0x%02x%02x, project 0x%02x%02x", identity[3], identity[2],
                 identity[1], identity[0]);
    }
    pulse_reset(reset);
    return err;
}

esp_err_t touch_init(i2c_master_bus_handle_t bus, const board_profile_t *profile,
                     const board_model_facts_t *facts)
{
    s_kind = facts->touch_kind;
    s_geometry = (touch_geometry_t){
        .width = facts->width,
        .height = facts->height,
        .mirror_x = facts->touch_mirror_x,
        .mirror_y = facts->touch_mirror_y,
    };
    if (profile->touch_reset != GPIO_NUM_NC) {
        const gpio_config_t reset = {.pin_bit_mask = 1ULL << profile->touch_reset,
                                     .mode = GPIO_MODE_OUTPUT};
        gpio_config(&reset);
        pulse_reset(profile->touch_reset);
    }
    esp_err_t err = i2c_reg_attach(bus, facts->touch_address, BOARD_I2C_SPEED_HZ, &s_dev);
    if (err == ESP_OK && s_kind == BOARD_TOUCH_CST9217 && profile->touch_reset != GPIO_NUM_NC) {
        err = meet_cst9217(profile->touch_reset);
    }
    if (err == ESP_OK) {
        err = listen_to_interrupt(profile->touch_int);
    }
    if (err != ESP_OK && s_dev != NULL) {
        i2c_master_bus_rm_device(s_dev);
    }
    if (err != ESP_OK) {
        s_dev = NULL;
    }
    return err;
}

bool touch_signalled(void)
{
    bool signalled = atomic_exchange_explicit(&s_signalled, false, memory_order_relaxed);
    if (s_line != GPIO_NUM_NC) {
        /* A waking by the line is a signal too, said once: its level may have gone before the
         * woken processor could see it. Then the line is listened to again: the caller reads
         * the controller now. */
        const bool by_line = esp_sleep_get_wakeup_cause() == ESP_SLEEP_WAKEUP_GPIO;
        signalled = signalled || (by_line && !s_woken_by_line);
        s_woken_by_line = by_line;
        gpio_intr_enable(s_line);
    }
    return signalled;
}

esp_err_t touch_read(board_touch_t *out)
{
    if (s_dev == NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    touch_report_t report;
    if (s_kind == BOARD_TOUCH_CST9217) {
        uint8_t data[TOUCH_CST9217_BYTES];
        const esp_err_t err = i2c_reg_read16(s_dev, TOUCH_CST9217_REGISTER, data, sizeof(data));
        if (err != ESP_OK) {
            return err;
        }
        report = touch_report_cst9217(data, &s_geometry, out);
    } else {
        uint8_t data[TOUCH_CST8XX_BYTES];
        const esp_err_t err = i2c_reg_read(s_dev, TOUCH_CST8XX_REGISTER, data, sizeof(data));
        if (err != ESP_OK) {
            return err;
        }
        report = touch_report_cst8xx(data, &s_geometry, out);
    }
    switch (report) {
    case TOUCH_REPORT_READ:
        return ESP_OK;
    case TOUCH_REPORT_NONE:
        return ESP_ERR_NOT_FOUND;
    default:
        return ESP_ERR_INVALID_RESPONSE;
    }
}

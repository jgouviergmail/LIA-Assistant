/*
 * Touch controller of the Waveshare board: CST820 on V2, FT3168 on V1, read by their registers.
 *
 * Both lay their first finger out the same way from register 0x02: the number of fingers in the
 * low four bits, then x and y on twelve bits each, high byte first (the high byte's upper bits
 * carry an event flag, masked away). Their coordinates are the screen's: no swap, no mirror.
 *
 * The CST820 sleeps between touches and does not answer then; it pulls its interrupt line low
 * when a finger lands. The line is watched, so the controller is read only once it has spoken
 * (and, by the caller, as long as a finger stays on it).
 */
#include "touch.h"

#include <stdatomic.h>

#include "board_pins.h"
#include "driver/gpio.h"
#include "esp_attr.h"
#include "i2c_reg.h"

#define REG_FINGERS 0x02
#define FINGERS_MASK 0x0F
#define HIGH_BITS_MASK 0x0F
/** More fingers than either controller can report: a misread. */
#define FINGERS_MAX 5

static i2c_master_dev_handle_t s_dev;
static atomic_bool s_signalled;

static void IRAM_ATTR on_interrupt(void *arg)
{
    (void)arg;
    atomic_store_explicit(&s_signalled, true, memory_order_relaxed);
}

static esp_err_t listen_to_interrupt(void)
{
    const gpio_config_t config = {
        .pin_bit_mask = 1ULL << BOARD_TOUCH_PIN_INT,
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_ENABLE,
        .intr_type = GPIO_INTR_NEGEDGE,
    };
    esp_err_t err = gpio_config(&config);
    if (err == ESP_OK) {
        err = gpio_install_isr_service(0);
        if (err == ESP_ERR_INVALID_STATE) {
            err = ESP_OK; /* already installed by another part of the firmware */
        }
    }
    if (err == ESP_OK) {
        err = gpio_isr_handler_add(BOARD_TOUCH_PIN_INT, on_interrupt, NULL);
    }
    return err;
}

esp_err_t touch_init(i2c_master_bus_handle_t bus, board_revision_t revision)
{
    const uint8_t address =
        revision == BOARD_REVISION_V1 ? BOARD_I2C_ADDR_TOUCH_V1 : BOARD_I2C_ADDR_TOUCH_V2;
    esp_err_t err = i2c_reg_attach(bus, address, BOARD_I2C_SPEED_HZ, &s_dev);
    if (err == ESP_OK) {
        err = listen_to_interrupt();
    }
    if (err != ESP_OK) {
        s_dev = NULL;
    }
    return err;
}

bool touch_signalled(void)
{
    return atomic_exchange_explicit(&s_signalled, false, memory_order_relaxed);
}

static uint16_t within(uint16_t value, uint16_t size)
{
    return value < size ? value : (uint16_t)(size - 1);
}

esp_err_t touch_read(board_touch_t *out)
{
    if (s_dev == NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    uint8_t data[5];
    const esp_err_t err = i2c_reg_read(s_dev, REG_FINGERS, data, sizeof(data));
    if (err != ESP_OK) {
        return err;
    }
    const uint8_t fingers = data[0] & FINGERS_MASK;
    if (fingers > FINGERS_MAX) {
        return ESP_ERR_INVALID_RESPONSE;
    }
    const uint16_t x = (uint16_t)(((data[1] & HIGH_BITS_MASK) << 8) | data[2]);
    const uint16_t y = (uint16_t)(((data[3] & HIGH_BITS_MASK) << 8) | data[4]);
    /* A finger on the very edge may be reported one step beyond it. */
    *out = (board_touch_t){
        .down = fingers > 0,
        .x = within(x, BOARD_LCD_H_RES),
        .y = within(y, BOARD_LCD_V_RES),
    };
    return ESP_OK;
}

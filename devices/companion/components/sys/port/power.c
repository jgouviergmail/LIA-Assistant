/*
 * The processor's speed and its sleep (sys/power.h): ESP-IDF's power management, its frequency
 * scaling and its automatic light sleep, held off by a lock of our own until the device lets it.
 */
#include "sys/power.h"

#include <stdio.h>

#include "esp_attr.h"
#include "esp_log.h"
#include "esp_pm.h"
#include "esp_sleep.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "sdkconfig.h"

static const char *TAG = "power";

/* Held: no sleep. The device starts awake, and stays so wherever the lock could not be made. */
static esp_pm_lock_handle_t s_awake;
static bool s_may_sleep;
/* Written as the processor wakes, in its idle task; read by whoever asks. */
static portMUX_TYPE s_slept_lock = portMUX_INITIALIZER_UNLOCKED;
static power_slept_t s_slept;
/* The tick clock less the timer, as the device started: the scheduler starts after the timer. */
static int32_t s_clocks_apart_ms;

/* The tick clock less the timer, now. Both wrap, after 49 days and far later: their difference
 * is taken on the 32 bits they share, right while they stand within 24 days of each other. */
static int32_t clocks_apart_ms(void)
{
    const uint32_t ticks_ms = (uint32_t)xTaskGetTickCount() * (uint32_t)portTICK_PERIOD_MS;
    const uint32_t timer_ms = (uint32_t)(esp_timer_get_time() / 1000);
    return (int32_t)(ticks_ms - timer_ms);
}

/* Called by ESP-IDF each time the idle task comes back from a try at sleeping, interrupts off,
 * with the time the try took: zero when there was too little to sleep for. The chip refuses a
 * sleep when something to wake for is there already: the try took its time all the same, and
 * none of it was slept. */
static esp_err_t IRAM_ATTR on_woken(int64_t took_us, void *arg)
{
    (void)arg;
    if (took_us <= 0) {
        return ESP_OK;
    }
    /* What woke it: nothing did when it did not sleep. */
    const bool slept = esp_sleep_get_wakeup_cause() != ESP_SLEEP_WAKEUP_UNDEFINED;
    portENTER_CRITICAL(&s_slept_lock);
    if (slept) {
        s_slept.slept_us += (uint64_t)took_us;
        s_slept.sleeps++;
    } else {
        s_slept.refused++;
    }
    portEXIT_CRITICAL(&s_slept_lock);
    return ESP_OK;
}

/* Awake until told otherwise, and the sleeps counted. False where the sleep cannot be held off:
 * it is then not made possible at all. */
static bool hold_awake(void)
{
    esp_err_t err = esp_pm_lock_create(ESP_PM_NO_LIGHT_SLEEP, 0, "awake", &s_awake);
    if (err == ESP_OK) {
        err = esp_pm_lock_acquire(s_awake);
    }
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "sleep: not made possible, it could not be held off (%s)",
                 esp_err_to_name(err));
        s_awake = NULL;
        return false;
    }
    esp_pm_sleep_cbs_register_config_t woken = {.exit_cb = on_woken};
    err = esp_pm_light_sleep_register_cbs(&woken);
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "sleep: not counted (%s)", esp_err_to_name(err));
    }
    return true;
}

void power_start(int low_mhz)
{
    s_clocks_apart_ms = clocks_apart_ms();
    const bool sleeps = hold_awake();
    const esp_pm_config_t config = {
        .max_freq_mhz = CONFIG_ESP_DEFAULT_CPU_FREQ_MHZ,
        .min_freq_mhz = low_mhz,
        .light_sleep_enable = sleeps,
    };
    ESP_LOGI(TAG, "%d to %d MHz%s: %s", low_mhz, CONFIG_ESP_DEFAULT_CPU_FREQ_MHZ,
             sleeps ? ", sleep possible and held off" : "",
             esp_err_to_name(esp_pm_configure(&config)));
}

void power_let_sleep(bool may)
{
    if (s_awake == NULL || may == s_may_sleep) {
        return;
    }
    const esp_err_t err = may ? esp_pm_lock_release(s_awake) : esp_pm_lock_acquire(s_awake);
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "sleep: %s refused (%s)", may ? "letting it" : "holding it off",
                 esp_err_to_name(err));
        return;
    }
    s_may_sleep = may;
    ESP_LOGI(TAG, "sleep: %s", may ? "let" : "held off");
}

void power_slept(power_slept_t *out)
{
    portENTER_CRITICAL(&s_slept_lock);
    *out = s_slept;
    portEXIT_CRITICAL(&s_slept_lock);
    out->ticks_ahead_ms = (int32_t)((uint32_t)clocks_apart_ms() - (uint32_t)s_clocks_apart_ms);
}

void power_log(void)
{
#if CONFIG_PM_PROFILING
    esp_pm_dump_locks(stdout);
#endif
}

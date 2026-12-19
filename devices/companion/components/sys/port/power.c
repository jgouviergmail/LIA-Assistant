/*
 * The processor's speed (sys/power.h): ESP-IDF's power management, its frequency scaling alone
 * (no automatic light sleep).
 */
#include "sys/power.h"

#include <stdio.h>

#include "esp_log.h"
#include "esp_pm.h"
#include "sdkconfig.h"

#if CONFIG_PM_ENABLE
static const char *TAG = "power";
#endif

void power_start(int low_mhz)
{
#if CONFIG_PM_ENABLE
    const esp_pm_config_t config = {
        .max_freq_mhz = CONFIG_ESP_DEFAULT_CPU_FREQ_MHZ,
        .min_freq_mhz = low_mhz,
        .light_sleep_enable = false,
    };
    ESP_LOGI(TAG, "%d to %d MHz: %s", low_mhz, CONFIG_ESP_DEFAULT_CPU_FREQ_MHZ,
             esp_err_to_name(esp_pm_configure(&config)));
#else
    (void)low_mhz;
#endif
}

void power_log(void)
{
#if CONFIG_PM_PROFILING
    esp_pm_dump_locks(stdout);
#endif
}

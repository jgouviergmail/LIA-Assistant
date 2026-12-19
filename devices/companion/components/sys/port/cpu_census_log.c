/* sys - each core's largest task shares, logged (see cpu_census_log.h). */
#include "sys/cpu_census_log.h"

#include <stdbool.h>
#include <stdio.h>
#include <string.h>

#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "sys/cpu_census.h"

static const char *TAG = "cpu";

#define TASKS_MAX 64
#define SHOWN_PER_CORE 6
#define SHARES_MAX (TASKS_MAX)

static struct {
    TaskStatus_t *status;
    cpu_census_task_t *readings[2]; /* the previous one and the one being taken */
    int counts[2];
    cpu_census_share_t *shares;
    int previous; /* which of readings[] holds the previous reading */
    int64_t previous_us;
    bool ready;
} s_census;

static bool make(void)
{
    s_census.status = heap_caps_calloc(TASKS_MAX, sizeof(TaskStatus_t), MALLOC_CAP_SPIRAM);
    s_census.readings[0] = heap_caps_calloc(TASKS_MAX, sizeof(cpu_census_task_t), MALLOC_CAP_SPIRAM);
    s_census.readings[1] = heap_caps_calloc(TASKS_MAX, sizeof(cpu_census_task_t), MALLOC_CAP_SPIRAM);
    s_census.shares = heap_caps_calloc(SHARES_MAX, sizeof(cpu_census_share_t), MALLOC_CAP_SPIRAM);
    return s_census.status != NULL && s_census.readings[0] != NULL &&
           s_census.readings[1] != NULL && s_census.shares != NULL;
}

/* One core's line: its largest tasks, in tenths of a percent of the core. */
static void log_core(int core, int shown)
{
    char line[256];
    int used = snprintf(line, sizeof(line), "core %d:", core);
    int listed = 0;
    for (int i = 0; i < shown && listed < SHOWN_PER_CORE && used < (int)sizeof(line); i++) {
        const cpu_census_share_t *share = &s_census.shares[i];
        if (share->core != core && share->core != CPU_CENSUS_ANY_CORE) {
            continue;
        }
        used += snprintf(line + used, sizeof(line) - (size_t)used, " %s%s %u.%u%%", share->name,
                         share->core == CPU_CENSUS_ANY_CORE ? "*" : "", share->permille / 10,
                         share->permille % 10);
        listed++;
    }
    ESP_LOGI(TAG, "%s", line);
}

void cpu_census_log(void)
{
    if (!s_census.ready) {
        s_census.ready = make();
        if (!s_census.ready) {
            ESP_LOGW(TAG, "census: no memory");
            return;
        }
    }
    const int taking = 1 - s_census.previous;
    UBaseType_t count = uxTaskGetSystemState(s_census.status, TASKS_MAX, NULL);
    if (count == 0) {
        ESP_LOGW(TAG, "census: more than %d tasks, nothing measured", TASKS_MAX);
        return;
    }
    const int64_t at_us = esp_timer_get_time();
    cpu_census_task_t *reading = s_census.readings[taking];
    for (UBaseType_t i = 0; i < count; i++) {
        const TaskStatus_t *status = &s_census.status[i];
        reading[i] = (cpu_census_task_t){
            .id = (uintptr_t)status->xHandle,
            .core = status->xCoreID == tskNO_AFFINITY ? CPU_CENSUS_ANY_CORE : (int)status->xCoreID,
            .run_us = (uint32_t)status->ulRunTimeCounter,
        };
        strlcpy(reading[i].name, status->pcTaskName, sizeof(reading[i].name));
    }
    s_census.counts[taking] = (int)count;
    if (s_census.previous_us != 0) {
        const uint32_t window_us = (uint32_t)(at_us - s_census.previous_us);
        const int shown = cpu_census_shares(s_census.readings[s_census.previous],
                                            s_census.counts[s_census.previous], reading,
                                            (int)count, window_us, s_census.shares, SHARES_MAX);
        ESP_LOGI(TAG, "share of each core over %u s (* : either core):",
                 (unsigned)(window_us / 1000000u));
        for (int core = 0; core < portNUM_PROCESSORS; core++) {
            log_core(core, shown);
        }
    }
    s_census.previous = taking;
    s_census.previous_us = at_us;
}

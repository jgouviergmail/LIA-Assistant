/* sys - how the device's memory stands (see memory_census.h). */
#include "sys/memory_census.h"

#include "esp_heap_caps.h"
#include "esp_log.h"
#include "sdkconfig.h"

#if CONFIG_HEAP_TRACING_STANDALONE
#include "esp_heap_trace.h"
#endif

static const char *TAG = "memory";

void memory_census_take(memory_census_t *out)
{
    multi_heap_info_t internal;
    multi_heap_info_t psram;
    heap_caps_get_info(&internal, MALLOC_CAP_INTERNAL);
    heap_caps_get_info(&psram, MALLOC_CAP_SPIRAM);
    *out = (memory_census_t){
        .internal_free = (uint32_t)internal.total_free_bytes,
        .internal_largest = (uint32_t)internal.largest_free_block,
        .internal_lowest = (uint32_t)internal.minimum_free_bytes,
        .internal_pieces = (uint32_t)internal.free_blocks,
        .psram_free = (uint32_t)psram.total_free_bytes,
        .psram_largest = (uint32_t)psram.largest_free_block,
    };
}

void memory_census_log(const char *tag, const char *moment)
{
    memory_census_t census;
    memory_census_take(&census);
    ESP_LOGI(tag,
             "%s: internal_free=%u internal_largest=%u internal_lowest=%u internal_pieces=%u "
             "psram_free=%u psram_largest=%u",
             moment, (unsigned)census.internal_free, (unsigned)census.internal_largest,
             (unsigned)census.internal_lowest, (unsigned)census.internal_pieces,
             (unsigned)census.psram_free, (unsigned)census.psram_largest);
}

/* ESP-IDF allocates a few bytes to open a window and asserts they were had: a census never
 * risks the device, so the window opens only with room to spare. */
#define WINDOW_ROOM_BYTES 1024

void memory_census_window_open(void)
{
    if (heap_caps_get_free_size(MALLOC_CAP_DEFAULT) < WINDOW_ROOM_BYTES ||
        heap_caps_monitor_local_minimum_free_size_start() != ESP_OK) {
        ESP_LOGW(TAG, "the lowest of a window is not counted");
    }
}

void memory_census_window_close(void)
{
    (void)heap_caps_monitor_local_minimum_free_size_stop();
}

#if CONFIG_HEAP_TRACING_STANDALONE

/* Room for what a session may leave allocated: in PSRAM, which the trace allows (it then misses
 * allocations made from interrupts, which a session's code does not make). */
#define TRACE_RECORDS 2000

static heap_trace_record_t *s_records;

void memory_census_trace_start(void)
{
    if (s_records == NULL) {
        s_records = heap_caps_calloc(TRACE_RECORDS, sizeof(*s_records), MALLOC_CAP_SPIRAM);
        if (s_records == NULL || heap_trace_init_standalone(s_records, TRACE_RECORDS) != ESP_OK) {
            ESP_LOGW(TAG, "trace: no room for its records");
            heap_caps_free(s_records);
            s_records = NULL;
            return;
        }
    }
    const esp_err_t err = heap_trace_start(HEAP_TRACE_LEAKS);
    ESP_LOGI(TAG, "trace: started (%s)", esp_err_to_name(err));
}

void memory_census_trace_dump(void)
{
    if (s_records == NULL) {
        return;
    }
    (void)heap_trace_stop();
    ESP_LOGI(TAG, "trace: %u allocations still held, the internal ones follow",
             (unsigned)heap_trace_get_count());
    heap_trace_dump_caps(MALLOC_CAP_INTERNAL);
}

#else

void memory_census_trace_start(void)
{
}

void memory_census_trace_dump(void)
{
}

#endif

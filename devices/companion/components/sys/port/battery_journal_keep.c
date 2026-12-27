/* sys - the battery's journal, kept in the flash's memory (see battery_journal_keep.h). */
#include "sys/battery_journal_keep.h"

#include <stddef.h>
#include <stdint.h>

#include "esp_err.h"
#include "esp_log.h"
#include "sys/battery_journal.h"
#include "sys/store.h"

static const char *TAG = "battery";

/** The ring's place for the next line, and the last start that kept one. */
#define KEY_NEXT "bj_next"
#define KEY_RUN "bj_run"

static battery_journal_ring_t s_ring;
static uint8_t s_run;

int battery_journal_keep_start(void)
{
    battery_journal_ring_init(&s_ring, store_get_u8(KEY_NEXT, 0));
    s_run = (uint8_t)((store_get_u8(KEY_RUN, 0) + 1) % BATTERY_JOURNAL_RUNS);
    int kept = 0;
    for (int nth = 0; nth < BATTERY_JOURNAL_LINES; nth++) {
        char key[BATTERY_JOURNAL_KEY_BYTES];
        char line[BATTERY_JOURNAL_LINE_BYTES];
        battery_journal_ring_key(&s_ring, nth, key);
        if (store_get_str(key, line, sizeof(line))) {
            ESP_LOGI(TAG, "journal: %s", line);
            kept++;
        }
    }
    size_t used = 0;
    size_t available = 0;
    const bool room_read = store_room(&used, &available);
    ESP_LOGI(TAG,
             "journal: %d lines kept (run;seconds;hhmm;percent;mv;doing;light;supply), this "
             "start is run %d; memory: %d entries used, %d free",
             kept, (int)s_run, room_read ? (int)used : -1, room_read ? (int)available : -1);
    return s_run;
}

/* What waits, to the flash: each line in its place, then the place the next one takes, then this
 * start's number (written once: the memory writes a number only when it changed). */
static void write_what_waits(void)
{
    char key[BATTERY_JOURNAL_KEY_BYTES];
    char line[BATTERY_JOURNAL_LINE_BYTES];
    esp_err_t status = ESP_OK;
    int written = 0;
    while (battery_journal_ring_take(&s_ring, key, line)) {
        const esp_err_t err = store_set_str(key, line);
        status = err != ESP_OK ? err : status;
        written++;
        ESP_LOGI(TAG, "journal: noted %s", line);
    }
    if (written == 0) {
        return;
    }
    const esp_err_t next_status = store_set_u8(KEY_NEXT, (uint8_t)s_ring.next);
    const esp_err_t run_status = store_set_u8(KEY_RUN, s_run);
    status = status != ESP_OK ? status : next_status != ESP_OK ? next_status : run_status;
    if (status != ESP_OK) {
        ESP_LOGW(TAG, "journal: not kept in the flash: %s", esp_err_to_name(status));
    }
}

void battery_journal_keep(const char *line, bool to_flash)
{
    if (to_flash) {
        write_what_waits(); /* first: room for the new line */
    }
    if (line != NULL && !battery_journal_ring_hold(&s_ring, line)) {
        ESP_LOGW(TAG, "journal: too many lines wait for the flash, lost: %s", line);
    }
    if (to_flash) {
        write_what_waits();
    }
}

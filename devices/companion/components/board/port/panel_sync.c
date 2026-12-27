/*
 * The panel's tearing signal (panel_sync.h).
 *
 * An interrupt stamps each change of the line's level and keeps it in a small store; the drawing
 * task takes them once a frame and follows the panel's scan from them
 * (display_out/scan_clock.h). An interrupt served late stamps late, and two that waited together
 * come as one, with the level the line ended at: the clock holds each instant to the rhythm of
 * the ones before, so none of it is dealt with here.
 *
 * A line that is not a panel's (noise, a panel that pulses at every row) would call the interrupt
 * without end. A panel changes its line twice a redraw: edges that come faster than any panel's,
 * several takes in a row, are no panel's, and the line is left alone for good, said once
 * (board/sync_watch.h; a store found full because the drawing task was held up says nothing
 * against the panel).
 */
#include "panel_sync.h"

#include <stdatomic.h>
#include <stdbool.h>
#include <stdint.h>

#include "board/board.h"
#include "board/sync_watch.h"
#include "board_bus.h"
#include "constants.h"
#include "esp_attr.h"
#include "esp_log.h"
#include "esp_timer.h"

static const char *TAG = "panel_sync";

/* The store: written by the interrupt alone, read by the one task that takes. */
static board_display_sync_edge_t s_edges[BOARD_SYNC_EDGES_KEPT];
static atomic_uint s_written; /* edges ever written ... */
static atomic_uint s_taken;   /* ... and ever taken */
static atomic_uint s_lost;    /* edges that found the store full */
static gpio_num_t s_line = GPIO_NUM_NC;
static bool s_listening;
/* The taking task's alone: the counts and the instant of the last take, and what they say. */
static unsigned s_written_at_take;
static unsigned s_lost_at_take;
static int64_t s_taken_at_us;
static sync_watch_t s_watch;

static void IRAM_ATTR on_edge(void *arg)
{
    (void)arg;
    const unsigned written = atomic_load_explicit(&s_written, memory_order_relaxed);
    if (written - atomic_load_explicit(&s_taken, memory_order_acquire) >= BOARD_SYNC_EDGES_KEPT) {
        atomic_fetch_add_explicit(&s_lost, 1u, memory_order_relaxed);
        return;
    }
    board_display_sync_edge_t *edge = &s_edges[written % BOARD_SYNC_EDGES_KEPT];
    edge->at_us = esp_timer_get_time();
    edge->high = gpio_get_level(s_line) != 0;
    atomic_store_explicit(&s_written, written + 1u, memory_order_release);
}

esp_err_t panel_sync_start(gpio_num_t line)
{
    if (line == GPIO_NUM_NC) {
        return ESP_ERR_NOT_SUPPORTED;
    }
    s_line = line;
    const gpio_config_t config = {
        .pin_bit_mask = 1ULL << line,
        .mode = GPIO_MODE_INPUT,
        /* The panel drives the line both ways; left to itself it stays low and says nothing. */
        .pull_down_en = GPIO_PULLDOWN_ENABLE,
        .intr_type = GPIO_INTR_ANYEDGE,
    };
    esp_err_t err = gpio_config(&config);
    if (err == ESP_OK) {
        err = board_isr_service();
    }
    s_watch = (sync_watch_t){0};
    s_written_at_take = atomic_load_explicit(&s_written, memory_order_relaxed);
    s_lost_at_take = atomic_load_explicit(&s_lost, memory_order_relaxed);
    s_taken_at_us = esp_timer_get_time();
    if (err == ESP_OK) {
        err = gpio_isr_handler_add(line, on_edge, NULL);
    }
    s_listening = err == ESP_OK;
    return err;
}

int board_display_sync_take(board_display_sync_edge_t *out, int max)
{
    if (!s_listening || out == NULL || max <= 0) {
        return 0;
    }
    const unsigned written = atomic_load_explicit(&s_written, memory_order_acquire);
    unsigned taken = atomic_load_explicit(&s_taken, memory_order_relaxed);
    int count = 0;
    for (; taken != written && count < max; taken++, count++) {
        out[count] = s_edges[taken % BOARD_SYNC_EDGES_KEPT];
    }
    atomic_store_explicit(&s_taken, taken, memory_order_release);

    /* Every edge the line made since the take before, those the full store lost included: how
     * fast they came says whether the line is a panel's. */
    const unsigned lost = atomic_load_explicit(&s_lost, memory_order_relaxed);
    const int64_t now_us = esp_timer_get_time();
    const uint32_t edges =
        (uint32_t)(written - s_written_at_take) + (uint32_t)(lost - s_lost_at_take);
    const bool not_a_panel = sync_watch_take(&s_watch, edges, now_us - s_taken_at_us);
    s_written_at_take = written;
    s_lost_at_take = lost;
    s_taken_at_us = now_us;
    if (not_a_panel) {
        gpio_intr_disable(s_line);
        gpio_isr_handler_remove(s_line);
        s_listening = false;
        ESP_LOGW(TAG, "the tearing line changes more often than a panel's: left alone");
    }
    return count;
}

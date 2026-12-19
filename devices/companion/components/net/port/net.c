/*
 * net - the Wi-Fi task and the clock (ESP-IDF side). See net.h.
 *
 * The task scans, asks the policy which network to join, joins it, and then watches it: lost,
 * it starts again; on a network that is not the preferred one, it looks for the preferred one
 * now and then, at rest. It is watched: every wait is cut in slices that feed the watchdog.
 */
#include "net/net.h"

#include <stdatomic.h>
#include <stdlib.h>
#include <string.h>
#include <sys/time.h>
#include <time.h>

#include "board/board.h"
#include "constants.h"
#include "esp_event.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_netif_sntp.h"
#include "esp_task_wdt.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "net/daytime.h"
#include "net/wifi_policy.h"
#include "nvs_flash.h"
#include "user_settings.h"

static const char *TAG = "net";

#define SCAN_DONE_BIT BIT0
#define GOT_IP_BIT BIT1
#define DISCONNECTED_BIT BIT2
#define TIME_SET_BIT BIT3

/** A scan that has not ended after this long is abandoned. */
#define SCAN_TIMEOUT_MS 10000
/** The networks a scan keeps, strongest first. */
#define SCAN_RECORDS 20
/** A network lost this soon after it was joined counts as a failure to join it. */
#define STABLE_AFTER_MS 30000
/** How often the signal of the network in use is read again. */
#define RSSI_PERIOD_MS 10000
/** The longest the task blocks in one go: the watchdog is fed between two slices. */
#define SLICE_MS 1000
/** A date before this year is a clock that was never set. */
#define EARLIEST_YEAR 2025

static const char *const k_ssids[WIFI_POLICY_NETWORKS] = {
    COMPANION_WIFI_1_SSID, COMPANION_WIFI_2_SSID, COMPANION_WIFI_3_SSID};
static const char *const k_passwords[WIFI_POLICY_NETWORKS] = {
    COMPANION_WIFI_1_PASSWORD, COMPANION_WIFI_2_PASSWORD, COMPANION_WIFI_3_PASSWORD};

static portMUX_TYPE s_lock = portMUX_INITIALIZER_UNLOCKED;
static net_status_t s_status = {.phase = NET_UNCONFIGURED, .network = -1};
static atomic_bool s_idle = true;
static atomic_int s_last_reason;
static EventGroupHandle_t s_events;
static TaskHandle_t s_task;
static wifi_ap_record_t s_records[SCAN_RECORDS]; /* the task's alone */

static SemaphoreHandle_t s_sleep_lock;
static StaticSemaphore_t s_sleep_lock_space;

/* The radio's sleep (wifi_policy_sleep), set from the state as it is now. Whoever sets it last
 * reads the last state: a session's waking is never undone by a join ending at the same moment. */
static void set_radio_sleep(void)
{
    if (s_sleep_lock == NULL) {
        return; /* not started: the state is read as it joins */
    }
    static const wifi_ps_type_t k_modes[] = {
        [WIFI_SLEEP_NEVER] = WIFI_PS_NONE,
        [WIFI_SLEEP_REST] = WIFI_PS_MAX_MODEM, /* one beacon in NET_REST_LISTEN_BEACONS */
    };
    xSemaphoreTake(s_sleep_lock, portMAX_DELAY);
    taskENTER_CRITICAL(&s_lock);
    const bool joined = s_status.phase == NET_CONNECTED;
    taskEXIT_CRITICAL(&s_lock);
    const esp_err_t err =
        esp_wifi_set_ps(k_modes[wifi_policy_sleep(atomic_load(&s_idle), joined)]);
    xSemaphoreGive(s_sleep_lock);
    if (err != ESP_OK && err != ESP_ERR_WIFI_NOT_INIT) {
        ESP_LOGW(TAG, "radio power saving not changed: %s", esp_err_to_name(err));
    }
}

static int64_t now_ms(void)
{
    return esp_timer_get_time() / 1000;
}

static void set_phase(net_phase_t phase, int network)
{
    taskENTER_CRITICAL(&s_lock);
    s_status.phase = phase;
    s_status.network = network;
    if (network >= 0 && network < WIFI_POLICY_NETWORKS) {
        strlcpy(s_status.ssid, k_ssids[network], sizeof(s_status.ssid));
    } else {
        s_status.ssid[0] = '\0';
        s_status.rssi = 0;
    }
    taskEXIT_CRITICAL(&s_lock);
}

static void set_rssi(int8_t rssi)
{
    taskENTER_CRITICAL(&s_lock);
    s_status.rssi = rssi;
    taskEXIT_CRITICAL(&s_lock);
}

/* Wait for some bits, at most `timeout_ms`, the watchdog fed. Returns those seen (cleared). */
static EventBits_t wait_bits(EventBits_t bits, int64_t timeout_ms)
{
    const int64_t until = now_ms() + timeout_ms;
    for (;;) {
        const int64_t left = until - now_ms();
        const int64_t slice = left < SLICE_MS ? (left > 0 ? left : 0) : SLICE_MS;
        const EventBits_t seen =
            xEventGroupWaitBits(s_events, bits, pdTRUE, pdFALSE, pdMS_TO_TICKS(slice));
        esp_task_wdt_reset();
        if ((seen & bits) != 0 || now_ms() >= until) {
            return seen & bits;
        }
    }
}

/* --- Clock ------------------------------------------------------------------------------- */

static void log_local_time(const char *from)
{
    const time_t now = time(NULL);
    struct tm local;
    localtime_r(&now, &local);
    ESP_LOGI(TAG, "clock: %s, %04d-%02d-%02d %02d:%02d local time", from, local.tm_year + 1900,
             local.tm_mon + 1, local.tm_mday, local.tm_hour, local.tm_min);
}

/* At start: the time the board's clock kept, if it kept one. */
static void clock_from_board(void)
{
    struct tm utc;
    const esp_err_t err = board_clock_read(&utc);
    if (err != ESP_OK || utc.tm_year + 1900 < EARLIEST_YEAR) {
        ESP_LOGI(TAG, "clock: the board's clock has no time (%s)",
                 err != ESP_OK ? esp_err_to_name(err) : "never set");
        return;
    }
    const struct timeval now = {
        .tv_sec = (time_t)daytime_epoch(utc.tm_year + 1900, utc.tm_mon + 1, utc.tm_mday,
                                        utc.tm_hour, utc.tm_min, utc.tm_sec),
    };
    settimeofday(&now, NULL);
    taskENTER_CRITICAL(&s_lock);
    s_status.clock_set = true;
    taskEXIT_CRITICAL(&s_lock);
    log_local_time("from the board's clock");
}

/* The time server answered: the board's clock keeps its time for the next start. */
static void clock_to_board(void)
{
    const time_t now = time(NULL);
    struct tm utc;
    gmtime_r(&now, &utc);
    const esp_err_t err = board_clock_write(&utc);
    taskENTER_CRITICAL(&s_lock);
    s_status.clock_set = true;
    s_status.clock_from_server = true;
    taskEXIT_CRITICAL(&s_lock);
    log_local_time("from the time server");
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "clock: the board's clock was not set (%s)", esp_err_to_name(err));
    }
}

/* Called by the time service's task: the clock is set; the board's is written by ours. */
static void on_time(struct timeval *tv)
{
    (void)tv;
    xEventGroupSetBits(s_events, TIME_SET_BIT);
}

/* --- Wi-Fi ------------------------------------------------------------------------------- */

static void on_event(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    (void)arg;
    if (base == WIFI_EVENT && id == WIFI_EVENT_SCAN_DONE) {
        xEventGroupSetBits(s_events, SCAN_DONE_BIT);
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        atomic_store(&s_last_reason, ((const wifi_event_sta_disconnected_t *)data)->reason);
        xEventGroupSetBits(s_events, DISCONNECTED_BIT);
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        xEventGroupSetBits(s_events, GOT_IP_BIT);
    }
}

/* Which configured networks are in reach, and how strong. */
static bool scan(wifi_view_t *view)
{
    *view = (wifi_view_t){0};
    for (int n = 0; n < WIFI_POLICY_NETWORKS; n++) {
        view->configured[n] = k_ssids[n][0] != '\0';
    }
    xEventGroupClearBits(s_events, SCAN_DONE_BIT);
    const wifi_scan_config_t config = {.show_hidden = false};
    if (esp_wifi_scan_start(&config, false) != ESP_OK) {
        return false;
    }
    if (wait_bits(SCAN_DONE_BIT, SCAN_TIMEOUT_MS) == 0) {
        esp_wifi_scan_stop();
        esp_wifi_clear_ap_list();
        return false;
    }
    uint16_t count = SCAN_RECORDS;
    if (esp_wifi_scan_get_ap_records(&count, s_records) != ESP_OK) {
        esp_wifi_clear_ap_list();
        return false;
    }
    for (int i = 0; i < count; i++) {
        for (int n = 0; n < WIFI_POLICY_NETWORKS; n++) {
            if (view->configured[n] && strcmp((const char *)s_records[i].ssid, k_ssids[n]) == 0 &&
                (!view->visible[n] || s_records[i].rssi > view->rssi[n])) {
                view->visible[n] = true;
                view->rssi[n] = s_records[i].rssi;
            }
        }
    }
    return true;
}

static bool join(int network)
{
    set_phase(NET_JOINING, network);
    set_radio_sleep();
    wifi_config_t config = {0};
    strlcpy((char *)config.sta.ssid, k_ssids[network], sizeof(config.sta.ssid));
    strlcpy((char *)config.sta.password, k_passwords[network], sizeof(config.sta.password));
    config.sta.threshold.authmode =
        k_passwords[network][0] != '\0' ? WIFI_AUTH_WPA2_PSK : WIFI_AUTH_OPEN;
    config.sta.scan_method = WIFI_ALL_CHANNEL_SCAN;
    config.sta.sort_method = WIFI_CONNECT_AP_BY_SIGNAL;
    config.sta.sae_pwe_h2e = WPA3_SAE_PWE_BOTH;
    config.sta.listen_interval = NET_REST_LISTEN_BEACONS; /* said to the access point on joining */
    xEventGroupClearBits(s_events, GOT_IP_BIT | DISCONNECTED_BIT);
    const int64_t from = now_ms();
    if (esp_wifi_set_config(WIFI_IF_STA, &config) != ESP_OK || esp_wifi_connect() != ESP_OK) {
        return false;
    }
    const EventBits_t seen = wait_bits(GOT_IP_BIT | DISCONNECTED_BIT, NET_WIFI_JOIN_TIMEOUT_MS);
    if ((seen & GOT_IP_BIT) == 0) {
        if ((seen & DISCONNECTED_BIT) != 0) {
            ESP_LOGW(TAG, "wifi: network %d not joined (reason %d)", network + 1,
                     atomic_load(&s_last_reason));
        } else {
            ESP_LOGW(TAG, "wifi: network %d not joined (no answer)", network + 1);
        }
        esp_wifi_disconnect();
        wait_bits(DISCONNECTED_BIT, 2000);
        return false;
    }
    wifi_ap_record_t ap;
    const int8_t rssi = esp_wifi_sta_get_ap_info(&ap) == ESP_OK ? ap.rssi : 0;
    set_phase(NET_CONNECTED, network);
    set_radio_sleep();
    set_rssi(rssi);
    taskENTER_CRITICAL(&s_lock);
    s_status.joins++;
    taskEXIT_CRITICAL(&s_lock);
    ESP_LOGI(TAG, "wifi: network %d joined in %d ms, %d dBm", network + 1,
             (int)(now_ms() - from), rssi);
    return true;
}

/* Connected: watch the network until it is lost, or left for the preferred one. */
static void stay(int network, const wifi_policy_config_t *policy, wifi_backoff_t *backoff)
{
    const int64_t joined_at = now_ms();
    int64_t next_rssi = joined_at + RSSI_PERIOD_MS;
    int64_t next_look = joined_at + NET_WIFI_PREFERRED_CHECK_MS;
    for (;;) {
        const EventBits_t seen = wait_bits(DISCONNECTED_BIT | TIME_SET_BIT, SLICE_MS);
        if ((seen & TIME_SET_BIT) != 0) {
            clock_to_board();
        }
        if ((seen & DISCONNECTED_BIT) != 0) {
            ESP_LOGW(TAG, "wifi: network %d lost (reason %d)", network + 1,
                     atomic_load(&s_last_reason));
            if (now_ms() - joined_at < STABLE_AFTER_MS) {
                wifi_backoff_failed(policy, backoff, network, now_ms());
            }
            return;
        }
        if (now_ms() >= next_rssi) {
            wifi_ap_record_t ap;
            if (esp_wifi_sta_get_ap_info(&ap) == ESP_OK) {
                set_rssi(ap.rssi);
            }
            next_rssi = now_ms() + RSSI_PERIOD_MS;
        }
        if (network > 0 && atomic_load(&s_idle) && now_ms() >= next_look) {
            next_look = now_ms() + NET_WIFI_PREFERRED_CHECK_MS;
            wifi_view_t around;
            int better = -1;
            if (scan(&around) && wifi_policy_should_move(policy, &around, backoff, network,
                                                         atomic_load(&s_idle), now_ms(),
                                                         &better)) {
                ESP_LOGI(TAG, "wifi: network %d back in reach, leaving network %d", better + 1,
                         network + 1);
                xEventGroupClearBits(s_events, DISCONNECTED_BIT);
                esp_wifi_disconnect();
                wait_bits(DISCONNECTED_BIT, 3000);
                return;
            }
        }
    }
}

static void net_task(void *arg)
{
    (void)arg;
    esp_task_wdt_add(NULL);
    wifi_policy_config_t policy;
    wifi_policy_config_default(&policy);
    wifi_backoff_t backoff;
    wifi_backoff_reset(&backoff);
    int64_t scan_wait = NET_WIFI_SCAN_WAIT_MIN_MS;
    bool time_service_started = false;
    for (;;) {
        set_phase(NET_SEARCHING, -1);
        wifi_view_t view;
        const bool scanned = scan(&view);
        const int network = scanned ? wifi_policy_choose(&view, &backoff, now_ms()) : -1;
        if (network < 0) {
            /* Nothing to try now: wait for the first wait to end, or scan again later. */
            const int64_t next = scanned ? wifi_policy_next_try_ms(&view, &backoff, now_ms()) : -1;
            const int64_t pause = next >= 0 ? next - now_ms() : scan_wait;
            if (next < 0) {
                scan_wait = scan_wait * 2 < NET_WIFI_SCAN_WAIT_MAX_MS ? scan_wait * 2
                                                                     : NET_WIFI_SCAN_WAIT_MAX_MS;
            }
            if (wait_bits(TIME_SET_BIT, pause > 0 ? pause : 0) != 0) {
                clock_to_board();
            }
            continue;
        }
        scan_wait = NET_WIFI_SCAN_WAIT_MIN_MS;
        if (!join(network)) {
            wifi_backoff_failed(&policy, &backoff, network, now_ms());
            continue;
        }
        wifi_backoff_joined(&backoff, network);
        if (!time_service_started) {
            time_service_started = esp_netif_sntp_start() == ESP_OK;
        }
        stay(network, &policy, &backoff);
    }
}

static esp_err_t start_wifi(void)
{
    /* The Wi-Fi keeps its calibration in the key-value partition, opened by the caller
     * (sys/store.h): opened already, this answers at once. */
    esp_err_t err = nvs_flash_init();
    if (err != ESP_OK) {
        return err;
    }
    err = esp_netif_init();
    if (err != ESP_OK) {
        return err;
    }
    err = esp_event_loop_create_default();
    if (err != ESP_OK && err != ESP_ERR_INVALID_STATE) {
        return err;
    }
    if (esp_netif_create_default_wifi_sta() == NULL) {
        return ESP_FAIL;
    }
    const wifi_init_config_t config = WIFI_INIT_CONFIG_DEFAULT();
    err = esp_wifi_init(&config);
    if (err != ESP_OK) {
        return err;
    }
    /* The driver writes the network's name and its access point's address at this level. */
    esp_log_level_set("wifi", ESP_LOG_WARN);
    esp_log_level_set("esp_netif_handlers", ESP_LOG_WARN);
    err = esp_event_handler_instance_register(WIFI_EVENT, ESP_EVENT_ANY_ID, on_event, NULL, NULL);
    if (err == ESP_OK) {
        err = esp_event_handler_instance_register(IP_EVENT, IP_EVENT_STA_GOT_IP, on_event, NULL,
                                                  NULL);
    }
    if (err == ESP_OK) {
        err = esp_wifi_set_storage(WIFI_STORAGE_RAM); /* the settings are in the firmware */
    }
    if (err == ESP_OK) {
        err = esp_wifi_set_mode(WIFI_MODE_STA);
    }
    if (err == ESP_OK) {
        err = esp_wifi_start();
    }
    if (err == ESP_OK) {
        esp_sntp_config_t time_config = ESP_NETIF_SNTP_DEFAULT_CONFIG(NET_NTP_SERVER);
        time_config.start = false; /* once a network is joined */
        time_config.sync_cb = on_time;
        err = esp_netif_sntp_init(&time_config);
    }
    return err;
}

esp_err_t net_start(void)
{
    if (s_events != NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    setenv("TZ", COMPANION_TIME_ZONE, 1);
    tzset();
    s_events = xEventGroupCreate();
    if (s_events == NULL) {
        return ESP_ERR_NO_MEM;
    }
    s_sleep_lock = xSemaphoreCreateMutexStatic(&s_sleep_lock_space);
    clock_from_board();
    bool any = false;
    for (int n = 0; n < WIFI_POLICY_NETWORKS; n++) {
        any = any || k_ssids[n][0] != '\0';
    }
    if (!any) {
        ESP_LOGI(TAG, "wifi: no network in the settings");
        set_phase(NET_UNCONFIGURED, -1);
        return ESP_OK;
    }
    const esp_err_t err = start_wifi();
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "wifi: could not start (%s)", esp_err_to_name(err));
        set_phase(NET_BROKEN, -1);
        return err;
    }
    if (xTaskCreatePinnedToCore(net_task, "net", NET_TASK_STACK_BYTES, NULL, NET_TASK_PRIORITY,
                                &s_task, NET_TASK_CORE) != pdPASS) {
        set_phase(NET_BROKEN, -1);
        return ESP_ERR_NO_MEM;
    }
    return ESP_OK;
}

void net_get_status(net_status_t *out)
{
    taskENTER_CRITICAL(&s_lock);
    *out = s_status;
    taskEXIT_CRITICAL(&s_lock);
}

void net_set_idle(bool idle)
{
    atomic_store(&s_idle, idle);
    set_radio_sleep();
}

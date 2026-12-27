/* lia_client - the device's side of LIA's Live door (ESP-IDF side). See lia_client.h. */
#include "lia_client/lia_client.h"

#include <stdio.h>
#include <string.h>

#include "constants.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "lia_client/door_orphan.h"
#include "lia_client/door_queue.h"
#include "sys/busy_watch.h"
#include "sys/store.h"
#include "user_settings.h"

static const char *TAG = "lia_client";

/** The door's routes, after LIA's API address. */
#define SESSIONS_PATH "/assistant/live/sessions"
#define PATH_MAX_BYTES (sizeof(SESSIONS_PATH) + LIA_SESSION_ID_MAX + 16)

/** The code an opening reads when the settings cannot be sent as they are. */
#define SETTINGS_REFUSED "device_settings_invalid"

/** LIA's public configuration: the door's contract is read there (door_read_contract). */
#define CONFIG_PATH "/config"
/** The status of a request the door could not read (FastAPI's validation): a server whose
 *  contract went back (a rolled-back version) refuses the wires; its page is read again. */
#define HTTP_UNPROCESSABLE 422

/** The open session's id, kept in flash while it lives (spec § 6.4): after an unexpected restart,
 *  or an end LIA never answered, the device ends it first (door_orphan.h), so that its words are
 *  still relayed and the account's one voice slot is given back. Written and erased by the
 *  door's task alone (its stack is internal RAM: the flash may be written from it). */
#define STORE_KEY_SESSION "lia_session"
/** The wire of the last session opened, kept for good and read once, at the start
 *  (lia_client_last_wire). */
#define STORE_KEY_WIRE "lia_wire"

typedef struct {
    /* Shared with the callers, under `lock`. */
    SemaphoreHandle_t lock;
    door_queue_t queue;
    bool open_asked;
    bool session_open; /* an opening answered, its end not gone yet */
    door_orphan_t orphan; /* the end still owed for the session session_id names, if any */
    char lookup_failed_line[LIA_LINE_MAX]; /* written by the door's task, read by any */

    /* Written at init, then read by any. */
    char last_wire[LIA_WORD_MAX];

    /* The door's task alone. */
    TaskHandle_t task;
    int watch; /* its entry in the busy watch: a call outliving its deadline restarts */
    lia_client_callbacks_t callbacks;
    const char *const *wires; /* the voice link's, static */
    size_t wire_count;
    int contract; /* the door's contract as LIA's page last said it; 0: not read yet */
    net_http_t *http;
    char session_id[LIA_SESSION_ID_MAX + 1];
    uint32_t tool_deadline_ms;
    uint32_t turn_text_max_chars;
    unsigned turn_attempts;
    unsigned end_attempts;
    door_tool_job_t tool_job;
    door_turn_job_t turn_job;
    door_end_job_t end_job;
    lia_session_t session;
    lia_tool_answer_t tool_answer;
    lia_extend_answer_t extend_answer;
    lia_credential_t credential;
    lia_end_answer_t end_answer;
    char request[LIA_REQUEST_MAX];
    char answer[LIA_ANSWER_MAX];
} client_t;

/** Taken once, in PSRAM: about 490 KB. */
static client_t *client;

typedef enum {
    JOB_NONE = 0,
    JOB_OPEN,
    JOB_CREDENTIAL,
    JOB_TOOL,
    JOB_TURN,
    JOB_EXTEND,
    JOB_END,
} job_t;

static void lock(void)
{
    xSemaphoreTake(client->lock, portMAX_DELAY);
}

static void unlock(void)
{
    xSemaphoreGive(client->lock);
}

static const char *status_word(lia_status_t status)
{
    switch (status) {
    case LIA_CALL_DONE:
        return "done";
    case LIA_CALL_REFUSED:
        return "refused";
    case LIA_CALL_UNREACHABLE:
        return "unreachable";
    default:
        return "unreadable";
    }
}

/* One POST to the door with the key; the answer's body in client->answer. */
static lia_status_t call(const char *label, const char *path, const char *json,
                         uint32_t timeout_ms, net_http_answer_t *answer, lia_result_t *result)
{
    const net_http_call_t request = {
        .method = NET_HTTP_POST,
        .path = path,
        .bearer = LIA_DEVICE_KEY,
        .json = json,
        .timeout_ms = timeout_ms,
    };
    const int64_t started_us = esp_timer_get_time();
    const esp_err_t err =
        net_http_request(client->http, &request, client->answer, sizeof(client->answer), answer);
    memset(result, 0, sizeof(*result));
    const door_exchange_t exchange = err == ESP_OK                  ? DOOR_EXCHANGE_ANSWERED
                                     : err == ESP_ERR_INVALID_SIZE ? DOOR_EXCHANGE_TOO_LONG
                                                                   : DOOR_EXCHANGE_FAILED;
    result->status = door_call_status(exchange, answer->status, answer->lia_ok);
    /* LIA's status only from an answer read whole: one refused as too long may not be LIA's,
     * and an exchange that reached nobody has none. */
    const bool whole = err == ESP_OK && result->status != LIA_CALL_UNREACHABLE;
    result->http_status = whole ? answer->status : 0;
    strlcpy(result->code, answer->error_code, sizeof(result->code));
    result->retry_after_s = answer->retry_after_s;
    /* Facts only: never the key, a credential, a lookup's text or a spoken word. */
    ESP_LOGI(TAG, "%s: %s, status %d%s%s, %u bytes, %lld ms (%s)", label,
             status_word(result->status), answer->status, result->code[0] != '\0' ? ", " : "",
             result->code, (unsigned)answer->length,
             (long long)((esp_timer_get_time() - started_us) / 1000), esp_err_to_name(err));
    if (err == ESP_ERR_INVALID_SIZE) {
        /* Too long to read: who sent it, and how long it said it was. */
        ESP_LOGW(TAG, "%s: the answer announced %lld bytes (-1: sent in chunks), at most %u read; "
                      "%s",
                 label, (long long)answer->announced, (unsigned)(sizeof(client->answer) - 1),
                 answer->lia_ok ? "signed by LIA" : "not signed by LIA");
    }
    return result->status;
}

static void session_path(char *out, size_t max, const char *route)
{
    snprintf(out, max, SESSIONS_PATH "/%s/%s", client->session_id, route);
}

/* The job that goes now, copied for the task: an opening first, then the queue's order. */
static job_t take_next(void)
{
    job_t job = JOB_NONE;
    lock();
    if (client->open_asked && !client->session_open) {
        job = JOB_OPEN;
    } else if (client->session_open) {
        switch (door_queue_next(&client->queue)) {
        case DOOR_JOB_CREDENTIAL:
            job = JOB_CREDENTIAL;
            break;
        case DOOR_JOB_TOOL:
            client->tool_job = *door_queue_tool_now(&client->queue);
            job = JOB_TOOL;
            break;
        case DOOR_JOB_TURN:
            client->turn_job = *door_queue_turn_now(&client->queue);
            job = JOB_TURN;
            break;
        case DOOR_JOB_EXTEND:
            job = JOB_EXTEND;
            break;
        case DOOR_JOB_END:
            client->end_job = *door_queue_end_now(&client->queue);
            job = JOB_END;
            break;
        default:
            break;
        }
    }
    unlock();
    return job;
}

static void done(door_job_kind_t kind)
{
    lock();
    door_queue_done(&client->queue, kind);
    unlock();
}

/* The door's contract, from LIA's public page (unsigned, read without the key); false when the
 * page could not be read: no opening then, rather than one in a form LIA may not speak. */
static bool read_contract(lia_result_t *result)
{
    if (client->contract != 0) {
        return true;
    }
    const net_http_call_t request = {.method = NET_HTTP_GET, .path = CONFIG_PATH};
    net_http_answer_t answer;
    const esp_err_t err =
        net_http_request(client->http, &request, client->answer, sizeof(client->answer), &answer);
    int contract = 0;
    if (err == ESP_OK && answer.status == 200 &&
        door_read_contract(client->answer, answer.length, &contract) == DOOR_READ_OK) {
        client->contract = contract;
        ESP_LOGI(TAG, "LIA's door speaks contract %d", contract);
        return true;
    }
    memset(result, 0, sizeof(*result));
    result->status = err == ESP_OK ? LIA_CALL_UNREADABLE : LIA_CALL_UNREACHABLE;
    result->http_status = err == ESP_OK ? answer.status : 0;
    ESP_LOGW(TAG, "open: LIA's configuration not read (%s, status %d)", esp_err_to_name(err),
             result->http_status);
    return false;
}

/* The opening's body in the contract LIA speaks: the wires the voice link declares, or, to a
 * server of the first contract, the provider whose wire it knows. */
static bool start_body(void)
{
    if (client->contract >= LIA_DOOR_CONTRACT_WIRES) {
        return door_start_body_wires(client->request, sizeof(client->request), client->wires,
                                     client->wire_count, LIA_DISCUSSION);
    }
    return door_start_body(client->request, sizeof(client->request), LIA_DEVICE_LIVE_PROVIDER,
                           LIA_DISCUSSION);
}

/* An answer that carried a credential or the session's setup (the person's mandate, as LIA
 * rendered it) is read and copied by now: the page it came in keeps none of it. */
static void forget_answer(void)
{
    memset(client->answer, 0, sizeof(client->answer));
}

/* What the next start reads of the session just opened. The same value again writes nothing. */
static void keep(const char *key, const char *value)
{
    const esp_err_t kept = store_set_str(key, value);
    if (kept != ESP_OK) {
        ESP_LOGW(TAG, "open: %s not kept (%s)", key, esp_err_to_name(kept));
    }
}

static void run_open(void)
{
    lia_result_t result = {0};
    net_http_answer_t answer;
    if (!read_contract(&result)) {
        /* result says why: unreachable, or not LIA's page */
    } else if (!start_body()) {
        result.status = LIA_CALL_REFUSED;
        strlcpy(result.code, SETTINGS_REFUSED, sizeof(result.code));
        ESP_LOGW(TAG, "open: the settings' discussion or the wires cannot be sent");
    } else if (call("open", SESSIONS_PATH, client->request, LIA_OPEN_WAIT_MS, &answer, &result) ==
                   LIA_CALL_DONE &&
               door_read_start(client->answer, answer.length, &client->session) != DOOR_READ_OK) {
        result.status = LIA_CALL_UNREADABLE;
        ESP_LOGW(TAG, "open: the answer is not the door's");
    } else if (result.status == LIA_CALL_REFUSED && result.http_status == HTTP_UNPROCESSABLE) {
        client->contract = 0; /* the next opening reads LIA's page again */
    }
    lock();
    client->open_asked = false;
    if (result.status == LIA_CALL_DONE) {
        strlcpy(client->session_id, client->session.session_id, sizeof(client->session_id));
        strlcpy(client->lookup_failed_line, client->session.lookup_failed_line,
                sizeof(client->lookup_failed_line));
        client->tool_deadline_ms = door_tool_deadline_ms(client->session.tool_wait_s);
        client->turn_text_max_chars = client->session.turn_text_max_chars;
        client->turn_attempts = 0;
        client->end_attempts = 0;
        door_queue_init(&client->queue);
        client->session_open = true;
        /* The id kept is this session's from here on: nothing older is owed an end. */
        door_orphan_opened(&client->orphan);
    }
    unlock();
    if (result.status == LIA_CALL_DONE) {
        keep(STORE_KEY_SESSION, client->session_id);
        keep(STORE_KEY_WIRE, client->session.wire);
        ESP_LOGI(TAG, "open: on %s, wire %s (%s over %s), %u s to join, %u s before the cap, "
                      "lookups wait %u ms, setup %u bytes, %s, %s",
                 client->session.provider, client->session.wire, client->session.connection,
                 client->session.audio_transport, (unsigned)client->session.connect_within_s,
                 (unsigned)client->session.expires_in_s, (unsigned)client->tool_deadline_ms,
                 (unsigned)client->session.setup_len,
                 client->session.has_rates ? "priced" : "billed by the vendor or unpriced",
                 client->session.has_budget ? "a ceiling" : "no ceiling");
    }
    if (client->callbacks.on_open != NULL) {
        client->callbacks.on_open(client->callbacks.ctx, &result,
                                  result.status == LIA_CALL_DONE ? &client->session : NULL);
    }
    /* The credential is single use and the voice link took it: it is not kept. */
    memset(client->session.credential, 0, sizeof(client->session.credential));
    client->session.setup = NULL; /* it pointed into the answer, forgotten now */
    client->session.setup_len = 0;
    forget_answer();
}

/* A session's call answered that LIA no longer holds the session: said once to the app. */
static void tell_if_gone(const lia_result_t *result)
{
    if (door_session_gone(result->code) && client->callbacks.on_session_gone != NULL) {
        ESP_LOGW(TAG, "LIA no longer holds the session");
        client->callbacks.on_session_gone(client->callbacks.ctx);
    }
}

static void run_tool(void)
{
    lia_result_t result = {0};
    net_http_answer_t answer;
    char path[PATH_MAX_BYTES];
    session_path(path, sizeof(path), "tools");
    bool answered = false;
    if (door_tool_body(client->request, sizeof(client->request), client->tool_job.name,
                       client->tool_job.args) &&
        call("tool", path, client->request, client->tool_deadline_ms, &answer, &result) ==
            LIA_CALL_DONE) {
        answered = door_read_tool(client->answer, answer.length, &client->tool_answer) ==
                   DOOR_READ_OK;
    }
    if (!answered) {
        /* LIA could not answer in time: the voice says the session's own sentence. */
        memset(&client->tool_answer, 0, sizeof(client->tool_answer));
        strlcpy(client->tool_answer.text, client->lookup_failed_line,
                sizeof(client->tool_answer.text));
    }
    done(DOOR_JOB_TOOL);
    tell_if_gone(&result);
    if (client->callbacks.on_tool != NULL) {
        client->callbacks.on_tool(client->callbacks.ctx, client->tool_job.call_id,
                                  &client->tool_answer);
    }
}

/* false when the turn waits for another try. */
static bool run_turn(void)
{
    lia_result_t result = {0};
    net_http_answer_t answer;
    char path[PATH_MAX_BYTES];
    session_path(path, sizeof(path), "turns");
    if (!door_turn_body(client->request, sizeof(client->request), client->turn_job.user,
                        client->turn_job.assistant, client->turn_text_max_chars)) {
        ESP_LOGW(TAG, "turn: not kept (it cannot be sent)");
    } else if (call("turn", path, client->request, 0, &answer, &result) == LIA_CALL_UNREACHABLE &&
               ++client->turn_attempts < LIA_RETRY_ATTEMPTS) {
        return false;
    } else if (result.status != LIA_CALL_DONE) {
        ESP_LOGW(TAG, "turn: not kept (%s)", status_word(result.status));
    }
    client->turn_attempts = 0;
    done(DOOR_JOB_TURN);
    tell_if_gone(&result);
    return true;
}

static void run_extend(void)
{
    lia_result_t result = {0};
    net_http_answer_t answer;
    char path[PATH_MAX_BYTES];
    session_path(path, sizeof(path), "extend");
    if (call("extend", path, NULL, 0, &answer, &result) == LIA_CALL_DONE &&
        door_read_extend(client->answer, answer.length, &client->extend_answer) !=
            DOOR_READ_OK) {
        result.status = LIA_CALL_UNREADABLE;
    }
    done(DOOR_JOB_EXTEND);
    tell_if_gone(&result);
    if (client->callbacks.on_extend != NULL) {
        client->callbacks.on_extend(client->callbacks.ctx, &result,
                                    result.status == LIA_CALL_DONE ? &client->extend_answer : NULL);
    }
    memset(client->extend_answer.credential, 0, sizeof(client->extend_answer.credential));
    forget_answer();
}

/* A reconnection's fresh credential: never tried again (the voice would be gone meanwhile; the
 * caller ends the session it cannot reconnect). */
static void run_credential(void)
{
    lia_result_t result = {0};
    net_http_answer_t answer;
    char path[PATH_MAX_BYTES];
    session_path(path, sizeof(path), "credential");
    if (call("credential", path, NULL, 0, &answer, &result) == LIA_CALL_DONE &&
        door_read_credential(client->answer, answer.length, &client->credential) !=
            DOOR_READ_OK) {
        result.status = LIA_CALL_UNREADABLE;
    }
    done(DOOR_JOB_CREDENTIAL);
    tell_if_gone(&result);
    if (client->callbacks.on_credential != NULL) {
        client->callbacks.on_credential(client->callbacks.ctx, &result,
                                        result.status == LIA_CALL_DONE ? &client->credential
                                                                       : NULL);
    }
    /* Single use, and the voice link took its copy: not kept. */
    memset(client->credential.credential, 0, sizeof(client->credential.credential));
    forget_answer();
}

/* false when the end waits for another try. */
static bool run_end(void)
{
    lia_result_t result = {0};
    net_http_answer_t answer;
    char path[PATH_MAX_BYTES];
    session_path(path, sizeof(path), "end");
    bool sent = true;
    if (!door_end_body(client->request, sizeof(client->request), client->end_job.outcome,
                       client->end_job.detail, client->end_job.conversation_id)) {
        sent = false; /* LIA was told nothing: the end stays owed, as one it never answered */
        result.status = LIA_CALL_REFUSED;
        strlcpy(result.code, SETTINGS_REFUSED, sizeof(result.code));
    } else if (call("end", path, client->request, 0, &answer, &result) == LIA_CALL_UNREACHABLE &&
               ++client->end_attempts < LIA_RETRY_ATTEMPTS) {
        return false;
    } else if (result.status == LIA_CALL_DONE &&
               door_read_end(client->answer, answer.length, &client->end_answer) !=
                   DOOR_READ_OK) {
        result.status = LIA_CALL_UNREADABLE;
    }
    lock();
    door_queue_done(&client->queue, DOOR_JOB_END);
    client->session_open = false;
    /* LIA answered (ended, or the session is not one it holds any more): nothing left to end.
     * Unanswered, LIA may still hold the session, and with it the account's one voice slot: its
     * id stays, here as in flash, and the next opening, or the next start, ends it first (seen
     * 2026-12-22: the device kept out until the owner ended the session from LIA's page). */
    const bool answered = sent && result.status != LIA_CALL_UNREACHABLE;
    const bool forget = door_orphan_ended(&client->orphan, answered);
    if (forget) {
        client->session_id[0] = '\0';
    }
    unlock();
    if (!forget) {
        ESP_LOGW(TAG, "end: %s, owed before the next opening",
                 sent ? "LIA did not answer" : "it could not be sent");
    } else {
        const esp_err_t forgotten = store_erase(STORE_KEY_SESSION);
        if (forgotten != ESP_OK) {
            ESP_LOGW(TAG, "end: the session's id not forgotten (%s)", esp_err_to_name(forgotten));
        }
    }
    client->end_attempts = 0;
    if (client->callbacks.on_end != NULL) {
        client->callbacks.on_end(client->callbacks.ctx, &result,
                                 result.status == LIA_CALL_DONE ? &client->end_answer : NULL);
    }
    return true;
}

static unsigned failed_attempts(void)
{
    return client->turn_attempts > client->end_attempts ? client->turn_attempts
                                                        : client->end_attempts;
}

/* How long a piece of work may take before the device restarts: one call, or a lookup as long as
 * LIA lets it run, and a margin for the name's resolution and the handshake. An opening may read
 * LIA's page first, then waits for its own answer longer than any other call (LIA_OPEN_WAIT_MS). */
static uint32_t busy_deadline_ms(job_t job)
{
    const uint32_t calls_ms = job == JOB_TOOL   ? client->tool_deadline_ms
                              : job == JOB_OPEN ? NET_HTTP_TIMEOUT_MS + LIA_OPEN_WAIT_MS
                                                : NET_HTTP_TIMEOUT_MS;
    return calls_ms + SYS_BUSY_MARGIN_MS;
}

static void door_task(void *arg)
{
    (void)arg;
    uint32_t wait_ms = 0; /* 0: until something is asked */
    for (;;) {
        ulTaskNotifyTake(pdTRUE, wait_ms == 0 ? portMAX_DELAY : pdMS_TO_TICKS(wait_ms));
        wait_ms = 0;
        for (;;) {
            bool gone = true;
            const job_t job = take_next();
            busy_watch_begin(client->watch, (uint32_t)(esp_timer_get_time() / 1000),
                             busy_deadline_ms(job));
            switch (job) {
            case JOB_OPEN:
                run_open();
                break;
            case JOB_CREDENTIAL:
                run_credential();
                break;
            case JOB_TOOL:
                run_tool();
                break;
            case JOB_TURN:
                gone = run_turn();
                break;
            case JOB_EXTEND:
                run_extend();
                break;
            case JOB_END:
                gone = run_end();
                break;
            default:
                gone = false;
                break;
            }
            busy_watch_end(client->watch);
            if (!gone) {
                const unsigned attempts = failed_attempts();
                if (attempts > 0) {
                    wait_ms = (uint32_t)LIA_RETRY_WAIT_MS << (attempts - 1);
                }
                break;
            }
        }
    }
}

static void wake(void)
{
    xTaskNotifyGive(client->task);
}

esp_err_t lia_client_init(const lia_client_callbacks_t *callbacks, const char *const *wires,
                          size_t wire_count)
{
    if (client != NULL || callbacks == NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    if (LIA_API_BASE_URL[0] == '\0' || LIA_DEVICE_KEY[0] == '\0') {
        return ESP_ERR_INVALID_STATE; /* the device never calls LIA */
    }
    /* Checked once here, as the door would: an opening never fails on its own list. */
    static char probe[LIA_DEVICE_WIRES_MAX * (LIA_WORD_MAX + 3) + 32];
    if (!door_start_body_wires(probe, sizeof(probe), wires, wire_count, NULL)) {
        return ESP_ERR_INVALID_ARG;
    }
    client_t *made = heap_caps_calloc(1, sizeof(client_t), MALLOC_CAP_SPIRAM);
    if (made == NULL) {
        return ESP_ERR_NO_MEM;
    }
    made->lock = xSemaphoreCreateMutex();
    url_verdict_t verdict = URL_ACCEPTED;
    esp_err_t err = made->lock != NULL ? net_http_open(LIA_API_BASE_URL, &made->http, &verdict)
                                       : ESP_ERR_NO_MEM;
    if (err != ESP_OK) {
        if (made->lock != NULL) {
            vSemaphoreDelete(made->lock);
        }
        heap_caps_free(made);
        return err;
    }
    made->callbacks = *callbacks;
    made->wires = wires;
    made->wire_count = wire_count;
    made->watch = busy_watch_add("lia_client");
    /* A session the last start left open (a crash, a restart mid-conversation, an end LIA never
     * answered): ended first. */
    door_orphan_init(&made->orphan,
                     store_get_str(STORE_KEY_SESSION, made->session_id, sizeof(made->session_id)));
    if (door_orphan_owed(&made->orphan)) {
        ESP_LOGI(TAG, "a session the last start left open waits to be ended");
    }
    (void)store_get_str(STORE_KEY_WIRE, made->last_wire, sizeof(made->last_wire));
    client = made;
    if (xTaskCreatePinnedToCore(door_task, "lia_client", LIA_CLIENT_STACK_BYTES, NULL,
                                LIA_CLIENT_PRIORITY, &made->task, LIA_CLIENT_CORE) != pdPASS) {
        client = NULL;
        net_http_close(made->http);
        vSemaphoreDelete(made->lock);
        heap_caps_free(made);
        return ESP_ERR_NO_MEM;
    }
    ESP_LOGI(TAG, "ready: %u bytes in PSRAM", (unsigned)sizeof(client_t));
    return ESP_OK;
}

/* Under the lock: a session left open (by a restart, or by an end LIA never answered) is ended
 * first, as any end goes (its words still relayed); an opening asked meanwhile follows it.
 * Returns its close code, NULL when nothing is owed or a session is open. */
static const char *begin_orphan_end(void)
{
    if (client->session_open) {
        return NULL; /* asked first: taking what is owed would lose it */
    }
    const char *code = door_orphan_take(&client->orphan);
    if (code != NULL) {
        client->session_open = true;
        door_queue_init(&client->queue);
        door_queue_end(&client->queue, LIA_OUTCOME_ERROR, code, "");
    }
    return code;
}

const char *lia_client_last_wire(void)
{
    return client != NULL ? client->last_wire : "";
}

bool lia_client_open(void)
{
    if (client == NULL) {
        return false;
    }
    lock();
    const bool asked = !client->session_open && !client->open_asked;
    const char *owed = asked ? begin_orphan_end() : NULL;
    client->open_asked = client->open_asked || asked;
    unlock();
    if (owed != NULL) {
        ESP_LOGI(TAG, "open: a session left open is ended first (%s)", owed);
    }
    if (asked) {
        wake();
    }
    return asked;
}

bool lia_client_close_orphan(void)
{
    if (client == NULL) {
        return false;
    }
    lock();
    const char *owed = !client->open_asked ? begin_orphan_end() : NULL;
    unlock();
    if (owed != NULL) {
        ESP_LOGI(TAG, "a session the last start left open is ended first (%s)", owed);
        wake();
    }
    return owed != NULL;
}

bool lia_client_tool(const char *call_id, const char *name, const char *args_json)
{
    if (client == NULL) {
        return false;
    }
    lock();
    const bool held =
        client->session_open && door_queue_tool(&client->queue, call_id, name, args_json);
    unlock();
    if (held) {
        wake();
    }
    return held;
}

void lia_client_lookup_failed_line(char *out, size_t out_size)
{
    if (out == NULL || out_size == 0) {
        return;
    }
    out[0] = '\0';
    if (client == NULL) {
        return;
    }
    lock();
    strlcpy(out, client->lookup_failed_line, out_size);
    unlock();
}

bool lia_client_turn(const char *user_text, const char *assistant_text)
{
    if (client == NULL) {
        return false;
    }
    lock();
    const uint32_t dropped_before = client->queue.turns_dropped;
    const bool held =
        client->session_open && door_queue_turn(&client->queue, user_text, assistant_text);
    const uint32_t dropped = client->queue.turns_dropped;
    unlock();
    if (held) {
        wake();
    } else if (dropped != dropped_before) {
        ESP_LOGW(TAG, "turn: dropped, %u turns already wait (%u dropped this session)",
                 (unsigned)LIA_TURNS_PENDING_MAX, (unsigned)dropped);
    }
    return held;
}

bool lia_client_extend(void)
{
    if (client == NULL) {
        return false;
    }
    lock();
    const bool held = client->session_open;
    if (held) {
        door_queue_extend(&client->queue);
    }
    unlock();
    if (held) {
        wake();
    }
    return held;
}

bool lia_client_reconnect(void)
{
    if (client == NULL) {
        return false;
    }
    lock();
    const bool held = client->session_open;
    if (held) {
        door_queue_credential(&client->queue);
    }
    unlock();
    if (held) {
        wake();
    }
    return held;
}

bool lia_client_end(lia_outcome_t outcome, const char *detail, const char *conversation_id)
{
    if (client == NULL) {
        return false;
    }
    lock();
    const bool held = client->session_open;
    if (held) {
        door_queue_end(&client->queue, outcome, detail, conversation_id);
    }
    unlock();
    if (held) {
        wake();
    }
    return held;
}

/* net - HTTP to LIA (ESP-IDF side). See http.h. */
#include "net/http.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/select.h>

#include "constants.h"
#include "esp_crt_bundle.h"
#include "esp_http_client.h"
#include "net/net.h"
#include "user_settings.h"

/** The longest base address kept, and the longest address of a request. */
#define BASE_MAX 160
#define URL_MAX 256
/** `Bearer ` and the longest key the device holds. */
#define AUTHORIZATION_MAX 192

struct net_http {
    esp_http_client_handle_t client;
    char base[BASE_MAX];
    net_http_answer_t *answer; /**< Where the request on its way writes what LIA's headers say. */
    uint32_t joins;            /**< The networks joined so far when its connection last served. */
};

/* LIA's headers, as the answer of the request on its way arrives. */
static esp_err_t on_event(esp_http_client_event_t *event)
{
    net_http_t *http = event->user_data;
    if (event->event_id != HTTP_EVENT_ON_HEADER || http == NULL || http->answer == NULL ||
        event->header_key == NULL || event->header_value == NULL) {
        return ESP_OK;
    }
    net_http_answer_t *answer = http->answer;
    if (strcasecmp(event->header_key, "X-LIA-Error") == 0) {
        strlcpy(answer->error_code, event->header_value, sizeof(answer->error_code));
    } else if (strcasecmp(event->header_key, "X-LIA-Status") == 0) {
        answer->lia_ok = strcasecmp(event->header_value, "ok") == 0;
    } else if (strcasecmp(event->header_key, "Retry-After") == 0) {
        /* Seconds only; a date, or a number past a day, is no advice the device takes. */
        uint32_t seconds = 0;
        const char *p = event->header_value;
        for (; *p >= '0' && *p <= '9' && seconds <= 86400u; p++) {
            seconds = seconds * 10u + (uint32_t)(*p - '0');
        }
        answer->retry_after_s = (*p == '\0' && seconds <= 86400u) ? seconds : 0;
    }
    return ESP_OK;
}

esp_err_t net_http_open(const char *base_url, net_http_t **out, url_verdict_t *verdict)
{
    url_parts_t parts;
    const url_verdict_t checked =
        url_policy_check(base_url, LIA_ALLOW_PLAIN_HTTP_ON_LAN != 0, &parts);
    if (verdict != NULL) {
        *verdict = checked;
    }
    if (checked != URL_ACCEPTED || strlen(base_url) >= BASE_MAX) {
        return ESP_ERR_INVALID_ARG;
    }
    net_http_t *http = calloc(1, sizeof(*http));
    if (http == NULL) {
        return ESP_ERR_NO_MEM;
    }
    strlcpy(http->base, base_url, sizeof(http->base));
    /* Requests add their path, which starts with a slash. */
    for (size_t end = strlen(http->base); end > 0 && http->base[end - 1] == '/'; end--) {
        http->base[end - 1] = '\0';
    }
    esp_http_client_config_t config = {
        .url = http->base,
        .timeout_ms = NET_HTTP_TIMEOUT_MS,
        .keep_alive_enable = true,
        .disable_auto_redirect = true, /* an address means what it says */
        .event_handler = on_event,
        .user_data = http,
    };
    if (parts.tls) {
        if (LIA_PRIVATE_CA_PEM[0] != '\0') {
            config.cert_pem = LIA_PRIVATE_CA_PEM;
        } else {
            config.crt_bundle_attach = esp_crt_bundle_attach;
        }
    }
    http->client = esp_http_client_init(&config);
    if (http->client == NULL) {
        free(http);
        return ESP_ERR_NO_MEM;
    }
    *out = http;
    return ESP_OK;
}

/* The connection kept for the next call may have been closed at the other end meanwhile (LIA's
 * proxy does once idle), lost, or made on a network left since: the call would fail on it, at
 * once or at its deadline, and a press has one attempt. Nothing is to be read of a connection at
 * rest: one that has something to say is over. */
static void drop_if_over(net_http_t *http)
{
    net_status_t net;
    net_get_status(&net);
    const bool elsewhere = net.joins != http->joins;
    http->joins = net.joins;
    const int fd = esp_http_client_get_socket(http->client);
    if (fd < 0) {
        return;
    }
    fd_set speaks;
    FD_ZERO(&speaks);
    FD_SET(fd, &speaks);
    struct timeval at_once = {0};
    if (elsewhere || select(fd + 1, &speaks, NULL, NULL, &at_once) != 0) {
        esp_http_client_close(http->client);
    }
}

/* The connection cannot be used again (an answer left half read): it is closed. */
static esp_err_t give_up(net_http_t *http, esp_err_t err)
{
    esp_http_client_close(http->client);
    return err;
}

esp_err_t net_http_get(net_http_t *http, const char *path, char *body, size_t max,
                       size_t *length, int *status)
{
    const net_http_call_t call = {.method = NET_HTTP_GET, .path = path};
    net_http_answer_t answer;
    const esp_err_t err = net_http_request(http, &call, body, max, &answer);
    *length = answer.length;
    *status = answer.status;
    return err;
}

/* The request's headers: the key when there is one, a JSON body's type when there is one. */
static esp_err_t set_headers(net_http_t *http, const net_http_call_t *call)
{
    esp_err_t err = esp_http_client_set_header(http->client, "Accept", "application/json");
    if (err == ESP_OK && call->json != NULL) {
        err = esp_http_client_set_header(http->client, "Content-Type", "application/json");
    } else if (err == ESP_OK) {
        esp_http_client_delete_header(http->client, "Content-Type");
    }
    if (err != ESP_OK) {
        return err;
    }
    if (call->bearer == NULL || call->bearer[0] == '\0') {
        esp_http_client_delete_header(http->client, "Authorization");
        return ESP_OK;
    }
    char authorization[AUTHORIZATION_MAX];
    const int written = snprintf(authorization, sizeof(authorization), "Bearer %s", call->bearer);
    if (written < 0 || (size_t)written >= sizeof(authorization)) {
        return ESP_ERR_INVALID_SIZE;
    }
    err = esp_http_client_set_header(http->client, "Authorization", authorization);
    memset(authorization, 0, sizeof(authorization)); /* the client keeps its own copy */
    return err;
}

/* The whole body, written on the request just opened. */
static esp_err_t write_body(net_http_t *http, const char *json, size_t length)
{
    size_t sent = 0;
    while (sent < length) {
        const int wrote = esp_http_client_write(http->client, json + sent, (int)(length - sent));
        if (wrote <= 0) {
            return ESP_FAIL;
        }
        sent += (size_t)wrote;
    }
    return ESP_OK;
}

esp_err_t net_http_request(net_http_t *http, const net_http_call_t *call, char *body,
                           size_t max, net_http_answer_t *answer)
{
    memset(answer, 0, sizeof(*answer));
    if (http == NULL || call == NULL || call->path == NULL || body == NULL || max == 0) {
        return ESP_ERR_INVALID_ARG;
    }
    body[0] = '\0';
    char url[URL_MAX];
    const int written = snprintf(url, sizeof(url), "%s%s", http->base, call->path);
    if (written < 0 || (size_t)written >= sizeof(url)) {
        return ESP_ERR_INVALID_SIZE;
    }
    const size_t json_length = call->json != NULL ? strlen(call->json) : 0;
    esp_err_t err = esp_http_client_set_url(http->client, url);
    if (err == ESP_OK) {
        err = esp_http_client_set_method(
            http->client, call->method == NET_HTTP_POST ? HTTP_METHOD_POST : HTTP_METHOD_GET);
    }
    if (err == ESP_OK) {
        err = esp_http_client_set_timeout_ms(
            http->client, call->timeout_ms > 0 ? (int)call->timeout_ms : NET_HTTP_TIMEOUT_MS);
    }
    if (err == ESP_OK) {
        err = set_headers(http, call);
    }
    if (err == ESP_OK) {
        /* The connection already open is reused, if it still is one. */
        drop_if_over(http);
        err = esp_http_client_open(http->client, (int)json_length);
    }
    if (err == ESP_OK && json_length > 0) {
        err = write_body(http, call->json, json_length);
    }
    if (err != ESP_OK) {
        return give_up(http, err);
    }
    http->answer = answer;
    const int64_t declared = esp_http_client_fetch_headers(http->client);
    http->answer = NULL;
    /* Negative: no header came (the connection died, or the deadline passed). Nothing else is
     * asked of the client then: its « sent in chunks » mark is the answer before's, and an
     * answer with no body (a turn's 204) leaves it set. Read on that mark, an end that met its
     * deadline went on as an answer with no status, and counted as answered (2026-12-22). */
    if (declared < 0) {
        return give_up(http, ESP_FAIL);
    }
    /* Known from the headers: an answer refused as too long still says who sent it. */
    answer->status = esp_http_client_get_status_code(http->client);
    answer->announced = esp_http_client_get_content_length(http->client);
    if (declared > 0 && (uint64_t)declared > max - 1) {
        return give_up(http, ESP_ERR_INVALID_SIZE);
    }
    size_t got = 0;
    for (;;) {
        const size_t room = max - 1 - got;
        if (room == 0) {
            /* Full: one byte more would be an answer too long. */
            char extra;
            const int more = esp_http_client_read(http->client, &extra, 1);
            if (more != 0) {
                return give_up(http, more > 0 ? ESP_ERR_INVALID_SIZE : ESP_FAIL);
            }
            break;
        }
        const int read = esp_http_client_read(http->client, body + got, (int)room);
        if (read == 0) {
            break;
        }
        /* Negative is an error; more than asked is a code, not a length (a timed-out read). */
        if (read < 0 || (size_t)read > room) {
            return give_up(http, ESP_FAIL);
        }
        got += (size_t)read;
    }
    body[got] = '\0';
    answer->length = got;
    /* Said to close with this answer: its closing may still be on its way at the next call. */
    if (!esp_http_client_is_persistent_connection(http->client)) {
        esp_http_client_close(http->client);
    }
    return ESP_OK;
}

void net_http_close(net_http_t *http)
{
    if (http == NULL) {
        return;
    }
    esp_http_client_close(http->client);
    esp_http_client_cleanup(http->client);
    free(http);
}

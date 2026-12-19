/*
 * net - HTTP to LIA: one connection kept open across requests (one TLS handshake, not one per
 * request), verified against the public certificate authorities or the person's own, or in
 * plain HTTP to the local network when the settings allow it (url_policy.h). An answer longer
 * than its buffer is refused, never cut; a request has a deadline.
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "esp_err.h"
#include "net/url_policy.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct net_http net_http_t;

/** The longest code an answer names in X-LIA-Error. */
#define NET_HTTP_ERROR_CODE_MAX 64

typedef enum {
    NET_HTTP_GET = 0,
    NET_HTTP_POST,
} net_http_method_t;

/** One request to LIA. */
typedef struct {
    net_http_method_t method;
    const char *path;    /**< After the base address, starting with a slash. */
    const char *bearer;  /**< The key for `Authorization: Bearer`, or NULL. Never logged. */
    const char *json;    /**< A POST's body, or NULL for none. */
    uint32_t timeout_ms; /**< 0: NET_HTTP_TIMEOUT_MS. */
} net_http_call_t;

/** What an answer said besides its body. */
typedef struct {
    int status;                                /**< The HTTP status. */
    size_t length;                             /**< The body's length. */
    int64_t announced;                         /**< The length its headers announced; -1 when
                                                    they announced none (sent in chunks). */
    char error_code[NET_HTTP_ERROR_CODE_MAX];  /**< X-LIA-Error; "" when none. */
    bool lia_ok;                               /**< X-LIA-Status said "ok". */
    uint32_t retry_after_s;                    /**< Retry-After in seconds; 0 when none. */
} net_http_answer_t;

/**
 * @brief Prepare a connection to an address of LIA (it connects at the first request).
 *
 * @param base_url The settings' LIA_API_BASE_URL.
 * @param[out] verdict Why the address was refused, when it was.
 * @return ESP_OK; ESP_ERR_INVALID_ARG for an address the policy refuses; ESP_ERR_NO_MEM.
 */
esp_err_t net_http_open(const char *base_url, net_http_t **out, url_verdict_t *verdict);

/**
 * @brief GET the base address followed by `path`; the answer goes into `body`, terminated.
 *
 * @param max The size of `body`: an answer of more than `max - 1` bytes is refused
 *            (ESP_ERR_INVALID_SIZE) and the connection closed.
 * @param[out] length The answer's length.
 * @param[out] status The HTTP status.
 * @return ESP_OK when an answer came, whatever its status; an error otherwise.
 */
esp_err_t net_http_get(net_http_t *http, const char *path, char *body, size_t max,
                       size_t *length, int *status);

/**
 * @brief One request on the kept connection; the answer's body goes into `body`, terminated.
 *
 * @param max The size of `body`: an answer of more than `max - 1` bytes is refused
 *            (ESP_ERR_INVALID_SIZE) and the connection closed, as is one past its deadline.
 * @param[out] answer The status, the length and what LIA's headers said.
 * @return ESP_OK when an answer came, whatever its status; an error otherwise.
 */
esp_err_t net_http_request(net_http_t *http, const net_http_call_t *call, char *body,
                           size_t max, net_http_answer_t *answer);

/** @brief Close the connection and free it. */
void net_http_close(net_http_t *http);

#ifdef __cplusplus
}
#endif

/*
 * net - whether an address of LIA may be used: always over TLS, or in plain HTTP to a host of
 * the local network when the configuration says so explicitly; never with a name and password
 * written in it. Portable C: it runs unchanged in the host tests.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    URL_ACCEPTED = 0,
    URL_MALFORMED,        /**< Not scheme://host[:port][/path]. */
    URL_SCHEME_REFUSED,   /**< Neither https nor http. */
    URL_PLAIN_REFUSED,    /**< http, and the configuration does not allow it. */
    URL_PLAIN_NOT_LOCAL,  /**< http is allowed on the local network only; this host is not on it. */
    URL_CREDENTIALS,      /**< A name or a password written in the address. */
} url_verdict_t;

#define URL_HOST_MAX 64

typedef struct {
    bool tls;
    char host[URL_HOST_MAX]; /**< As written, lower case. */
    uint16_t port;           /**< As written, or the scheme's. */
} url_parts_t;

/**
 * @brief Read an address and say whether it may be used.
 *
 * @param allow_plain_on_lan The configuration allows plain HTTP to a host of the local network.
 * @param[out] parts What it names, filled when it is accepted (may be NULL).
 */
url_verdict_t url_policy_check(const char *url, bool allow_plain_on_lan, url_parts_t *parts);

/**
 * @brief Whether a host is on the local network: a private or link-local IPv4 address, or a
 * name the local network gives (a single word, or one ending in .local, .lan, .home.arpa,
 * .internal).
 *
 * An address is read in one spelling only: four decimal numbers, none with a zero before another
 * digit. The network stack reads more (010.1.1.1 as 8.1.1.1, an octal; 0x08080808 as 8.8.8.8;
 * 127.1 as 127.0.0.1): whatever it may read as a number and this does not read the same way is
 * never local, so that no spelling is judged as one host and reached as another. A name made of
 * such numbers alone (« 1e3 », « 0cafe ») is refused with them.
 */
bool url_host_is_local(const char *host);

/** @brief A short English name of a verdict, for the log. */
const char *url_verdict_name(url_verdict_t verdict);

#ifdef __cplusplus
}
#endif

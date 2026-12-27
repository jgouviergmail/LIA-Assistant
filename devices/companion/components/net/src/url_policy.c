/* net - whether an address of LIA may be used (see url_policy.h). */
#include "net/url_policy.h"

#include <stddef.h>
#include <string.h>

static char lower(char c)
{
    return c >= 'A' && c <= 'Z' ? (char)(c - 'A' + 'a') : c;
}

static bool is_digit(char c)
{
    return c >= '0' && c <= '9';
}

/* The first `length` characters of `text` read as `word`, in any case. */
static bool same_word(const char *text, size_t length, const char *word)
{
    if (strlen(word) != length) {
        return false;
    }
    for (size_t i = 0; i < length; i++) {
        if (lower(text[i]) != word[i]) {
            return false;
        }
    }
    return true;
}

static bool ends_with(const char *text, const char *suffix)
{
    const size_t length = strlen(text);
    const size_t tail = strlen(suffix);
    return length > tail && same_word(text + length - tail, tail, suffix);
}

/* Four decimal numbers 0..255 joined by dots, nothing else, each written as the network stack
 * reads a decimal: no zero before another digit, which is an octal number to it. */
static bool read_ipv4(const char *host, unsigned octets[4])
{
    const char *p = host;
    for (int part = 0; part < 4; part++) {
        unsigned value = 0;
        int digits = 0;
        const bool zero_first = *p == '0';
        while (is_digit(*p) && digits < 4) {
            value = value * 10u + (unsigned)(*p - '0');
            p++;
            digits++;
        }
        if (digits == 0 || digits > 3 || value > 255u || (zero_first && digits > 1)) {
            return false;
        }
        octets[part] = value;
        if (part < 3) {
            if (*p != '.') {
                return false;
            }
            p++;
        }
    }
    return *p == '\0';
}

/* Whether a label may read as a number to the network stack: it begins with a digit and goes on
 * in digits, hexadecimal letters or an x (a decimal, an octal by its leading zero, a hexadecimal
 * by its 0x). Wider than the stack's own reading, never narrower. */
static bool numeric_label(const char *label, size_t length)
{
    if (length == 0 || !is_digit(label[0])) {
        return false;
    }
    for (size_t i = 1; i < length; i++) {
        const char c = lower(label[i]);
        if (!(is_digit(c) || (c >= 'a' && c <= 'f') || c == 'x')) {
            return false;
        }
    }
    return true;
}

/* A name has a label that is no number. Digits and dots alone are none; nor is any spelling the
 * stack reads as an address without the device reading it the same way (010.1.1.1 is 8.1.1.1 to
 * it, 0x08080808 is 8.8.8.8, 127.1 is 127.0.0.1): judged as names, they would be local. */
static bool is_name(const char *host)
{
    for (const char *label = host; *label != '\0';) {
        const size_t length = strcspn(label, ".");
        if (length > 0 && !numeric_label(label, length)) {
            return true;
        }
        label += length + (label[length] == '.' ? 1u : 0u);
    }
    return false;
}

bool url_host_is_local(const char *host)
{
    if (host == NULL || host[0] == '\0') {
        return false;
    }
    unsigned ip[4];
    if (read_ipv4(host, ip)) {
        return ip[0] == 10u || (ip[0] == 172u && ip[1] >= 16u && ip[1] <= 31u) ||
               (ip[0] == 192u && ip[1] == 168u) || (ip[0] == 169u && ip[1] == 254u) ||
               ip[0] == 127u;
    }
    if (!is_name(host)) {
        return false;
    }
    return strchr(host, '.') == NULL || ends_with(host, ".local") || ends_with(host, ".lan") ||
           ends_with(host, ".home.arpa") || ends_with(host, ".internal");
}

static bool host_character(char c)
{
    return is_digit(c) || (c >= 'a' && c <= 'z') || c == '-' || c == '.' || c == '_';
}

url_verdict_t url_policy_check(const char *url, bool allow_plain_on_lan, url_parts_t *parts)
{
    if (url == NULL) {
        return URL_MALFORMED;
    }
    for (const char *p = url; *p != '\0'; p++) {
        if ((unsigned char)*p <= ' ' || *p == 0x7F) {
            return URL_MALFORMED; /* spaces and control characters, anywhere */
        }
    }
    const char *separator = strstr(url, "://");
    if (separator == NULL || separator == url) {
        return URL_MALFORMED;
    }
    const size_t scheme_length = (size_t)(separator - url);
    bool tls;
    if (same_word(url, scheme_length, "https")) {
        tls = true;
    } else if (same_word(url, scheme_length, "http")) {
        tls = false;
    } else {
        return URL_SCHEME_REFUSED;
    }
    const char *authority = separator + 3;
    const size_t authority_length = strcspn(authority, "/?#");
    if (authority_length == 0 || memchr(authority, '[', authority_length) != NULL) {
        return URL_MALFORMED;
    }
    if (memchr(authority, '@', authority_length) != NULL) {
        return URL_CREDENTIALS;
    }
    const char *colon = memchr(authority, ':', authority_length);
    const size_t host_length = colon != NULL ? (size_t)(colon - authority) : authority_length;
    if (host_length == 0 || host_length >= URL_HOST_MAX) {
        return URL_MALFORMED;
    }
    unsigned long port = tls ? 443ul : 80ul;
    if (colon != NULL) {
        const char *digits = colon + 1;
        const size_t count = (size_t)(authority + authority_length - digits);
        if (count == 0 || count > 5) {
            return URL_MALFORMED;
        }
        port = 0;
        for (size_t i = 0; i < count; i++) {
            if (!is_digit(digits[i])) {
                return URL_MALFORMED;
            }
            port = port * 10ul + (unsigned long)(digits[i] - '0');
        }
        if (port == 0 || port > 65535ul) {
            return URL_MALFORMED;
        }
    }
    char host[URL_HOST_MAX];
    for (size_t i = 0; i < host_length; i++) {
        host[i] = lower(authority[i]);
        if (!host_character(host[i])) {
            return URL_MALFORMED;
        }
    }
    host[host_length] = '\0';
    if (!tls) {
        if (!allow_plain_on_lan) {
            return URL_PLAIN_REFUSED;
        }
        if (!url_host_is_local(host)) {
            return URL_PLAIN_NOT_LOCAL;
        }
    }
    if (parts != NULL) {
        parts->tls = tls;
        memcpy(parts->host, host, host_length + 1);
        parts->port = (uint16_t)port;
    }
    return URL_ACCEPTED;
}

const char *url_verdict_name(url_verdict_t verdict)
{
    switch (verdict) {
    case URL_ACCEPTED:
        return "accepted";
    case URL_MALFORMED:
        return "malformed";
    case URL_SCHEME_REFUSED:
        return "scheme_refused";
    case URL_PLAIN_REFUSED:
        return "plain_refused";
    case URL_PLAIN_NOT_LOCAL:
        return "plain_not_local";
    case URL_CREDENTIALS:
        return "credentials";
    }
    return "unknown";
}

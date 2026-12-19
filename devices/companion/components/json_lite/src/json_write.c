/* json_lite - writing the JSON the device sends (see json_write.h). */
#include "json_lite/json_write.h"

#include <string.h>

/** U+FFFD, the replacement character, in UTF-8. */
static const char REPLACEMENT[] = "\xef\xbf\xbd";

void json_write_begin(json_writer_t *w, char *out, size_t max)
{
    w->out = out;
    w->max = max;
    w->len = 0;
    w->overflow = out == NULL || max == 0;
    if (!w->overflow) {
        out[0] = '\0';
    }
}

void json_write_rawn(json_writer_t *w, const char *text, size_t len)
{
    if (w->overflow) {
        return;
    }
    /* Room left beside the terminator, compared as is: a sum could wrap. */
    if (len >= w->max - w->len) {
        w->overflow = true;
        return;
    }
    memcpy(w->out + w->len, text, len);
    w->len += len;
}

void json_write_raw(json_writer_t *w, const char *text)
{
    json_write_rawn(w, text, strlen(text));
}

static bool continuation(unsigned char byte)
{
    return (byte & 0xC0) == 0x80;
}

/*
 * The length of the well-formed UTF-8 sequence at `p` (at most `left` bytes), 0 when it is not
 * one: no overlong form, no surrogate, nothing past U+10FFFF.
 */
static size_t sequence_length(const unsigned char *p, size_t left)
{
    const unsigned char lead = p[0];
    if (lead < 0x80) {
        return 1;
    }
    size_t length;
    unsigned char low = 0x80;
    unsigned char high = 0xBF;
    if (lead >= 0xC2 && lead <= 0xDF) {
        length = 2;
    } else if (lead >= 0xE0 && lead <= 0xEF) {
        length = 3;
        if (lead == 0xE0) {
            low = 0xA0; /* shorter forms are overlong */
        } else if (lead == 0xED) {
            high = 0x9F; /* beyond are the surrogates */
        }
    } else if (lead >= 0xF0 && lead <= 0xF4) {
        length = 4;
        if (lead == 0xF0) {
            low = 0x90;
        } else if (lead == 0xF4) {
            high = 0x8F; /* beyond is past U+10FFFF */
        }
    } else {
        return 0;
    }
    if (left < length || p[1] < low || p[1] > high) {
        return 0;
    }
    for (size_t i = 2; i < length; i++) {
        if (!continuation(p[i])) {
            return 0;
        }
    }
    return length;
}

/* One ASCII character as JSON writes it inside a string. */
static void write_ascii(json_writer_t *w, unsigned char ch)
{
    switch (ch) {
    case '"':
        json_write_raw(w, "\\\"");
        return;
    case '\\':
        json_write_raw(w, "\\\\");
        return;
    case '\b':
        json_write_raw(w, "\\b");
        return;
    case '\f':
        json_write_raw(w, "\\f");
        return;
    case '\n':
        json_write_raw(w, "\\n");
        return;
    case '\r':
        json_write_raw(w, "\\r");
        return;
    case '\t':
        json_write_raw(w, "\\t");
        return;
    default:
        break;
    }
    if (ch < 0x20) {
        static const char hex[] = "0123456789abcdef";
        const char escaped[] = {'\\', 'u', '0', '0', hex[ch >> 4], hex[ch & 0x0F]};
        json_write_rawn(w, escaped, sizeof(escaped));
        return;
    }
    const char plain = (char)ch;
    json_write_rawn(w, &plain, 1);
}

void json_write_string(json_writer_t *w, const char *text, size_t max_chars)
{
    if (text == NULL) {
        json_write_raw(w, "null");
        return;
    }
    json_write_raw(w, "\"");
    const unsigned char *p = (const unsigned char *)text;
    size_t left = strlen(text);
    size_t chars = 0;
    while (left > 0 && (max_chars == 0 || chars < max_chars)) {
        const size_t length = sequence_length(p, left);
        if (length == 0) {
            json_write_rawn(w, REPLACEMENT, sizeof(REPLACEMENT) - 1);
            p++;
            left--;
        } else if (length == 1) {
            write_ascii(w, p[0]);
            p++;
            left--;
        } else {
            json_write_rawn(w, (const char *)p, length);
            p += length;
            left -= length;
        }
        chars++;
    }
    json_write_raw(w, "\"");
}

bool json_write_end(json_writer_t *w)
{
    if (w->overflow) {
        if (w->out != NULL && w->max > 0) {
            w->out[0] = '\0';
        }
        return false;
    }
    w->out[w->len] = '\0';
    return true;
}

/* json_lite - reading JSON without allocating (see json_read.h). */
#include "json_lite/json_read.h"

#include <math.h>
#include <stdlib.h>
#include <string.h>

/** Where a scan is, and the end it never reads past. */
typedef struct {
    const char *at;
    const char *end;
} cursor_t;

/** The longest member name compared after unescaping (the door's names are short). */
#define NAME_MAX_BYTES 64

static void skip_space(cursor_t *c)
{
    while (c->at < c->end &&
           (*c->at == ' ' || *c->at == '\t' || *c->at == '\n' || *c->at == '\r')) {
        c->at++;
    }
}

static bool is_digit(char ch)
{
    return ch >= '0' && ch <= '9';
}

static int hex_digit(char ch)
{
    if (ch >= '0' && ch <= '9') {
        return ch - '0';
    }
    if (ch >= 'a' && ch <= 'f') {
        return ch - 'a' + 10;
    }
    if (ch >= 'A' && ch <= 'F') {
        return ch - 'A' + 10;
    }
    return -1;
}

/* Four hexadecimal digits at `p` (bounds checked by the caller); -1 when they are not. */
static int32_t hex4(const char *p)
{
    int32_t value = 0;
    for (int i = 0; i < 4; i++) {
        const int digit = hex_digit(p[i]);
        if (digit < 0) {
            return -1;
        }
        value = value * 16 + digit;
    }
    return value;
}

/* A string, the cursor on its opening quote; after its closing quote on success. */
static bool scan_string(cursor_t *c)
{
    if (c->at >= c->end || *c->at != '"') {
        return false;
    }
    c->at++;
    while (c->at < c->end) {
        const unsigned char ch = (unsigned char)*c->at;
        if (ch == '"') {
            c->at++;
            return true;
        }
        if (ch < 0x20) {
            return false; /* a control character is written escaped, never raw */
        }
        if (ch != '\\') {
            c->at++;
            continue;
        }
        c->at++;
        if (c->at >= c->end) {
            return false;
        }
        const char escape = *c->at;
        if (escape == 'u') {
            if (c->end - c->at < 5 || hex4(c->at + 1) < 0) {
                return false;
            }
            c->at += 5;
            continue;
        }
        if (escape == '\0' || strchr("\"\\/bfnrt", escape) == NULL) {
            return false;
        }
        c->at++;
    }
    return false;
}

static bool scan_digits(cursor_t *c)
{
    if (c->at >= c->end || !is_digit(*c->at)) {
        return false;
    }
    while (c->at < c->end && is_digit(*c->at)) {
        c->at++;
    }
    return true;
}

/* A number as JSON writes one: no plus sign, no leading zero, digits around the point. */
static bool scan_number(cursor_t *c)
{
    if (c->at < c->end && *c->at == '-') {
        c->at++;
    }
    if (c->at >= c->end) {
        return false;
    }
    if (*c->at == '0') {
        c->at++;
    } else if (!scan_digits(c)) {
        return false;
    }
    if (c->at < c->end && *c->at == '.') {
        c->at++;
        if (!scan_digits(c)) {
            return false;
        }
    }
    if (c->at < c->end && (*c->at == 'e' || *c->at == 'E')) {
        c->at++;
        if (c->at < c->end && (*c->at == '+' || *c->at == '-')) {
            c->at++;
        }
        if (!scan_digits(c)) {
            return false;
        }
    }
    return true;
}

static bool scan_word(cursor_t *c, const char *word)
{
    const size_t n = strlen(word);
    if ((size_t)(c->end - c->at) < n || memcmp(c->at, word, n) != 0) {
        return false;
    }
    c->at += n;
    return true;
}

static bool scan_value(cursor_t *c, int depth, json_kind_t *kind);

/* The items of an array or the members of an object, the cursor on its opening bracket. */
static bool scan_container(cursor_t *c, int depth, bool object)
{
    const char close = object ? '}' : ']';
    c->at++;
    skip_space(c);
    if (c->at < c->end && *c->at == close) {
        c->at++;
        return true;
    }
    for (;;) {
        skip_space(c);
        if (object) {
            if (!scan_string(c)) {
                return false;
            }
            skip_space(c);
            if (c->at >= c->end || *c->at != ':') {
                return false;
            }
            c->at++;
            skip_space(c);
        }
        json_kind_t kind = JSON_ABSENT;
        if (!scan_value(c, depth, &kind)) {
            return false;
        }
        skip_space(c);
        if (c->at >= c->end) {
            return false;
        }
        if (*c->at == ',') {
            c->at++;
            continue;
        }
        if (*c->at == close) {
            c->at++;
            return true;
        }
        return false;
    }
}

static bool scan_value(cursor_t *c, int depth, json_kind_t *kind)
{
    if (c->at >= c->end) {
        return false;
    }
    switch (*c->at) {
    case '{':
    case '[': {
        const bool object = *c->at == '{';
        if (depth >= JSON_READ_MAX_DEPTH) {
            return false;
        }
        *kind = object ? JSON_OBJECT : JSON_ARRAY;
        return scan_container(c, depth + 1, object);
    }
    case '"':
        *kind = JSON_STRING;
        return scan_string(c);
    case 't':
        *kind = JSON_TRUE;
        return scan_word(c, "true");
    case 'f':
        *kind = JSON_FALSE;
        return scan_word(c, "false");
    case 'n':
        *kind = JSON_NULL;
        return scan_word(c, "null");
    default:
        *kind = JSON_NUMBER;
        return scan_number(c);
    }
}

bool json_read_document(const char *text, size_t len, json_value_t *out)
{
    if (text == NULL || out == NULL) {
        return false;
    }
    cursor_t c = {text, text + len};
    skip_space(&c);
    const char *start = c.at;
    json_kind_t kind = JSON_ABSENT;
    if (!scan_value(&c, 0, &kind)) {
        return false;
    }
    const char *stop = c.at;
    skip_space(&c);
    if (c.at != c.end) {
        return false;
    }
    *out = (json_value_t){kind, start, (size_t)(stop - start)};
    return true;
}

/* Whether the member name `key` (a string value, quotes included) is `name`. */
static bool name_is(const json_value_t *key, const char *name)
{
    const size_t raw = key->len - 2;
    if (memchr(key->at + 1, '\\', raw) == NULL) {
        return strlen(name) == raw && memcmp(key->at + 1, name, raw) == 0;
    }
    char unescaped[NAME_MAX_BYTES];
    return json_read_string(key, unescaped, sizeof(unescaped), NULL) &&
           strcmp(unescaped, name) == 0;
}

json_value_t json_read_member(const json_value_t *object, const char *name)
{
    const json_value_t none = {JSON_ABSENT, NULL, 0};
    if (object == NULL || object->kind != JSON_OBJECT || object->len < 2 || name == NULL) {
        return none;
    }
    cursor_t c = {object->at + 1, object->at + object->len};
    for (;;) {
        skip_space(&c);
        const char *key_at = c.at;
        if (!scan_string(&c)) {
            return none; /* the closing brace, or a document nobody validated */
        }
        const json_value_t key = {JSON_STRING, key_at, (size_t)(c.at - key_at)};
        skip_space(&c);
        if (c.at >= c.end || *c.at != ':') {
            return none;
        }
        c.at++;
        skip_space(&c);
        const char *value_at = c.at;
        json_kind_t kind = JSON_ABSENT;
        /* Depth 1: any member's value of a validated document fits under it. */
        if (!scan_value(&c, 1, &kind)) {
            return none;
        }
        if (name_is(&key, name)) {
            return (json_value_t){kind, value_at, (size_t)(c.at - value_at)};
        }
        skip_space(&c);
        if (c.at >= c.end || *c.at != ',') {
            return none;
        }
        c.at++;
    }
}

json_value_t json_read_element(const json_value_t *array, size_t index)
{
    const json_value_t none = {JSON_ABSENT, NULL, 0};
    if (array == NULL || array->kind != JSON_ARRAY || array->len < 2) {
        return none;
    }
    cursor_t c = {array->at + 1, array->at + array->len - 1}; /* inside the brackets */
    for (size_t i = 0;; i++) {
        skip_space(&c);
        if (c.at >= c.end) {
            return none; /* past the last element, or an empty array */
        }
        const char *value_at = c.at;
        json_kind_t kind = JSON_ABSENT;
        if (!scan_value(&c, 1, &kind)) {
            return none;
        }
        if (i == index) {
            return (json_value_t){kind, value_at, (size_t)(c.at - value_at)};
        }
        skip_space(&c);
        if (c.at >= c.end || *c.at != ',') {
            return none;
        }
        c.at++;
    }
}

/* `code` as UTF-8 at out[*n] (counted only when `out` is NULL); false when it does not fit
 * beside the terminator. */
static bool put_utf8(char *out, size_t max, size_t *n, uint32_t code)
{
    unsigned char bytes[4];
    size_t count;
    if (code < 0x80) {
        bytes[0] = (unsigned char)code;
        count = 1;
    } else if (code < 0x800) {
        bytes[0] = (unsigned char)(0xC0 | (code >> 6));
        bytes[1] = (unsigned char)(0x80 | (code & 0x3F));
        count = 2;
    } else if (code < 0x10000) {
        bytes[0] = (unsigned char)(0xE0 | (code >> 12));
        bytes[1] = (unsigned char)(0x80 | ((code >> 6) & 0x3F));
        bytes[2] = (unsigned char)(0x80 | (code & 0x3F));
        count = 3;
    } else {
        bytes[0] = (unsigned char)(0xF0 | (code >> 18));
        bytes[1] = (unsigned char)(0x80 | ((code >> 12) & 0x3F));
        bytes[2] = (unsigned char)(0x80 | ((code >> 6) & 0x3F));
        bytes[3] = (unsigned char)(0x80 | (code & 0x3F));
        count = 4;
    }
    if (out == NULL) {
        *n += count;
        return true;
    }
    if (*n + count + 1 > max) {
        return false;
    }
    memcpy(out + *n, bytes, count);
    *n += count;
    return true;
}

/* The code point of the escape `\uXXXX` at `p` (a pair when it is one); 0 when invalid. */
static uint32_t escaped_code(const char **p, const char *end)
{
    if (end - *p < 6) {
        return 0;
    }
    const int32_t first = hex4(*p + 2);
    if (first < 0) {
        return 0;
    }
    *p += 6;
    if (first >= 0xDC00 && first <= 0xDFFF) {
        return 0; /* a low surrogate alone */
    }
    if (first < 0xD800 || first > 0xDBFF) {
        return (uint32_t)first;
    }
    if (end - *p < 6 || (*p)[0] != '\\' || (*p)[1] != 'u') {
        return 0; /* a high surrogate alone */
    }
    const int32_t second = hex4(*p + 2);
    if (second < 0xDC00 || second > 0xDFFF) {
        return 0;
    }
    *p += 6;
    return 0x10000u + (((uint32_t)first - 0xD800u) << 10) + ((uint32_t)second - 0xDC00u);
}

/*
 * A string value unescaped into `out`, or only measured when `out` is NULL. `*length` is the
 * bytes written (or needed), terminator aside. false: not a string a C buffer can carry, or,
 * writing, it does not fit; `out` is then left empty.
 */
static bool unescape(const json_value_t *value, char *out, size_t max, size_t *length)
{
    *length = 0;
    if (value == NULL || value->kind != JSON_STRING || value->len < 2) {
        return false;
    }
    const char *p = value->at + 1;
    const char *end = value->at + value->len - 1; /* the closing quote */
    size_t n = 0;
    while (p < end) {
        if (*p != '\\') {
            if (out != NULL) {
                if (n + 2 > max) {
                    out[0] = '\0';
                    return false;
                }
                out[n] = *p;
            }
            n++;
            p++;
            continue;
        }
        if (end - p < 2) {
            if (out != NULL) {
                out[0] = '\0';
            }
            return false;
        }
        uint32_t code;
        switch (p[1]) {
        case '"':
        case '\\':
        case '/':
            code = (uint32_t)(unsigned char)p[1];
            p += 2;
            break;
        case 'b':
            code = '\b';
            p += 2;
            break;
        case 'f':
            code = '\f';
            p += 2;
            break;
        case 'n':
            code = '\n';
            p += 2;
            break;
        case 'r':
            code = '\r';
            p += 2;
            break;
        case 't':
            code = '\t';
            p += 2;
            break;
        case 'u':
            code = escaped_code(&p, end); /* 0: invalid, or U+0000 a C string cannot hold */
            break;
        default:
            code = 0;
            break;
        }
        if (code == 0 || !put_utf8(out, max, &n, code)) {
            if (out != NULL) {
                out[0] = '\0';
            }
            return false;
        }
    }
    if (out != NULL) {
        out[n] = '\0';
    }
    *length = n;
    return true;
}

bool json_read_string(const json_value_t *value, char *out, size_t max, size_t *length)
{
    size_t written = 0;
    if (length != NULL) {
        *length = 0;
    }
    if (out == NULL || max == 0) {
        return false;
    }
    out[0] = '\0';
    if (!unescape(value, out, max, &written)) {
        return false;
    }
    if (length != NULL) {
        *length = written;
    }
    return true;
}

bool json_read_string_length(const json_value_t *value, size_t *length)
{
    size_t needed = 0;
    const bool ok = unescape(value, NULL, 0, &needed);
    if (length != NULL) {
        *length = ok ? needed : 0;
    }
    return ok;
}

bool json_read_int(const json_value_t *value, int64_t min, int64_t max, int64_t *out)
{
    if (value == NULL || out == NULL || value->kind != JSON_NUMBER || value->len == 0) {
        return false;
    }
    const char *p = value->at;
    const char *end = value->at + value->len;
    const bool negative = *p == '-';
    if (negative) {
        p++;
    }
    if (p >= end) {
        return false;
    }
    uint64_t magnitude = 0;
    for (; p < end; p++) {
        if (!is_digit(*p)) {
            return false; /* a point or an exponent: not an integer */
        }
        const uint64_t digit = (uint64_t)(*p - '0');
        if (magnitude > (UINT64_MAX - digit) / 10u) {
            return false;
        }
        magnitude = magnitude * 10u + digit;
    }
    int64_t result;
    if (negative) {
        if (magnitude > (uint64_t)INT64_MAX + 1u) {
            return false;
        }
        result = magnitude == (uint64_t)INT64_MAX + 1u ? INT64_MIN : -(int64_t)magnitude;
    } else {
        if (magnitude > (uint64_t)INT64_MAX) {
            return false;
        }
        result = (int64_t)magnitude;
    }
    if (result < min || result > max) {
        return false;
    }
    *out = result;
    return true;
}

bool json_read_number(const json_value_t *value, double min, double max, double *out)
{
    if (value == NULL || out == NULL || value->kind != JSON_NUMBER || value->len == 0 ||
        value->len > JSON_NUMBER_TEXT_MAX) {
        return false;
    }
    /* The span was read as a JSON number: its grammar is strtod's, its point a '.' in every
     * locale the device knows (C). A copy terminates it. */
    char numeral[JSON_NUMBER_TEXT_MAX + 1];
    memcpy(numeral, value->at, value->len);
    numeral[value->len] = '\0';
    char *end = NULL;
    const double result = strtod(numeral, &end);
    if (end != numeral + value->len || !isfinite(result) || result < min || result > max) {
        return false;
    }
    *out = result;
    return true;
}

bool json_read_bool(const json_value_t *value, bool *out)
{
    if (value == NULL || out == NULL ||
        (value->kind != JSON_TRUE && value->kind != JSON_FALSE)) {
        return false;
    }
    *out = value->kind == JSON_TRUE;
    return true;
}

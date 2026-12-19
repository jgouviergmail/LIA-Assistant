/* voice_link - base64 for the voice's frames (see base64.h). */
#include "voice_link/base64.h"

static const char ALPHABET[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

/* A character's six bits, or -1 for one that is not of the alphabet. */
static int sextet(char ch)
{
    if (ch >= 'A' && ch <= 'Z') {
        return ch - 'A';
    }
    if (ch >= 'a' && ch <= 'z') {
        return ch - 'a' + 26;
    }
    if (ch >= '0' && ch <= '9') {
        return ch - '0' + 52;
    }
    return ch == '+' ? 62 : ch == '/' ? 63 : -1;
}

size_t base64_encoded_length(size_t len)
{
    return (len + 2) / 3 * 4;
}

size_t base64_decoded_max(size_t len)
{
    return len / 4 * 3 + 3;
}

bool base64_encode(const uint8_t *in, size_t len, char *out, size_t max, size_t *written)
{
    const size_t needed = base64_encoded_length(len);
    if (out == NULL || (in == NULL && len > 0) || needed + 1 > max) {
        return false;
    }
    size_t at = 0;
    for (size_t i = 0; i < len; i += 3) {
        const uint32_t rest = (uint32_t)(len - i);
        const uint32_t group = (uint32_t)in[i] << 16 | (rest > 1 ? (uint32_t)in[i + 1] << 8 : 0u) |
                               (rest > 2 ? (uint32_t)in[i + 2] : 0u);
        out[at++] = ALPHABET[(group >> 18) & 0x3F];
        out[at++] = ALPHABET[(group >> 12) & 0x3F];
        out[at++] = rest > 1 ? ALPHABET[(group >> 6) & 0x3F] : '=';
        out[at++] = rest > 2 ? ALPHABET[group & 0x3F] : '=';
    }
    out[at] = '\0';
    if (written != NULL) {
        *written = at;
    }
    return true;
}

bool base64_decode(const char *in, size_t len, uint8_t *out, size_t max, size_t *written)
{
    if (in == NULL && len > 0) {
        return false;
    }
    uint32_t group = 0;
    size_t symbols = 0; /* in the quantum being read */
    size_t pads = 0;
    size_t at = 0;
    for (size_t i = 0; i < len; i++) {
        char ch = in[i];
        if (ch == '\\') {
            /* A JSON string may escape a slash; nothing else is base64. */
            if (i + 1 >= len || in[i + 1] != '/') {
                return false;
            }
            ch = in[++i];
        }
        if (ch == '=') {
            pads++;
            continue;
        }
        const int value = sextet(ch);
        if (value < 0 || pads > 0) {
            return false; /* not of the alphabet, or a symbol after the padding */
        }
        group = group << 6 | (uint32_t)value;
        if (++symbols == 4) {
            if (at + 3 > max) {
                return false;
            }
            out[at++] = (uint8_t)(group >> 16);
            out[at++] = (uint8_t)(group >> 8);
            out[at++] = (uint8_t)group;
            group = 0;
            symbols = 0;
        }
    }
    /* The last quantum: two or three symbols carry one or two bytes; padded, it is whole. */
    if (symbols == 1 || pads > 2 || (pads > 0 && symbols + pads != 4)) {
        return false;
    }
    if (symbols >= 2) {
        const size_t extra = symbols - 1;
        if (at + extra > max) {
            return false;
        }
        group <<= 6 * (4 - symbols);
        out[at++] = (uint8_t)(group >> 16);
        if (extra == 2) {
            out[at++] = (uint8_t)(group >> 8);
        }
    }
    if (written != NULL) {
        *written = at;
    }
    return true;
}

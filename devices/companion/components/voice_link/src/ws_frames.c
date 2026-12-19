/* voice_link - what the WebSocket protocols share to read and write their frames (ws_frames.h). */
#include "voice_link/ws_frames.h"

#include <string.h>

#include "voice_link/base64.h"

bool ws_frame_object(const char *frame, size_t len, json_value_t *doc)
{
    return frame != NULL && json_read_document(frame, len, doc) && doc->kind == JSON_OBJECT;
}

bool ws_text(const json_value_t *object, const char *name, char *out, size_t max)
{
    const json_value_t value = json_read_member(object, name);
    size_t needed = 0;
    if (!json_read_string_length(&value, &needed) || needed + 1 > max) {
        out[0] = '\0';
        return false;
    }
    return json_read_string(&value, out, max, NULL);
}

bool ws_raw_text(const json_value_t *value, const char **at, size_t *len)
{
    if (value->kind != JSON_STRING || value->len < 2) {
        return false;
    }
    *at = value->at + 1;
    *len = value->len - 2;
    return true;
}

void ws_begin(json_writer_t *w, ws_frame_t *out)
{
    out->len = 0;
    json_write_begin(w, out->at, out->max);
}

bool ws_end(json_writer_t *w, ws_frame_t *out)
{
    if (!json_write_end(w)) {
        return false;
    }
    out->len = w->len;
    return true;
}

void ws_write_base64(json_writer_t *w, const uint8_t *pcm, size_t bytes)
{
    size_t written = 0;
    if (w->overflow || w->len >= w->max ||
        !base64_encode(pcm, bytes, w->out + w->len, w->max - w->len, &written)) {
        w->overflow = true;
        return;
    }
    w->len += written;
}

void ws_write_string_in_string(json_writer_t *w, const char *text)
{
    static const char HEX[] = "0123456789abcdef";
    json_write_raw(w, "\\\""); /* the inner string's quote, escaped for the outer one */
    for (const unsigned char *p = (const unsigned char *)text; *p != '\0'; p++) {
        if (*p == '"') {
            json_write_raw(w, "\\\\\\\""); /* \" inside, then each of its two characters */
        } else if (*p == '\\') {
            json_write_raw(w, "\\\\\\\\"); /* \\ inside, escaped once more */
        } else if (*p < 0x20) {
            /* \u00XX inside: its backslash escaped for the outer string. */
            const char control[] = {'\\', '\\', 'u', '0', '0', HEX[*p >> 4], HEX[*p & 0x0F], '\0'};
            json_write_raw(w, control);
        } else {
            json_write_rawn(w, (const char *)p, 1);
        }
    }
    json_write_raw(w, "\\\"");
}

bool ws_url_encode(const char *text, char *out, size_t max)
{
    static const char HEX[] = "0123456789ABCDEF";
    size_t at = 0;
    for (const unsigned char *p = (const unsigned char *)text; *p != '\0'; p++) {
        const bool kept = (*p >= 'A' && *p <= 'Z') || (*p >= 'a' && *p <= 'z') ||
                          (*p >= '0' && *p <= '9') || *p == '-' || *p == '_' || *p == '.' ||
                          *p == '~';
        const size_t needed = kept ? 1 : 3;
        if (at + needed + 1 > max) {
            return false;
        }
        if (kept) {
            out[at++] = (char)*p;
        } else {
            out[at++] = '%';
            out[at++] = HEX[*p >> 4];
            out[at++] = HEX[*p & 0x0F];
        }
    }
    if (at + 1 > max) {
        return false;
    }
    out[at] = '\0';
    return true;
}

bool ws_header_token(const char *token)
{
    if (token == NULL || token[0] == '\0') {
        return false;
    }
    for (const unsigned char *p = (const unsigned char *)token; *p != '\0'; p++) {
        if (*p < 0x21 || *p > 0x7E || *p == ',') {
            return false;
        }
    }
    return true;
}

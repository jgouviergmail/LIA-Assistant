/* display_out - text (see text.h). */
#include "display_out/text.h"

#include <stdbool.h>
#include <stddef.h>
#include <string.h>

#define REPLACEMENT_CHARACTER 0xFFFDu

uint32_t text_next(const char **utf8)
{
    if (utf8 == NULL || *utf8 == NULL) {
        return 0;
    }
    const unsigned char *p = (const unsigned char *)*utf8;
    const unsigned lead = p[0];
    if (lead == 0) {
        return 0;
    }
    if (lead < 0x80u) {
        *utf8 += 1;
        return lead;
    }
    uint32_t c;
    int extra;
    uint32_t least;
    if ((lead & 0xE0u) == 0xC0u) {
        c = lead & 0x1Fu;
        extra = 1;
        least = 0x80u;
    } else if ((lead & 0xF0u) == 0xE0u) {
        c = lead & 0x0Fu;
        extra = 2;
        least = 0x800u;
    } else if ((lead & 0xF8u) == 0xF0u) {
        c = lead & 0x07u;
        extra = 3;
        least = 0x10000u;
    } else {
        *utf8 += 1; /* a continuation with no start, or a byte UTF-8 never uses */
        return REPLACEMENT_CHARACTER;
    }
    /* A byte that is not a continuation, the terminator included, ends the reading there. */
    for (int i = 1; i <= extra; i++) {
        if ((p[i] & 0xC0u) != 0x80u) {
            *utf8 += 1;
            return REPLACEMENT_CHARACTER;
        }
        c = (c << 6) | (p[i] & 0x3Fu);
    }
    if (c < least || c > 0x10FFFFu || (c >= 0xD800u && c <= 0xDFFFu)) {
        *utf8 += 1;
        return REPLACEMENT_CHARACTER;
    }
    *utf8 += 1 + extra;
    return c;
}

const text_glyph_t *text_glyph(const text_font_t *font, uint32_t codepoint)
{
    int low = 0;
    int high = font->count - 1;
    while (low <= high) {
        const int middle = low + (high - low) / 2;
        const uint32_t found = font->glyphs[middle].codepoint;
        if (found == codepoint) {
            return &font->glyphs[middle];
        }
        if (found < codepoint) {
            low = middle + 1;
        } else {
            high = middle - 1;
        }
    }
    return NULL;
}

const text_glyph_t *text_glyph_or_replacement(const text_font_t *font, uint32_t codepoint)
{
    const text_glyph_t *glyph = text_glyph(font, codepoint);
    return glyph != NULL ? glyph : text_glyph(font, font->replacement);
}

int text_width(const text_font_t *font, const char *utf8)
{
    int width = 0;
    for (uint32_t c = text_next(&utf8); c != 0; c = text_next(&utf8)) {
        const text_glyph_t *glyph = text_glyph_or_replacement(font, c);
        width += glyph != NULL ? glyph->advance : 0;
    }
    return width;
}

static int advance_of(const text_font_t *font, uint32_t c)
{
    const text_glyph_t *glyph = text_glyph_or_replacement(font, c);
    return glyph != NULL ? glyph->advance : 0;
}

static int encode(uint32_t c, char out[4])
{
    if (c < 0x80u) {
        out[0] = (char)c;
        return 1;
    }
    if (c < 0x800u) {
        out[0] = (char)(0xC0u | (c >> 6));
        out[1] = (char)(0x80u | (c & 0x3Fu));
        return 2;
    }
    if (c < 0x10000u) {
        out[0] = (char)(0xE0u | (c >> 12));
        out[1] = (char)(0x80u | ((c >> 6) & 0x3Fu));
        out[2] = (char)(0x80u | (c & 0x3Fu));
        return 3;
    }
    out[0] = (char)(0xF0u | (c >> 18));
    out[1] = (char)(0x80u | ((c >> 12) & 0x3Fu));
    out[2] = (char)(0x80u | ((c >> 6) & 0x3Fu));
    out[3] = (char)(0x80u | (c & 0x3Fu));
    return 4;
}

int text_fit(const text_font_t *font, const char *utf8, int limit_px, char *out, size_t out_size)
{
    if (out == NULL || out_size == 0) {
        return 0;
    }
    size_t used = 0;
    int width = 0;
    bool cut = false;
    for (uint32_t c = text_next(&utf8); c != 0; c = text_next(&utf8)) {
        char bytes[4];
        const int length = encode(c, bytes);
        const int advance = advance_of(font, c);
        if (used + (size_t)length + 1 > out_size || width + advance > limit_px) {
            cut = true;
            break;
        }
        memcpy(out + used, bytes, (size_t)length);
        used += (size_t)length;
        width += advance;
    }
    if (cut) {
        char ellipsis[4];
        const int ellipsis_length = encode(font->ellipsis, ellipsis);
        const int ellipsis_width = advance_of(font, font->ellipsis);
        /* Give back characters from the end until the ellipsis fits. */
        while (used > 0 && (width + ellipsis_width > limit_px ||
                            used + (size_t)ellipsis_length + 1 > out_size)) {
            size_t start = used - 1;
            while (start > 0 && ((unsigned char)out[start] & 0xC0u) == 0x80u) {
                start--;
            }
            const char *last = out + start;
            width -= advance_of(font, text_next(&last));
            used = start;
        }
        if (width + ellipsis_width <= limit_px && used + (size_t)ellipsis_length + 1 <= out_size) {
            memcpy(out + used, ellipsis, (size_t)ellipsis_length);
            used += (size_t)ellipsis_length;
            width += ellipsis_width;
        }
    }
    out[used] = '\0';
    return width;
}

eyes_rect_t text_ink(const text_font_t *font, const char *utf8, int x, int baseline)
{
    int x0 = 0;
    int y0 = 0;
    int x1 = 0;
    int y1 = 0;
    bool any = false;
    int pen = x;
    for (uint32_t c = text_next(&utf8); c != 0; c = text_next(&utf8)) {
        const text_glyph_t *glyph = text_glyph_or_replacement(font, c);
        if (glyph == NULL) {
            continue;
        }
        if (glyph->width > 0 && glyph->height > 0) {
            const int gx0 = pen + glyph->left;
            const int gy0 = baseline - glyph->top;
            const int gx1 = gx0 + glyph->width;
            const int gy1 = gy0 + glyph->height;
            x0 = !any || gx0 < x0 ? gx0 : x0;
            y0 = !any || gy0 < y0 ? gy0 : y0;
            x1 = !any || gx1 > x1 ? gx1 : x1;
            y1 = !any || gy1 > y1 ? gy1 : y1;
            any = true;
        }
        pen += glyph->advance;
    }
    if (!any) {
        return (eyes_rect_t){(int16_t)x, (int16_t)baseline, 0, 0};
    }
    return (eyes_rect_t){(int16_t)x0, (int16_t)y0, (int16_t)(x1 - x0), (int16_t)(y1 - y0)};
}

void text_draw(const text_font_t *font, const char *utf8, int x, int baseline, uint8_t alpha,
               const eyes_rect_t *band, uint8_t *coverage, int stride)
{
    if (alpha == 0) {
        return;
    }
    const int band_x1 = band->x + band->w;
    const int band_y1 = band->y + band->h;
    int pen = x;
    for (uint32_t c = text_next(&utf8); c != 0; c = text_next(&utf8)) {
        const text_glyph_t *glyph = text_glyph_or_replacement(font, c);
        if (glyph == NULL) {
            continue;
        }
        const int gx0 = pen + glyph->left;
        const int gy0 = baseline - glyph->top;
        pen += glyph->advance;
        /* What of the glyph falls inside the band. */
        const int x0 = gx0 > band->x ? gx0 : band->x;
        const int y0 = gy0 > band->y ? gy0 : band->y;
        const int x1 = gx0 + glyph->width < band_x1 ? gx0 + glyph->width : band_x1;
        const int y1 = gy0 + glyph->height < band_y1 ? gy0 + glyph->height : band_y1;
        for (int y = y0; y < y1; y++) {
            const uint8_t *source = font->pool + glyph->offset + (size_t)(y - gy0) * glyph->width;
            uint8_t *target = coverage + (size_t)(y - band->y) * (size_t)stride;
            for (int px = x0; px < x1; px++) {
                const unsigned light = ((unsigned)source[px - gx0] * alpha + 127u) / 255u;
                if (light > target[px - band->x]) {
                    target[px - band->x] = (uint8_t)light;
                }
            }
        }
    }
}

/*
 * display_out - text: the glyphs baked from the texts, and how a line of them is drawn.
 *
 * A glyph is its ink as coverage (0 dark .. 255 lit), placed from the pen on the baseline. A
 * line is drawn into a band of coverage, like the face, so it goes through the same palette:
 * white, soft-edged, never darker than what is under it. Portable C: it runs unchanged in the
 * host tests.
 */
#pragma once

#include <stddef.h>
#include <stdint.h>

#include "eyes/eyes_types.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    uint32_t codepoint;
    uint32_t offset; /**< Its first row in the font's pool. */
    uint8_t width;
    uint8_t height;
    int8_t left;     /**< From the pen to its first column. */
    int8_t top;      /**< From the baseline up to its first row. */
    uint8_t advance; /**< How far the pen moves after it. */
} text_glyph_t;

typedef struct {
    const text_glyph_t *glyphs; /**< Sorted by codepoint. */
    int count;
    const uint8_t *pool;        /**< Every glyph's rows of coverage. */
    uint32_t pool_bytes;
    uint8_t size_px;
    uint8_t ascent;             /**< From the baseline up to the top of a line. */
    uint8_t descent;            /**< From the baseline down to its bottom. */
    uint32_t replacement;       /**< Drawn for a character the font has no glyph for. */
    uint32_t ellipsis;          /**< What ends a line cut to fit. */
    uint64_t source_hash;       /**< The texts file it was baked from (see texts_baked_from()). */
} text_font_t;

/** The glyphs baked by tools/glyphs/bake.ps1 (glyph_data.c): the notices' size, the card's. */
extern const text_font_t text_font;
extern const text_font_t text_font_small;

/**
 * @brief Read one character of UTF-8 and move past it.
 *
 * @return The character; U+FFFD for a malformed byte (one byte is skipped); 0 at the end, where
 *         it stays.
 */
uint32_t text_next(const char **utf8);

/** @brief The glyph of a character, or NULL when the font has none. */
const text_glyph_t *text_glyph(const text_font_t *font, uint32_t codepoint);

/** @brief The glyph drawn for a character: its own, or the replacement's. */
const text_glyph_t *text_glyph_or_replacement(const text_font_t *font, uint32_t codepoint);

/** @brief How far the pen moves across a line, in pixels. */
int text_width(const text_font_t *font, const char *utf8);

/**
 * @brief Copy a line so that it fits: whole characters, `limit_px` wide at most, `out_size`
 * bytes with its terminator; when some do not fit, it ends with the font's ellipsis. Malformed
 * bytes become U+FFFD: what is written is always valid UTF-8.
 *
 * @return How wide the copy is drawn, in pixels.
 */
int text_fit(const text_font_t *font, const char *utf8, int limit_px, char *out, size_t out_size);

/** @brief The pixels a line lights, its pen starting at (x, baseline); empty (w = 0) if none. */
eyes_rect_t text_ink(const text_font_t *font, const char *utf8, int x, int baseline);

/**
 * @brief Draw a line into a band of coverage, over what is there (never darker).
 *
 * @param x Where the pen starts, in screen pixels.
 * @param baseline The line's baseline, in screen pixels.
 * @param alpha 0..255: how much of its light it gives.
 * @param band The band's rectangle, in screen pixels.
 * @param[in,out] coverage The band's coverage.
 * @param stride Bytes between the starts of two rows.
 */
void text_draw(const text_font_t *font, const char *utf8, int x, int baseline, uint8_t alpha,
               const eyes_rect_t *band, uint8_t *coverage, int stride);

#ifdef __cplusplus
}
#endif

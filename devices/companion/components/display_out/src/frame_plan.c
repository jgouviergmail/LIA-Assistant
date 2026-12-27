/* display_out - what a frame sends to the panel. */
#include "display_out/frame_plan.h"

#include <math.h>
#include <stdbool.h>

/** Levels of the narrowest colour channel of RGB565. */
#define LEVELS 31

/* A share of a colour brought into 0..1; one that is no number is the full. */
static float share_of(float share)
{
    return share >= 0.0f ? (share <= 1.0f ? share : 1.0f) : (share < 0.0f ? 0.0f : 1.0f);
}

void frame_plan_build_palette(uint16_t palette[FRAME_PLAN_PALETTE_SIZE], float gamma,
                              frame_plan_ink_t ink)
{
    const float exponent = gamma > 0.0f ? 1.0f / gamma : 1.0f;
    const float shares[3] = {share_of(ink.red), share_of(ink.green), share_of(ink.blue)};
    for (int value = 0; value < FRAME_PLAN_PALETTE_SIZE; value++) {
        const float light = (float)value / (float)(FRAME_PLAN_PALETTE_SIZE - 1);
        const float code = (float)LEVELS * powf(light, exponent);
        unsigned levels[3];
        for (int colour = 0; colour < 3; colour++) {
            levels[colour] = (unsigned)lroundf(code * shares[colour]);
        }
        /* Green has six bits: its level, its top bit repeated at the bottom, so that with the
         * white ink the three channels reach black and white together. */
        const unsigned green = (levels[1] << 1) | (levels[1] >> 4);
        const unsigned pixel = (levels[0] << 11) | (green << 5) | levels[2];
        /* The panel reads the high byte first. */
        const uint8_t bytes[2] = {(uint8_t)(pixel >> 8), (uint8_t)(pixel & 0xFFu)};
        palette[value] = (uint16_t)(bytes[0] | (bytes[1] << 8));
    }
}

/* Four coverages, or two pixels, read and written at once whatever they were stored as. */
typedef uint32_t __attribute__((may_alias)) word_t;

static bool on_a_word(const void *address)
{
    return ((uintptr_t)address & (sizeof(word_t) - 1u)) == 0u;
}

void frame_plan_convert(const uint8_t *coverage, uint16_t *pixels, int count,
                        const uint16_t palette[FRAME_PLAN_PALETTE_SIZE])
{
    const uint32_t black = palette[0] * 0x00010001u;
    const uint32_t white = palette[FRAME_PLAN_PALETTE_SIZE - 1] * 0x00010001u;
    int i = 0;
    /* One by one up to where both are on a word; to the end if they never are together. */
    while (i < count && !(on_a_word(coverage + i) && on_a_word(pixels + i))) {
        pixels[i] = palette[coverage[i]];
        i++;
    }
    for (; i + 4 <= count; i += 4) {
        const uint32_t four = *(const word_t *)(const void *)(coverage + i);
        word_t *out = (word_t *)(void *)(pixels + i);
        if (four == 0u) {
            out[0] = black;
            out[1] = black;
        } else if (four == 0xFFFFFFFFu) {
            out[0] = white;
            out[1] = white;
        } else {
            pixels[i] = palette[coverage[i]];
            pixels[i + 1] = palette[coverage[i + 1]];
            pixels[i + 2] = palette[coverage[i + 2]];
            pixels[i + 3] = palette[coverage[i + 3]];
        }
    }
    for (; i < count; i++) {
        pixels[i] = palette[coverage[i]];
    }
}

static bool overlap(const eyes_rect_t *a, const eyes_rect_t *b)
{
    return a->x < b->x + b->w && b->x < a->x + a->w && a->y < b->y + b->h && b->y < a->y + a->h;
}

static eyes_rect_t hull(const eyes_rect_t *a, const eyes_rect_t *b)
{
    const int x0 = a->x < b->x ? a->x : b->x;
    const int y0 = a->y < b->y ? a->y : b->y;
    const int x1 = a->x + a->w > b->x + b->w ? a->x + a->w : b->x + b->w;
    const int y1 = a->y + a->h > b->y + b->h ? a->y + a->h : b->y + b->h;
    return (eyes_rect_t){
        .x = (int16_t)x0, .y = (int16_t)y0, .w = (int16_t)(x1 - x0), .h = (int16_t)(y1 - y0)};
}

int frame_plan_merge(eyes_rect_t *rects, int count)
{
    /* A merge can make a rectangle reach one it did not touch before: start over until none
     * overlaps. With the handful of rectangles of a frame, this is a few comparisons. */
    bool merged = true;
    while (merged) {
        merged = false;
        for (int i = 0; i < count && !merged; i++) {
            for (int j = i + 1; j < count && !merged; j++) {
                if (overlap(&rects[i], &rects[j])) {
                    rects[i] = hull(&rects[i], &rects[j]);
                    rects[j] = rects[count - 1];
                    count--;
                    merged = true;
                }
            }
        }
    }
    return count;
}

bool frame_plan_overlap_any(const eyes_rect_t *a, int a_count, const eyes_rect_t *b, int b_count)
{
    for (int i = 0; i < a_count; i++) {
        for (int j = 0; j < b_count; j++) {
            if (overlap(&a[i], &b[j])) {
                return true;
            }
        }
    }
    return false;
}

int frame_plan_band_lines(int width, int lines_left, int max_pixels)
{
    int lines = width > 0 ? (max_pixels / width) & ~1 : lines_left;
    if (lines < 2) {
        lines = 2;
    }
    return lines < lines_left ? lines : lines_left;
}

frame_plan_span_t frame_plan_order(eyes_rect_t *rects, int count)
{
    frame_plan_span_t span = {0, -1, 0};
    /* A handful at the most, already nearly in order: each is slid up to its place. */
    for (int i = 0; i < count; i++) {
        const eyes_rect_t rect = rects[i];
        int at = i;
        for (; at > 0 && (rects[at - 1].y > rect.y ||
                          (rects[at - 1].y == rect.y && rects[at - 1].x > rect.x));
             at--) {
            rects[at] = rects[at - 1];
        }
        rects[at] = rect;
        const int last = rect.y + rect.h - 1;
        span.top = (i == 0 || rect.y < span.top) ? rect.y : span.top;
        span.bottom = (i == 0 || last > span.bottom) ? last : span.bottom;
        span.pixels += rect.w * rect.h;
    }
    return span;
}

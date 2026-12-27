/* sources: components/display_out/src components/eyes_core/src components/texts/src */
/* What a frame sends to the panel: the pixel of each coverage, rectangles that are not sent
 * twice, bands that fill a transfer without overflowing it. */
#include "display_out/frame_plan.h"

#include <math.h>

#include "test.h"

static uint16_t s_palette[FRAME_PLAN_PALETTE_SIZE];

/* A panel pixel back in the order a program reads: red in the high bits. */
static unsigned in_reading_order(uint16_t panel_pixel)
{
    return (unsigned)((panel_pixel >> 8) | ((panel_pixel & 0xFFu) << 8));
}

static unsigned red(uint16_t panel_pixel)
{
    return in_reading_order(panel_pixel) >> 11;
}

static unsigned green(uint16_t panel_pixel)
{
    return (in_reading_order(panel_pixel) >> 5) & 0x3Fu;
}

static unsigned blue(uint16_t panel_pixel)
{
    return in_reading_order(panel_pixel) & 0x1Fu;
}

static const frame_plan_ink_t k_bluish = {0.80f, 0.87f, 1.0f};

static void black_stays_black_and_full_is_white(void)
{
    frame_plan_build_palette(s_palette, 2.2f, FRAME_PLAN_WHITE);
    CHECK(s_palette[0] == 0x0000);
    CHECK(s_palette[255] == 0xFFFF);
}

static void more_coverage_is_never_darker(void)
{
    const frame_plan_ink_t inks[] = {FRAME_PLAN_WHITE, k_bluish};
    for (unsigned k = 0; k < sizeof(inks) / sizeof(inks[0]); k++) {
        frame_plan_build_palette(s_palette, 2.2f, inks[k]);
        int darker = 0;
        for (int value = 1; value < FRAME_PLAN_PALETTE_SIZE; value++) {
            darker += red(s_palette[value]) < red(s_palette[value - 1]) ? 1 : 0;
            darker += green(s_palette[value]) < green(s_palette[value - 1]) ? 1 : 0;
            darker += blue(s_palette[value]) < blue(s_palette[value - 1]) ? 1 : 0;
        }
        CHECK(darker == 0);
    }
}

/* The face's ink colours what is lit, as much at every coverage: black stays black, full
 * coverage is the ink, and half the light is half the light in each colour. */
static void the_ink_colours_what_is_lit_and_leaves_black_black(void)
{
    frame_plan_build_palette(s_palette, 2.2f, k_bluish);
    CHECK(s_palette[0] == 0x0000);
    CHECK(red(s_palette[255]) == 25);   /* 0.80 of 31 */
    CHECK(blue(s_palette[255]) == 31);
    const unsigned g = 27;              /* 0.87 of 31, its top bit repeated at the bottom */
    CHECK(green(s_palette[255]) == ((g << 1) | (g >> 4)));
    /* Gamma 2.2: half the light is 73 % of the code in each colour. */
    CHECK(red(s_palette[128]) >= 17 && red(s_palette[128]) <= 19);
    CHECK(blue(s_palette[128]) >= 22 && blue(s_palette[128]) <= 24);
    /* The white ink is the panel's white, exactly. */
    frame_plan_build_palette(s_palette, 2.2f, FRAME_PLAN_WHITE);
    CHECK(s_palette[255] == 0xFFFF);
}

/* An ink outside its range is brought into it; a colour that is no number is the panel's
 * full. */
static void an_ink_out_of_its_range_is_brought_into_it(void)
{
    const frame_plan_ink_t odd = {2.0f, -1.0f, NAN};
    frame_plan_build_palette(s_palette, 2.2f, odd);
    CHECK(red(s_palette[255]) == 31);
    CHECK(green(s_palette[255]) == 0);
    CHECK(blue(s_palette[255]) == 31);
    CHECK(s_palette[0] == 0x0000);
}

static void a_grey_has_no_tint(void)
{
    frame_plan_build_palette(s_palette, 2.2f, FRAME_PLAN_WHITE);
    int tinted = 0;
    for (int value = 0; value < FRAME_PLAN_PALETTE_SIZE; value++) {
        const unsigned level = red(s_palette[value]);
        /* Green has one more bit: the same level, its top bit repeated at the bottom. */
        if (blue(s_palette[value]) != level || green(s_palette[value]) != ((level << 1) | (level >> 4))) {
            tinted++;
        }
    }
    CHECK(tinted == 0);
}

static void half_the_light_is_more_than_half_the_code(void)
{
    /* Gamma 2.2: half the light is 73 % of the code, 23 of 31. A panel fed half the code would
     * emit a fifth of the light, and every edge would look thinner than it is. */
    frame_plan_build_palette(s_palette, 2.2f, FRAME_PLAN_WHITE);
    CHECK(red(s_palette[128]) >= 22 && red(s_palette[128]) <= 24);
    /* With a gamma of one, the code is the coverage. */
    frame_plan_build_palette(s_palette, 1.0f, FRAME_PLAN_WHITE);
    CHECK(red(s_palette[128]) >= 15 && red(s_palette[128]) <= 16);
}

static void pixels_are_stored_high_byte_first(void)
{
    frame_plan_build_palette(s_palette, 1.0f, FRAME_PLAN_WHITE);
    /* Coverage 132 with a gamma of one is level 16: red 16, green 33, blue 16 = 0x8430, which
     * the panel must receive as 0x84 then 0x30: on this little-endian machine, 0x3084. */
    CHECK(red(s_palette[132]) == 16);
    const uint8_t *bytes = (const uint8_t *)&s_palette[132];
    CHECK(bytes[0] == 0x84 && bytes[1] == 0x30);
}

static void overlapping_rectangles_become_one(void)
{
    eyes_rect_t rects[3] = {{10, 10, 40, 40}, {30, 20, 40, 60}, {200, 200, 20, 20}};
    const int count = frame_plan_merge(rects, 3);
    CHECK(count == 2);
    int merged = -1;
    for (int i = 0; i < count; i++) {
        merged = rects[i].x == 10 ? i : merged;
    }
    CHECK(merged >= 0);
    if (merged >= 0) {
        CHECK(rects[merged].y == 10 && rects[merged].w == 60 && rects[merged].h == 70);
    }
}

static void a_chain_of_overlaps_becomes_one(void)
{
    /* The first and the last only meet through the middle one. */
    eyes_rect_t rects[3] = {{0, 0, 20, 20}, {30, 0, 20, 20}, {10, 10, 30, 4}};
    const int count = frame_plan_merge(rects, 3);
    CHECK(count == 1);
    CHECK(rects[0].x == 0 && rects[0].y == 0 && rects[0].w == 50 && rects[0].h == 20);
}

static void rectangles_that_only_touch_stay_apart(void)
{
    eyes_rect_t rects[2] = {{0, 0, 20, 20}, {20, 0, 20, 20}};
    CHECK(frame_plan_merge(rects, 2) == 2);
    eyes_rect_t alone[1] = {{4, 4, 8, 8}};
    CHECK(frame_plan_merge(alone, 1) == 1);
    CHECK(frame_plan_merge(alone, 0) == 0);
}

static void rectangles_of_two_lists_that_share_a_pixel_overlap(void)
{
    /* What tells that a layer is sent over an eye whose change waits (present.h). */
    const eyes_rect_t eyes[2] = {{10, 10, 40, 40}, {100, 10, 40, 40}};
    const eyes_rect_t apart[1] = {{60, 10, 20, 20}};
    const eyes_rect_t touching[1] = {{50, 10, 20, 20}}; /* starts where the first eye ends */
    const eyes_rect_t over[2] = {{300, 300, 10, 10}, {130, 40, 30, 30}};
    CHECK(!frame_plan_overlap_any(eyes, 2, apart, 1));
    CHECK(!frame_plan_overlap_any(eyes, 2, touching, 1));
    CHECK(frame_plan_overlap_any(eyes, 2, over, 2));
    CHECK(frame_plan_overlap_any(over, 2, eyes, 2));
    CHECK(!frame_plan_overlap_any(eyes, 0, over, 2));
    CHECK(!frame_plan_overlap_any(eyes, 2, over, 0));
}

static void no_pixel_is_sent_twice_and_none_is_forgotten(void)
{
    /* Random rectangles on a small screen: after merging, every pixel that was in one is in
     * exactly one. */
    enum { SIDE = 64 };
    static uint8_t before[SIDE * SIDE];
    static uint8_t after[SIDE * SIDE];
    uint32_t rng = 0x1234ABCDu;
    int wrong = 0;
    for (int round = 0; round < 300; round++) {
        eyes_rect_t rects[5];
        for (int i = 0; i < SIDE * SIDE; i++) {
            before[i] = 0;
            after[i] = 0;
        }
        for (int r = 0; r < 5; r++) {
            rng ^= rng << 13;
            rng ^= rng >> 17;
            rng ^= rng << 5;
            const int x = (int)(rng % 24u) * 2;
            const int y = (int)((rng >> 8) % 24u) * 2;
            const int w = 2 + (int)((rng >> 16) % 8u) * 2;
            const int h = 2 + (int)((rng >> 24) % 8u) * 2;
            rects[r] = (eyes_rect_t){(int16_t)x, (int16_t)y, (int16_t)w, (int16_t)h};
            for (int yy = y; yy < y + h; yy++) {
                for (int xx = x; xx < x + w; xx++) {
                    before[yy * SIDE + xx] = 1;
                }
            }
        }
        const int count = frame_plan_merge(rects, 5);
        for (int r = 0; r < count; r++) {
            wrong += (rects[r].x % 2) != 0 || (rects[r].w % 2) != 0 ? 1 : 0;
            for (int yy = rects[r].y; yy < rects[r].y + rects[r].h; yy++) {
                for (int xx = rects[r].x; xx < rects[r].x + rects[r].w; xx++) {
                    after[yy * SIDE + xx]++;
                }
            }
        }
        for (int i = 0; i < SIDE * SIDE; i++) {
            wrong += after[i] > 1 ? 1 : 0;               /* sent twice */
            wrong += before[i] != 0 && after[i] == 0 ? 1 : 0; /* forgotten */
        }
    }
    CHECK(wrong == 0);
}

static void coverage_becomes_pixels_whatever_its_length_and_place(void)
{
    /* Coverage as a face gives it: long runs of black and of white, short edges in between. */
    enum { LENGTH = 1021 };
    static uint32_t coverage_words[LENGTH / 4 + 4]; /* words: a start aligned as the device's is */
    static uint32_t pixel_words[LENGTH / 2 + 8];
    uint8_t *coverage = (uint8_t *)coverage_words;
    uint16_t *pixels = (uint16_t *)pixel_words;
    frame_plan_build_palette(s_palette, 2.2f, FRAME_PLAN_WHITE);
    uint32_t rng = 0xC0FFEE01u;
    int i = 0;
    while (i < LENGTH + 8) {
        rng ^= rng << 13;
        rng ^= rng >> 17;
        rng ^= rng << 5;
        const int run = 1 + (int)(rng % 23u);
        const uint32_t kind = (rng >> 8) % 4u;
        for (int k = 0; k < run && i < LENGTH + 8; k++, i++) {
            coverage[i] = kind == 0 ? 0u : (kind == 1 ? 255u : (uint8_t)(rng >> (8 + k % 16)));
        }
    }
    int wrong = 0;
    int spilled = 0;
    const int lengths[] = {0, 1, 2, 3, 4, 5, 7, 8, 64, 333, LENGTH};
    for (unsigned l = 0; l < sizeof(lengths) / sizeof(lengths[0]); l++) {
        for (int start = 0; start < 4; start++) {
            const int count = lengths[l];
            if (start + count > LENGTH) {
                continue;
            }
            for (int k = 0; k < LENGTH + 8; k++) {
                pixels[k] = 0xABCD;
            }
            frame_plan_convert(coverage + start, pixels + start, count, s_palette);
            for (int k = 0; k < count; k++) {
                wrong += pixels[start + k] != s_palette[coverage[start + k]] ? 1 : 0;
            }
            spilled += start > 0 && pixels[start - 1] != 0xABCD ? 1 : 0;
            spilled += pixels[start + count] != 0xABCD ? 1 : 0;
        }
    }
    CHECK(wrong == 0);
    CHECK(spilled == 0);
}

static void a_band_fills_a_transfer_without_overflowing_it(void)
{
    const int budget = 368 * 16;
    CHECK(frame_plan_band_lines(368, 448, budget) == 16);
    CHECK(frame_plan_band_lines(120, 160, budget) == 48); /* 49 would fit: bands are even */
    CHECK(frame_plan_band_lines(120, 20, budget) == 20);  /* what is left of the rectangle */
    CHECK(frame_plan_band_lines(2, 448, budget) == 448);
    int overflow = 0;
    int odd = 0;
    for (int width = 2; width <= 368; width += 2) {
        for (int left = 2; left <= 448; left += 2) {
            const int lines = frame_plan_band_lines(width, left, budget);
            overflow += lines * width > budget || lines > left || lines < 2 ? 1 : 0;
            odd += (lines % 2) != 0 ? 1 : 0;
        }
    }
    CHECK(overflow == 0);
    CHECK(odd == 0);
}

/* The scan comes back from the top: what it meets first is sent first. */
static void rectangles_go_in_the_order_the_scan_meets_them(void)
{
    eyes_rect_t rects[] = {
        {200, 130, 150, 200}, /* the right eye */
        {10, 400, 80, 30},    /* a notice, under the face */
        {20, 130, 152, 198},  /* the left eye, on the same row */
        {300, 20, 40, 16},    /* the dot, above */
    };
    const frame_plan_span_t span = frame_plan_order(rects, 4);
    CHECK(rects[0].x == 300 && rects[0].y == 20 && rects[0].w == 40 && rects[0].h == 16);
    CHECK(rects[1].x == 20 && rects[1].y == 130 && rects[1].w == 152 && rects[1].h == 198);
    CHECK(rects[2].x == 200 && rects[2].y == 130 && rects[2].w == 150 && rects[2].h == 200);
    CHECK(rects[3].x == 10 && rects[3].y == 400 && rects[3].w == 80 && rects[3].h == 30);
    CHECK(span.top == 20);
    CHECK(span.bottom == 429);
    CHECK(span.pixels == 150 * 200 + 80 * 30 + 152 * 198 + 40 * 16);
}

/* The lowest row is the lowest of any, not the last one's: a tall rectangle that starts higher
 * may end lower. */
static void the_rows_spanned_are_those_of_all_the_rectangles(void)
{
    eyes_rect_t rects[] = {{0, 100, 10, 300}, {50, 200, 10, 20}};
    const frame_plan_span_t span = frame_plan_order(rects, 2);
    CHECK(span.top == 100);
    CHECK(span.bottom == 399);
    CHECK(rects[0].y == 100 && rects[1].y == 200);
    /* One rectangle is its own span, left as it is; none spans nothing. */
    eyes_rect_t one[] = {{7, 9, 30, 12}};
    const frame_plan_span_t alone = frame_plan_order(one, 1);
    CHECK(alone.top == 9 && alone.bottom == 20 && alone.pixels == 360);
    CHECK(one[0].x == 7 && one[0].y == 9 && one[0].w == 30 && one[0].h == 12);
    const frame_plan_span_t none = frame_plan_order(one, 0);
    CHECK(none.bottom < none.top && none.pixels == 0);
    CHECK(one[0].x == 7);
}

int main(void)
{
    RUN(black_stays_black_and_full_is_white);
    RUN(more_coverage_is_never_darker);
    RUN(the_ink_colours_what_is_lit_and_leaves_black_black);
    RUN(an_ink_out_of_its_range_is_brought_into_it);
    RUN(a_grey_has_no_tint);
    RUN(half_the_light_is_more_than_half_the_code);
    RUN(pixels_are_stored_high_byte_first);
    RUN(overlapping_rectangles_become_one);
    RUN(a_chain_of_overlaps_becomes_one);
    RUN(rectangles_that_only_touch_stay_apart);
    RUN(rectangles_of_two_lists_that_share_a_pixel_overlap);
    RUN(no_pixel_is_sent_twice_and_none_is_forgotten);
    RUN(coverage_becomes_pixels_whatever_its_length_and_place);
    RUN(a_band_fills_a_transfer_without_overflowing_it);
    RUN(rectangles_go_in_the_order_the_scan_meets_them);
    RUN(the_rows_spanned_are_those_of_all_the_rectangles);
    return test_summary("test_frame_plan");
}

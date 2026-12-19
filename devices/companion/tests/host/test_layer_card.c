/* sources: components/display_out/src components/eyes_core/src components/texts/src */
/* The status card: through dark and back, its rows laid out and whole on the screen. */
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "constants.h"
#include "display_out/layer_card.h"
#include "test.h"
#include "texts/texts.h"

#define W 368
#define H 448
#define FRAME_MS (1000.0f / 60.0f)

static layer_card_t s_card;
static uint8_t s_cover[W * H];

static void start(void)
{
    layer_card_config_t cfg;
    layer_card_config_default(&cfg);
    layer_card_init(&s_card, &cfg, &text_font_small, W, H);
}

static void row(layer_card_row_t *r, const char *label, const char *value)
{
    snprintf(r->label, sizeof(r->label), "%s", label);
    snprintf(r->value, sizeof(r->value), "%s", value);
}

/* The card's rows in a language, with values as long as they will be. */
static int rows_of(texts_language_t language, layer_card_row_t rows[5])
{
    row(&rows[0], texts_get(TEXT_CARD_WIFI, language), texts_get(TEXT_NOT_YET, language));
    row(&rows[1], texts_get(TEXT_CARD_LIA, language), texts_get(TEXT_NOT_YET, language));
    row(&rows[2], texts_get(TEXT_CARD_SESSION, language), texts_get(TEXT_NOT_YET, language));
    char power[LAYER_CARD_MAX_BYTES];
    snprintf(power, sizeof(power), "%s 100 %%", texts_get(TEXT_POWER_BATTERY, language));
    row(&rows[3], texts_get(TEXT_CARD_POWER, language), power);
    row(&rows[4], texts_get(TEXT_CARD_VERSION, language), "0.1.0");
    return 5;
}

static void draw_all(void)
{
    memset(s_cover, 0, sizeof(s_cover));
    const eyes_rect_t all = {0, 0, W, H};
    layer_card_draw(&s_card, &all, s_cover, W);
}

static int lit_pixels(void)
{
    int lit = 0;
    for (int i = 0; i < W * H; i++) {
        lit += s_cover[i] != 0 ? 1 : 0;
    }
    return lit;
}

/* Up to the card being shown: dark asked, then given. */
static void bring_it_on(const layer_card_row_t *rows, int count)
{
    layer_card_show(&s_card, rows, count, NULL);
    layer_card_update(&s_card, FRAME_MS, true);
    layer_card_presented(&s_card);
}

static bool whole_on_screen(int x, int y, float radius)
{
    if (x < 0 || y < 0 || x >= W || y >= H) {
        return false;
    }
    const float cx = x + 0.5f < radius            ? radius
                     : x + 0.5f > (float)W - radius ? (float)W - radius
                                                    : -1.0f;
    const float cy = y + 0.5f < radius            ? radius
                     : y + 0.5f > (float)H - radius ? (float)H - radius
                                                    : -1.0f;
    if (cx < 0.0f || cy < 0.0f) {
        return true;
    }
    const float far_x = fmaxf(fabsf((float)x - cx), fabsf((float)(x + 1) - cx));
    const float far_y = fmaxf(fabsf((float)y - cy), fabsf((float)(y + 1) - cy));
    return far_x * far_x + far_y * far_y <= radius * radius;
}

static void there_is_no_card_until_one_is_shown(void)
{
    start();
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_OFF);
    CHECK(!layer_card_wants_dark(&s_card));
    CHECK(!layer_card_hides_face(&s_card));
    CHECK(!layer_card_redraw_all(&s_card));
    eyes_rect_t rects[2];
    CHECK(layer_card_dirty(&s_card, rects) == 0);
    draw_all();
    CHECK(lit_pixels() == 0);
    layer_card_show(&s_card, NULL, 0, NULL); /* nothing to show: nothing happens */
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_OFF);
}

static void it_comes_through_dark_and_goes_the_same_way(void)
{
    start();
    layer_card_row_t rows[5];
    const int count = rows_of(TEXTS_FR, rows);
    layer_card_show(&s_card, rows, count, NULL);
    /* The panel dims; the face is still there. */
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_DARKENING);
    CHECK(layer_card_wants_dark(&s_card) && !layer_card_hides_face(&s_card));
    for (int i = 0; i < 3; i++) {
        layer_card_update(&s_card, FRAME_MS, false);
    }
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_DARKENING);
    CHECK(!layer_card_redraw_all(&s_card));
    /* Dark: the card replaces the face, the whole screen at once, and the panel comes back. */
    layer_card_update(&s_card, FRAME_MS, true);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON);
    CHECK(layer_card_hides_face(&s_card) && !layer_card_wants_dark(&s_card));
    CHECK(layer_card_redraw_all(&s_card));
    draw_all();
    CHECK(lit_pixels() > 200);
    layer_card_presented(&s_card);
    CHECK(!layer_card_redraw_all(&s_card));
    /* It stays its time, the panel lit. */
    float shown_ms = 0.0f;
    while (layer_card_phase(&s_card) == LAYER_CARD_ON && shown_ms < 60000.0f) {
        layer_card_update(&s_card, FRAME_MS, false);
        shown_ms += FRAME_MS;
        eyes_rect_t rects[2];
        CHECK(layer_card_dirty(&s_card, rects) == 0); /* still: nothing to send */
        layer_card_presented(&s_card);
    }
    CHECK_NEAR(shown_ms, DISPLAY_CARD_HOLD_MS, FRAME_MS + 1.0f);
    /* Then it leaves through dark, and the face comes back with the whole screen. */
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_LEAVING);
    CHECK(layer_card_wants_dark(&s_card) && layer_card_hides_face(&s_card));
    layer_card_update(&s_card, FRAME_MS, true);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_OFF);
    CHECK(!layer_card_hides_face(&s_card) && !layer_card_wants_dark(&s_card));
    CHECK(layer_card_redraw_all(&s_card));
    layer_card_presented(&s_card);
    CHECK(!layer_card_redraw_all(&s_card));
    draw_all();
    CHECK(lit_pixels() == 0);
}

static void it_never_waits_for_dark_for_ever(void)
{
    start();
    layer_card_row_t rows[5];
    layer_card_show(&s_card, rows, rows_of(TEXTS_EN, rows), NULL);
    float waited = 0.0f;
    while (layer_card_phase(&s_card) == LAYER_CARD_DARKENING && waited < 10000.0f) {
        layer_card_update(&s_card, FRAME_MS, false);
        waited += FRAME_MS;
    }
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON);
    CHECK(waited <= DISPLAY_CARD_DARK_WAIT_MS + FRAME_MS + 1.0f);
    layer_card_update(&s_card, DISPLAY_CARD_HOLD_MS + 1.0f, false);
    waited = 0.0f;
    while (layer_card_phase(&s_card) == LAYER_CARD_LEAVING && waited < 10000.0f) {
        layer_card_update(&s_card, FRAME_MS, false);
        waited += FRAME_MS;
    }
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_OFF);
    CHECK(waited <= DISPLAY_CARD_DARK_WAIT_MS + FRAME_MS + 1.0f);
}

static void shown_again_it_stays_longer_with_its_new_rows(void)
{
    start();
    layer_card_row_t rows[5];
    const int count = rows_of(TEXTS_FR, rows);
    bring_it_on(rows, count);
    layer_card_update(&s_card, DISPLAY_CARD_HOLD_MS - 1000.0f, false);
    snprintf(rows[4].value, sizeof(rows[4].value), "0.2.0");
    layer_card_show(&s_card, rows, count, NULL);
    eyes_rect_t rects[2];
    CHECK(layer_card_dirty(&s_card, rects) == 1); /* its new rows are sent */
    const eyes_rect_t rect = rects[0];
    draw_all();
    bool inside = true;
    for (int y = 0; y < H; y++) {
        for (int x = 0; x < W; x++) {
            inside = inside && (s_cover[y * W + x] == 0 ||
                                (x >= rect.x && x < rect.x + rect.w && y >= rect.y &&
                                 y < rect.y + rect.h));
        }
    }
    CHECK(inside);
    CHECK(rect.x % 2 == 0 && rect.y % 2 == 0 && rect.w % 2 == 0 && rect.h % 2 == 0);
    layer_card_presented(&s_card);
    layer_card_update(&s_card, DISPLAY_CARD_HOLD_MS - 100.0f, false);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON); /* its time started again */
    /* While it leaves, shown again: it comes back, the panel lit again. */
    layer_card_update(&s_card, 200.0f, false);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_LEAVING);
    layer_card_show(&s_card, rows, count, NULL);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON);
    CHECK(!layer_card_wants_dark(&s_card));
}

static void its_rows_are_whole_on_the_screen_in_every_language(void)
{
    int outside = 0;
    int crossing = 0;
    int unaligned = 0;
    for (int language = 0; language < TEXTS_LANGUAGE_COUNT; language++) {
        start();
        layer_card_row_t rows[5];
        const int count = rows_of((texts_language_t)language, rows);
        bring_it_on(rows, count);
        draw_all();
        for (int y = 0; y < H; y++) {
            for (int x = 0; x < W; x++) {
                if (s_cover[y * W + x] != 0) {
                    outside += whole_on_screen(x, y, DISPLAY_SAFE_CORNER_RADIUS_PX) &&
                                       x >= DISPLAY_CARD_MARGIN_PX - 2 &&
                                       x < W - DISPLAY_CARD_MARGIN_PX + 2
                                   ? 0
                                   : 1;
                }
            }
        }
        /* Each row's label ends before its value starts, and labels end together. */
        for (int r = 0; r < count; r++) {
            const int baseline = s_card.first_baseline + r * DISPLAY_CARD_ROW_PX;
            const eyes_rect_t label = text_ink(&text_font_small, s_card.rows[r].label,
                                               s_card.label_x[r], baseline);
            const eyes_rect_t value = text_ink(&text_font_small, s_card.rows[r].value,
                                               s_card.value_x, baseline);
            crossing += label.w > 0 && value.w > 0 && label.x + label.w >= value.x ? 1 : 0;
            const int label_end = s_card.label_x[r] + text_width(&text_font_small,
                                                                 s_card.rows[r].label);
            const int first_end = s_card.label_x[0] + text_width(&text_font_small,
                                                                 s_card.rows[0].label);
            unaligned += label_end != first_end ? 1 : 0;
        }
    }
    CHECK(outside == 0);
    CHECK(crossing == 0);
    CHECK(unaligned == 0);
}

static void it_is_centred_and_its_labels_are_dimmer(void)
{
    start();
    layer_card_row_t rows[5];
    bring_it_on(rows, rows_of(TEXTS_FR, rows));
    draw_all();
    int left = W;
    int right = -1;
    int top = H;
    int bottom = -1;
    int brightest_label = 0;
    int brightest_value = 0;
    for (int y = 0; y < H; y++) {
        for (int x = 0; x < W; x++) {
            const int v = s_cover[y * W + x];
            if (v == 0) {
                continue;
            }
            left = x < left ? x : left;
            right = x > right ? x : right;
            top = y < top ? y : top;
            bottom = y > bottom ? y : bottom;
            if (x < s_card.value_x) {
                brightest_label = v > brightest_label ? v : brightest_label;
            } else {
                brightest_value = v > brightest_value ? v : brightest_value;
            }
        }
    }
    printf("     card from (%d, %d) to (%d, %d)\n", left, top, right, bottom);
    CHECK(abs(left - (W - 1 - right)) <= 24);  /* centred, give or take its ragged right */
    CHECK(abs(top - (H - 1 - bottom)) <= 12);
    CHECK(brightest_value == 255);
    CHECK(brightest_label <= DISPLAY_CARD_LABEL_LIGHT && brightest_label > 0);
}

static void a_row_too_wide_is_cut_and_at_most_its_rows_are_kept(void)
{
    start();
    layer_card_row_t rows[LAYER_CARD_MAX_ROWS + 3];
    for (int r = 0; r < LAYER_CARD_MAX_ROWS + 3; r++) {
        row(&rows[r], "Label", "WWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWW");
    }
    row(&rows[0], "A label far too long to share its line with any value at all", "v");
    bring_it_on(rows, LAYER_CARD_MAX_ROWS + 3);
    CHECK(s_card.count == LAYER_CARD_MAX_ROWS);
    int too_wide = 0;
    int cut = 0;
    for (int r = 0; r < s_card.count; r++) {
        const int end = s_card.value_x + text_width(&text_font_small, s_card.rows[r].value);
        too_wide += end > W - DISPLAY_CARD_MARGIN_PX ? 1 : 0;
        too_wide += s_card.label_x[r] < DISPLAY_CARD_MARGIN_PX ? 1 : 0;
        cut += strstr(s_card.rows[r].value, "\xE2\x80\xA6") != NULL ? 1 : 0;
    }
    CHECK(too_wide == 0);
    CHECK(cut == LAYER_CARD_MAX_ROWS - 1); /* every long value, not the short one */
    CHECK(strstr(s_card.rows[0].label, "\xE2\x80\xA6") != NULL);
    draw_all();
    int outside = 0;
    for (int y = 0; y < H; y++) {
        for (int x = 0; x < W; x++) {
            outside += s_cover[y * W + x] != 0 && !whole_on_screen(x, y, DISPLAY_SAFE_CORNER_RADIUS_PX)
                           ? 1
                           : 0;
        }
    }
    CHECK(outside == 0);
}

static void a_long_life_of_cards_never_sticks(void)
{
    start();
    layer_card_row_t rows[5];
    const int count = rows_of(TEXTS_DE, rows);
    uint32_t draw = 7u;
    float since_show = 1e9f;
    long stuck = 0;
    long dark_unasked = 0;
    for (long step = 0; step < 300000; step++) {
        draw = draw * 1664525u + 1013904223u;
        if ((draw >> 24) < 1) {
            layer_card_show(&s_card, rows, count, NULL);
            since_show = 0.0f;
        }
        const bool dark = ((draw >> 12) & 3u) == 0u && layer_card_wants_dark(&s_card);
        layer_card_update(&s_card, FRAME_MS, dark);
        since_show += FRAME_MS;
        layer_card_presented(&s_card);
        const float longest = 2.0f * DISPLAY_CARD_DARK_WAIT_MS + DISPLAY_CARD_HOLD_MS + 100.0f;
        stuck += layer_card_phase(&s_card) != LAYER_CARD_OFF && since_show > longest ? 1 : 0;
        dark_unasked += layer_card_phase(&s_card) == LAYER_CARD_OFF &&
                                (layer_card_wants_dark(&s_card) || layer_card_hides_face(&s_card))
                            ? 1
                            : 0;
    }
    CHECK(stuck == 0);
    CHECK(dark_unasked == 0);
}

/* --- The volume bar ------------------------------------------------------------------------ */

static layer_card_volume_t volume_of(int value, texts_language_t language)
{
    layer_card_volume_t volume = {.value = value};
    snprintf(volume.label, sizeof(volume.label), "%s", texts_get(TEXT_CARD_VOLUME, language));
    snprintf(volume.pattern, sizeof(volume.pattern), "%s",
             texts_get(TEXT_VOLUME_VALUE, language));
    return volume;
}

static void bring_it_on_with_volume(int value, texts_language_t language)
{
    start();
    layer_card_row_t rows[5];
    const int count = rows_of(language, rows);
    const layer_card_volume_t volume = volume_of(value, language);
    layer_card_show(&s_card, rows, count, &volume);
    layer_card_update(&s_card, FRAME_MS, true);
    layer_card_presented(&s_card);
}

static float track_at(float share)
{
    return (float)s_card.track_x0 + share * (float)(s_card.track_x1 - s_card.track_x0);
}

/* The bar's length: a finger that goes this far sideways goes through the whole range. */
static float span(void)
{
    return (float)(s_card.track_x1 - s_card.track_x0);
}

/* A touch that does not move, and off again; the volume it left, or -1 when none was taken. */
static int tap(float x, float y)
{
    layer_card_finger(&s_card, true, x, y);
    layer_card_finger(&s_card, false, x, y);
    int volume = -1;
    return layer_card_take_volume(&s_card, &volume) ? volume : -1;
}

/* A finger down at (x, y), slid sideways by `share` of the bar's length in small moves, drifting
 * up and down as a finger does, and lifted; the volume it left, or -1 when none was taken. */
static int slide(float x, float y, float share)
{
    layer_card_finger(&s_card, true, x, y);
    const int moves = 16;
    for (int i = 1; i <= moves; i++) {
        layer_card_finger(&s_card, true, x + share * span() * (float)i / (float)moves,
                          y + (float)(i % 3) * 5.0f);
    }
    layer_card_finger(&s_card, false, x + share * span(), y);
    int volume = -1;
    return layer_card_take_volume(&s_card, &volume) ? volume : -1;
}

static void the_volume_bar_sits_under_the_rows_whole_on_the_screen(void)
{
    int outside = 0;
    int above = 0;
    int unlit = 0;
    for (int language = 0; language < TEXTS_LANGUAGE_COUNT; language++) {
        bring_it_on_with_volume(60, (texts_language_t)language);
        draw_all();
        for (int y = 0; y < H; y++) {
            for (int x = 0; x < W; x++) {
                outside += s_cover[y * W + x] != 0 &&
                                   !whole_on_screen(x, y, DISPLAY_SAFE_CORNER_RADIUS_PX)
                               ? 1
                               : 0;
            }
        }
        const int last_row = s_card.first_baseline + (s_card.count - 1) * DISPLAY_CARD_ROW_PX;
        above += s_card.track_y - DISPLAY_CARD_KNOB_PX <= last_row + text_font_small.descent ? 1
                                                                                             : 0;
        /* Filled up to its value, dim beyond, the knob at its value. */
        const int y = s_card.track_y;
        unlit += s_cover[y * W + s_card.track_x0 + 3] != 255 ? 1 : 0;
        unlit += s_cover[y * W + s_card.track_x1 - 3] != DISPLAY_CARD_TRACK_LIGHT ? 1 : 0;
        unlit += s_cover[(y - DISPLAY_CARD_KNOB_PX + 3) * W + (int)track_at(0.6f)] != 255 ? 1 : 0;
    }
    CHECK(outside == 0);
    CHECK(above == 0);
    CHECK(unlit == 0);
}

/* The bar is not aimed at: a finger put anywhere on the card, on the bar far from its knob too,
 * changes nothing until it moves. */
static void a_touch_that_does_not_move_changes_nothing(void)
{
    bring_it_on_with_volume(60, TEXTS_FR);
    const float y = (float)s_card.track_y;
    CHECK(tap(track_at(0.0f), y) == -1);
    CHECK(tap(track_at(1.0f), y) == -1);
    CHECK(tap(180.0f, (float)s_card.first_baseline) == -1);
    CHECK(tap(20.0f, (float)(H - 10)) == -1);
    CHECK(s_card.volume == 60);
}

/* On the bar, on the rows, at the bottom of the screen: how far the finger goes sideways is all
 * that counts, the bar's length being the whole range. */
static void a_slide_anywhere_moves_the_volume_by_steps(void)
{
    bring_it_on_with_volume(60, TEXTS_FR);
    CHECK(slide(track_at(0.6f), (float)s_card.track_y, 0.20f) == 80);
    CHECK(slide(40.0f, (float)s_card.first_baseline, -0.30f) == 50);
    CHECK(slide(300.0f, (float)(H - 6), -0.10f) == 40);
    /* By steps, the nearest: two points more are no change to take, three are a step. Each
     * touch starts from the volume there is, not from where the last slide stopped between two
     * steps: two points, then one, are not three. */
    CHECK(slide(100.0f, 200.0f, 0.02f) == -1);
    CHECK(slide(100.0f, 200.0f, 0.01f) == -1);
    CHECK(s_card.volume == 40);
    CHECK(slide(100.0f, 200.0f, 0.03f) == 45);
    CHECK(slide(100.0f, 200.0f, -0.03f) == 40);
    CHECK(s_card.volume == 40);
}

static void a_slide_is_followed_and_taken_once_the_finger_lifts(void)
{
    bring_it_on_with_volume(0, TEXTS_EN);
    const float from = 30.0f;
    const float y = 60.0f; /* on the rows, far above the bar */
    layer_card_finger(&s_card, true, from, y);
    int previous = 0;
    int backwards = 0;
    int volume = -1;
    int taken_early = 0;
    for (int i = 1; i <= 40; i++) {
        /* Drifting up and down as a finger does, then far down the screen. */
        const float wobble = (float)(i % 5) * 7.0f + (i > 30 ? 200.0f : 0.0f);
        layer_card_finger(&s_card, true, from + span() * (float)i / 40.0f, y + wobble);
        backwards += s_card.volume < previous ? 1 : 0;
        previous = s_card.volume;
        taken_early += layer_card_take_volume(&s_card, &volume) ? 1 : 0;
    }
    CHECK(backwards == 0);
    CHECK(taken_early == 0); /* not while the finger is on it */
    CHECK(s_card.volume == 100);
    /* Back by half the bar's length: half the range. */
    layer_card_finger(&s_card, true, from + 0.5f * span(), y);
    CHECK(s_card.volume == 50);
    layer_card_finger(&s_card, false, from + 0.5f * span(), y);
    CHECK(layer_card_take_volume(&s_card, &volume) && volume == 50);
    CHECK(!layer_card_take_volume(&s_card, &volume)); /* once */
}

/* A finger that went on past an end owes nothing on its way back: the volume follows at once. */
static void past_an_end_the_way_back_counts_at_once(void)
{
    bring_it_on_with_volume(90, TEXTS_FR);
    const float x = 100.0f;
    layer_card_finger(&s_card, true, x, 100.0f);
    layer_card_finger(&s_card, true, x + 0.5f * span(), 100.0f); /* fifty more: the top */
    CHECK(s_card.volume == 100);
    layer_card_finger(&s_card, true, x + 0.4f * span(), 100.0f); /* ten back */
    CHECK(s_card.volume == 90);
    layer_card_finger(&s_card, true, x - 0.9f * span(), 100.0f); /* far down: the bottom */
    CHECK(s_card.volume == 0);
    layer_card_finger(&s_card, true, x - 0.8f * span(), 100.0f); /* ten up */
    CHECK(s_card.volume == 10);
    layer_card_finger(&s_card, false, x, 100.0f);
    int volume = -1;
    CHECK(layer_card_take_volume(&s_card, &volume) && volume == 10);
}

/* Moves smaller than a step add up: nothing of the way is lost between two steps. */
static void small_moves_add_up(void)
{
    bring_it_on_with_volume(0, TEXTS_FR);
    layer_card_finger(&s_card, true, 50.0f, 300.0f);
    const float half_a_point_px = span() / 200.0f;
    for (int i = 1; i <= 120; i++) {
        layer_card_finger(&s_card, true, 50.0f + half_a_point_px * (float)i, 300.0f);
    }
    CHECK(s_card.volume == 60);
    layer_card_finger(&s_card, false, 0.0f, 0.0f);
}

/* A reading that is no place moves nothing, and the slide goes on from the last place known. */
static void a_reading_that_is_no_place_moves_nothing(void)
{
    bring_it_on_with_volume(50, TEXTS_FR);
    layer_card_finger(&s_card, true, 100.0f, 100.0f);
    layer_card_finger(&s_card, true, NAN, 100.0f);
    layer_card_finger(&s_card, true, INFINITY, 100.0f);
    layer_card_finger(&s_card, true, -INFINITY, NAN);
    CHECK(s_card.volume == 50);
    layer_card_finger(&s_card, true, 100.0f + 0.2f * span(), 100.0f);
    CHECK(s_card.volume == 70);
    layer_card_finger(&s_card, false, 0.0f, 0.0f);
    /* A finger that lands nowhere known starts from the first place it is known to be. */
    layer_card_finger(&s_card, true, NAN, NAN);
    CHECK(s_card.volume == 70);
    layer_card_finger(&s_card, true, 200.0f, 100.0f);
    CHECK(s_card.volume == 70);
    layer_card_finger(&s_card, true, 200.0f - 0.2f * span(), 100.0f);
    CHECK(s_card.volume == 50);
    layer_card_finger(&s_card, false, 0.0f, 0.0f);
}

/* A card shown without its bar moves no volume, even after one that had it; a bar with no
 * length (bounds that leave it none) moves nothing either. */
static void no_bar_no_volume_to_move(void)
{
    bring_it_on_with_volume(50, TEXTS_FR);
    for (float t = 0.0f; t < DISPLAY_CARD_HOLD_MS + 2.0f * DISPLAY_CARD_DARK_WAIT_MS; t += FRAME_MS) {
        layer_card_update(&s_card, FRAME_MS, true);
    }
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_OFF);
    layer_card_row_t rows[5];
    const int count = rows_of(TEXTS_FR, rows);
    layer_card_show(&s_card, rows, count, NULL);
    layer_card_update(&s_card, FRAME_MS, true);
    layer_card_presented(&s_card);
    CHECK(slide(60.0f, 200.0f, 0.4f) == -1);
    CHECK(s_card.volume == 50);
    eyes_rect_t rects[2];
    CHECK(layer_card_dirty(&s_card, rects) == 0);

    const int no_length[] = {W / 2 - DISPLAY_CARD_KNOB_PX, W / 2, W};
    for (size_t i = 0; i < sizeof(no_length) / sizeof(no_length[0]); i++) {
        layer_card_config_t cfg;
        layer_card_config_default(&cfg);
        cfg.bar_margin_px = no_length[i];
        layer_card_init(&s_card, &cfg, &text_font_small, W, H);
        const layer_card_volume_t volume = volume_of(50, TEXTS_FR);
        layer_card_show(&s_card, rows, count, &volume);
        layer_card_update(&s_card, FRAME_MS, true);
        layer_card_presented(&s_card);
        CHECK(s_card.track_x1 <= s_card.track_x0);
        layer_card_finger(&s_card, true, 60.0f, 200.0f);
        layer_card_finger(&s_card, true, 160.0f, 200.0f);
        layer_card_finger(&s_card, true, 20.0f, 200.0f);
        CHECK(s_card.volume == 50);
        layer_card_finger(&s_card, false, 20.0f, 200.0f);
        int taken = -1;
        CHECK(!layer_card_take_volume(&s_card, &taken));
    }
}

/* A tap, come and gone between two frames, gives the card its whole time again. */
static void a_tap_gives_it_its_whole_time_again(void)
{
    bring_it_on_with_volume(40, TEXTS_FR);
    layer_card_update(&s_card, DISPLAY_CARD_HOLD_MS - 200.0f, false);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON);
    CHECK(tap(200.0f, 120.0f) == -1);
    layer_card_update(&s_card, DISPLAY_CARD_HOLD_MS - 100.0f, false);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON);
    layer_card_update(&s_card, 200.0f, false);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_LEAVING);
}

/* A finger anywhere on the card keeps it there: on its rows as on its bar. */
static void while_a_finger_is_on_the_card_it_stays(void)
{
    bring_it_on_with_volume(40, TEXTS_FR);
    const float y = (float)s_card.first_baseline;
    layer_card_finger(&s_card, true, 60.0f, y);
    for (float t = 0.0f; t < 2.0f * DISPLAY_CARD_HOLD_MS; t += FRAME_MS) {
        layer_card_update(&s_card, FRAME_MS, false);
    }
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON);
    layer_card_finger(&s_card, false, 60.0f, y);
    /* Lifted: its whole time again. */
    layer_card_update(&s_card, DISPLAY_CARD_HOLD_MS - 100.0f, false);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON);
    layer_card_update(&s_card, 200.0f, false);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_LEAVING);
    /* On its way out, a finger brings it back, wherever it lands. */
    CHECK(layer_card_finger(&s_card, true, 300.0f, 30.0f));
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON);
    layer_card_finger(&s_card, false, 300.0f, 30.0f);
    CHECK(s_card.volume == 40);
}

static void the_finger_goes_to_the_card_only_when_it_is_there(void)
{
    start();
    layer_card_row_t rows[5];
    const int count = rows_of(TEXTS_FR, rows);
    const layer_card_volume_t volume = volume_of(50, TEXTS_FR);
    CHECK(!layer_card_finger(&s_card, true, 180.0f, 330.0f)); /* no card: the eyes' */
    layer_card_show(&s_card, rows, count, &volume);
    CHECK(!layer_card_finger(&s_card, true, 180.0f, 330.0f)); /* the face is still there */
    layer_card_update(&s_card, FRAME_MS, true);
    CHECK(layer_card_finger(&s_card, true, 180.0f, 20.0f)); /* the card's, even off the bar */
    CHECK(layer_card_finger(&s_card, false, 180.0f, 20.0f));
    /* Without a volume, the card still takes the finger, and nothing moves. */
    start();
    layer_card_show(&s_card, rows, count, NULL);
    layer_card_update(&s_card, FRAME_MS, true);
    layer_card_presented(&s_card);
    CHECK(layer_card_finger(&s_card, true, 180.0f, 340.0f));
    CHECK(layer_card_finger(&s_card, true, 300.0f, 340.0f));
    /* ... and stays while the finger is on it, as with one. */
    for (float t = 0.0f; t < 2.0f * DISPLAY_CARD_HOLD_MS; t += FRAME_MS) {
        layer_card_update(&s_card, FRAME_MS, false);
    }
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON);
    layer_card_finger(&s_card, false, 300.0f, 340.0f);
    int taken = -1;
    CHECK(!layer_card_take_volume(&s_card, &taken));
    draw_all();
    int below_rows = 0;
    const int last_row = s_card.first_baseline + (s_card.count - 1) * DISPLAY_CARD_ROW_PX;
    for (int y = last_row + text_font_small.descent + 2; y < H; y++) {
        for (int x = 0; x < W; x++) {
            below_rows += s_cover[y * W + x] != 0 ? 1 : 0;
        }
    }
    CHECK(below_rows == 0); /* no bar */
}

static void moving_the_volume_redraws_the_bar(void)
{
    bring_it_on_with_volume(20, TEXTS_DE);
    eyes_rect_t rects[2];
    CHECK(layer_card_dirty(&s_card, rects) == 0);
    draw_all();
    static uint8_t before[W * H];
    memcpy(before, s_cover, sizeof(before));
    /* A finger landing moves nothing: nothing to redraw. Sliding does. */
    layer_card_finger(&s_card, true, 60.0f, 100.0f);
    CHECK(layer_card_dirty(&s_card, rects) == 0);
    layer_card_finger(&s_card, true, 60.0f + 0.7f * span(), 100.0f);
    CHECK(s_card.volume == 90);
    const int count = layer_card_dirty(&s_card, rects);
    CHECK(count == 1);
    draw_all();
    /* Every pixel that changed lies in the rectangle sent. */
    int outside = 0;
    for (int y = 0; y < H; y++) {
        for (int x = 0; x < W; x++) {
            const bool moved = s_cover[y * W + x] != before[y * W + x];
            const bool in = x >= rects[0].x && x < rects[0].x + rects[0].w && y >= rects[0].y &&
                            y < rects[0].y + rects[0].h;
            outside += moved && !in ? 1 : 0;
        }
    }
    CHECK(outside == 0);
    CHECK(rects[0].x % 2 == 0 && rects[0].y % 2 == 0 && rects[0].w % 2 == 0 && rects[0].h % 2 == 0);
    layer_card_presented(&s_card);
    CHECK(layer_card_dirty(&s_card, rects) == 0);
}

int main(void)
{
    RUN(the_volume_bar_sits_under_the_rows_whole_on_the_screen);
    RUN(a_touch_that_does_not_move_changes_nothing);
    RUN(a_slide_anywhere_moves_the_volume_by_steps);
    RUN(a_slide_is_followed_and_taken_once_the_finger_lifts);
    RUN(past_an_end_the_way_back_counts_at_once);
    RUN(small_moves_add_up);
    RUN(a_reading_that_is_no_place_moves_nothing);
    RUN(no_bar_no_volume_to_move);
    RUN(a_tap_gives_it_its_whole_time_again);
    RUN(while_a_finger_is_on_the_card_it_stays);
    RUN(the_finger_goes_to_the_card_only_when_it_is_there);
    RUN(moving_the_volume_redraws_the_bar);
    RUN(there_is_no_card_until_one_is_shown);
    RUN(it_comes_through_dark_and_goes_the_same_way);
    RUN(it_never_waits_for_dark_for_ever);
    RUN(shown_again_it_stays_longer_with_its_new_rows);
    RUN(its_rows_are_whole_on_the_screen_in_every_language);
    RUN(it_is_centred_and_its_labels_are_dimmer);
    RUN(a_row_too_wide_is_cut_and_at_most_its_rows_are_kept);
    RUN(a_long_life_of_cards_never_sticks);
    return test_summary("test_layer_card");
}

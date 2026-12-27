/* sources: components/display_out/src components/eyes_core/src components/texts/src */
/* The status card: through dark and back, its two pages, its rows and its bars whole on the
 * screen. */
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
/** The panel's light as a device shows it: from the least a person may choose to a ceiling. */
#define LIGHT_CEILING 80

/** The card's bars, in their order on the device. */
enum {
    VOLUME = 0,
    MIC,
    LIGHT,
    BARS,
};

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
    row(&rows[4], texts_get(TEXT_CARD_VERSION, language), "0.2.0");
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

/* The dark asked for is given: the card comes, or turns its page. */
static void give_the_dark(void)
{
    layer_card_update(&s_card, FRAME_MS, true);
    layer_card_presented(&s_card);
}

/* Up to the card being shown, with no bar: dark asked, then given. */
static void bring_it_on(const layer_card_row_t *rows, int count)
{
    layer_card_show(&s_card, rows, count, NULL, 0);
    give_the_dark();
}

/* A bar as the device fills it: its name and how its value is written, in a language. */
static layer_card_bar_t bar_of(text_id_t label, int value, texts_language_t language)
{
    layer_card_bar_t bar = {.value = value};
    snprintf(bar.label, sizeof(bar.label), "%s", texts_get(label, language));
    snprintf(bar.pattern, sizeof(bar.pattern), "%s", texts_get(TEXT_VOLUME_VALUE, language));
    return bar;
}

/* The device's three bars: the volume, the microphone's level, the panel's light. */
static void bars_of(layer_card_bar_t bars[BARS], int volume, int mic, int light,
                    texts_language_t language)
{
    bars[VOLUME] = bar_of(TEXT_CARD_VOLUME, volume, language);
    bars[MIC] = bar_of(TEXT_CARD_MIC, mic, language);
    bars[LIGHT] = bar_of(TEXT_CARD_LIGHT, light, language);
    bars[LIGHT].lowest = DISPLAY_BRIGHTNESS_LEVEL_MIN_PERCENT;
    bars[LIGHT].highest = LIGHT_CEILING;
}

/* The card as it is, come on its rows with these bars behind them. */
static void show_it_with(const layer_card_bar_t *bars, int bar_count, texts_language_t language)
{
    layer_card_row_t rows[5];
    const int count = rows_of(language, rows);
    layer_card_show(&s_card, rows, count, bars, bar_count);
    give_the_dark();
}

/* A new card, come on its rows with these bars behind them. */
static void bring_it_on_with(const layer_card_bar_t *bars, int bar_count,
                             texts_language_t language)
{
    start();
    show_it_with(bars, bar_count, language);
}

/* From its rows to its bars: asked to go on (a press of PWR), the dark given. */
static void turn_to_its_bars(void)
{
    layer_card_next(&s_card);
    give_the_dark();
}

/* A new card, on the page of its bars. */
static void bring_its_bars_on(const layer_card_bar_t *bars, int bar_count,
                              texts_language_t language)
{
    bring_it_on_with(bars, bar_count, language);
    turn_to_its_bars();
}

static void bring_the_volume_on(int value, texts_language_t language)
{
    const layer_card_bar_t volume = bar_of(TEXT_CARD_VOLUME, value, language);
    bring_its_bars_on(&volume, 1, language);
}

static void bring_three_bars_on(int volume, int mic, int light, texts_language_t language)
{
    layer_card_bar_t bars[BARS];
    bars_of(bars, volume, mic, light, language);
    bring_its_bars_on(bars, BARS, language);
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

/* How many lit pixels are not whole on the screen. */
static int lit_off_the_screen(void)
{
    int outside = 0;
    for (int y = 0; y < H; y++) {
        for (int x = 0; x < W; x++) {
            outside += s_cover[y * W + x] != 0 &&
                               !whole_on_screen(x, y, DISPLAY_SAFE_CORNER_RADIUS_PX)
                           ? 1
                           : 0;
        }
    }
    return outside;
}

/* How many pixels of the card as drawn differ from `before` outside a rectangle. */
static int changed_outside(const uint8_t *before, const eyes_rect_t *rect)
{
    int outside = 0;
    for (int y = 0; y < H; y++) {
        for (int x = 0; x < W; x++) {
            const bool in = x >= rect->x && x < rect->x + rect->w && y >= rect->y &&
                            y < rect->y + rect->h;
            outside += s_cover[y * W + x] != before[y * W + x] && !in ? 1 : 0;
        }
    }
    return outside;
}

/* The first row of the screen under which nothing but the page's two dots is lit. */
static int dots_top(void)
{
    return H - DISPLAY_CARD_PAGE_DOT_BOTTOM_PX - DISPLAY_CARD_PAGE_DOT_PX - 2;
}

static float length_of(int bar)
{
    return (float)(s_card.bars[bar].track_x1 - s_card.bars[bar].track_x0);
}

/* Where a bar's knob is for a value, along its track. */
static int knob_x(int bar, int value)
{
    const layer_card_bar_state_t *b = &s_card.bars[bar];
    return b->track_x0 + (int)(length_of(bar) * (float)(value - b->lowest) /
                               (float)(b->highest - b->lowest));
}

/* --- The card itself ------------------------------------------------------------------------ */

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
    layer_card_show(&s_card, NULL, 0, NULL, 0); /* nothing to show: nothing happens */
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_OFF);
}

static void it_comes_through_dark_and_goes_the_same_way(void)
{
    start();
    layer_card_row_t rows[5];
    const int count = rows_of(TEXTS_FR, rows);
    layer_card_show(&s_card, rows, count, NULL, 0);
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

/* Asked to go on from its last page (a press of PWR while it is there; the owner, 2026-12-21),
 * it goes as it goes when its time is up, through dark, and a finger still on it does not bring
 * it back; asked while it is only on its way in, it never comes; with none there, nothing
 * happens. */
static void asked_on_from_its_last_page_it_goes_at_once_and_stays_gone(void)
{
    start();
    layer_card_row_t rows[5];
    const int count = rows_of(TEXTS_FR, rows);
    bring_it_on(rows, count);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON);
    layer_card_next(&s_card); /* no bar: its rows are its last page */
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_LEAVING && layer_card_wants_dark(&s_card));
    layer_card_update(&s_card, FRAME_MS, true);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_OFF && layer_card_redraw_all(&s_card));
    layer_card_presented(&s_card);
    /* On its way in, the panel dimming: it does not come, and the panel comes back. */
    layer_card_show(&s_card, rows, count, NULL, 0);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_DARKENING);
    layer_card_next(&s_card);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_OFF);
    CHECK(!layer_card_wants_dark(&s_card) && !layer_card_hides_face(&s_card));
    layer_card_update(&s_card, FRAME_MS, true);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_OFF && !layer_card_redraw_all(&s_card));
    /* None there: nothing. */
    layer_card_next(&s_card);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_OFF);
    /* A finger on its bar when it is asked on, still sliding: the bar does not move, nothing is
     * taken, and it goes all the same; lifted and put back while it goes, it does not come back. */
    bring_the_volume_on(50, TEXTS_FR);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON);
    const float bar_y = (float)s_card.bars[VOLUME].track_y;
    layer_card_finger(&s_card, true, (float)W / 2.0f, bar_y);
    layer_card_next(&s_card);
    for (int i = 1; i <= 8; i++) {
        CHECK(layer_card_finger(&s_card, true,
                                (float)W / 2.0f + 0.05f * length_of(VOLUME) * (float)i, bar_y));
        layer_card_update(&s_card, FRAME_MS, false);
    }
    CHECK(s_card.bars[VOLUME].value == 50);
    layer_card_finger(&s_card, false, 0.0f, 0.0f);
    int taken = -1;
    CHECK(!layer_card_take_bar(&s_card, VOLUME, &taken));
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_LEAVING);
    layer_card_finger(&s_card, true, (float)W / 2.0f, bar_y);
    layer_card_update(&s_card, FRAME_MS, false);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_LEAVING);
    layer_card_update(&s_card, FRAME_MS, true);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_OFF);
    /* Shown again later, it comes as ever. */
    layer_card_finger(&s_card, false, 0.0f, 0.0f);
    bring_it_on(rows, count);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON);
    layer_card_finger(&s_card, true, (float)W / 2.0f, (float)H / 2.0f);
    layer_card_update(&s_card, 10.0f * (float)DISPLAY_CARD_HOLD_MS, false);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON); /* in use: it stays */
}

static void it_never_waits_for_dark_for_ever(void)
{
    start();
    layer_card_row_t rows[5];
    layer_card_bar_t bars[BARS];
    bars_of(bars, 60, 50, 70, TEXTS_EN);
    layer_card_show(&s_card, rows, rows_of(TEXTS_EN, rows), bars, BARS);
    float waited = 0.0f;
    while (layer_card_phase(&s_card) == LAYER_CARD_DARKENING && waited < 10000.0f) {
        layer_card_update(&s_card, FRAME_MS, false);
        waited += FRAME_MS;
    }
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON);
    CHECK(waited <= DISPLAY_CARD_DARK_WAIT_MS + FRAME_MS + 1.0f);
    /* Its page turns the same: after its wait, dark or not. */
    layer_card_next(&s_card);
    waited = 0.0f;
    while (layer_card_phase(&s_card) == LAYER_CARD_TURNING && waited < 10000.0f) {
        layer_card_update(&s_card, FRAME_MS, false);
        waited += FRAME_MS;
    }
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON && s_card.page == LAYER_CARD_BARS);
    CHECK(waited > 0.0f && waited <= DISPLAY_CARD_DARK_WAIT_MS + FRAME_MS + 1.0f);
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
    layer_card_show(&s_card, rows, count, NULL, 0);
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
    layer_card_show(&s_card, rows, count, NULL, 0);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON);
    CHECK(!layer_card_wants_dark(&s_card));
}

static void its_rows_are_whole_on_the_screen_in_every_language(void)
{
    int outside = 0;
    int crossing = 0;
    int unaligned = 0;
    for (int language = 0; language < TEXTS_LANGUAGE_COUNT; language++) {
        layer_card_bar_t bars[BARS];
        bars_of(bars, 60, 50, 70, (texts_language_t)language);
        bring_it_on_with(bars, BARS, (texts_language_t)language);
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
        for (int r = 0; r < s_card.count; r++) {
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

/* Its rows are in the middle of the screen, alone on their page: the bars behind them take none
 * of their room. */
static void it_is_centred_and_its_labels_are_dimmer(void)
{
    layer_card_bar_t bars[BARS];
    bars_of(bars, 60, 50, 70, TEXTS_FR);
    bring_it_on_with(bars, BARS, TEXTS_FR);
    draw_all();
    int left = W;
    int right = -1;
    int top = H;
    int bottom = -1;
    int brightest_label = 0;
    int brightest_value = 0;
    for (int y = 0; y < dots_top(); y++) {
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
    printf("     rows from (%d, %d) to (%d, %d)\n", left, top, right, bottom);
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
    CHECK(lit_off_the_screen() == 0);
}

/* --- Its two pages -------------------------------------------------------------------------- */

/* It comes on its rows: nothing of a bar is there, and its rows are where a card with no bar
 * has them. Only the two dots that say there is another page are more. */
static void it_comes_on_its_rows_and_its_bars_wait_behind(void)
{
    layer_card_bar_t bars[BARS];
    bars_of(bars, 60, 50, 70, TEXTS_FR);
    bring_it_on_with(bars, BARS, TEXTS_FR);
    CHECK(s_card.page == LAYER_CARD_ROWS);
    draw_all();
    static uint8_t with_bars[W * H];
    memcpy(with_bars, s_cover, sizeof(with_bars));
    start();
    layer_card_row_t rows[5];
    bring_it_on(rows, rows_of(TEXTS_FR, rows));
    draw_all();
    CHECK(lit_pixels() > 200);
    CHECK(memcmp(with_bars, s_cover, (size_t)(dots_top() * W)) == 0);
    /* With no bar there is no other page to tell: no dot. */
    int under = 0;
    int dots = 0;
    for (int i = dots_top() * W; i < W * H; i++) {
        under += s_cover[i] != 0 ? 1 : 0;
        dots += with_bars[i] != 0 ? 1 : 0;
    }
    CHECK(under == 0);
    CHECK(dots > 0);
}

/* Asked to go on while its rows are there (a press of PWR; the owner, 2026-12-23), it turns to
 * its bars: the panel dims with the rows still there, the bars replace them in the dark, the
 * panel comes back, and it stays its whole time again. A finger sliding across its rows turns
 * nothing: its page is turned by asking. */
static void asked_on_from_its_rows_it_turns_to_its_bars_through_dark(void)
{
    layer_card_bar_t bars[BARS];
    bars_of(bars, 60, 50, 70, TEXTS_FR);
    bring_it_on_with(bars, BARS, TEXTS_FR);
    draw_all();
    static uint8_t rows_picture[W * H];
    memcpy(rows_picture, s_cover, sizeof(rows_picture));
    /* A finger across its rows, from one side of the screen to the other and back: they stay. */
    CHECK(layer_card_finger(&s_card, true, 20.0f, (float)H / 2.0f));
    CHECK(layer_card_finger(&s_card, true, (float)(W - 20), (float)H / 2.0f + 40.0f));
    CHECK(layer_card_finger(&s_card, true, 20.0f, (float)H / 2.0f));
    CHECK(layer_card_finger(&s_card, false, 0.0f, 0.0f));
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON && s_card.page == LAYER_CARD_ROWS);
    CHECK(!layer_card_wants_dark(&s_card));
    /* Asked on, its rows read for a while: the panel dims, its rows still there, nothing to
     * send, and its page waits for the dark from then, however long it was there before. */
    layer_card_update(&s_card, DISPLAY_CARD_HOLD_MS - 500.0f, false);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON);
    layer_card_next(&s_card);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_TURNING);
    CHECK(layer_card_wants_dark(&s_card) && layer_card_hides_face(&s_card));
    CHECK(!layer_card_redraw_all(&s_card));
    eyes_rect_t rects[2];
    CHECK(layer_card_dirty(&s_card, rects) == 0);
    for (int i = 0; i < 3; i++) {
        layer_card_update(&s_card, FRAME_MS, false);
    }
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_TURNING && s_card.page == LAYER_CARD_ROWS);
    draw_all();
    CHECK(memcmp(rows_picture, s_cover, sizeof(rows_picture)) == 0);
    /* Dark: its bars replace its rows, the whole screen at once, and the panel comes back. */
    layer_card_update(&s_card, FRAME_MS, true);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON && s_card.page == LAYER_CARD_BARS);
    CHECK(layer_card_hides_face(&s_card) && !layer_card_wants_dark(&s_card));
    CHECK(layer_card_redraw_all(&s_card));
    draw_all();
    static uint8_t bars_picture[W * H];
    memcpy(bars_picture, s_cover, sizeof(bars_picture));
    CHECK(memcmp(rows_picture, bars_picture, sizeof(rows_picture)) != 0);
    for (int b = 0; b < BARS; b++) {
        CHECK(s_cover[s_card.bars[b].track_y * W + s_card.bars[b].track_x0 + 3] == 255);
    }
    layer_card_presented(&s_card);
    CHECK(!layer_card_redraw_all(&s_card));
    CHECK(layer_card_dirty(&s_card, rects) == 0);
    /* Its whole time starts again with its bars. */
    layer_card_update(&s_card, DISPLAY_CARD_HOLD_MS - 100.0f, false);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON);
    layer_card_update(&s_card, 200.0f, false);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_LEAVING);

    /* Nothing of its rows is on the page of its bars: other rows, the same bars, the same
     * picture. */
    start();
    layer_card_row_t rows[5];
    const int count = rows_of(TEXTS_FR, rows);
    row(&rows[0], "Another label", "another value");
    row(&rows[4], "Version", "9.9.9");
    layer_card_show(&s_card, rows, count, bars, BARS);
    give_the_dark();
    turn_to_its_bars();
    draw_all();
    CHECK(memcmp(bars_picture, s_cover, sizeof(bars_picture)) == 0);
}

/* The owner's round (2026-12-23: « clic 1 page state, clic 2 les barres, clic 3 écran et de
 * manière cyclique »): shown, its rows; asked on, its bars; asked on again, away; and again. */
static void shown_then_asked_on_twice_it_goes_round(void)
{
    layer_card_bar_t bars[BARS];
    bars_of(bars, 60, 50, 70, TEXTS_FR);
    start();
    for (int round = 0; round < 3; round++) {
        show_it_with(bars, BARS, TEXTS_FR);
        CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON && s_card.page == LAYER_CARD_ROWS);
        layer_card_next(&s_card);
        CHECK(layer_card_phase(&s_card) == LAYER_CARD_TURNING);
        give_the_dark();
        CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON && s_card.page == LAYER_CARD_BARS);
        layer_card_next(&s_card);
        CHECK(layer_card_phase(&s_card) == LAYER_CARD_LEAVING && layer_card_wants_dark(&s_card));
        give_the_dark();
        CHECK(layer_card_phase(&s_card) == LAYER_CARD_OFF && !layer_card_hides_face(&s_card));
    }
    /* Three quick presses are the whole round: asked on again while its page turns, before its
     * bars are there, it goes away all the same. */
    show_it_with(bars, BARS, TEXTS_FR);
    layer_card_next(&s_card);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_TURNING);
    layer_card_next(&s_card);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_LEAVING && layer_card_wants_dark(&s_card));
    /* ... and a press more while it goes does not call its bars back: it is going. */
    layer_card_next(&s_card);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_LEAVING && s_card.page == LAYER_CARD_ROWS);
    give_the_dark();
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_OFF);
    /* Its time up on its rows, the panel dimming: asked on, its bars come all the same. */
    show_it_with(bars, BARS, TEXTS_FR);
    layer_card_update(&s_card, DISPLAY_CARD_HOLD_MS + 1.0f, false);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_LEAVING && s_card.page == LAYER_CARD_ROWS);
    layer_card_next(&s_card);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_TURNING);
    give_the_dark();
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON && s_card.page == LAYER_CARD_BARS);
    /* Its time up on its bars: asked on, it is going already, and goes. */
    layer_card_update(&s_card, DISPLAY_CARD_HOLD_MS + 1.0f, false);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_LEAVING);
    layer_card_next(&s_card);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_LEAVING && s_card.page == LAYER_CARD_BARS);
    give_the_dark();
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_OFF);
}

/* A finger on its rows when its page turns (PWR pressed with the other hand) landed before the
 * bars were there: still on the card when they come, it holds the card and moves none of them,
 * however far it goes on. The next one does. */
static void a_finger_on_its_rows_when_its_page_turns_moves_no_bar(void)
{
    layer_card_bar_t bars[BARS];
    bars_of(bars, 60, 50, 70, TEXTS_FR);
    bring_it_on_with(bars, BARS, TEXTS_FR);
    const float from = (float)W / 2.0f;
    CHECK(layer_card_finger(&s_card, true, from, (float)H / 2.0f));
    CHECK(layer_card_finger(&s_card, true, from + 30.0f, (float)H / 2.0f));
    layer_card_next(&s_card);
    give_the_dark();
    CHECK(s_card.page == LAYER_CARD_BARS);
    int moving = -1;
    int told = 0;
    for (int b = 0; b < BARS; b++) {
        const float y = (float)s_card.bars[b].track_y;
        for (int i = 1; i <= 12; i++) {
            CHECK(layer_card_finger(&s_card, true, from + 0.08f * length_of(b) * (float)i, y));
            CHECK(layer_card_finger(&s_card, true, from - 0.08f * length_of(b) * (float)i, y));
            told += layer_card_bar_moving(&s_card, b, &moving) ? 1 : 0;
        }
    }
    CHECK(told == 0);
    CHECK(s_card.bars[VOLUME].value == 60 && s_card.bars[MIC].value == 50 &&
          s_card.bars[LIGHT].value == 70);
    eyes_rect_t rects[2];
    CHECK(layer_card_dirty(&s_card, rects) == 0);
    layer_card_update(&s_card, 2.0f * DISPLAY_CARD_HOLD_MS, false);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON); /* on the card: it stays */
    layer_card_finger(&s_card, false, 0.0f, 0.0f);
    int taken = -1;
    for (int b = 0; b < BARS; b++) {
        CHECK(!layer_card_take_bar(&s_card, b, &taken));
    }
    /* The next touch moves a bar as ever. */
    const float y = (float)s_card.bars[VOLUME].track_y;
    layer_card_finger(&s_card, true, 120.0f, y);
    layer_card_finger(&s_card, true, 120.0f + 0.2f * length_of(VOLUME), y);
    layer_card_finger(&s_card, false, 0.0f, 0.0f);
    CHECK(layer_card_take_bar(&s_card, VOLUME, &taken) && taken == 80);
}

/* A finger that lands while the page turns was put on rows that are going: it is the card's, it
 * does not call the rows back, and it moves no bar once they are there. */
static void a_finger_that_lands_while_it_turns_moves_nothing(void)
{
    layer_card_bar_t bars[BARS];
    bars_of(bars, 60, 50, 70, TEXTS_FR);
    bring_it_on_with(bars, BARS, TEXTS_FR);
    layer_card_next(&s_card);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_TURNING);
    CHECK(layer_card_finger(&s_card, true, 100.0f, 200.0f));
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_TURNING);
    give_the_dark();
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON && s_card.page == LAYER_CARD_BARS);
    const float y = (float)s_card.bars[MIC].track_y;
    CHECK(layer_card_finger(&s_card, true, 100.0f, y));
    CHECK(layer_card_finger(&s_card, true, 100.0f + 0.5f * length_of(MIC), y));
    CHECK(s_card.bars[VOLUME].value == 60 && s_card.bars[MIC].value == 50 &&
          s_card.bars[LIGHT].value == 70);
    layer_card_finger(&s_card, false, 0.0f, 0.0f);
    int taken = -1;
    CHECK(!layer_card_take_bar(&s_card, MIC, &taken));
    /* Lifted and put back, it sets the bar it lands on. */
    layer_card_finger(&s_card, true, 100.0f, y);
    layer_card_finger(&s_card, true, 100.0f + 0.5f * length_of(MIC), y);
    layer_card_finger(&s_card, false, 0.0f, 0.0f);
    CHECK(layer_card_take_bar(&s_card, MIC, &taken) && taken == 100);
}

/* Asked on again while its page turns, it goes; gone from its bars, when its time is up, it goes
 * too. Shown later, it comes on its rows either time. */
static void gone_from_its_bars_it_comes_back_on_its_rows(void)
{
    layer_card_bar_t bars[BARS];
    bars_of(bars, 60, 50, 70, TEXTS_FR);
    bring_it_on_with(bars, BARS, TEXTS_FR);
    draw_all();
    static uint8_t rows_picture[W * H];
    memcpy(rows_picture, s_cover, sizeof(rows_picture));
    layer_card_next(&s_card);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_TURNING);
    layer_card_next(&s_card);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_LEAVING && layer_card_wants_dark(&s_card));
    CHECK(layer_card_finger(&s_card, true, 300.0f, 200.0f)); /* still on it: it goes all the same */
    layer_card_update(&s_card, FRAME_MS, true);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_OFF && layer_card_redraw_all(&s_card));
    layer_card_presented(&s_card);
    layer_card_finger(&s_card, false, 0.0f, 0.0f);
    show_it_with(bars, BARS, TEXTS_FR);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON && s_card.page == LAYER_CARD_ROWS);
    draw_all();
    CHECK(memcmp(rows_picture, s_cover, sizeof(rows_picture)) == 0);
    /* On its bars until its time is up, then shown again. */
    turn_to_its_bars();
    CHECK(s_card.page == LAYER_CARD_BARS);
    layer_card_update(&s_card, DISPLAY_CARD_HOLD_MS + 1.0f, false);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_LEAVING);
    layer_card_update(&s_card, FRAME_MS, true);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_OFF);
    layer_card_presented(&s_card);
    show_it_with(bars, BARS, TEXTS_FR);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON && s_card.page == LAYER_CARD_ROWS);
    draw_all();
    CHECK(memcmp(rows_picture, s_cover, sizeof(rows_picture)) == 0);
}

/* Shown again while it is on its bars, it stays on them, its whole time again, with the values it
 * is given: what changed is sent, in one rectangle that holds it all. */
static void shown_again_on_its_bars_it_stays_on_them(void)
{
    bring_three_bars_on(60, 50, 70, TEXTS_FR);
    layer_card_update(&s_card, DISPLAY_CARD_HOLD_MS - 1000.0f, false);
    draw_all();
    static uint8_t before[W * H];
    memcpy(before, s_cover, sizeof(before));
    layer_card_bar_t bars[BARS];
    bars_of(bars, 20, 50, 70, TEXTS_FR);
    layer_card_row_t rows[5];
    layer_card_show(&s_card, rows, rows_of(TEXTS_FR, rows), bars, BARS);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON && s_card.page == LAYER_CARD_BARS);
    CHECK(!layer_card_wants_dark(&s_card) && !layer_card_redraw_all(&s_card));
    CHECK(s_card.bars[VOLUME].value == 20);
    eyes_rect_t rects[2];
    CHECK(layer_card_dirty(&s_card, rects) == 1);
    draw_all();
    CHECK(changed_outside(before, &rects[0]) == 0);
    CHECK(memcmp(before, s_cover, sizeof(before)) != 0);
    layer_card_presented(&s_card);
    layer_card_update(&s_card, DISPLAY_CARD_HOLD_MS - 100.0f, false);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON); /* its time started again */
    /* Shown again with no bar at all, there is no page of bars to stay on: its rows, and the
     * rectangle sent holds the bars they take the place of, which are no more. */
    memcpy(before, s_cover, sizeof(before));
    layer_card_show(&s_card, rows, rows_of(TEXTS_FR, rows), NULL, 0);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON && s_card.page == LAYER_CARD_ROWS);
    CHECK(layer_card_dirty(&s_card, rects) == 1);
    draw_all();
    CHECK(lit_pixels() > 200);
    CHECK(changed_outside(before, &rects[0]) == 0);
    CHECK(s_cover[s_card.bars[VOLUME].track_y * W + s_card.bars[VOLUME].track_x0 + 3] == 0);
}

/* A card shown without a bar has one page: a slide across it turns nothing, moves nothing, and
 * the card stays as it is. */
static void with_no_bar_there_is_no_second_page(void)
{
    start();
    layer_card_row_t rows[5];
    bring_it_on(rows, rows_of(TEXTS_FR, rows));
    draw_all();
    static uint8_t before[W * H];
    memcpy(before, s_cover, sizeof(before));
    CHECK(layer_card_finger(&s_card, true, 300.0f, 200.0f));
    CHECK(layer_card_finger(&s_card, true, 20.0f, 300.0f));
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON && s_card.page == LAYER_CARD_ROWS);
    CHECK(!layer_card_wants_dark(&s_card));
    eyes_rect_t rects[2];
    CHECK(layer_card_dirty(&s_card, rects) == 0);
    /* ... and stays while the finger is on it, as with bars. */
    for (float t = 0.0f; t < 2.0f * DISPLAY_CARD_HOLD_MS; t += FRAME_MS) {
        layer_card_update(&s_card, FRAME_MS, false);
    }
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON);
    layer_card_finger(&s_card, false, 0.0f, 0.0f);
    int taken = -1;
    for (int b = 0; b < LAYER_CARD_MAX_BARS; b++) {
        CHECK(!layer_card_take_bar(&s_card, b, &taken));
    }
    draw_all();
    CHECK(memcmp(before, s_cover, sizeof(before)) == 0);
    /* Asked on, it has no other page to turn to: away, with no turn on the way. */
    layer_card_next(&s_card);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_LEAVING && s_card.page == LAYER_CARD_ROWS);
    give_the_dark();
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_OFF);
    /* Shown with no bar while its page turns to them: no such page is to come. It stays on its
     * rows, the panel lit again, whatever the dark that was asked gives. */
    layer_card_bar_t bars[BARS];
    bars_of(bars, 60, 50, 70, TEXTS_FR);
    bring_it_on_with(bars, BARS, TEXTS_FR);
    layer_card_next(&s_card);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_TURNING);
    layer_card_show(&s_card, rows, rows_of(TEXTS_FR, rows), NULL, 0);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON && s_card.page == LAYER_CARD_ROWS);
    CHECK(!layer_card_wants_dark(&s_card));
    layer_card_update(&s_card, FRAME_MS, true);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON && s_card.page == LAYER_CARD_ROWS);
}

/* The device draws by bands of a few lines, and sends a bar as a rectangle of its own: band by
 * band, down or across, each page is the picture drawn at once. */
static void drawn_band_by_band_each_page_is_the_same_picture(void)
{
    layer_card_bar_t bars[BARS];
    bars_of(bars, 60, 50, 70, TEXTS_FR);
    bring_it_on_with(bars, BARS, TEXTS_FR);
    const int lines = DISPLAY_BAND_PIXELS / W;
    const int columns = 46;
    for (int page = LAYER_CARD_ROWS; page <= LAYER_CARD_BARS; page++) {
        if (page == LAYER_CARD_BARS) {
            turn_to_its_bars();
        }
        CHECK((int)s_card.page == page);
        draw_all();
        static uint8_t whole[W * H];
        memcpy(whole, s_cover, sizeof(whole));
        CHECK(lit_pixels() > 200);
        memset(s_cover, 0, sizeof(s_cover));
        for (int y = 0; y < H; y += lines) {
            const eyes_rect_t band = {0, (int16_t)y, W, (int16_t)(H - y < lines ? H - y : lines)};
            layer_card_draw(&s_card, &band, s_cover + y * W, W);
        }
        CHECK(memcmp(whole, s_cover, sizeof(whole)) == 0);
        memset(s_cover, 0, sizeof(s_cover));
        for (int x = 0; x < W; x += columns) {
            const eyes_rect_t band = {(int16_t)x, 0, (int16_t)(W - x < columns ? W - x : columns),
                                      H};
            layer_card_draw(&s_card, &band, s_cover + x, W);
        }
        CHECK(memcmp(whole, s_cover, sizeof(whole)) == 0);
    }
}

/* Two dots at the bottom say which page is shown: the lit one. */
static void two_dots_say_which_page_it_is_on(void)
{
    layer_card_bar_t bars[BARS];
    bars_of(bars, 60, 50, 70, TEXTS_FR);
    bring_it_on_with(bars, BARS, TEXTS_FR);
    draw_all();
    const int y = H - DISPLAY_CARD_PAGE_DOT_BOTTOM_PX;
    const int first = W / 2 - DISPLAY_CARD_PAGE_DOT_GAP_PX / 2;
    const int second = W / 2 + DISPLAY_CARD_PAGE_DOT_GAP_PX / 2;
    CHECK(s_cover[y * W + first] == 255);
    CHECK(s_cover[y * W + second] == DISPLAY_CARD_TRACK_LIGHT);
    CHECK(s_cover[y * W + W / 2] == 0); /* two dots, apart */
    /* Small: nothing of them beyond their radius. */
    CHECK(s_cover[(y - DISPLAY_CARD_PAGE_DOT_PX - 2) * W + first] == 0);
    CHECK(s_cover[(y + DISPLAY_CARD_PAGE_DOT_PX + 2) * W + second] == 0);
    CHECK(s_cover[y * W + first - DISPLAY_CARD_PAGE_DOT_PX - 2] == 0);
    CHECK(s_cover[y * W + second + DISPLAY_CARD_PAGE_DOT_PX + 2] == 0);
    CHECK(lit_off_the_screen() == 0);
    turn_to_its_bars();
    draw_all();
    CHECK(s_cover[y * W + first] == DISPLAY_CARD_TRACK_LIGHT);
    CHECK(s_cover[y * W + second] == 255);
    CHECK(lit_off_the_screen() == 0);
}

/* --- Its bars ------------------------------------------------------------------------------- */

static float track_at(float share)
{
    return (float)s_card.bars[VOLUME].track_x0 + share * length_of(VOLUME);
}

/* The first bar's length: a finger that goes this far sideways goes through its whole range. */
static float span(void)
{
    return length_of(VOLUME);
}

/* A touch that does not move, and off again; the volume it left, or -1 when none was taken. */
static int tap(float x, float y)
{
    layer_card_finger(&s_card, true, x, y);
    layer_card_finger(&s_card, false, x, y);
    int volume = -1;
    return layer_card_take_bar(&s_card, VOLUME, &volume) ? volume : -1;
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
    return layer_card_take_bar(&s_card, VOLUME, &volume) ? volume : -1;
}

/* One under the other in the middle of their page, whole on the screen in every language, apart
 * from each other, each drawn at its value: filled up to it, dim beyond, its knob there. */
static void its_bars_sit_one_under_the_other_in_the_middle_of_their_page(void)
{
    int outside = 0;
    int unlit = 0;
    int crowded = 0;
    for (int language = 0; language < TEXTS_LANGUAGE_COUNT; language++) {
        bring_three_bars_on(60, 50, 40, (texts_language_t)language);
        CHECK(s_card.bar_count == BARS);
        for (int b = 0; b + 1 < BARS; b++) {
            const layer_card_bar_state_t *upper = &s_card.bars[b];
            const layer_card_bar_state_t *lower = &s_card.bars[b + 1];
            CHECK(upper->track_y + DISPLAY_CARD_KNOB_PX < lower->baseline - text_font_small.ascent);
            CHECK(upper->box.y + upper->box.h <= lower->box.y);
        }
        draw_all();
        outside += lit_off_the_screen();
        const int values[BARS] = {60, 50, 40};
        int top = H;
        int bottom = -1;
        for (int y = 0; y < dots_top(); y++) {
            for (int x = 0; x < W; x++) {
                if (s_cover[y * W + x] != 0) {
                    top = y < top ? y : top;
                    bottom = y > bottom ? y : bottom;
                }
            }
        }
        CHECK(abs(top - (H - 1 - bottom)) <= 12);
        for (int b = 0; b < BARS; b++) {
            const layer_card_bar_state_t *bar = &s_card.bars[b];
            const int y = bar->track_y;
            unlit += s_cover[y * W + bar->track_x0 + 3] != 255 ? 1 : 0;
            unlit += s_cover[y * W + bar->track_x1 - 3] != DISPLAY_CARD_TRACK_LIGHT ? 1 : 0;
            unlit += s_cover[(y - DISPLAY_CARD_KNOB_PX + 3) * W + knob_x(b, values[b])] != 255
                         ? 1
                         : 0;
            /* Its line holds its name and its widest value apart. */
            char widest[LAYER_CARD_MAX_BYTES];
            texts_with_number(bar->pattern, 100, widest, sizeof(widest));
            const int line = bar->track_x1 - bar->track_x0 + 2 * DISPLAY_CARD_KNOB_PX;
            crowded += text_width(&text_font_small, bar->label) + DISPLAY_CARD_GAP_PX +
                                   text_width(&text_font_small, widest) >
                               line
                           ? 1
                           : 0;
        }
    }
    CHECK(outside == 0);
    CHECK(unlit == 0);
    CHECK(crowded == 0);
}

/* A bar's track is as thick as it is said to be all along, lit up to the knob and dim beyond,
 * and ends in a round cap at either end: nothing of it is lit past them, nor above or below. */
static void a_bar_s_track_is_as_thick_as_said_and_round_at_its_ends(void)
{
    const int half = DISPLAY_CARD_TRACK_PX / 2;
    const int lights[2] = {255, DISPLAY_CARD_TRACK_LIGHT};
    for (int side = 0; side < 2; side++) {
        /* The knob at the far end from the one looked at: lit all along, then dim all along. */
        bring_the_volume_on(side == 0 ? 100 : 0, TEXTS_FR);
        draw_all();
        const layer_card_bar_state_t *bar = &s_card.bars[VOLUME];
        const int light = lights[side];
        const int middle = (bar->track_x0 + bar->track_x1) / 2;
        int thick = 0;
        for (int y = bar->track_y - DISPLAY_CARD_KNOB_PX; y < bar->track_y + DISPLAY_CARD_KNOB_PX;
             y++) {
            thick += s_cover[y * W + middle] == light ? 1 : 0;
        }
        CHECK(thick == DISPLAY_CARD_TRACK_PX);
        CHECK(s_cover[(bar->track_y - half - 1) * W + middle] == 0);
        CHECK(s_cover[(bar->track_y + half) * W + middle] == 0);
        /* Its end on that side: on the track's line, lit nearly half its height past the end and
         * no farther; off the line, dark where a square end would be lit. */
        const int end = side == 0 ? bar->track_x0 : bar->track_x1;
        const int out = side == 0 ? -1 : 1;
        CHECK(s_cover[bar->track_y * W + end + out * (half - 2)] == light);
        CHECK(s_cover[bar->track_y * W + end + out * (half + 2)] == 0);
        CHECK(s_cover[(bar->track_y - half) * W + end + out * (half - 2)] == 0);
        CHECK(s_cover[(bar->track_y + half - 1) * W + end + out * (half - 2)] == 0);
    }
}

/* A finger moves the bar nearest where it lands: on the microphone's, the microphone's level
 * alone; anywhere above them all, the volume; anywhere below, the last. Each is taken by its own
 * index. */
static void each_bar_moves_under_the_finger_that_lands_nearest(void)
{
    bring_three_bars_on(60, 50, 40, TEXTS_FR);
    /* On the microphone's bar, a fifth of its length to the right: +20. */
    const float y_mic = (float)s_card.bars[MIC].track_y + 6.0f;
    layer_card_finger(&s_card, true, 200.0f, y_mic);
    for (int i = 1; i <= 16; i++) {
        layer_card_finger(&s_card, true, 200.0f + 0.2f * length_of(MIC) * (float)i / 16.0f, y_mic);
    }
    layer_card_finger(&s_card, false, 0.0f, 0.0f);
    int value = -1;
    CHECK(!layer_card_take_bar(&s_card, VOLUME, &value));
    CHECK(!layer_card_take_bar(&s_card, LIGHT, &value));
    CHECK(layer_card_take_bar(&s_card, MIC, &value) && value == 70);
    CHECK(s_card.bars[VOLUME].value == 60 && s_card.bars[LIGHT].value == 40);
    /* At the top of the screen, far above them all: the volume. */
    CHECK(slide(160.0f, 4.0f, -0.2f) == 40);
    CHECK(s_card.bars[MIC].value == 70 && s_card.bars[LIGHT].value == 40);
    CHECK(!layer_card_take_bar(&s_card, MIC, &value));
    /* Between the first two, nearer the volume's: the volume. */
    const float between =
        0.5f * (float)(s_card.bars[VOLUME].track_y + s_card.bars[MIC].track_y) - 4.0f;
    CHECK(slide(160.0f, between, 0.1f) == 50);
    /* At the bottom of the screen, far below them all: the light, half its length to the right,
     * half its range more. */
    layer_card_finger(&s_card, true, 100.0f, (float)(H - 4));
    layer_card_finger(&s_card, true, 100.0f + 0.5f * length_of(LIGHT), (float)(H - 4));
    layer_card_finger(&s_card, false, 0.0f, 0.0f);
    CHECK(layer_card_take_bar(&s_card, LIGHT, &value));
    CHECK(value == 40 + (LIGHT_CEILING - DISPLAY_BRIGHTNESS_LEVEL_MIN_PERCENT) / 2);
    CHECK(s_card.bars[VOLUME].value == 50 && s_card.bars[MIC].value == 70);
    /* Shown again while a finger moves the microphone's, its value is the finger's. */
    layer_card_finger(&s_card, true, 200.0f, y_mic);
    layer_card_finger(&s_card, true, 200.0f + 0.1f * length_of(MIC), y_mic);
    layer_card_row_t rows[5];
    const int count = rows_of(TEXTS_FR, rows);
    layer_card_bar_t bars[BARS];
    bars_of(bars, 50, 70, 40, TEXTS_FR);
    layer_card_show(&s_card, rows, count, bars, BARS);
    CHECK(s_card.bars[MIC].value == 80);
    CHECK(s_card.bars[LIGHT].value == 40); /* the others are what they are given */
    layer_card_finger(&s_card, false, 0.0f, 0.0f);
    CHECK(layer_card_take_bar(&s_card, MIC, &value) && value == 80);
    /* An index that is no bar: nothing. */
    CHECK(!layer_card_take_bar(&s_card, BARS, &value) && !layer_card_take_bar(&s_card, -1, &value));
}

/* A bar keeps within its bounds, and its length is its range (the panel's light, from the least
 * a person may choose to their ceiling): its knob goes from one end of the track to the other. */
static void a_bar_keeps_within_its_bounds_and_its_length_is_its_range(void)
{
    const int lowest = DISPLAY_BRIGHTNESS_LEVEL_MIN_PERCENT;
    bring_three_bars_on(60, 50, 40, TEXTS_FR);
    const layer_card_bar_state_t *light = &s_card.bars[LIGHT];
    const float y = (float)light->track_y;
    const float length = length_of(LIGHT);
    /* Far to the left, past its end: its lowest, no lower. */
    layer_card_finger(&s_card, true, 300.0f, y);
    layer_card_finger(&s_card, true, 300.0f - 2.0f * length, y);
    CHECK(light->value == lowest);
    draw_all();
    CHECK(s_cover[(light->track_y - DISPLAY_CARD_KNOB_PX + 3) * W + light->track_x0] == 255);
    /* The way back counts at once: half its length, half its range. */
    layer_card_finger(&s_card, true, 300.0f - 1.5f * length, y);
    CHECK(light->value == lowest + (LIGHT_CEILING - lowest) / 2);
    /* Far to the right: its highest, no higher, the knob at the end of its track. */
    layer_card_finger(&s_card, true, 300.0f + 5.0f * length, y);
    CHECK(light->value == LIGHT_CEILING);
    draw_all();
    CHECK(s_cover[(light->track_y - DISPLAY_CARD_KNOB_PX + 3) * W + light->track_x1] == 255);
    CHECK(s_cover[light->track_y * W + light->track_x1 - 3] == 255); /* filled to its end */
    /* From there too the way back counts at once. */
    layer_card_finger(&s_card, true, 300.0f + 4.5f * length, y);
    CHECK(light->value == LIGHT_CEILING - (LIGHT_CEILING - lowest) / 2);
    layer_card_finger(&s_card, true, 300.0f + 9.0f * length, y);
    CHECK(light->value == LIGHT_CEILING);
    layer_card_finger(&s_card, false, 0.0f, 0.0f);
    int value = -1;
    CHECK(layer_card_take_bar(&s_card, LIGHT, &value) && value == LIGHT_CEILING);
    /* A value given outside its bounds is read as the bound. */
    layer_card_bar_t bars[BARS];
    layer_card_row_t rows[5];
    bars_of(bars, 60, 50, 0, TEXTS_FR);
    layer_card_show(&s_card, rows, rows_of(TEXTS_FR, rows), bars, BARS);
    CHECK(light->value == lowest);
    bars_of(bars, 60, 50, 100, TEXTS_FR);
    layer_card_show(&s_card, rows, rows_of(TEXTS_FR, rows), bars, BARS);
    CHECK(light->value == LIGHT_CEILING);
    /* Bounds that are none are read as what they can be: within the whole scale, the lowest no
     * higher than the highest. A bar left at zeroes has the whole range. */
    bars[VOLUME].lowest = -30;
    bars[VOLUME].highest = 250;
    bars[VOLUME].value = 250;
    bars[MIC].lowest = 0;
    bars[MIC].highest = 0;
    bars[MIC].value = 100;
    bars[LIGHT].lowest = 90;
    bars[LIGHT].highest = 40;
    bars[LIGHT].value = 70;
    layer_card_show(&s_card, rows, rows_of(TEXTS_FR, rows), bars, BARS);
    CHECK(s_card.bars[VOLUME].lowest == 0 && s_card.bars[VOLUME].highest == 100);
    CHECK(s_card.bars[VOLUME].value == 100);
    CHECK(s_card.bars[MIC].lowest == 0 && s_card.bars[MIC].highest == 100);
    CHECK(s_card.bars[MIC].value == 100);
    CHECK(light->lowest == 40 && light->highest == 40 && light->value == 40);
    /* A bar of one value is drawn, full, and nothing moves it. */
    layer_card_presented(&s_card);
    draw_all();
    CHECK(s_cover[light->track_y * W + light->track_x1 - 3] == 255);
    layer_card_finger(&s_card, true, 200.0f, y);
    layer_card_finger(&s_card, true, 200.0f - 0.5f * length, y);
    layer_card_finger(&s_card, true, 200.0f + 0.5f * length, y);
    CHECK(light->value == 40);
    layer_card_finger(&s_card, false, 0.0f, 0.0f);
    CHECK(!layer_card_take_bar(&s_card, LIGHT, &value));
}

/* Whatever its bounds, a bar reaches both its ends; between them it goes by steps. */
static void a_bar_reaches_both_its_ends_whatever_its_bounds(void)
{
    layer_card_bar_t bar = bar_of(TEXT_CARD_LIGHT, 50, TEXTS_FR);
    bar.lowest = 12;
    bar.highest = 77;
    bring_its_bars_on(&bar, 1, TEXTS_FR);
    const layer_card_bar_state_t *state = &s_card.bars[0];
    CHECK(state->value == 50);
    const float y = (float)state->track_y;
    const float length = length_of(0);
    layer_card_finger(&s_card, true, 40.0f, y);
    layer_card_finger(&s_card, true, 40.0f - 2.0f * length, y);
    CHECK(state->value == 12);
    int off_a_step = 0;
    int backwards = 0;
    int previous = state->value;
    const int moves = 400;
    for (int i = 1; i <= moves; i++) {
        layer_card_finger(&s_card, true,
                          40.0f - 2.0f * length + length * (float)i / (float)moves, y);
        const int value = state->value;
        off_a_step += value % DISPLAY_CARD_BAR_STEP != 0 && value != 12 && value != 77 ? 1 : 0;
        backwards += value < previous ? 1 : 0;
        previous = value;
    }
    CHECK(off_a_step == 0);
    CHECK(backwards == 0);
    CHECK(state->value == 77);
    layer_card_finger(&s_card, false, 0.0f, 0.0f);
    int value = -1;
    CHECK(layer_card_take_bar(&s_card, 0, &value) && value == 77);
}

/* What follows a bar at once (the panel's light) is told its value while a finger moves it,
 * before the finger lifts and the value is taken. */
static void a_bar_s_value_is_told_while_a_finger_moves_it(void)
{
    layer_card_bar_t bars[BARS];
    bars_of(bars, 60, 50, 40, TEXTS_FR);
    bring_it_on_with(bars, BARS, TEXTS_FR);
    int value = -1;
    /* On its rows no bar is moving, whatever the finger does. */
    layer_card_finger(&s_card, true, 200.0f, 200.0f);
    layer_card_finger(&s_card, true, 230.0f, 200.0f);
    for (int b = -1; b <= BARS; b++) {
        CHECK(!layer_card_bar_moving(&s_card, b, &value));
    }
    layer_card_finger(&s_card, false, 0.0f, 0.0f);
    turn_to_its_bars();
    const float y = (float)s_card.bars[LIGHT].track_y;
    const float length = length_of(LIGHT);
    CHECK(!layer_card_bar_moving(&s_card, LIGHT, &value)); /* nobody on it */
    layer_card_finger(&s_card, true, 200.0f, y);
    CHECK(!layer_card_bar_moving(&s_card, LIGHT, &value)); /* landed: nothing moved */
    layer_card_finger(&s_card, true, 200.0f + length * 15.0f / 70.0f, y);
    CHECK(layer_card_bar_moving(&s_card, LIGHT, &value) && value == 55);
    CHECK(!layer_card_bar_moving(&s_card, VOLUME, &value));
    CHECK(!layer_card_bar_moving(&s_card, MIC, &value));
    CHECK(!layer_card_bar_moving(&s_card, BARS, &value));
    CHECK(!layer_card_bar_moving(&s_card, -1, &value));
    CHECK(!layer_card_take_bar(&s_card, LIGHT, &value)); /* not taken while the finger is on it */
    /* Back where it started: told still, so that what follows it comes back too. */
    layer_card_finger(&s_card, true, 200.0f, y);
    CHECK(layer_card_bar_moving(&s_card, LIGHT, &value) && value == 40);
    layer_card_finger(&s_card, true, 200.0f - length * 10.0f / 70.0f, y);
    CHECK(layer_card_bar_moving(&s_card, LIGHT, &value) && value == 30);
    /* Lifted: no longer moving, and to take. */
    layer_card_finger(&s_card, false, 0.0f, 0.0f);
    CHECK(!layer_card_bar_moving(&s_card, LIGHT, &value));
    CHECK(layer_card_take_bar(&s_card, LIGHT, &value) && value == 30);
}

/* Shown again with fewer bars while a finger moves one that is no more: that bar is gone from
 * under the finger, which moves nothing from then on and leaves nothing to take. */
static void a_bar_that_is_no_more_is_not_moved(void)
{
    bring_three_bars_on(60, 50, 40, TEXTS_FR);
    const float y = (float)s_card.bars[LIGHT].track_y;
    layer_card_finger(&s_card, true, 200.0f, y);
    layer_card_finger(&s_card, true, 200.0f + 0.2f * length_of(LIGHT), y);
    int value = -1;
    CHECK(layer_card_bar_moving(&s_card, LIGHT, &value) && value != 40);
    const layer_card_bar_t volume = bar_of(TEXT_CARD_VOLUME, 60, TEXTS_FR);
    layer_card_row_t rows[5];
    layer_card_show(&s_card, rows, rows_of(TEXTS_FR, rows), &volume, 1);
    CHECK(s_card.bar_count == 1);
    CHECK(!layer_card_bar_moving(&s_card, LIGHT, &value));
    CHECK(layer_card_finger(&s_card, true, 200.0f + 0.7f * length_of(VOLUME), y));
    CHECK(s_card.bars[VOLUME].value == 60);
    CHECK(!layer_card_bar_moving(&s_card, VOLUME, &value));
    layer_card_finger(&s_card, false, 0.0f, 0.0f);
    CHECK(!layer_card_take_bar(&s_card, LIGHT, &value));
    CHECK(!layer_card_take_bar(&s_card, VOLUME, &value));
    /* The next finger moves the bar there is, and the one that comes back starts afresh. */
    layer_card_finger(&s_card, true, 100.0f, y);
    layer_card_finger(&s_card, true, 100.0f + 0.2f * length_of(VOLUME), y);
    layer_card_finger(&s_card, false, 0.0f, 0.0f);
    CHECK(layer_card_take_bar(&s_card, VOLUME, &value) && value == 80);
    layer_card_bar_t bars[BARS];
    bars_of(bars, 80, 50, 40, TEXTS_FR);
    layer_card_show(&s_card, rows, rows_of(TEXTS_FR, rows), bars, BARS);
    layer_card_finger(&s_card, true, 200.0f, (float)s_card.bars[LIGHT].track_y);
    CHECK(!layer_card_bar_moving(&s_card, LIGHT, &value)); /* landed: nothing moved */
    layer_card_finger(&s_card, false, 0.0f, 0.0f);
    CHECK(!layer_card_take_bar(&s_card, LIGHT, &value));
}

/* Asked away while a finger still moves a bar (PWR pressed with the other hand): what the bar
 * was moved to is kept, taken once, and what the finger does after changes nothing. */
static void asked_away_under_a_finger_it_keeps_what_the_finger_set(void)
{
    bring_three_bars_on(60, 50, 40, TEXTS_FR);
    const float y_mic = (float)s_card.bars[MIC].track_y;
    layer_card_finger(&s_card, true, 200.0f, y_mic);
    for (int i = 1; i <= 8; i++) {
        layer_card_finger(&s_card, true, 200.0f + 0.1f * length_of(MIC) * (float)i / 8.0f, y_mic);
    }
    CHECK(s_card.bars[MIC].value == 60);
    layer_card_next(&s_card);
    int value = -1;
    CHECK(!layer_card_bar_moving(&s_card, MIC, &value)); /* done with it */
    CHECK(layer_card_take_bar(&s_card, MIC, &value) && value == 60);
    CHECK(!layer_card_take_bar(&s_card, MIC, &value));
    for (int i = 1; i <= 8; i++) {
        CHECK(layer_card_finger(&s_card, true, 200.0f + 0.3f * length_of(MIC) * (float)i / 8.0f,
                                y_mic));
    }
    layer_card_finger(&s_card, false, 0.0f, 0.0f);
    CHECK(s_card.bars[MIC].value == 60);
    CHECK(!layer_card_take_bar(&s_card, MIC, &value) &&
          !layer_card_take_bar(&s_card, VOLUME, &value));
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_LEAVING);
}

/* Asked away, then shown again before it is gone: wanted again, it stays on its bars, and a
 * finger holds it and moves them as ever. */
static void shown_again_while_it_goes_it_is_wanted_again(void)
{
    bring_three_bars_on(60, 50, 40, TEXTS_FR);
    layer_card_next(&s_card);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_LEAVING);
    layer_card_row_t rows[5];
    const int count = rows_of(TEXTS_FR, rows);
    layer_card_bar_t bars[BARS];
    bars_of(bars, 60, 50, 40, TEXTS_FR);
    layer_card_show(&s_card, rows, count, bars, BARS);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON && s_card.page == LAYER_CARD_BARS);
    CHECK(slide(160.0f, 4.0f, 0.2f) == 80);
    layer_card_finger(&s_card, true, 160.0f, 4.0f);
    for (int i = 0; i < 2 * (int)(DISPLAY_CARD_HOLD_MS / FRAME_MS); i++) {
        layer_card_update(&s_card, FRAME_MS, false);
    }
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON);
    layer_card_finger(&s_card, false, 0.0f, 0.0f);
}

/* The bar is not aimed at: a finger put anywhere on the page, on the bar far from its knob too,
 * changes nothing until it moves. */
static void a_touch_that_does_not_move_changes_nothing(void)
{
    bring_the_volume_on(60, TEXTS_FR);
    const float y = (float)s_card.bars[VOLUME].track_y;
    CHECK(tap(track_at(0.0f), y) == -1);
    CHECK(tap(track_at(1.0f), y) == -1);
    CHECK(tap(180.0f, 20.0f) == -1);
    CHECK(tap(20.0f, (float)(H - 10)) == -1);
    CHECK(s_card.bars[VOLUME].value == 60);
}

/* On the bar, at the top, at the bottom of the screen: how far the finger goes sideways is all
 * that counts, the bar's length being the whole range. */
static void a_slide_anywhere_moves_the_volume_by_steps(void)
{
    bring_the_volume_on(60, TEXTS_FR);
    CHECK(slide(track_at(0.6f), (float)s_card.bars[VOLUME].track_y, 0.20f) == 80);
    CHECK(slide(40.0f, 12.0f, -0.30f) == 50);
    CHECK(slide(300.0f, (float)(H - 6), -0.10f) == 40);
    /* By steps, the nearest: two points more are no change to take, three are a step. Each
     * touch starts from the volume there is, not from where the last slide stopped between two
     * steps: two points, then one, are not three. */
    CHECK(slide(100.0f, 200.0f, 0.02f) == -1);
    CHECK(slide(100.0f, 200.0f, 0.01f) == -1);
    CHECK(s_card.bars[VOLUME].value == 40);
    CHECK(slide(100.0f, 200.0f, 0.03f) == 45);
    CHECK(slide(100.0f, 200.0f, -0.03f) == 40);
    CHECK(s_card.bars[VOLUME].value == 40);
}

static void a_slide_is_followed_and_taken_once_the_finger_lifts(void)
{
    bring_the_volume_on(0, TEXTS_EN);
    const float from = 30.0f;
    const float y = 60.0f; /* far above the bar */
    layer_card_finger(&s_card, true, from, y);
    int previous = 0;
    int backwards = 0;
    int volume = -1;
    int taken_early = 0;
    for (int i = 1; i <= 40; i++) {
        /* Drifting up and down as a finger does, then far down the screen. */
        const float wobble = (float)(i % 5) * 7.0f + (i > 30 ? 200.0f : 0.0f);
        layer_card_finger(&s_card, true, from + span() * (float)i / 40.0f, y + wobble);
        backwards += s_card.bars[VOLUME].value < previous ? 1 : 0;
        previous = s_card.bars[VOLUME].value;
        taken_early += layer_card_take_bar(&s_card, VOLUME, &volume) ? 1 : 0;
    }
    CHECK(backwards == 0);
    CHECK(taken_early == 0); /* not while the finger is on it */
    CHECK(s_card.bars[VOLUME].value == 100);
    /* Back by half the bar's length: half the range. */
    layer_card_finger(&s_card, true, from + 0.5f * span(), y);
    CHECK(s_card.bars[VOLUME].value == 50);
    layer_card_finger(&s_card, false, from + 0.5f * span(), y);
    CHECK(layer_card_take_bar(&s_card, VOLUME, &volume) && volume == 50);
    CHECK(!layer_card_take_bar(&s_card, VOLUME, &volume)); /* once */
}

/* A finger that went on past an end owes nothing on its way back: the volume follows at once. */
static void past_an_end_the_way_back_counts_at_once(void)
{
    bring_the_volume_on(90, TEXTS_FR);
    const float x = 100.0f;
    layer_card_finger(&s_card, true, x, 100.0f);
    layer_card_finger(&s_card, true, x + 0.5f * span(), 100.0f); /* fifty more: the top */
    CHECK(s_card.bars[VOLUME].value == 100);
    layer_card_finger(&s_card, true, x + 0.4f * span(), 100.0f); /* ten back */
    CHECK(s_card.bars[VOLUME].value == 90);
    layer_card_finger(&s_card, true, x - 0.9f * span(), 100.0f); /* far down: the bottom */
    CHECK(s_card.bars[VOLUME].value == 0);
    layer_card_finger(&s_card, true, x - 0.8f * span(), 100.0f); /* ten up */
    CHECK(s_card.bars[VOLUME].value == 10);
    layer_card_finger(&s_card, false, x, 100.0f);
    int volume = -1;
    CHECK(layer_card_take_bar(&s_card, VOLUME, &volume) && volume == 10);
}

/* Moves smaller than a step add up: nothing of the way is lost between two steps. */
static void small_moves_add_up(void)
{
    bring_the_volume_on(0, TEXTS_FR);
    layer_card_finger(&s_card, true, 50.0f, 300.0f);
    const float half_a_point_px = span() / 200.0f;
    for (int i = 1; i <= 120; i++) {
        layer_card_finger(&s_card, true, 50.0f + half_a_point_px * (float)i, 300.0f);
    }
    CHECK(s_card.bars[VOLUME].value == 60);
    layer_card_finger(&s_card, false, 0.0f, 0.0f);
}

/* A reading that is no place moves nothing, and the slide goes on from the last place known. */
static void a_reading_that_is_no_place_moves_nothing(void)
{
    bring_the_volume_on(50, TEXTS_FR);
    layer_card_finger(&s_card, true, 100.0f, 100.0f);
    layer_card_finger(&s_card, true, NAN, 100.0f);
    layer_card_finger(&s_card, true, INFINITY, 100.0f);
    layer_card_finger(&s_card, true, -INFINITY, NAN);
    CHECK(s_card.bars[VOLUME].value == 50);
    layer_card_finger(&s_card, true, 100.0f + 0.2f * span(), 100.0f);
    CHECK(s_card.bars[VOLUME].value == 70);
    layer_card_finger(&s_card, false, 0.0f, 0.0f);
    /* A finger that lands nowhere known starts from the first place it is known to be. */
    layer_card_finger(&s_card, true, NAN, NAN);
    CHECK(s_card.bars[VOLUME].value == 70);
    layer_card_finger(&s_card, true, 200.0f, 100.0f);
    CHECK(s_card.bars[VOLUME].value == 70);
    layer_card_finger(&s_card, true, 200.0f - 0.2f * span(), 100.0f);
    CHECK(s_card.bars[VOLUME].value == 50);
    layer_card_finger(&s_card, false, 0.0f, 0.0f);
}

/* A bar with no length (bounds that leave it none) moves nothing; the page turns all the same. */
static void a_bar_with_no_length_moves_nothing(void)
{
    const int no_length[] = {W / 2 - DISPLAY_CARD_KNOB_PX, W / 2, W};
    for (size_t i = 0; i < sizeof(no_length) / sizeof(no_length[0]); i++) {
        layer_card_config_t cfg;
        layer_card_config_default(&cfg);
        cfg.bar_margin_px = no_length[i];
        layer_card_init(&s_card, &cfg, &text_font_small, W, H);
        const layer_card_bar_t volume = bar_of(TEXT_CARD_VOLUME, 50, TEXTS_FR);
        show_it_with(&volume, 1, TEXTS_FR);
        turn_to_its_bars();
        CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON && s_card.page == LAYER_CARD_BARS);
        CHECK(s_card.bars[VOLUME].track_x1 <= s_card.bars[VOLUME].track_x0);
        draw_all(); /* drawn without harm */
        layer_card_finger(&s_card, true, 60.0f, 200.0f);
        layer_card_finger(&s_card, true, 160.0f, 200.0f);
        layer_card_finger(&s_card, true, 20.0f, 200.0f);
        CHECK(s_card.bars[VOLUME].value == 50);
        layer_card_finger(&s_card, false, 20.0f, 200.0f);
        int taken = -1;
        CHECK(!layer_card_take_bar(&s_card, VOLUME, &taken));
    }
}

/* A tap, come and gone between two frames, gives the card its whole time again, on either page. */
static void a_tap_gives_it_its_whole_time_again(void)
{
    const layer_card_bar_t volume = bar_of(TEXT_CARD_VOLUME, 40, TEXTS_FR);
    for (int page = LAYER_CARD_ROWS; page <= LAYER_CARD_BARS; page++) {
        bring_it_on_with(&volume, 1, TEXTS_FR);
        if (page == LAYER_CARD_BARS) {
            turn_to_its_bars();
        }
        CHECK((int)s_card.page == page);
        layer_card_update(&s_card, DISPLAY_CARD_HOLD_MS - 200.0f, false);
        CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON);
        CHECK(tap(200.0f, 120.0f) == -1);
        layer_card_update(&s_card, DISPLAY_CARD_HOLD_MS - 100.0f, false);
        CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON);
        layer_card_update(&s_card, 200.0f, false);
        CHECK(layer_card_phase(&s_card) == LAYER_CARD_LEAVING);
    }
}

/* A finger anywhere on the card keeps it there, on its rows as on its bars. */
static void while_a_finger_is_on_the_card_it_stays(void)
{
    const layer_card_bar_t volume = bar_of(TEXT_CARD_VOLUME, 40, TEXTS_FR);
    for (int page = LAYER_CARD_ROWS; page <= LAYER_CARD_BARS; page++) {
        bring_it_on_with(&volume, 1, TEXTS_FR);
        if (page == LAYER_CARD_BARS) {
            turn_to_its_bars();
        }
        layer_card_finger(&s_card, true, 60.0f, 80.0f);
        for (float t = 0.0f; t < 2.0f * DISPLAY_CARD_HOLD_MS; t += FRAME_MS) {
            layer_card_update(&s_card, FRAME_MS, false);
        }
        CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON);
        layer_card_finger(&s_card, false, 60.0f, 80.0f);
        /* Lifted: its whole time again. */
        layer_card_update(&s_card, DISPLAY_CARD_HOLD_MS - 100.0f, false);
        CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON);
        layer_card_update(&s_card, 200.0f, false);
        CHECK(layer_card_phase(&s_card) == LAYER_CARD_LEAVING);
        /* On its way out, a finger brings it back, wherever it lands, on the page it was on. */
        CHECK(layer_card_finger(&s_card, true, 300.0f, 30.0f));
        CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON && (int)s_card.page == page);
        layer_card_finger(&s_card, false, 300.0f, 30.0f);
        CHECK(s_card.bars[VOLUME].value == 40);
    }
}

static void the_finger_goes_to_the_card_only_when_it_is_there(void)
{
    start();
    layer_card_row_t rows[5];
    const int count = rows_of(TEXTS_FR, rows);
    const layer_card_bar_t volume = bar_of(TEXT_CARD_VOLUME, 50, TEXTS_FR);
    CHECK(!layer_card_finger(&s_card, true, 180.0f, 330.0f)); /* no card: the eyes' */
    layer_card_show(&s_card, rows, count, &volume, 1);
    CHECK(!layer_card_finger(&s_card, true, 180.0f, 330.0f)); /* the face is still there */
    CHECK(!layer_card_finger(&s_card, true, 320.0f, 330.0f)); /* ... and its to stroke */
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_DARKENING);
    layer_card_update(&s_card, FRAME_MS, true);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_ON && s_card.page == LAYER_CARD_ROWS);
    CHECK(layer_card_finger(&s_card, true, 180.0f, 20.0f)); /* the card's, wherever it is */
    CHECK(layer_card_finger(&s_card, false, 180.0f, 20.0f));
    /* On its bars, and while its page turns to them, the card's too. */
    layer_card_next(&s_card);
    CHECK(layer_card_finger(&s_card, true, 180.0f, 20.0f));
    CHECK(layer_card_finger(&s_card, false, 180.0f, 20.0f));
    layer_card_update(&s_card, FRAME_MS, true);
    CHECK(s_card.page == LAYER_CARD_BARS);
    CHECK(layer_card_finger(&s_card, true, 180.0f, 20.0f));
    CHECK(layer_card_finger(&s_card, false, 180.0f, 20.0f));
    /* Gone, the finger is the eyes' again. */
    layer_card_next(&s_card);
    layer_card_update(&s_card, FRAME_MS, true);
    CHECK(layer_card_phase(&s_card) == LAYER_CARD_OFF);
    CHECK(!layer_card_finger(&s_card, true, 180.0f, 20.0f));
}

static void moving_the_volume_redraws_the_bar(void)
{
    bring_three_bars_on(20, 50, 40, TEXTS_DE);
    eyes_rect_t rects[2];
    CHECK(layer_card_dirty(&s_card, rects) == 0);
    draw_all();
    static uint8_t before[W * H];
    memcpy(before, s_cover, sizeof(before));
    /* A finger landing moves nothing: nothing to redraw. Sliding does. */
    layer_card_finger(&s_card, true, 60.0f, 10.0f);
    CHECK(layer_card_dirty(&s_card, rects) == 0);
    layer_card_finger(&s_card, true, 60.0f + 0.7f * span(), 10.0f);
    CHECK(s_card.bars[VOLUME].value == 90);
    const int count = layer_card_dirty(&s_card, rects);
    CHECK(count == 1);
    draw_all();
    /* Every pixel that changed lies in the rectangle sent, which is the bar's alone. */
    CHECK(changed_outside(before, &rects[0]) == 0);
    CHECK(memcmp(before, s_cover, sizeof(before)) != 0);
    CHECK(rects[0].y + rects[0].h <= s_card.bars[MIC].box.y);
    CHECK(rects[0].x % 2 == 0 && rects[0].y % 2 == 0 && rects[0].w % 2 == 0 && rects[0].h % 2 == 0);
    layer_card_presented(&s_card);
    CHECK(layer_card_dirty(&s_card, rects) == 0);
}

/* A long life of cards, shown, asked on, touched and slid across at random: it never sticks, the
 * panel is never asked dark for nothing, its page of bars never comes without a bar, and no bar
 * leaves its bounds. */
static void a_long_life_of_cards_never_sticks(void)
{
    start();
    layer_card_row_t rows[5];
    const int count = rows_of(TEXTS_DE, rows);
    layer_card_bar_t bars[BARS];
    bars_of(bars, 60, 50, 70, TEXTS_DE);
    uint32_t draw = 7u;
    float since_asked = 1e9f;
    bool down = false;
    float x = 0.0f;
    long stuck = 0;
    long dark_unasked = 0;
    long bars_without_a_bar = 0;
    long out_of_bounds = 0;
    long pages_turned = 0;
    long bars_set = 0;
    for (long step = 0; step < 600000; step++) {
        draw = draw * 1664525u + 1013904223u;
        const uint32_t dice = draw >> 20;
        if (dice < 12u) {
            const int with = (int)((draw >> 8) & 3u); /* now and then, with no bar */
            layer_card_show(&s_card, rows, count, bars, with == 0 ? 0 : BARS);
            since_asked = 0.0f;
        } else if (dice < 30u) {
            layer_card_next(&s_card);
            since_asked = 0.0f;
        } else if (dice < 74u) {
            down = !down;
            x = (float)((draw >> 4) % W);
        }
        if (down) {
            x += (float)((int)((draw >> 10) % 41u) - 20);
            layer_card_finger(&s_card, true, x, (float)((draw >> 2) % H));
            since_asked = 0.0f;
        } else {
            layer_card_finger(&s_card, false, 0.0f, 0.0f);
        }
        const layer_card_page_t page_before = s_card.page;
        const bool dark = ((draw >> 12) & 3u) == 0u && layer_card_wants_dark(&s_card);
        layer_card_update(&s_card, FRAME_MS, dark);
        since_asked += FRAME_MS;
        layer_card_presented(&s_card);
        pages_turned += page_before == LAYER_CARD_ROWS && s_card.page == LAYER_CARD_BARS ? 1 : 0;
        const float longest = 3.0f * DISPLAY_CARD_DARK_WAIT_MS + DISPLAY_CARD_HOLD_MS + 100.0f;
        stuck += layer_card_phase(&s_card) != LAYER_CARD_OFF && since_asked > longest ? 1 : 0;
        dark_unasked += layer_card_phase(&s_card) == LAYER_CARD_OFF &&
                                (layer_card_wants_dark(&s_card) || layer_card_hides_face(&s_card))
                            ? 1
                            : 0;
        bars_without_a_bar += layer_card_hides_face(&s_card) && s_card.page == LAYER_CARD_BARS &&
                                      s_card.bar_count == 0
                                  ? 1
                                  : 0;
        for (int b = 0; b < s_card.bar_count; b++) {
            const layer_card_bar_state_t *bar = &s_card.bars[b];
            out_of_bounds += bar->value < bar->lowest || bar->value > bar->highest ? 1 : 0;
            int value = 0;
            bars_set += layer_card_take_bar(&s_card, b, &value) ? 1 : 0;
        }
    }
    CHECK(stuck == 0);
    CHECK(dark_unasked == 0);
    CHECK(bars_without_a_bar == 0);
    CHECK(out_of_bounds == 0);
    /* The walk went everywhere: pages were turned and bars were set. */
    printf("     %ld pages turned, %ld bars set\n", pages_turned, bars_set);
    CHECK(pages_turned > 50 && bars_set > 50);
}

int main(void)
{
    RUN(it_comes_on_its_rows_and_its_bars_wait_behind);
    RUN(asked_on_from_its_rows_it_turns_to_its_bars_through_dark);
    RUN(shown_then_asked_on_twice_it_goes_round);
    RUN(a_finger_on_its_rows_when_its_page_turns_moves_no_bar);
    RUN(a_finger_that_lands_while_it_turns_moves_nothing);
    RUN(gone_from_its_bars_it_comes_back_on_its_rows);
    RUN(shown_again_on_its_bars_it_stays_on_them);
    RUN(with_no_bar_there_is_no_second_page);
    RUN(drawn_band_by_band_each_page_is_the_same_picture);
    RUN(two_dots_say_which_page_it_is_on);
    RUN(its_bars_sit_one_under_the_other_in_the_middle_of_their_page);
    RUN(a_bar_s_track_is_as_thick_as_said_and_round_at_its_ends);
    RUN(each_bar_moves_under_the_finger_that_lands_nearest);
    RUN(a_bar_keeps_within_its_bounds_and_its_length_is_its_range);
    RUN(a_bar_reaches_both_its_ends_whatever_its_bounds);
    RUN(a_bar_s_value_is_told_while_a_finger_moves_it);
    RUN(a_bar_that_is_no_more_is_not_moved);
    RUN(a_touch_that_does_not_move_changes_nothing);
    RUN(a_slide_anywhere_moves_the_volume_by_steps);
    RUN(a_slide_is_followed_and_taken_once_the_finger_lifts);
    RUN(past_an_end_the_way_back_counts_at_once);
    RUN(small_moves_add_up);
    RUN(a_reading_that_is_no_place_moves_nothing);
    RUN(a_bar_with_no_length_moves_nothing);
    RUN(a_tap_gives_it_its_whole_time_again);
    RUN(while_a_finger_is_on_the_card_it_stays);
    RUN(the_finger_goes_to_the_card_only_when_it_is_there);
    RUN(moving_the_volume_redraws_the_bar);
    RUN(there_is_no_card_until_one_is_shown);
    RUN(it_comes_through_dark_and_goes_the_same_way);
    RUN(asked_on_from_its_last_page_it_goes_at_once_and_stays_gone);
    RUN(asked_away_under_a_finger_it_keeps_what_the_finger_set);
    RUN(shown_again_while_it_goes_it_is_wanted_again);
    RUN(it_never_waits_for_dark_for_ever);
    RUN(shown_again_it_stays_longer_with_its_new_rows);
    RUN(its_rows_are_whole_on_the_screen_in_every_language);
    RUN(it_is_centred_and_its_labels_are_dimmer);
    RUN(a_row_too_wide_is_cut_and_at_most_its_rows_are_kept);
    RUN(a_long_life_of_cards_never_sticks);
    return test_summary("test_layer_card");
}

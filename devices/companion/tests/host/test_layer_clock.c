/* sources: components/display_out/src components/eyes_core/src components/texts/src */
/* The listening clock: how long the companion has been listening, beside the dot. */
#include "display_out/layer_clock.h"

#include <math.h>
#include <stdlib.h>
#include <string.h>

#include "constants.h"
#include "display_out/layer_dot.h"
#include "test.h"

#define SCREEN_W 368
#define SCREEN_H 448
#define FRAME_MS (1000.0f / 60.0f)

static layer_clock_t s_clock;
static uint8_t s_band[SCREEN_W * SCREEN_H];

static const layer_dot_look_t k_dot = {.cx = 330, .cy = 38, .level = 80, .listening = true,
                                       .shown = true};

static void start(void)
{
    layer_clock_config_t cfg;
    layer_clock_config_default(&cfg);
    layer_clock_init(&s_clock, &cfg, &text_font_small, SCREEN_W, SCREEN_H);
}

/* Frames of a given length, the clock moved and presented as the display does. */
static int run(float ms, const layer_dot_look_t *dot)
{
    int redrawn = 0;
    for (float t = 0.0f; t < ms; t += FRAME_MS) {
        layer_clock_update(&s_clock, FRAME_MS, dot);
        eyes_rect_t rects[2];
        redrawn += layer_clock_dirty(&s_clock, rects) > 0 ? 1 : 0;
        layer_clock_presented(&s_clock);
    }
    return redrawn;
}

static void the_clock_tells_minutes_and_seconds(void)
{
    const struct {
        uint32_t seconds;
        const char *text;
    } cases[] = {
        {0, "0:00"},       {7, "0:07"},       {127, "2:07"},           {3599, "59:59"},
        {3600, "1:00:00"}, {3725, "1:02:05"}, {400000, "99:59:59"},
    };
    for (unsigned i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
        char text[LAYER_CLOCK_TEXT_BYTES];
        layer_clock_format(cases[i].seconds, text, sizeof(text));
        CHECK(strcmp(text, cases[i].text) == 0);
    }
}

/* It counts from the moment the listening starts, and starts again from nothing next time. */
static void the_clock_counts_from_when_the_listening_starts(void)
{
    start();
    run(2000.0f, &k_dot);
    CHECK(!layer_clock_look(&s_clock)->shown); /* not listening: nothing */
    layer_clock_set(&s_clock, true);
    run(61500.0f, &k_dot);
    CHECK(layer_clock_look(&s_clock)->shown);
    CHECK(strcmp(layer_clock_look(&s_clock)->text, "1:01") == 0);
    layer_clock_set(&s_clock, false);
    run(2000.0f, &k_dot);
    CHECK(!layer_clock_look(&s_clock)->shown);
    layer_clock_set(&s_clock, true);
    run(500.0f, &k_dot);
    CHECK(strcmp(layer_clock_look(&s_clock)->text, "0:00") == 0);
}

/* It stands at the dot's left, its middle on the dot's, and moves when the dot moves. */
static void it_stands_left_of_the_dot_and_moves_with_it(void)
{
    start();
    layer_clock_set(&s_clock, true);
    run(1000.0f, &k_dot);
    const eyes_rect_t box = layer_clock_look(&s_clock)->box;
    CHECK(box.w > 0 && box.h > 0);
    CHECK(box.x + box.w <= k_dot.cx - (int)DISPLAY_DOT_RADIUS_PX - 2);
    CHECK(box.x + box.w >= k_dot.cx - (int)DISPLAY_DOT_RADIUS_PX - 2 * DISPLAY_CLOCK_GAP_PX);
    const int middle = box.y + box.h / 2;
    CHECK(middle >= k_dot.cy - 6 && middle <= k_dot.cy + 6);
    layer_dot_look_t moved = k_dot;
    moved.cx = (int16_t)(moved.cx - 4);
    moved.cy = (int16_t)(moved.cy + 4);
    run(100.0f, &moved);
    const eyes_rect_t after = layer_clock_look(&s_clock)->box;
    CHECK(after.x - box.x >= -6 && after.x - box.x <= -2);
    CHECK(after.y - box.y >= 2 && after.y - box.y <= 6);
}

/* It comes and goes with a fade: never a flash. */
static void it_fades_in_and_out(void)
{
    start();
    layer_clock_set(&s_clock, true);
    run(FRAME_MS, &k_dot);
    const uint8_t first = layer_clock_look(&s_clock)->alpha;
    CHECK(first > 0 && first < DISPLAY_CLOCK_LIGHT / 2);
    run(DISPLAY_CLOCK_FADE_MS + 100.0f, &k_dot);
    CHECK(layer_clock_look(&s_clock)->alpha == DISPLAY_CLOCK_LIGHT);
    layer_clock_set(&s_clock, false);
    run(FRAME_MS, &k_dot);
    const uint8_t going = layer_clock_look(&s_clock)->alpha;
    CHECK(going > DISPLAY_CLOCK_LIGHT / 2 && going < DISPLAY_CLOCK_LIGHT);
    CHECK(layer_clock_look(&s_clock)->shown);
    run(DISPLAY_CLOCK_FADE_MS + 100.0f, &k_dot);
    CHECK(!layer_clock_look(&s_clock)->shown);
}

/* Once there, it redraws when its text changes: once a second, not every frame. */
static void it_redraws_once_a_second(void)
{
    start();
    layer_clock_set(&s_clock, true);
    run(1000.0f, &k_dot);
    const int redrawn = run(5000.0f, &k_dot);
    CHECK(redrawn >= 4 && redrawn <= 6);
}

/* Its figures keep their places: a 1 and an 8 take as much room, the text never shifts (until
 * ten minutes, when a figure is added at its left). */
static void its_figures_never_shift(void)
{
    start();
    layer_clock_set(&s_clock, true);
    run(1000.0f, &k_dot);
    const eyes_rect_t first = layer_clock_look(&s_clock)->box;
    for (int second = 1; second < 599; second++) {
        run(1000.0f, &k_dot);
        const eyes_rect_t now = layer_clock_look(&s_clock)->box;
        CHECK(now.x == first.x && now.w == first.w && now.y == first.y && now.h == first.h);
    }
}

/* Drawn dim, white like the eyes, within its box, never darker than what is under it. */
static void it_draws_dim_within_its_box(void)
{
    start();
    layer_clock_set(&s_clock, true);
    run(2000.0f, &k_dot);
    const eyes_rect_t whole = {0, 0, SCREEN_W, SCREEN_H};
    memset(s_band, 0, sizeof(s_band));
    s_band[0] = 200; /* something already lit, elsewhere */
    layer_clock_draw(&s_clock, &whole, s_band, SCREEN_W);
    const eyes_rect_t box = layer_clock_look(&s_clock)->box;
    int lit = 0;
    int brightest = 0;
    int outside = 0;
    for (int y = 0; y < SCREEN_H; y++) {
        for (int x = 0; x < SCREEN_W; x++) {
            const int value = s_band[y * SCREEN_W + x];
            const bool inside =
                x >= box.x && x < box.x + box.w && y >= box.y && y < box.y + box.h;
            if (inside) {
                lit += value > 0 ? 1 : 0;
                brightest = value > brightest ? value : brightest;
            } else if (!(x == 0 && y == 0)) {
                outside += value > 0 ? 1 : 0;
            }
        }
    }
    CHECK(lit > 40);
    CHECK(brightest <= DISPLAY_CLOCK_LIGHT && brightest > DISPLAY_CLOCK_LIGHT / 2);
    CHECK(outside == 0);
    CHECK(s_band[0] == 200);
}

/* A frame that says it lasted days, or forever, or nothing a number can tell: the clock shows its
 * longest count and goes on, never anything else. */
static void absurd_frame_times_are_survived(void)
{
    start();
    layer_clock_set(&s_clock, true);
    layer_clock_update(&s_clock, 3.0e9f, &k_dot);
    CHECK(strcmp(layer_clock_look(&s_clock)->text, "99:59:59") == 0);
    layer_clock_update(&s_clock, INFINITY, &k_dot);
    layer_clock_update(&s_clock, NAN, &k_dot);
    layer_clock_update(&s_clock, -5.0f, &k_dot);
    CHECK(strcmp(layer_clock_look(&s_clock)->text, "99:59:59") == 0);
    layer_clock_set(&s_clock, false);
    layer_clock_update(&s_clock, 1.0e9f, &k_dot);
    CHECK(!layer_clock_look(&s_clock)->shown);
    layer_clock_set(&s_clock, true);
    run(1500.0f, &k_dot);
    CHECK(strcmp(layer_clock_look(&s_clock)->text, "0:01") == 0);
}

/* Whatever the dot's place, the clock stays inside the screen, on even pixels. */
static void it_stays_inside_the_screen(void)
{
    start();
    layer_clock_set(&s_clock, true);
    const layer_dot_look_t corner = {.cx = 8, .cy = 3, .level = 80, .listening = true,
                                     .shown = true};
    run(4000.0f, &corner);
    const layer_clock_look_t *look = layer_clock_look(&s_clock);
    const eyes_rect_t box = look->box;
    CHECK(box.x >= 0 && box.y >= 0 && box.x + box.w <= SCREEN_W && box.y + box.h <= SCREEN_H);
    CHECK(box.x % 2 == 0 && box.y % 2 == 0 && box.w % 2 == 0 && box.h % 2 == 0);
    /* The text itself whole on the screen, not cut by its edge. */
    CHECK(look->x >= box.x && look->baseline - text_font_small.ascent >= box.y);
    eyes_rect_t rects[2];
    layer_clock_set(&s_clock, false);
    layer_clock_update(&s_clock, FRAME_MS, &corner);
    const int count = layer_clock_dirty(&s_clock, rects);
    for (int i = 0; i < count; i++) {
        CHECK(rects[i].x >= 0 && rects[i].y >= 0 && rects[i].x + rects[i].w <= SCREEN_W &&
              rects[i].y + rects[i].h <= SCREEN_H);
    }
}

static const char COST[] = "0,0450 \xE2\x82\xAC / 2,00 \xE2\x82\xAC";

/* The person's meter (design 2026-12-17): a note under the clock, its right end on the clock's,
 * the clock where it stood; none, nothing more. */
static void a_note_stands_under_the_clock_without_moving_it(void)
{
    start();
    layer_clock_set(&s_clock, true);
    run(1000.0f, &k_dot);
    const layer_clock_look_t before = *layer_clock_look(&s_clock);
    CHECK(before.note[0] == '\0');
    layer_clock_set_note(&s_clock, COST);
    run(100.0f, &k_dot);
    const layer_clock_look_t *look = layer_clock_look(&s_clock);
    CHECK(strcmp(look->note, COST) == 0);
    CHECK(look->x == before.x && look->baseline == before.baseline);
    CHECK(look->note_baseline >= look->baseline + text_font_small.ascent);
    CHECK(look->note_x < look->x); /* wider than « 0:01 », it starts further left */
    /* The box holds both lines whole. */
    CHECK(look->box.x <= look->note_x - 1 && look->box.y <= before.box.y);
    CHECK(look->box.y + look->box.h >= look->note_baseline + text_font_small.descent);
    layer_clock_set_note(&s_clock, "");
    run(100.0f, &k_dot);
    look = layer_clock_look(&s_clock);
    CHECK(look->note[0] == '\0' && look->box.x == before.box.x && look->box.w == before.box.w &&
          look->box.h == before.box.h);
}

static void a_note_that_changes_is_redrawn_its_figures_in_place(void)
{
    start();
    layer_clock_set(&s_clock, true);
    run(1000.0f, &k_dot);
    layer_clock_set_note(&s_clock, "0,0111 \xE2\x82\xAC");
    run(100.0f, &k_dot);
    const int16_t x = layer_clock_look(&s_clock)->note_x;
    layer_clock_set_note(&s_clock, "0,0888 \xE2\x82\xAC");
    layer_clock_update(&s_clock, 1.0f, &k_dot);
    eyes_rect_t rects[2];
    CHECK(layer_clock_dirty(&s_clock, rects) > 0);
    layer_clock_presented(&s_clock);
    CHECK(layer_clock_look(&s_clock)->note_x == x); /* a 1 and an 8 take the same room */
    /* A note longer than the layer keeps is cut where no character is split: here the room
     * ends inside a €, which goes whole. */
    char longer[LAYER_CLOCK_NOTE_BYTES + 8];
    const size_t before_euro = LAYER_CLOCK_NOTE_BYTES - 2;
    memset(longer, '9', before_euro);
    memcpy(longer + before_euro, "\xE2\x82\xAC" "99", 6);
    layer_clock_set_note(&s_clock, longer);
    run(100.0f, &k_dot);
    const char *note = layer_clock_look(&s_clock)->note;
    CHECK(strlen(note) == before_euro && note[before_euro - 1] == '9');
}

static void a_note_stays_inside_the_screen(void)
{
    start();
    layer_clock_set(&s_clock, true);
    layer_clock_set_note(&s_clock, COST);
    const layer_dot_look_t corner = {.cx = 8, .cy = SCREEN_H - 3, .level = 80,
                                     .listening = true, .shown = true};
    run(1000.0f, &corner);
    const layer_clock_look_t *look = layer_clock_look(&s_clock);
    const eyes_rect_t box = look->box;
    CHECK(box.x >= 0 && box.y >= 0 && box.x + box.w <= SCREEN_W && box.y + box.h <= SCREEN_H);
    CHECK(look->note_x >= box.x && look->x >= box.x);
    CHECK(look->note_baseline + text_font_small.descent <= box.y + box.h);
    CHECK(look->baseline - text_font_small.ascent >= box.y);
}

/* --- The hour of the day and the date, while nothing is counted -------------------------- */

static const char DATE[] = "23 d\xC3\xA9" "c.";

/* How wide a line stands, each character in its cell: a figure in the widest figure's. */
static int cells_width(const char *utf8)
{
    int figure = 0;
    for (uint32_t c = '0'; c <= '9'; c++) {
        const int advance = text_glyph_or_replacement(&text_font_small, c)->advance;
        figure = advance > figure ? advance : figure;
    }
    int width = 0;
    for (uint32_t c = text_next(&utf8); c != 0; c = text_next(&utf8)) {
        width += c >= '0' && c <= '9' ? figure
                                      : text_glyph_or_replacement(&text_font_small, c)->advance;
    }
    return width;
}

/* Lit pixels of the clock as it is now, drawn whole; and those outside its box. */
static int lit_pixels(int *outside)
{
    const eyes_rect_t whole = {0, 0, SCREEN_W, SCREEN_H};
    const eyes_rect_t box = layer_clock_look(&s_clock)->box;
    memset(s_band, 0, sizeof(s_band));
    layer_clock_draw(&s_clock, &whole, s_band, SCREEN_W);
    int lit = 0;
    *outside = 0;
    for (int y = 0; y < SCREEN_H; y++) {
        for (int x = 0; x < SCREEN_W; x++) {
            if (s_band[y * SCREEN_W + x] == 0) {
                continue;
            }
            lit++;
            *outside += x >= box.x && x < box.x + box.w && y >= box.y && y < box.y + box.h ? 0 : 1;
        }
    }
    return lit;
}

/* Two figures each, so that it never shifts; none for a minute that is none. */
static void the_hour_is_told_in_two_figures_each(void)
{
    const struct {
        int minute;
        const char *text;
    } cases[] = {
        {0, "00:00"}, {545, "09:05"}, {864, "14:24"}, {1439, "23:59"}, {-1, ""}, {1440, ""},
    };
    for (unsigned i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
        char text[LAYER_CLOCK_TEXT_BYTES] = "kept";
        layer_clock_format_hour(cases[i].minute, text, sizeof(text));
        CHECK(strcmp(text, cases[i].text) == 0);
    }
    char small[4] = "zzz";
    layer_clock_format_hour(864, small, sizeof(small));
    CHECK(strcmp(small, "14:") == 0); /* cut, terminated */
}

/* While nothing is counted, the hour and the date stand side by side in the middle of the top,
 * the hour first: on the dot's line, at a count's light, moving as the dot moves. No hour (the
 * time unknown, the night): nothing, no date. */
static void at_rest_the_hour_and_the_date_stand_in_the_middle_of_the_top(void)
{
    const int hour_width = cells_width("14:24");
    const int date_width = cells_width(DATE);
    const int pair = hour_width + DISPLAY_CLOCK_DATE_GAP_PX + date_width;
    start();
    layer_clock_set(&s_clock, true);
    run(1000.0f, &k_dot);
    const layer_clock_look_t count = *layer_clock_look(&s_clock);
    start();
    run(1000.0f, &k_dot);
    CHECK(!layer_clock_look(&s_clock)->shown); /* no hour given: nothing, as before */
    layer_clock_set_wall(&s_clock, "14:24", DATE);
    run(1000.0f, &k_dot);
    const layer_clock_look_t *look = layer_clock_look(&s_clock);
    CHECK(look->shown && look->alpha == DISPLAY_CLOCK_LIGHT);
    CHECK(strcmp(look->text, "14:24") == 0 && strcmp(look->date, DATE) == 0);
    CHECK(look->note[0] == '\0');
    CHECK(look->baseline == count.baseline); /* on the dot's line, as a count is */
    CHECK(look->date_x == look->x + hour_width + DISPLAY_CLOCK_DATE_GAP_PX);
    CHECK(abs(2 * look->x + pair - SCREEN_W) <= 1); /* their middle on the screen's */
    CHECK(look->box.x <= look->x - 1 && look->box.x + look->box.w >= look->date_x + date_width);
    CHECK(look->box.y == count.box.y && look->box.h == count.box.h);
    int outside = 0;
    const int pair_lit = lit_pixels(&outside);
    CHECK(pair_lit > 80 && outside == 0);
    /* They move as the dot moves, across and down: nothing marks the panel. */
    const int16_t x = look->x;
    layer_dot_look_t moved = k_dot;
    moved.cx = (int16_t)(moved.cx - 4);
    moved.dx = -4;
    moved.cy = (int16_t)(moved.cy + 4);
    run(100.0f, &moved);
    CHECK(layer_clock_look(&s_clock)->x == x - 4);
    CHECK(layer_clock_look(&s_clock)->baseline == count.baseline + 4);
    /* The hour alone stands in the middle too. */
    layer_clock_set_wall(&s_clock, "14:24", "");
    run(100.0f, &k_dot);
    look = layer_clock_look(&s_clock);
    CHECK(look->date[0] == '\0' && abs(2 * look->x + hour_width - SCREEN_W) <= 1);
    CHECK(lit_pixels(&outside) < pair_lit - 40 && outside == 0); /* the date's ink is gone */
    layer_clock_set_wall(&s_clock, "", DATE);
    run(1000.0f, &k_dot);
    CHECK(!layer_clock_look(&s_clock)->shown);
}

/* A count and the hour never show together: one goes before the other comes, the text never
 * changes under the eye, and the date is never beside a count. */
static void a_count_and_the_hour_never_show_together(void)
{
    start();
    layer_clock_set_wall(&s_clock, "14:24", DATE);
    run(1000.0f, &k_dot);
    CHECK(strcmp(layer_clock_look(&s_clock)->text, "14:24") == 0);
    layer_clock_set(&s_clock, true);
    int changed_lit = 0;
    int date_beside_a_count = 0;
    bool was_hour = true;
    uint8_t light_before = layer_clock_look(&s_clock)->alpha;
    for (float t = 0.0f; t < 1500.0f; t += FRAME_MS) {
        layer_clock_update(&s_clock, FRAME_MS, &k_dot);
        const layer_clock_look_t *look = layer_clock_look(&s_clock);
        const bool is_hour = strcmp(look->text, "14:24") == 0;
        changed_lit += is_hour != was_hour && light_before > DISPLAY_CLOCK_LIGHT / 8 ? 1 : 0;
        date_beside_a_count += !is_hour && look->date[0] != '\0' ? 1 : 0;
        was_hour = is_hour;
        light_before = look->alpha;
        layer_clock_presented(&s_clock);
    }
    CHECK(changed_lit == 0 && date_beside_a_count == 0 && !was_hour);
    const layer_clock_look_t *look = layer_clock_look(&s_clock);
    CHECK(look->shown && look->alpha == DISPLAY_CLOCK_LIGHT && strcmp(look->text, "0:01") == 0);
    layer_clock_set(&s_clock, false);
    run(FRAME_MS, &k_dot);
    CHECK(strcmp(layer_clock_look(&s_clock)->text, "0:01") == 0); /* the count goes first */
    run(1500.0f, &k_dot);
    look = layer_clock_look(&s_clock);
    CHECK(look->shown && look->alpha == DISPLAY_CLOCK_LIGHT);
    CHECK(strcmp(look->text, "14:24") == 0 && strcmp(look->date, DATE) == 0);
}

/* A dot in the middle of the top stands in their way: the hour goes at its left, where a count
 * ends, and the date at its right; a dot that only brushes their line parts them as well. */
static void a_dot_in_their_way_has_the_hour_at_its_left_and_the_date_at_its_right(void)
{
    const int hour_width = cells_width("14:24");
    const int date_width = cells_width(DATE);
    const int dot_edge = (int)DISPLAY_DOT_RADIUS_PX + DISPLAY_CLOCK_GAP_PX;
    const layer_dot_look_t middle = {.cx = SCREEN_W / 2, .cy = 38, .level = 80, .shown = true};
    start();
    layer_clock_set(&s_clock, true);
    run(1000.0f, &middle);
    const layer_clock_look_t count = *layer_clock_look(&s_clock);
    start();
    layer_clock_set_wall(&s_clock, "14:24", DATE);
    run(1000.0f, &middle);
    const layer_clock_look_t *look = layer_clock_look(&s_clock);
    CHECK(look->x + hour_width == middle.cx - dot_edge);
    CHECK(look->x + hour_width == count.x + cells_width(count.text));
    CHECK(look->date_x == middle.cx + dot_edge);
    CHECK(look->baseline == count.baseline);
    CHECK(look->box.x <= look->x - 1 && look->box.x + look->box.w >= look->date_x + date_width);
    int outside = 0;
    CHECK(lit_pixels(&outside) > 80 && outside == 0);
    /* The hour alone keeps its side of the dot. */
    layer_clock_set_wall(&s_clock, "14:24", "");
    run(100.0f, &middle);
    CHECK(layer_clock_look(&s_clock)->x + hour_width == middle.cx - dot_edge);
    /* A dot off the middle, yet on their line. */
    const layer_dot_look_t brushing = {.cx = SCREEN_W / 2 + 60, .cy = 38, .level = 80,
                                       .shown = true};
    start();
    layer_clock_set_wall(&s_clock, "14:24", DATE);
    run(1000.0f, &brushing);
    look = layer_clock_look(&s_clock);
    CHECK(look->x + hour_width == brushing.cx - dot_edge);
    CHECK(look->date_x == brushing.cx + dot_edge);
}

/* Nothing is redrawn while the minute lasts; a new minute redraws once, its figures in place. */
static void a_new_minute_redraws_the_hour_once(void)
{
    start();
    layer_clock_set_wall(&s_clock, "14:21", DATE);
    run(1000.0f, &k_dot);
    const eyes_rect_t box = layer_clock_look(&s_clock)->box;
    CHECK(run(5000.0f, &k_dot) == 0);
    layer_clock_set_wall(&s_clock, "14:28", DATE);
    CHECK(run(5000.0f, &k_dot) == 1);
    const eyes_rect_t now = layer_clock_look(&s_clock)->box;
    CHECK(now.x == box.x && now.w == box.w && now.y == box.y && now.h == box.h);
    layer_clock_set_wall(&s_clock, "14:28", "24 d\xC3\xA9" "c.");
    CHECK(run(5000.0f, &k_dot) == 1); /* a new day redraws once too */
}

/* The meter's note is a count's: an hour never carries it, and its line takes no room. */
static void the_note_is_the_count_s_alone(void)
{
    start();
    layer_clock_set_wall(&s_clock, "14:24", DATE);
    run(1000.0f, &k_dot);
    const eyes_rect_t box = layer_clock_look(&s_clock)->box;
    layer_clock_set_note(&s_clock, COST);
    run(100.0f, &k_dot);
    const layer_clock_look_t *look = layer_clock_look(&s_clock);
    CHECK(look->shown && look->note[0] == '\0');
    CHECK(look->box.y == box.y && look->box.h == box.h && look->box.x == box.x);
    layer_clock_set(&s_clock, true);
    run(1500.0f, &k_dot);
    CHECK(strcmp(layer_clock_look(&s_clock)->note, COST) == 0); /* the count has its note */
}

/* Whatever the dot's place, the hour and its date stay inside the screen, whole and apart. */
static void the_hour_and_its_date_stay_inside_the_screen(void)
{
    const int hour_width = cells_width("14:24");
    const int date_width = cells_width(DATE);
    const int16_t places[][2] = {
        {8, 3},
        {SCREEN_W - 8, 3},
        {8, SCREEN_H - 3},
        {SCREEN_W - 8, SCREEN_H - 3},
        {SCREEN_W / 2, 38},
        {60, 38},
        {SCREEN_W - 60, 38},
    };
    for (unsigned i = 0; i < sizeof(places) / sizeof(places[0]); i++) {
        const layer_dot_look_t dot = {.cx = places[i][0], .cy = places[i][1], .level = 80,
                                      .shown = true};
        start();
        layer_clock_set_wall(&s_clock, "14:24", DATE);
        run(1000.0f, &dot);
        const layer_clock_look_t *look = layer_clock_look(&s_clock);
        const eyes_rect_t box = look->box;
        CHECK(box.x >= 0 && box.y >= 0 && box.x + box.w <= SCREEN_W && box.y + box.h <= SCREEN_H);
        CHECK(box.x % 2 == 0 && box.y % 2 == 0 && box.w % 2 == 0 && box.h % 2 == 0);
        CHECK(look->x >= box.x && look->x + hour_width <= box.x + box.w);
        CHECK(look->date_x >= box.x && look->date_x + date_width <= box.x + box.w);
        CHECK(look->baseline - text_font_small.ascent >= box.y);
        /* Apart: the date wholly before the hour, or wholly after it. */
        CHECK(look->date_x + date_width <= look->x || look->date_x >= look->x + hour_width);
        int outside = 0;
        CHECK(lit_pixels(&outside) > 80 && outside == 0);
    }
}

static uint8_t s_whole[SCREEN_W * SCREEN_H];

/* The clock drawn strip by strip of a given size, each strip as its own band: how many pixels
 * differ from the clock drawn whole. */
static long strips_differ(int strip_w, int strip_h)
{
    const eyes_rect_t all = {0, 0, SCREEN_W, SCREEN_H};
    memset(s_whole, 0, sizeof(s_whole));
    layer_clock_draw(&s_clock, &all, s_whole, SCREEN_W);
    memset(s_band, 0, sizeof(s_band));
    static uint8_t strip[SCREEN_W * SCREEN_H];
    for (int y = 0; y < SCREEN_H; y += strip_h) {
        for (int x = 0; x < SCREEN_W; x += strip_w) {
            const int w = SCREEN_W - x < strip_w ? SCREEN_W - x : strip_w;
            const int h = SCREEN_H - y < strip_h ? SCREEN_H - y : strip_h;
            const eyes_rect_t band = {(int16_t)x, (int16_t)y, (int16_t)w, (int16_t)h};
            memset(strip, 0, (size_t)w * (size_t)h);
            layer_clock_draw(&s_clock, &band, strip, w);
            for (int row = 0; row < h; row++) {
                memcpy(s_band + (y + row) * SCREEN_W + x, strip + row * w, (size_t)w);
            }
        }
    }
    long differ = 0;
    for (int i = 0; i < SCREEN_W * SCREEN_H; i++) {
        differ += s_band[i] != s_whole[i] ? 1 : 0;
    }
    return differ;
}

/* A band draws its own part and no other: whatever the bands' size and wherever they cut, the
 * hour and its date, then a count and its note, come out as when drawn whole. (A band the clock
 * does not reach is given back at once: the face's bands, sent at every frame, cost it nothing.) */
static void drawn_strip_by_strip_it_is_the_same_picture(void)
{
    const layer_dot_look_t middle = {.cx = SCREEN_W / 2, .cy = 38, .level = 80, .shown = true};
    const int strips[][2] = {{1, SCREEN_H}, {SCREEN_W, 1}, {3, 5}, {7, 2}, {12, 12}, {64, 16}};
    for (int scene = 0; scene < 3; scene++) {
        start();
        layer_clock_set_wall(&s_clock, "14:24", DATE);
        if (scene == 2) {
            layer_clock_set_note(&s_clock, COST);
            layer_clock_set(&s_clock, true);
        }
        run(1500.0f, scene == 1 ? &middle : &k_dot);
        int outside = 0;
        CHECK(lit_pixels(&outside) > 80);
        for (unsigned i = 0; i < sizeof(strips) / sizeof(strips[0]); i++) {
            CHECK(strips_differ(strips[i][0], strips[i][1]) == 0);
        }
    }
}

/* An hour or a date longer than the layer keeps is cut where no character is split. */
static void a_date_too_long_is_cut_between_two_characters(void)
{
    char longer[LAYER_CLOCK_DATE_BYTES + 8];
    const size_t before = LAYER_CLOCK_DATE_BYTES - 2;
    memset(longer, '9', before);
    memcpy(longer + before, "\xC3\xA9" "99", 5);
    start();
    layer_clock_set_wall(&s_clock, "14:24", longer);
    run(1000.0f, &k_dot);
    const char *date = layer_clock_look(&s_clock)->date;
    CHECK(strlen(date) == before && date[before - 1] == '9');
    layer_clock_set_wall(&s_clock, "123456789012345", "");
    run(100.0f, &k_dot);
    CHECK(strlen(layer_clock_look(&s_clock)->text) == LAYER_CLOCK_TEXT_BYTES - 1);
    layer_clock_set_wall(&s_clock, NULL, NULL);
    run(1000.0f, &k_dot);
    CHECK(!layer_clock_look(&s_clock)->shown);
}

int main(void)
{
    RUN(the_hour_is_told_in_two_figures_each);
    RUN(at_rest_the_hour_and_the_date_stand_in_the_middle_of_the_top);
    RUN(a_count_and_the_hour_never_show_together);
    RUN(a_dot_in_their_way_has_the_hour_at_its_left_and_the_date_at_its_right);
    RUN(a_new_minute_redraws_the_hour_once);
    RUN(the_note_is_the_count_s_alone);
    RUN(the_hour_and_its_date_stay_inside_the_screen);
    RUN(drawn_strip_by_strip_it_is_the_same_picture);
    RUN(a_date_too_long_is_cut_between_two_characters);
    RUN(the_clock_tells_minutes_and_seconds);
    RUN(the_clock_counts_from_when_the_listening_starts);
    RUN(it_stands_left_of_the_dot_and_moves_with_it);
    RUN(it_fades_in_and_out);
    RUN(it_redraws_once_a_second);
    RUN(its_figures_never_shift);
    RUN(it_draws_dim_within_its_box);
    RUN(absurd_frame_times_are_survived);
    RUN(it_stays_inside_the_screen);
    RUN(a_note_stands_under_the_clock_without_moving_it);
    RUN(a_note_that_changes_is_redrawn_its_figures_in_place);
    RUN(a_note_stays_inside_the_screen);
    return test_summary("test_layer_clock");
}

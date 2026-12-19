/* sources: components/display_out/src components/eyes_core/src components/texts/src */
/* The listening clock: how long the companion has been listening, beside the dot. */
#include "display_out/layer_clock.h"

#include <math.h>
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

int main(void)
{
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

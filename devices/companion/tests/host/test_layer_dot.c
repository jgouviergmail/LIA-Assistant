/* sources: components/display_out/src components/eyes_core/src components/texts/src */
/* The listening dot: where it is, how it lives, what it asks to redraw, how it is drawn. */
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#include "constants.h"
#include "display_out/frame_plan.h"
#include "display_out/layer_dot.h"
#include "test.h"

#define W 368
#define H 448
#define GAMMA 2.2f
#define FRAME_MS (1000.0f / 60.0f)
#define MINUTE_MS 60000.0f

static layer_dot_t s_dot;
static uint16_t s_screen[W * H];
static uint16_t s_reference[W * H];

static void start(bool shown, bool listening)
{
    layer_dot_config_t cfg;
    layer_dot_config_default(&cfg);
    layer_dot_init(&s_dot, &cfg, W, H, GAMMA);
    layer_dot_set(&s_dot, shown, listening);
}

static const layer_dot_look_t *look(void)
{
    return layer_dot_look(&s_dot);
}

static void fill(uint16_t value)
{
    for (int i = 0; i < W * H; i++) {
        s_screen[i] = value;
    }
}

static void draw_all(void)
{
    const eyes_rect_t all = {0, 0, W, H};
    layer_dot_draw(&s_dot, &all, s_screen, W);
}

/* A panel pixel (high byte first) back in the order a program reads, and its channels. */
static unsigned reading(uint16_t pixel)
{
    return ((unsigned)(pixel >> 8) | ((unsigned)(pixel & 0xFFu) << 8)) & 0xFFFFu;
}

static unsigned red_of(uint16_t pixel)
{
    return reading(pixel) >> 11;
}

static unsigned green_of(uint16_t pixel)
{
    return (reading(pixel) >> 5) & 63u;
}

static unsigned blue_of(uint16_t pixel)
{
    return reading(pixel) & 31u;
}

/* The light a channel's code emits, a share of its full light. */
static float light_of(unsigned code, unsigned full)
{
    return powf((float)code / (float)full, GAMMA);
}

static int lit_pixels(void)
{
    int lit = 0;
    for (int i = 0; i < W * H; i++) {
        lit += s_screen[i] != 0 ? 1 : 0;
    }
    return lit;
}

static bool even_and_inside(const eyes_rect_t *r)
{
    return r->x % 2 == 0 && r->y % 2 == 0 && r->w % 2 == 0 && r->h % 2 == 0 && r->w > 0 &&
           r->h > 0 && r->x >= 0 && r->y >= 0 && r->x + r->w <= W && r->y + r->h <= H;
}

/* Every lit pixel of the screen lies inside the rectangle. */
static bool lit_inside(const eyes_rect_t *r)
{
    for (int y = 0; y < H; y++) {
        for (int x = 0; x < W; x++) {
            if (s_screen[y * W + x] != 0 &&
                (x < r->x || x >= r->x + r->w || y < r->y || y >= r->y + r->h)) {
                return false;
            }
        }
    }
    return true;
}

static void the_dot_is_hidden_until_shown(void)
{
    start(false, false);
    CHECK(!look()->shown);
    eyes_rect_t rects[2];
    CHECK(layer_dot_dirty(&s_dot, rects) == 0);
    fill(0);
    draw_all();
    CHECK(lit_pixels() == 0);
}

static void it_is_red_at_rest_and_green_while_listening(void)
{
    start(true, false);
    layer_dot_update(&s_dot, 1000.0f);
    fill(0);
    draw_all();
    uint16_t centre = s_screen[look()->cy * W + look()->cx];
    CHECK(red_of(centre) > 0 && green_of(centre) == 0 && blue_of(centre) == 0);
    layer_dot_set(&s_dot, true, true);
    fill(0);
    draw_all();
    centre = s_screen[look()->cy * W + look()->cx];
    CHECK(green_of(centre) > 0 && red_of(centre) == 0 && blue_of(centre) == 0);
}

static void it_is_a_soft_disc_ten_pixels_across(void)
{
    start(true, true);
    layer_dot_update(&s_dot, 1000.0f);
    fill(0);
    draw_all();
    const int cx = look()->cx;
    const int cy = look()->cy;
    const float full = light_of(green_of(s_screen[cy * W + cx]), 63u);
    float area = 0.0f;
    int left = W;
    int right = -1;
    for (int y = 0; y < H; y++) {
        for (int x = 0; x < W; x++) {
            const uint16_t pixel = s_screen[y * W + x];
            area += light_of(green_of(pixel), 63u) / full;
            if (pixel != 0 && y == cy) {
                left = x < left ? x : left;
                right = x > right ? x : right;
            }
        }
    }
    printf("     disc of %.1f px (a disc of radius %.1f: %.1f)\n", (double)area,
           (double)DISPLAY_DOT_RADIUS_PX,
           (double)(3.14159265f * DISPLAY_DOT_RADIUS_PX * DISPLAY_DOT_RADIUS_PX));
    CHECK(fabsf(area / (3.14159265f * DISPLAY_DOT_RADIUS_PX * DISPLAY_DOT_RADIUS_PX) - 1.0f) <
          0.05f);
    CHECK(right - left + 1 == (int)(2.0f * DISPLAY_DOT_RADIUS_PX));
    /* Soft: between the lit middle and the dark, the rim has pixels partly lit. */
    int partial = 0;
    for (int i = 0; i < W * H; i++) {
        const unsigned g = green_of(s_screen[i]);
        partial += g > 0 && light_of(g, 63u) < 0.8f * full ? 1 : 0;
    }
    CHECK(partial >= 8);
}

/* Is the pixel whole on a screen whose corners are rounded to `radius`? */
static bool whole_on_screen(int x, int y, float radius)
{
    if (x < 0 || y < 0 || x >= W || y >= H) {
        return false;
    }
    /* In a corner's square, its farthest point from the corner's centre is within the arc. */
    const float cx = x + 0.5f < radius ? radius : x + 0.5f > (float)W - radius ? (float)W - radius : -1.0f;
    const float cy = y + 0.5f < radius ? radius : y + 0.5f > (float)H - radius ? (float)H - radius : -1.0f;
    if (cx < 0.0f || cy < 0.0f) {
        return true;
    }
    const float far_x = fmaxf(fabsf((float)x - cx), fabsf((float)(x + 1) - cx));
    const float far_y = fmaxf(fabsf((float)y - cy), fabsf((float)(y + 1) - cy));
    return far_x * far_x + far_y * far_y <= radius * radius;
}

static void wherever_it_wanders_it_stays_whole_in_the_corner(void)
{
    start(true, true);
    int outside = 0;
    int nowhere = 0;
    for (int minute = 0; minute < 20; minute++) {
        layer_dot_update(&s_dot, MINUTE_MS);
        fill(0);
        draw_all();
        int lit = 0;
        for (int y = 0; y < H; y++) {
            for (int x = 0; x < W; x++) {
                if (s_screen[y * W + x] != 0) {
                    lit++;
                    outside += whole_on_screen(x, y, DISPLAY_SAFE_CORNER_RADIUS_PX) ? 0 : 1;
                }
            }
        }
        nowhere += lit == 0 ? 1 : 0;
        /* In the top right corner: right of the middle, above the eyes. */
        CHECK(look()->cx > W / 2 && look()->cy < H / 4);
    }
    CHECK(outside == 0);
    CHECK(nowhere == 0);
}

static void it_moves_every_minute_to_another_of_a_few_places(void)
{
    start(true, false);
    const int base_x = look()->cx;
    const int base_y = look()->cy;
    int places[32][2];
    int distinct = 0;
    int visits[32] = {0};
    int stayed = 0;
    int moved = 0;
    int far = 0;
    const int minutes = 90;
    for (int minute = 0; minute < minutes; minute++) {
        const int x = look()->cx;
        const int y = look()->cy;
        layer_dot_update(&s_dot, MINUTE_MS - 1000.0f);
        stayed += look()->cx == x && look()->cy == y ? 1 : 0;
        layer_dot_update(&s_dot, 1000.0f);
        moved += look()->cx != x || look()->cy != y ? 1 : 0;
        far += abs(look()->cx - base_x) > DISPLAY_DOT_WANDER_PX ||
                       abs(look()->cy - base_y) > DISPLAY_DOT_WANDER_PX
                   ? 1
                   : 0;
        int found = -1;
        for (int i = 0; i < distinct; i++) {
            found = places[i][0] == look()->cx && places[i][1] == look()->cy ? i : found;
        }
        if (found < 0 && distinct < 32) {
            places[distinct][0] = look()->cx;
            places[distinct][1] = look()->cy;
            found = distinct++;
        }
        visits[found]++;
    }
    CHECK(stayed == minutes);
    CHECK(moved == minutes);
    CHECK(far == 0);
    printf("     %d places, visited", distinct);
    int fewest = minutes;
    int most = 0;
    for (int i = 0; i < distinct; i++) {
        printf(" %d", visits[i]);
        fewest = visits[i] < fewest ? visits[i] : fewest;
        most = visits[i] > most ? visits[i] : most;
    }
    printf(" times in %d minutes\n", minutes);
    CHECK(distinct >= 5);
    CHECK(most - fewest <= 1); /* the wear is shared out evenly */
}

/* Its look says how far across it stands from the middle of its walk: what stands elsewhere on
 * its line (the hour, the date) moves as much, and marks the panel no more than it does. */
static void its_look_says_how_far_across_it_has_moved(void)
{
    start(true, false);
    const int home = look()->cx - look()->dx;
    CHECK(home == W - DISPLAY_DOT_MARGIN_PX);
    int wrong = 0;
    int left = 0;
    int right = 0;
    int still = 0;
    for (int minute = 0; minute < 18; minute++) {
        layer_dot_update(&s_dot, MINUTE_MS);
        wrong += look()->cx - look()->dx != home ? 1 : 0;
        left += look()->dx == -DISPLAY_DOT_WANDER_PX ? 1 : 0;
        right += look()->dx == DISPLAY_DOT_WANDER_PX ? 1 : 0;
        still += look()->dx == 0 ? 1 : 0;
    }
    CHECK(wrong == 0);
    CHECK(left == 6 && right == 6 && still == 6); /* nine places, a third on each side */
}

static void a_long_wait_moves_it_once(void)
{
    start(true, false);
    const int x = look()->cx;
    const int y = look()->cy;
    layer_dot_update(&s_dot, 10.0f * MINUTE_MS); /* a frame that came very late */
    CHECK(look()->cx != x || look()->cy != y);
    const int x2 = look()->cx;
    const int y2 = look()->cy;
    layer_dot_update(&s_dot, MINUTE_MS - 1000.0f);
    CHECK(look()->cx == x2 && look()->cy == y2); /* no backlog of moves to catch up */
}

static void it_breathes_slowly_between_two_dim_levels(void)
{
    start(true, true);
    int lowest = 255;
    int highest = 0;
    int largest_step = 0;
    int previous = look()->level;
    const int frames = (int)(2.0f * DISPLAY_DOT_BREATH_MS / FRAME_MS);
    for (int i = 0; i < frames; i++) {
        layer_dot_update(&s_dot, FRAME_MS);
        const int level = look()->level;
        lowest = level < lowest ? level : lowest;
        highest = level > highest ? level : highest;
        largest_step = abs(level - previous) > largest_step ? abs(level - previous) : largest_step;
        previous = level;
    }
    CHECK_NEAR(lowest, DISPLAY_DOT_LEVEL_LOW * 255.0f, 1.0f);
    CHECK_NEAR(highest, DISPLAY_DOT_LEVEL_HIGH * 255.0f, 1.0f);
    CHECK(largest_step <= 1); /* no jump from one frame to the next */
    /* One breath later, the same level. */
    const int level = look()->level;
    layer_dot_update(&s_dot, DISPLAY_DOT_BREATH_MS);
    CHECK(abs(look()->level - level) <= 1);
}

/* Ten seconds of the dot as the screen shows it: how often it went from lit to dark or back, how
 * many frames it was dark, and whether it was ever lit at another light than `level`. */
typedef struct {
    int changes;
    int dark;
    int other;
} blinks_t;

static blinks_t ten_seconds(int level)
{
    blinks_t seen = {0};
    bool was_dark = look()->level == 0;
    const int frames = (int)(10000.0f / FRAME_MS);
    for (int i = 0; i < frames; i++) {
        layer_dot_update(&s_dot, FRAME_MS);
        const bool dark = look()->level == 0;
        seen.changes += dark != was_dark ? 1 : 0;
        seen.dark += dark ? 1 : 0;
        seen.other += !dark && abs(look()->level - level) > 1 ? 1 : 0;
        was_dark = dark;
    }
    return seen;
}

static void it_blinks_red_while_the_network_is_too_weak(void)
{
    const int lit = (int)(DISPLAY_DOT_LEVEL_HIGH * 255.0f);
    start(true, false);
    layer_dot_update(&s_dot, 1000.0f);
    layer_dot_blink(&s_dot, true);
    layer_dot_update(&s_dot, FRAME_MS);
    CHECK(abs(look()->level - lit) <= 1); /* lit first: seen at once */
    const blinks_t seen = ten_seconds(lit);
    const int frames = (int)(10000.0f / FRAME_MS);
    printf("     %d changes in ten seconds, dark %d frames of %d\n", seen.changes, seen.dark,
           frames);
    CHECK(abs(seen.changes - (int)(2.0f * 10000.0f / DISPLAY_DOT_BLINK_MS)) <= 1);
    CHECK(abs(seen.dark - frames / 2) <= frames / 20);
    CHECK(seen.other == 0);
    CHECK(!look()->listening);
    /* Told again and again, as every reading of the network does, it keeps its beat. */
    int changes = 0;
    bool was_dark = look()->level == 0;
    for (int i = 0; i < frames; i++) {
        layer_dot_blink(&s_dot, true);
        layer_dot_update(&s_dot, FRAME_MS);
        changes += (look()->level == 0) != was_dark ? 1 : 0;
        was_dark = look()->level == 0;
    }
    CHECK(abs(changes - seen.changes) <= 1);
}

static void dark_it_leaves_nothing_on_the_screen(void)
{
    eyes_rect_t rects[2];
    start(true, false);
    layer_dot_blink(&s_dot, true);
    layer_dot_update(&s_dot, FRAME_MS);
    layer_dot_presented(&s_dot);
    fill(0);
    draw_all();
    CHECK(lit_pixels() > 0);
    memcpy(s_reference, s_screen, sizeof(s_screen));
    int quiet = 0;
    while (look()->level != 0 && quiet < 600) {
        CHECK(layer_dot_dirty(&s_dot, rects) == 0); /* lit, it asks for nothing more */
        layer_dot_update(&s_dot, FRAME_MS);
        quiet++;
    }
    CHECK(quiet > 1 && quiet < 600);
    CHECK(layer_dot_dirty(&s_dot, rects) == 1); /* where it was, to be cleared */
    memcpy(s_screen, s_reference, sizeof(s_screen));
    CHECK(lit_inside(&rects[0]));
    fill(0);
    draw_all();
    CHECK(lit_pixels() == 0);
}

static void it_breathes_again_once_the_network_is_back(void)
{
    start(true, false);
    layer_dot_blink(&s_dot, true);
    ten_seconds(0);
    layer_dot_blink(&s_dot, false);
    const blinks_t seen = ten_seconds(0);
    CHECK(seen.dark == 0 && seen.changes <= 1);
}

static void a_green_dot_never_blinks(void)
{
    start(true, true);
    layer_dot_blink(&s_dot, true);
    layer_dot_update(&s_dot, FRAME_MS);
    const blinks_t seen = ten_seconds(0);
    CHECK(seen.dark == 0 && seen.changes == 0);
}

static void it_is_drawn_over_the_face_never_darker(void)
{
    uint16_t palette[FRAME_PLAN_PALETTE_SIZE];
    frame_plan_build_palette(palette, GAMMA, FRAME_PLAN_WHITE);
    for (int listening = 0; listening < 2; listening++) {
        start(true, listening != 0);
        layer_dot_update(&s_dot, 1000.0f);
        fill(palette[FRAME_PLAN_PALETTE_SIZE - 1]);
        draw_all();
        int changed = 0;
        for (int i = 0; i < W * H; i++) {
            changed += s_screen[i] != palette[FRAME_PLAN_PALETTE_SIZE - 1] ? 1 : 0;
        }
        CHECK(changed == 0); /* behind an eye, nothing shows */
        /* The faint grey of a halo's end (a tenth of the light), and one brighter than the dot. */
        const int greys[2] = {24, 160};
        int tinted[2] = {0, 0};
        for (int g = 0; g < 2; g++) {
            const uint16_t grey = palette[greys[g]];
            fill(grey);
            draw_all();
            int darker = 0;
            for (int i = 0; i < W * H; i++) {
                darker += red_of(s_screen[i]) < red_of(grey) ||
                                  green_of(s_screen[i]) < green_of(grey) ||
                                  blue_of(s_screen[i]) != blue_of(grey)
                              ? 1
                              : 0;
                tinted[g] += red_of(s_screen[i]) > red_of(grey) ||
                                     green_of(s_screen[i]) > green_of(grey)
                                 ? 1
                                 : 0;
            }
            CHECK(darker == 0);
        }
        CHECK(tinted[0] > 0);  /* over a faint grey, the dot shows */
        CHECK(tinted[1] == 0); /* over a brighter one, it is the grey that shows */
    }
}

static void a_band_draws_its_own_part_only(void)
{
    start(true, true);
    layer_dot_update(&s_dot, 1000.0f);
    fill(0);
    draw_all();
    memcpy(s_reference, s_screen, sizeof(s_screen));
    /* Two bands cut through the middle of the dot. */
    fill(0);
    const int split = look()->cy - 2;
    const eyes_rect_t top = {0, 0, W, (int16_t)split};
    const eyes_rect_t bottom = {0, (int16_t)split, W, (int16_t)(H - split)};
    layer_dot_draw(&s_dot, &top, s_screen, W);
    layer_dot_draw(&s_dot, &bottom, s_screen + split * W, W);
    CHECK(memcmp(s_screen, s_reference, sizeof(s_screen)) == 0);
    /* A narrow band of its own, starting left of the dot's middle: its pixels and no others. */
    static uint16_t narrow[8 * H];
    memset(narrow, 0, sizeof(narrow));
    const int x0 = (look()->cx - 4) & ~1;
    const eyes_rect_t band = {(int16_t)x0, 0, 8, H};
    layer_dot_draw(&s_dot, &band, narrow, 8);
    int wrong = 0;
    for (int y = 0; y < H; y++) {
        for (int x = 0; x < 8; x++) {
            wrong += narrow[y * 8 + x] != s_reference[y * W + x0 + x] ? 1 : 0;
        }
    }
    CHECK(wrong == 0);
}

static void it_asks_for_a_redraw_only_when_it_changed(void)
{
    eyes_rect_t rects[2];
    start(true, false);
    /* First shown: its place. */
    CHECK(layer_dot_dirty(&s_dot, rects) == 1);
    CHECK(even_and_inside(&rects[0]));
    fill(0);
    draw_all();
    CHECK(lit_inside(&rects[0]));
    layer_dot_presented(&s_dot);
    CHECK(layer_dot_dirty(&s_dot, rects) == 0);
    /* Breathing: its place again, once its light changed. */
    int frames = 0;
    const int level = look()->level;
    while (look()->level == level && frames++ < 600) {
        layer_dot_update(&s_dot, FRAME_MS);
    }
    CHECK(layer_dot_dirty(&s_dot, rects) == 1);
    layer_dot_presented(&s_dot);
    /* Moved: where it was, to be cleared, and where it is. */
    fill(0);
    draw_all();
    memcpy(s_reference, s_screen, sizeof(s_screen));
    layer_dot_update(&s_dot, MINUTE_MS);
    CHECK(layer_dot_dirty(&s_dot, rects) == 2);
    CHECK(even_and_inside(&rects[0]) && even_and_inside(&rects[1]));
    memcpy(s_screen, s_reference, sizeof(s_screen)); /* the old disc */
    const bool old_covered = lit_inside(&rects[0]) || lit_inside(&rects[1]);
    fill(0);
    draw_all(); /* the new disc */
    const bool new_covered = lit_inside(&rects[0]) || lit_inside(&rects[1]);
    CHECK(old_covered && new_covered);
    layer_dot_presented(&s_dot);
    /* Another colour: its place. */
    layer_dot_set(&s_dot, true, true);
    CHECK(layer_dot_dirty(&s_dot, rects) == 1);
    layer_dot_presented(&s_dot);
    /* Hidden: where it was, to be cleared; then nothing more. */
    fill(0);
    draw_all();
    layer_dot_set(&s_dot, false, true);
    CHECK(layer_dot_dirty(&s_dot, rects) == 1);
    CHECK(lit_inside(&rects[0]));
    layer_dot_presented(&s_dot);
    CHECK(layer_dot_dirty(&s_dot, rects) == 0);
    layer_dot_update(&s_dot, MINUTE_MS);
    CHECK(layer_dot_dirty(&s_dot, rects) == 0);
    fill(0);
    draw_all();
    CHECK(lit_pixels() == 0);
}

static void a_month_of_life_keeps_it_in_its_bounds(void)
{
    start(true, false);
    const int base_x = W - DISPLAY_DOT_MARGIN_PX;
    const int base_y = DISPLAY_DOT_MARGIN_PX;
    long faults = 0;
    uint32_t draw = 12345u;
    for (long second = 0; second < 30L * 24L * 3600L; second++) {
        draw = draw * 1664525u + 1013904223u;
        const float jitter_ms = (float)(draw >> 24) * 4.0f; /* 0 .. 1 s late */
        layer_dot_update(&s_dot, 1000.0f + jitter_ms);
        const layer_dot_look_t *now = look();
        faults += abs(now->cx - base_x) > DISPLAY_DOT_WANDER_PX ||
                          abs(now->cy - base_y) > DISPLAY_DOT_WANDER_PX ||
                          now->level < (int)(DISPLAY_DOT_LEVEL_LOW * 255.0f) - 1 ||
                          now->level > (int)(DISPLAY_DOT_LEVEL_HIGH * 255.0f) + 1 || !now->shown
                      ? 1
                      : 0;
    }
    CHECK(faults == 0);
}

int main(void)
{
    RUN(the_dot_is_hidden_until_shown);
    RUN(it_is_red_at_rest_and_green_while_listening);
    RUN(it_is_a_soft_disc_ten_pixels_across);
    RUN(wherever_it_wanders_it_stays_whole_in_the_corner);
    RUN(it_moves_every_minute_to_another_of_a_few_places);
    RUN(its_look_says_how_far_across_it_has_moved);
    RUN(a_long_wait_moves_it_once);
    RUN(it_breathes_slowly_between_two_dim_levels);
    RUN(it_blinks_red_while_the_network_is_too_weak);
    RUN(dark_it_leaves_nothing_on_the_screen);
    RUN(it_breathes_again_once_the_network_is_back);
    RUN(a_green_dot_never_blinks);
    RUN(it_is_drawn_over_the_face_never_darker);
    RUN(a_band_draws_its_own_part_only);
    RUN(it_asks_for_a_redraw_only_when_it_changed);
    RUN(a_month_of_life_keeps_it_in_its_bounds);
    return test_summary("test_layer_dot");
}

/* sources: components/display_out/src components/eyes_core/src components/texts/src */
/* sources: components/board/src */
/* The picture shown as the device starts (display_out/layer_splash.h): in the middle of the
 * screen, black around it, cut round on a round screen; it fades in, stays, fades out. And the
 * pictures the firmware carries: one for each screen it knows, baked from the picture as it is. */
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "board/board_models.h"
#include "constants.h"
#include "display_out/layer_splash.h"
#include "test.h"

#define COUNT(list) (sizeof(list) / sizeof((list)[0]))

/* The two screens the firmware knows. */
#define ROUND_SIDE 466
#define TALL_W 368
#define TALL_H 448

/* A picture whose every pixel tells where it is: never black, so that black is the layer's. */
static uint8_t s_bytes_466[ROUND_SIDE * ROUND_SIDE * 2];
static uint8_t s_bytes_368[TALL_W * TALL_W * 2];
static uint8_t s_bytes_small[40 * 30 * 2];
static uint8_t s_bytes_wide[500 * 100 * 2];

static uint16_t told(int x, int y)
{
    return (uint16_t)(1 + (x * 7 + y * 131) % 65535);
}

static layer_splash_picture_t picture_of(uint8_t *bytes, int width, int height)
{
    for (int y = 0; y < height; y++) {
        for (int x = 0; x < width; x++) {
            const uint16_t pixel = told(x, y);
            memcpy(&bytes[2 * (y * width + x)], &pixel, sizeof(pixel));
        }
    }
    return (layer_splash_picture_t){bytes, (int16_t)width, (int16_t)height};
}

static layer_splash_t s_splash;
static uint16_t s_screen[ROUND_SIDE * 500];

/* The whole screen drawn in bands of `lines` rows. */
static void draw_in_bands(const layer_splash_t *splash, int lines, uint16_t *screen)
{
    for (int y = 0; y < splash->screen_h; y += lines) {
        const int rows = splash->screen_h - y < lines ? splash->screen_h - y : lines;
        const eyes_rect_t band = {0, (int16_t)y, splash->screen_w, (int16_t)rows};
        layer_splash_draw(splash, &band, &screen[y * splash->screen_w], splash->screen_w);
    }
}

static void start(const layer_splash_picture_t *picture, int screen_w, int screen_h, bool round)
{
    layer_splash_config_t cfg;
    layer_splash_config_default(&cfg);
    layer_splash_init(&s_splash, &cfg, picture, screen_w, screen_h, round);
    memset(s_screen, 0xA5, sizeof(s_screen)); /* what a band held before is no part of it */
    draw_in_bands(&s_splash, 16, s_screen);
}

/* The whole pixel within the disc, as the round screen's own tests have it: its farthest corner
 * from the disc's centre (test_round_screen.c). */
static bool whole_in_disc(int x, int y, int side)
{
    const float radius = 0.5f * (float)side;
    const float dx = fmaxf(fabsf((float)x - radius), fabsf((float)(x + 1) - radius));
    const float dy = fmaxf(fabsf((float)y - radius), fabsf((float)(y + 1) - radius));
    return dx * dx + dy * dy <= radius * radius;
}

/* On the 1.8's screen the square picture is left square: in the middle, whole, every pixel its
 * own, and black above and under it. */
static void on_the_tall_screen_the_picture_is_left_square_in_the_middle(void)
{
    const layer_splash_picture_t picture = picture_of(s_bytes_368, TALL_W, TALL_W);
    start(&picture, TALL_W, TALL_H, false);
    const int top = (TALL_H - TALL_W) / 2;
    CHECK(s_splash.left == 0 && s_splash.top == top);
    long wrong = 0;
    for (int y = 0; y < TALL_H; y++) {
        for (int x = 0; x < TALL_W; x++) {
            const bool on_it = y >= top && y < top + TALL_W;
            const uint16_t wanted = on_it ? told(x, y - top) : 0;
            wrong += s_screen[y * TALL_W + x] != wanted ? 1 : 0;
        }
    }
    CHECK(wrong == 0);
    /* Its four corners are there: nothing of a square picture is cut on a screen with corners. */
    CHECK(s_screen[top * TALL_W] == told(0, 0));
    CHECK(s_screen[(top + TALL_W - 1) * TALL_W + TALL_W - 1] == told(TALL_W - 1, TALL_W - 1));
}

/* On the round screen it is cut round, as the screen is: every pixel wholly on the disc is the
 * picture's, every other is black. */
static void on_the_round_screen_the_picture_is_cut_round(void)
{
    const layer_splash_picture_t picture = picture_of(s_bytes_466, ROUND_SIDE, ROUND_SIDE);
    start(&picture, ROUND_SIDE, ROUND_SIDE, true);
    CHECK(s_splash.left == 0 && s_splash.top == 0);
    long wrong = 0;
    long lit = 0;
    for (int y = 0; y < ROUND_SIDE; y++) {
        for (int x = 0; x < ROUND_SIDE; x++) {
            const bool on_disc = whole_in_disc(x, y, ROUND_SIDE);
            const uint16_t wanted = on_disc ? told(x, y) : 0;
            wrong += s_screen[y * ROUND_SIDE + x] != wanted ? 1 : 0;
            lit += s_screen[y * ROUND_SIDE + x] != 0 ? 1 : 0;
        }
    }
    CHECK(wrong == 0);
    /* The disc is most of the square (pi / 4 of it), and its corners are dark. */
    CHECK(lit > ROUND_SIDE * ROUND_SIDE * 77 / 100 && lit < ROUND_SIDE * ROUND_SIDE * 79 / 100);
    CHECK(s_screen[0] == 0 && s_screen[ROUND_SIDE - 1] == 0);
    /* Its widest row: all of it but the pixel at each end, which the arc crosses. */
    const uint16_t *widest = &s_screen[(ROUND_SIDE / 2) * ROUND_SIDE];
    CHECK(widest[0] == 0 && widest[1] == told(1, ROUND_SIDE / 2));
    CHECK(widest[ROUND_SIDE - 1] == 0 &&
          widest[ROUND_SIDE - 2] == told(ROUND_SIDE - 2, ROUND_SIDE / 2));
    /* The same picture on a screen with corners keeps its own. */
    start(&picture, ROUND_SIDE, ROUND_SIDE, false);
    CHECK(s_screen[0] == told(0, 0));
    CHECK(s_screen[ROUND_SIDE * ROUND_SIDE - 1] == told(ROUND_SIDE - 1, ROUND_SIDE - 1));
}

/* A smaller picture sits in the middle, black all round; one wider than the screen is cut alike
 * on both sides, its middle in the screen's. On the round screen both are cut round as well. */
static void a_picture_of_another_size_sits_in_the_middle(void)
{
    const layer_splash_picture_t small = picture_of(s_bytes_small, 40, 30);
    start(&small, TALL_W, TALL_H, false);
    CHECK(s_splash.left == (TALL_W - 40) / 2 && s_splash.top == (TALL_H - 30) / 2);
    long lit = 0;
    for (int i = 0; i < TALL_W * TALL_H; i++) {
        lit += s_screen[i] != 0 ? 1 : 0;
    }
    CHECK(lit == 40 * 30);
    CHECK(s_screen[s_splash.top * TALL_W + s_splash.left] == told(0, 0));
    CHECK(s_screen[(s_splash.top + 29) * TALL_W + s_splash.left + 39] == told(39, 29));
    CHECK(s_screen[s_splash.top * TALL_W + s_splash.left - 1] == 0);
    CHECK(s_screen[(s_splash.top - 1) * TALL_W + s_splash.left] == 0);
    CHECK(s_screen[(s_splash.top + 30) * TALL_W + s_splash.left] == 0);
    CHECK(s_screen[s_splash.top * TALL_W + s_splash.left + 40] == 0);

    const layer_splash_picture_t wide = picture_of(s_bytes_wide, 500, 100);
    start(&wide, TALL_W, TALL_H, false);
    CHECK(s_splash.left == -(500 - TALL_W) / 2 && s_splash.top == (TALL_H - 100) / 2);
    CHECK(s_screen[s_splash.top * TALL_W] == told(-s_splash.left, 0));
    CHECK(s_screen[s_splash.top * TALL_W + TALL_W - 1] == told(TALL_W - 1 - s_splash.left, 0));
    CHECK(s_screen[(s_splash.top + 99) * TALL_W + 5] == told(5 - s_splash.left, 99));
    CHECK(s_screen[(s_splash.top - 1) * TALL_W + 5] == 0);

    start(&small, ROUND_SIDE, ROUND_SIDE, true);
    long off = 0;
    lit = 0;
    for (int y = 0; y < ROUND_SIDE; y++) {
        for (int x = 0; x < ROUND_SIDE; x++) {
            const bool is_lit = s_screen[y * ROUND_SIDE + x] != 0;
            lit += is_lit ? 1 : 0;
            off += is_lit && !whole_in_disc(x, y, ROUND_SIDE) ? 1 : 0;
        }
    }
    CHECK(lit == 40 * 30 && off == 0); /* in the disc's middle, nothing of it to cut */
}

/* Band by band, whatever the bands, the same picture; a band that is part of the screen's width
 * gets its own pixels, at its own stride, and nothing is written beside it. */
static void drawn_band_by_band_it_is_the_same_picture(void)
{
    static uint16_t whole[ROUND_SIDE * ROUND_SIDE];
    static uint16_t other[ROUND_SIDE * ROUND_SIDE];
    const layer_splash_picture_t picture = picture_of(s_bytes_466, ROUND_SIDE, ROUND_SIDE);
    start(&picture, ROUND_SIDE, ROUND_SIDE, true);
    draw_in_bands(&s_splash, ROUND_SIDE, whole);
    const int lines[] = {1, 7, 16, 100, 465};
    for (size_t i = 0; i < COUNT(lines); i++) {
        memset(other, 0x5A, sizeof(other));
        draw_in_bands(&s_splash, lines[i], other);
        CHECK(memcmp(whole, other, sizeof(whole)) == 0);
    }
    /* A rectangle inside the screen, in a buffer wider than it. */
    enum { X = 150, Y = 40, W = 90, H = 33, STRIDE = 97 };
    static uint16_t part[STRIDE * (H + 2)];
    memset(part, 0x5A, sizeof(part));
    const eyes_rect_t band = {X, Y, W, H};
    layer_splash_draw(&s_splash, &band, &part[STRIDE], STRIDE);
    long wrong = 0;
    for (int row = 0; row < H; row++) {
        const uint16_t *drawn = &part[STRIDE * (row + 1)];
        const uint16_t *wanted = &whole[(Y + row) * ROUND_SIDE + X];
        for (int column = 0; column < W; column++) {
            wrong += drawn[column] != wanted[column];
        }
        for (int column = W; column < STRIDE; column++) {
            wrong += part[STRIDE * (row + 1) + column] != 0x5A5A; /* beside the band: untouched */
        }
    }
    for (int column = 0; column < STRIDE; column++) {
        wrong += part[column] != 0x5A5A;                      /* above it */
        wrong += part[STRIDE * (H + 1) + column] != 0x5A5A; /* under it */
    }
    CHECK(wrong == 0);
}

/* The picture a screen shows is the largest the firmware carries that it holds whole: the round
 * screen its own, the tall one the smaller, and none where none fits. */
static void a_screen_shows_the_largest_picture_it_holds_whole(void)
{
    const layer_splash_picture_t pictures[] = {
        {s_bytes_368, TALL_W, TALL_W},
        {s_bytes_466, ROUND_SIDE, ROUND_SIDE},
        {s_bytes_small, 40, 30},
    };
    CHECK(layer_splash_pick(pictures, COUNT(pictures), ROUND_SIDE, ROUND_SIDE) == &pictures[1]);
    CHECK(layer_splash_pick(pictures, COUNT(pictures), TALL_W, TALL_H) == &pictures[0]);
    CHECK(layer_splash_pick(pictures, COUNT(pictures), 300, 300) == &pictures[2]);
    CHECK(layer_splash_pick(pictures, COUNT(pictures), 39, 300) == NULL);
    CHECK(layer_splash_pick(pictures, COUNT(pictures), 300, 29) == NULL);
    CHECK(layer_splash_pick(pictures, 0, ROUND_SIDE, ROUND_SIDE) == NULL);
    CHECK(layer_splash_pick(NULL, 0, ROUND_SIDE, ROUND_SIDE) == NULL);
    /* Whatever their order; a picture as wide but taller than the screen does not fit. */
    const layer_splash_picture_t others[] = {
        {s_bytes_small, 40, 30},
        {s_bytes_466, ROUND_SIDE, ROUND_SIDE},
        {s_bytes_368, TALL_W, TALL_W},
    };
    CHECK(layer_splash_pick(others, COUNT(others), ROUND_SIDE, ROUND_SIDE) == &others[1]);
    CHECK(layer_splash_pick(others, COUNT(others), ROUND_SIDE, TALL_W) == &others[2]);
    /* A picture with no pixel is none. */
    const layer_splash_picture_t none[] = {{NULL, 40, 30}, {s_bytes_small, 0, 30}};
    CHECK(layer_splash_pick(none, COUNT(none), ROUND_SIDE, ROUND_SIDE) == NULL);
}

/* It fades in from dark, stays at its light, fades out to dark, and is over: never a jump. */
static void it_fades_in_stays_and_fades_out(void)
{
    const layer_splash_picture_t picture = picture_of(s_bytes_small, 40, 30);
    start(&picture, TALL_W, TALL_H, false);
    const int in = DISPLAY_SPLASH_FADE_IN_MS;
    const int hold = DISPLAY_SPLASH_HOLD_MS;
    const int out = DISPLAY_SPLASH_FADE_OUT_MS;
    CHECK(layer_splash_light(&s_splash, 0) == 0);
    CHECK(layer_splash_light(&s_splash, in / 2) == 50);
    CHECK(layer_splash_light(&s_splash, in) == 100);
    CHECK(layer_splash_light(&s_splash, in + hold / 2) == 100);
    CHECK(layer_splash_light(&s_splash, in + hold) == 100);
    CHECK(layer_splash_light(&s_splash, in + hold + out / 4) == 75);
    CHECK(layer_splash_light(&s_splash, in + hold + out) == 0);
    CHECK(layer_splash_light(&s_splash, in + hold + out + 5000) == 0);
    CHECK(layer_splash_light(&s_splash, -40) == 0); /* before it came */
    /* Over once dark again, not before. */
    CHECK(!layer_splash_over(&s_splash, 0));
    CHECK(!layer_splash_over(&s_splash, in + hold));
    CHECK(!layer_splash_over(&s_splash, in + hold + out - 1));
    CHECK(layer_splash_over(&s_splash, in + hold + out));
    CHECK(layer_splash_over(&s_splash, in + hold + out + 5000));
    /* Millisecond by millisecond: up without a step down, then down without a step up, a point
     * or so at a time. */
    int before = 0;
    int largest_step = 0;
    bool falling = false;
    bool sane = true;
    for (int ms = 0; ms <= in + hold + out; ms++) {
        const int light = layer_splash_light(&s_splash, ms);
        sane = sane && light >= 0 && light <= 100;
        falling = falling || light < before;
        sane = sane && (!falling || light <= before);
        const int step = light > before ? light - before : before - light;
        largest_step = step > largest_step ? step : largest_step;
        before = light;
    }
    CHECK(sane);
    CHECK(largest_step <= 1);
    /* A fade of no time is no division by nothing: at once at its light, at once dark. */
    layer_splash_config_t sudden = {.fade_in_ms = 0, .hold_ms = 100, .fade_out_ms = 0};
    layer_splash_init(&s_splash, &sudden, &picture, TALL_W, TALL_H, false);
    CHECK(layer_splash_light(&s_splash, 0) == 100);
    CHECK(layer_splash_light(&s_splash, 99) == 100);
    CHECK(layer_splash_light(&s_splash, 100) == 0);
    CHECK(layer_splash_over(&s_splash, 100) && !layer_splash_over(&s_splash, 99));
}

/* A file's size, or -1 when it is not there; and its FNV-1a hash, as the bake reckons it. */
static long read_through(const char *path, uint64_t *hash)
{
    *hash = 0xCBF29CE484222325ull;
    FILE *file = fopen(path, "rb");
    if (file == NULL) {
        return -1;
    }
    long size = 0;
    for (int byte = fgetc(file); byte != EOF; byte = fgetc(file)) {
        *hash = (*hash ^ (uint64_t)byte) * 0x100000001B3ull;
        size++;
    }
    fclose(file);
    return size;
}

/* Each screen the firmware knows has a picture of its own, as wide as it is: a picture of
 * another size than its name says is not shown at all (display_out.c), and a new board without
 * one would show a smaller. */
static void every_screen_the_firmware_knows_has_its_own_picture(void)
{
    const layer_splash_picture_t carried[] = {
        {s_bytes_466, ROUND_SIDE, ROUND_SIDE},
        {s_bytes_368, TALL_W, TALL_W},
    };
    for (int model = BOARD_MODEL_UNKNOWN + 1; model < BOARD_MODEL_COUNT; model++) {
        const board_model_facts_t *facts = board_model_facts((board_model_t)model);
        const int side = facts->width < facts->height ? facts->width : facts->height;
        const layer_splash_picture_t *shown =
            layer_splash_pick(carried, COUNT(carried), facts->width, facts->height);
        CHECK(shown != NULL && shown->width == side && shown->height == side);
        char path[64];
        uint64_t hash;
        snprintf(path, sizeof(path), "/src/resources/splash_%d.rgb565", side);
        CHECK(read_through(path, &hash) == 2L * side * side);
    }
}

/* The pictures carried are the picture's own, as it is now (if not: run tools/splash/bake.ps1). */
static void the_pictures_were_baked_from_the_picture_as_it_is(void)
{
    uint64_t now;
    CHECK(read_through("/src/resources/splash.png", &now) > 0);
    unsigned long long baked_from = 0;
    FILE *record = fopen("/src/resources/splash.baked", "r");
    CHECK(record != NULL);
    if (record != NULL) {
        CHECK(fscanf(record, "%llx", &baked_from) == 1);
        fclose(record);
    }
    CHECK(baked_from == now);
}

int main(void)
{
    RUN(on_the_tall_screen_the_picture_is_left_square_in_the_middle);
    RUN(on_the_round_screen_the_picture_is_cut_round);
    RUN(a_picture_of_another_size_sits_in_the_middle);
    RUN(drawn_band_by_band_it_is_the_same_picture);
    RUN(a_screen_shows_the_largest_picture_it_holds_whole);
    RUN(it_fades_in_stays_and_fades_out);
    RUN(every_screen_the_firmware_knows_has_its_own_picture);
    RUN(the_pictures_were_baked_from_the_picture_as_it_is);
    return test_summary("test_layer_splash");
}

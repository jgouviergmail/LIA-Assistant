/* sources: components/eyes_core/src */
/* The shapes of the gags: what each mask looks like, and that drawing one never lights a pixel
 * outside the rectangle it declares. */
#include "eyes/eyes_sprites.h"

#include <stdlib.h>
#include <string.h>

#include "test.h"

#define N EYES_SPRITE_SIZE
#define SCREEN_W 368
#define SCREEN_H 448

static eyes_sprites_t s_sprites;
static uint8_t s_frame[SCREEN_W * SCREEN_H];
static const eyes_rect_t k_screen = {.x = 0, .y = 0, .w = SCREEN_W, .h = SCREEN_H};

static uint8_t at(eyes_sprite_kind_t kind, int x, int y)
{
    return eyes_sprite_mask(&s_sprites, kind)[y * N + x];
}

static float lit_share(eyes_sprite_kind_t kind)
{
    float sum = 0.0f;
    for (int i = 0; i < N * N; i++) {
        sum += (float)eyes_sprite_mask(&s_sprites, kind)[i];
    }
    return sum / (255.0f * (float)(N * N));
}

static void every_mask_is_dark_in_its_corners_and_lit_somewhere(void)
{
    for (int kind = EYES_SPRITE_HEART; kind < EYES_SPRITE_KIND_COUNT; kind++) {
        CHECK(at((eyes_sprite_kind_t)kind, 0, 0) == 0);
        CHECK(at((eyes_sprite_kind_t)kind, N - 1, 0) == 0);
        CHECK(at((eyes_sprite_kind_t)kind, 0, N - 1) == 0);
        CHECK(at((eyes_sprite_kind_t)kind, N - 1, N - 1) == 0);
        CHECK(lit_share((eyes_sprite_kind_t)kind) > 0.12f);
        CHECK(lit_share((eyes_sprite_kind_t)kind) < 0.70f);
    }
}

static void every_mask_is_dark_beyond_its_reach(void)
{
    const float centre = 0.5f * (float)N - 0.5f;
    for (int kind = EYES_SPRITE_HEART; kind < EYES_SPRITE_KIND_COUNT; kind++) {
        const float reach = s_sprites.reach[kind - 1];
        CHECK(reach > 0.25f * (float)N && reach < 0.75f * (float)N);
        int beyond = 0;
        for (int y = 0; y < N; y++) {
            for (int x = 0; x < N; x++) {
                const float from_centre = hypotf((float)x - centre, (float)y - centre);
                beyond += at((eyes_sprite_kind_t)kind, x, y) > 0 && from_centre > reach ? 1 : 0;
            }
        }
        CHECK(beyond == 0);
    }
}

static void a_turned_spiral_declares_no_more_than_its_disc(void)
{
    /* A spiral fits in a disc: turned an eighth of a turn, it needs no more than the disc's
     * square, though its mask's square, turned, is twice as large. */
    const float scale = 1.2f;
    const eyes_sprite_instance_t spiral = {
        .kind = EYES_SPRITE_SPIRAL, .x = 184.0f, .y = 224.0f, .scale = scale, .angle = 0.7853982f};
    eyes_rect_t bounds;
    CHECK(eyes_sprite_bounds(&s_sprites, &spiral, SCREEN_W, SCREEN_H, &bounds));
    const float side = 2.0f * (s_sprites.reach[EYES_SPRITE_SPIRAL - 1] + 1.5f) * scale + 4.0f;
    CHECK((float)bounds.w <= side && (float)bounds.h <= side);
}

static void the_heart_is_full_symmetric_and_notched(void)
{
    CHECK(at(EYES_SPRITE_HEART, N / 2, N / 2) == 255);
    int asymmetric = 0;
    for (int y = 0; y < N; y++) {
        for (int x = 0; x < N / 2; x++) {
            const int difference =
                (int)at(EYES_SPRITE_HEART, x, y) - (int)at(EYES_SPRITE_HEART, N - 1 - x, y);
            if (difference > 3 || difference < -3) {
                asymmetric++;
            }
        }
    }
    CHECK(asymmetric == 0);
    /* The notch between the two lobes: dark at the top centre, lit on both sides of it. */
    int notch_row = -1;
    for (int y = 0; y < N / 2; y++) {
        if (at(EYES_SPRITE_HEART, N / 2, y) == 0 && at(EYES_SPRITE_HEART, N / 4, y) == 255 &&
            at(EYES_SPRITE_HEART, 3 * N / 4, y) == 255) {
            notch_row = y;
            break;
        }
    }
    CHECK(notch_row >= 0);
    /* The point at the bottom: the lowest lit row is narrow and centred. */
    int lowest = -1;
    for (int y = N - 1; y >= 0 && lowest < 0; y--) {
        for (int x = 0; x < N; x++) {
            if (at(EYES_SPRITE_HEART, x, y) > 128) {
                lowest = y;
                CHECK(x > N / 2 - 8 && x < N / 2 + 8);
                break;
            }
        }
    }
    CHECK(lowest > 3 * N / 4);
}

static void the_spiral_has_several_arms_along_a_radius(void)
{
    int crossings = 0;
    bool lit = at(EYES_SPRITE_SPIRAL, N / 2, N / 2) > 128;
    for (int x = N / 2; x < N; x++) {
        const bool now = at(EYES_SPRITE_SPIRAL, x, N / 2) > 128;
        if (now != lit) {
            crossings++;
            lit = now;
        }
    }
    CHECK(crossings >= 4);
}

static void the_drop_is_round_below_and_pointed_above(void)
{
    /* Wide near the bottom, narrow near the top, along the vertical axis. */
    int width_low = 0;
    int width_high = 0;
    for (int x = 0; x < N; x++) {
        width_low += at(EYES_SPRITE_DROP, x, (2 * N) / 3) > 128 ? 1 : 0;
        width_high += at(EYES_SPRITE_DROP, x, N / 4) > 128 ? 1 : 0;
    }
    CHECK(width_low > 2 * width_high);
    CHECK(width_high > 0);
    CHECK(at(EYES_SPRITE_DROP, N / 2, (2 * N) / 3) == 255);
}

/* How many points of a mask are lit across its first diagonal, at `along` points from the top
 * left corner. */
static int thickness_across(eyes_sprite_kind_t kind, int along)
{
    int lit = 0;
    for (int k = -along; k <= along; k++) {
        lit += at(kind, along + k, along - k) > 128 ? 1 : 0;
    }
    return lit;
}

static void the_cross_is_two_bars_through_the_middle(void)
{
    /* Lit in the middle and along both diagonals, dark between the arms. */
    CHECK(at(EYES_SPRITE_CROSS, N / 2, N / 2) == 255);
    const int quarter = N / 4;
    CHECK(at(EYES_SPRITE_CROSS, quarter, quarter) == 255);
    CHECK(at(EYES_SPRITE_CROSS, N - 1 - quarter, quarter) == 255);
    CHECK(at(EYES_SPRITE_CROSS, quarter, N - 1 - quarter) == 255);
    CHECK(at(EYES_SPRITE_CROSS, N - 1 - quarter, N - 1 - quarter) == 255);
    const int eighth = N / 8;
    CHECK(at(EYES_SPRITE_CROSS, N / 2, eighth) == 0);
    CHECK(at(EYES_SPRITE_CROSS, eighth, N / 2) == 0);
    CHECK(at(EYES_SPRITE_CROSS, N / 2, N - 1 - eighth) == 0);
    CHECK(at(EYES_SPRITE_CROSS, N - 1 - eighth, N / 2) == 0);
    /* Its own mirror, left to right, top to bottom, and across a diagonal. */
    int uneven = 0;
    for (int y = 0; y < N; y++) {
        for (int x = 0; x < N; x++) {
            const uint8_t here = at(EYES_SPRITE_CROSS, x, y);
            uneven += here != at(EYES_SPRITE_CROSS, N - 1 - x, y) ? 1 : 0;
            uneven += here != at(EYES_SPRITE_CROSS, x, N - 1 - y) ? 1 : 0;
            uneven += here != at(EYES_SPRITE_CROSS, y, x) ? 1 : 0;
        }
    }
    CHECK(uneven == 0);
    /* An arm is a bar: as thick near its end as half way along, and a bold one (the eyes it
     * stands for are solid shapes), without filling the mask. */
    const int near_the_end = thickness_across(EYES_SPRITE_CROSS, N / 6);
    const int half_way = thickness_across(EYES_SPRITE_CROSS, N / 4);
    CHECK(abs(near_the_end - half_way) <= 1);
    CHECK(half_way >= 10 && half_way <= 16);
    /* As wide as an eye, drawn at its own size: it fills the mask nearly to its sides. */
    int leftmost = N;
    for (int y = 0; y < N; y++) {
        for (int x = 0; x < leftmost; x++) {
            if (at(EYES_SPRITE_CROSS, x, y) > 128) {
                leftmost = x;
            }
        }
    }
    CHECK(leftmost >= 1 && leftmost <= 6);
}

/* A star: five points, one of them straight up, the same on its left and on its right. */
static void the_star_has_five_points_one_up(void)
{
    const float centre = 0.5f * (float)N - 0.5f;
    CHECK(at(EYES_SPRITE_STAR, N / 2, N / 2) == 255);
    /* Along a circle through the points, past the notches: five arcs of light, as many of dark. */
    enum { AROUND = 720 };
    const float radius = 0.36f * (float)N;
    bool lit[AROUND];
    int points = 0;
    int share = 0;
    for (int i = 0; i < AROUND; i++) {
        const float angle = 6.2831853f * (float)i / (float)AROUND; /* clockwise from the top */
        const int x = (int)lroundf(centre + radius * sinf(angle));
        const int y = (int)lroundf(centre - radius * cosf(angle));
        lit[i] = at(EYES_SPRITE_STAR, x, y) > 127;
        share += lit[i] ? 1 : 0;
        points += i > 0 && lit[i] && !lit[i - 1] ? 1 : 0;
    }
    points += lit[0] && !lit[AROUND - 1] ? 1 : 0;
    CHECK(points == 5);
    CHECK(share > AROUND / 10 && share < AROUND / 2);
    for (int point = 0; point < 5; point++) { /* a point every fifth of a turn, from the top */
        CHECK(lit[point * AROUND / 5]);
        CHECK(!lit[point * AROUND / 5 + AROUND / 10]);
    }
    CHECK(at(EYES_SPRITE_STAR, N / 2, 2) > 0 && at(EYES_SPRITE_STAR, N / 2, N - 6) == 0);
    int asymmetric = 0;
    for (int y = 0; y < N; y++) {
        for (int x = 0; x < N / 2; x++) {
            const int left = at(EYES_SPRITE_STAR, x, y);
            const int right = at(EYES_SPRITE_STAR, N - 1 - x, y);
            asymmetric += abs(left - right) > 3 ? 1 : 0;
        }
    }
    CHECK(asymmetric == 0);
}

static void drawn_at_its_own_size_a_shape_is_its_mask(void)
{
    memset(s_frame, 0, sizeof(s_frame));
    const eyes_sprite_instance_t heart = {
        .kind = EYES_SPRITE_HEART, .x = 200.0f, .y = 220.0f, .scale = 1.0f, .angle = 0.0f};
    eyes_sprite_draw(&s_sprites, &heart, &k_screen, s_frame, SCREEN_W);
    int different = 0;
    for (int y = 1; y < N - 1; y++) {
        for (int x = 1; x < N - 1; x++) {
            const int drawn = s_frame[(220 - N / 2 + y) * SCREEN_W + (200 - N / 2 + x)];
            const int expected = at(EYES_SPRITE_HEART, x, y);
            if (drawn - expected > 2 || expected - drawn > 2) {
                different++;
            }
        }
    }
    CHECK(different == 0);
}

static void nothing_is_drawn_without_a_kind_or_a_size(void)
{
    memset(s_frame, 0, sizeof(s_frame));
    eyes_sprite_instance_t shape = {
        .kind = EYES_SPRITE_NONE, .x = 200.0f, .y = 220.0f, .scale = 1.0f, .angle = 0.0f};
    eyes_rect_t bounds;
    eyes_sprite_draw(&s_sprites, &shape, &k_screen, s_frame, SCREEN_W);
    CHECK(!eyes_sprite_bounds(&s_sprites, &shape, SCREEN_W, SCREEN_H, &bounds));
    shape.kind = EYES_SPRITE_SPIRAL;
    shape.scale = 0.0f;
    eyes_sprite_draw(&s_sprites, &shape, &k_screen, s_frame, SCREEN_W);
    CHECK(!eyes_sprite_bounds(&s_sprites, &shape, SCREEN_W, SCREEN_H, &bounds));
    int lit = 0;
    for (int i = 0; i < SCREEN_W * SCREEN_H; i++) {
        lit += s_frame[i] != 0 ? 1 : 0;
    }
    CHECK(lit == 0);
}

static void drawing_adds_to_what_is_there_without_overflow(void)
{
    memset(s_frame, 200, sizeof(s_frame));
    const eyes_sprite_instance_t heart = {
        .kind = EYES_SPRITE_HEART, .x = 200.0f, .y = 220.0f, .scale = 1.0f, .angle = 0.0f};
    eyes_sprite_draw(&s_sprites, &heart, &k_screen, s_frame, SCREEN_W);
    CHECK(s_frame[220 * SCREEN_W + 200] == 255);
    int lowered = 0;
    for (int i = 0; i < SCREEN_W * SCREEN_H; i++) {
        lowered += s_frame[i] < 200 ? 1 : 0;
    }
    CHECK(lowered == 0);
}

static eyes_sprites_t s_full;

static void a_turned_shape_is_drawn_whole(void)
{
    /* A mask lit to its corners, turned by an eighth of a turn: the corners are drawn too. */
    memset(&s_full, 0, sizeof(s_full));
    memset(eyes_sprite_mask(&s_full, EYES_SPRITE_HEART), 255, N * N);
    memset(s_frame, 0, sizeof(s_frame));
    const eyes_sprite_instance_t square = {
        .kind = EYES_SPRITE_HEART, .x = 184.0f, .y = 224.0f, .scale = 1.0f, .angle = 0.7853982f};
    eyes_sprite_draw(&s_full, &square, &k_screen, s_frame, SCREEN_W);
    float lit = 0.0f;
    for (int i = 0; i < SCREEN_W * SCREEN_H; i++) {
        lit += (float)s_frame[i] / 255.0f;
    }
    CHECK_NEAR(lit, (float)(N * N), 0.02f * (float)(N * N));
    /* Half a diagonal is 68 pixels: lit at 64 from the centre, dark at 72. */
    CHECK(s_frame[224 * SCREEN_W + 184 + 64] == 255);
    CHECK(s_frame[224 * SCREEN_W + 184 + 72] == 0);
    CHECK(s_frame[(224 - 64) * SCREEN_W + 184] == 255);
}

static uint32_t s_rng = 0xC0FFEE11u;

static float random_between(float low, float high)
{
    s_rng ^= s_rng << 13;
    s_rng ^= s_rng >> 17;
    s_rng ^= s_rng << 5;
    return low + (high - low) * ((float)(s_rng >> 8) / 16777216.0f);
}

static void a_shape_never_lights_a_pixel_outside_its_bounds(void)
{
    int escaped = 0;
    int misaligned = 0;
    long lit = 0;
    for (int iteration = 0; iteration < 600; iteration++) {
        const eyes_sprite_instance_t shape = {
            .kind = (uint8_t)(EYES_SPRITE_HEART + iteration % (EYES_SPRITE_KIND_COUNT - 1)),
            .x = random_between(-30.0f, SCREEN_W + 30.0f),
            .y = random_between(-30.0f, SCREEN_H + 30.0f),
            .scale = random_between(0.05f, 1.7f),
            .angle = random_between(-7.0f, 7.0f),
        };
        memset(s_frame, 0, sizeof(s_frame));
        eyes_sprite_draw(&s_sprites, &shape, &k_screen, s_frame, SCREEN_W);
        eyes_rect_t b = {0};
        const bool has_bounds = eyes_sprite_bounds(&s_sprites, &shape, SCREEN_W, SCREEN_H, &b);
        if (has_bounds && ((b.x % 2) != 0 || (b.y % 2) != 0 || (b.w % 2) != 0 ||
                           (b.h % 2) != 0 || b.x < 0 || b.y < 0 || b.x + b.w > SCREEN_W ||
                           b.y + b.h > SCREEN_H || b.w <= 0 || b.h <= 0)) {
            misaligned++;
        }
        for (int y = 0; y < SCREEN_H; y++) {
            for (int x = 0; x < SCREEN_W; x++) {
                if (s_frame[y * SCREEN_W + x] == 0) {
                    continue;
                }
                lit++;
                if (!has_bounds || x < b.x || x >= b.x + b.w || y < b.y || y >= b.y + b.h) {
                    escaped++;
                }
            }
        }
    }
    CHECK(escaped == 0);
    CHECK(misaligned == 0);
    CHECK(lit > 100000);
}

/* --- The definition of drawing a shape, as written first: every pixel of the rotated square
 * reads the mask between its four nearest points, in floating point. The drawing the device
 * uses must give the same light, to a level. -------------------------------------------------- */

static int reference_sample(const uint8_t *mask, float u, float v)
{
    if (!(u > -1.0f && u < (float)N && v > -1.0f && v < (float)N)) {
        return 0;
    }
    const float floor_u = floorf(u);
    const float floor_v = floorf(v);
    const int iu = (int)floor_u;
    const int iv = (int)floor_v;
    const float fu = u - floor_u;
    const float fv = v - floor_v;
    const int a = iu >= 0 && iv >= 0 ? mask[iv * N + iu] : 0;
    const int b = iu + 1 < N && iv >= 0 ? mask[iv * N + iu + 1] : 0;
    const int c = iu >= 0 && iv + 1 < N ? mask[(iv + 1) * N + iu] : 0;
    const int d = iu + 1 < N && iv + 1 < N ? mask[(iv + 1) * N + iu + 1] : 0;
    const float top = (float)a + ((float)b - (float)a) * fu;
    const float bottom = (float)c + ((float)d - (float)c) * fu;
    return (int)(top + (bottom - top) * fv + 0.5f);
}

static void reference_draw_from(eyes_sprites_t *sprites, const eyes_sprite_instance_t *instance,
                                uint8_t *frame);

static void reference_draw(const eyes_sprite_instance_t *instance, uint8_t *frame)
{
    reference_draw_from(&s_sprites, instance, frame);
}

static void reference_draw_from(eyes_sprites_t *sprites, const eyes_sprite_instance_t *instance,
                                uint8_t *frame)
{
    if (instance->kind <= EYES_SPRITE_NONE || !(instance->scale > 0.0f)) {
        return;
    }
    const float cos_a = cosf(instance->angle);
    const float sin_a = sinf(instance->angle);
    const float half = (0.5f * (float)N + 0.5f) * instance->scale * (fabsf(cos_a) + fabsf(sin_a)) +
                       0.5f;
    const int x0 = (int)fmaxf(floorf(instance->x - half), 0.0f);
    const int y0 = (int)fmaxf(floorf(instance->y - half), 0.0f);
    const int x1 = (int)fminf(ceilf(instance->x + half), (float)SCREEN_W);
    const int y1 = (int)fminf(ceilf(instance->y + half), (float)SCREEN_H);
    const float inverse = 1.0f / instance->scale;
    const float centre = 0.5f * (float)N - 0.5f;
    const uint8_t *mask = eyes_sprite_mask(sprites, (eyes_sprite_kind_t)instance->kind);
    for (int y = y0; y < y1; y++) {
        for (int x = x0; x < x1; x++) {
            const float dx = (float)x + 0.5f - instance->x;
            const float dy = (float)y + 0.5f - instance->y;
            const float u = (dx * cos_a + dy * sin_a) * inverse + centre;
            const float v = (-dx * sin_a + dy * cos_a) * inverse + centre;
            const int sum = frame[y * SCREEN_W + x] + reference_sample(mask, u, v);
            frame[y * SCREEN_W + x] = sum > 255 ? 255 : (uint8_t)sum;
        }
    }
}

static uint8_t s_reference[SCREEN_W * SCREEN_H];

static void the_drawing_of_a_shape_matches_its_definition(void)
{
    int worst = 0;
    long apart = 0;
    long lit = 0;
    for (int iteration = 0; iteration < 300; iteration++) {
        const eyes_sprite_instance_t shape = {
            .kind = (uint8_t)(EYES_SPRITE_HEART + iteration % (EYES_SPRITE_KIND_COUNT - 1)),
            .x = random_between(-30.0f, SCREEN_W + 30.0f),
            .y = random_between(-30.0f, SCREEN_H + 30.0f),
            .scale = random_between(0.05f, 1.7f),
            .angle = random_between(-7.0f, 7.0f),
        };
        memset(s_reference, 0, sizeof(s_reference));
        reference_draw(&shape, s_reference);
        /* Drawn in bands of 16 lines, as the device draws, into a frame. */
        memset(s_frame, 0, sizeof(s_frame));
        for (int y = 0; y < SCREEN_H; y += 16) {
            const eyes_rect_t band = {.x = 0, .y = (int16_t)y, .w = SCREEN_W, .h = 16};
            eyes_sprite_draw(&s_sprites, &shape, &band, s_frame + y * SCREEN_W, SCREEN_W);
        }
        for (int i = 0; i < SCREEN_W * SCREEN_H; i++) {
            const int difference = abs((int)s_frame[i] - (int)s_reference[i]);
            worst = difference > worst ? difference : worst;
            apart += difference > 0 ? 1 : 0;
            lit += s_reference[i] > 0 ? 1 : 0;
        }
    }
    printf("     %ld pixels lit, %ld differ, by %d level(s) at most\n", lit, apart, worst);
    CHECK(worst <= 1);
    CHECK(lit > 100000);
}

static void a_mask_lit_to_its_edges_is_drawn_as_defined(void)
{
    /* Lit to its very edges, with no reach known: every read near the borders of the mask is
     * one the drawing could get wrong, or make outside the mask. */
    memset(&s_full, 0, sizeof(s_full));
    memset(eyes_sprite_mask(&s_full, EYES_SPRITE_HEART), 255, N * N);
    int worst = 0;
    for (int iteration = 0; iteration < 120; iteration++) {
        const eyes_sprite_instance_t shape = {
            .kind = EYES_SPRITE_HEART,
            .x = random_between(60.0f, SCREEN_W - 60.0f),
            .y = random_between(60.0f, SCREEN_H - 60.0f),
            .scale = random_between(0.3f, 1.6f),
            .angle = random_between(-7.0f, 7.0f),
        };
        memset(s_reference, 0, sizeof(s_reference));
        reference_draw_from(&s_full, &shape, s_reference);
        memset(s_frame, 0, sizeof(s_frame));
        eyes_sprite_draw(&s_full, &shape, &k_screen, s_frame, SCREEN_W);
        for (int i = 0; i < SCREEN_W * SCREEN_H; i++) {
            const int difference = abs((int)s_frame[i] - (int)s_reference[i]);
            worst = difference > worst ? difference : worst;
        }
    }
    CHECK(worst <= 1);
}

static eyes_sprites_t s_soft;

/* Where, along a row of a mask from its left, the light first reaches `level`, between pixels. */
static float first_reaching(const uint8_t *row, float level)
{
    for (int x = 1; x < N; x++) {
        if ((float)row[x] >= level) {
            const float before = (float)row[x - 1];
            return (float)x - 1.0f + (level - before) / ((float)row[x] - before);
        }
    }
    return (float)N;
}

static void a_softened_shape_fades_as_the_eyes_do(void)
{
    /* The shapes of the gags take the place of the eyes: their edges are as soft as the eyes'.
     * Across an edge softened over 4.5 px the eyes go from a tenth to nine tenths of their light
     * over 0.61 of that, 2.7 px. */
    eyes_sprites_bake(&s_soft, 4.5f);
    const uint8_t *middle = eyes_sprite_mask(&s_soft, EYES_SPRITE_HEART) + (N / 2) * N;
    const float width = first_reaching(middle, 229.5f) - first_reaching(middle, 25.5f);
    printf("     the heart's edge goes from a tenth to nine tenths over %.1f px\n", (double)width);
    CHECK(width > 0.8f * 0.61f * 4.5f && width < 1.25f * 0.61f * 4.5f);
    CHECK(middle[N / 2] == 255);
}

static void a_shape_that_moves_or_turns_moves_its_rim(void)
{
    /* How far the screen is from a shape: what the display holds a small change back on. */
    const float reach = s_sprites.reach[EYES_SPRITE_SPIRAL - 1];
    const eyes_sprite_instance_t spiral = {
        .kind = EYES_SPRITE_SPIRAL, .x = 184.0f, .y = 224.0f, .scale = 1.0f, .angle = 0.0f};
    const eyes_sprite_instance_t none = {0};
    CHECK(eyes_sprite_change_px(&s_sprites, &spiral, &spiral) == 0.0f);
    CHECK(eyes_sprite_change_px(&s_sprites, &none, &none) == 0.0f);
    eyes_sprite_instance_t moved = spiral;
    moved.x += 3.0f;
    moved.y -= 4.0f;
    CHECK_NEAR(eyes_sprite_change_px(&s_sprites, &spiral, &moved), 4.0f, 0.01f);
    /* Turned a tenth of a radian, or a tenth larger: its rim moves a tenth of its reach. */
    eyes_sprite_instance_t turned = spiral;
    turned.angle = 0.1f;
    CHECK_NEAR(eyes_sprite_change_px(&s_sprites, &spiral, &turned), 0.1f * reach, 0.5f);
    eyes_sprite_instance_t grown = spiral;
    grown.scale = 1.1f;
    CHECK_NEAR(eyes_sprite_change_px(&s_sprites, &spiral, &grown), 0.1f * reach, 0.5f);
    /* One that comes, goes, or becomes another is a whole change. */
    eyes_sprite_instance_t heart = spiral;
    heart.kind = EYES_SPRITE_HEART;
    CHECK(eyes_sprite_change_px(&s_sprites, &none, &spiral) >= reach);
    CHECK(eyes_sprite_change_px(&s_sprites, &spiral, &none) >= reach);
    CHECK(eyes_sprite_change_px(&s_sprites, &spiral, &heart) >= reach);
    /* Without the masks' reach, the whole mask is assumed lit: never less. */
    CHECK(eyes_sprite_change_px(NULL, &spiral, &turned) >= 0.1f * reach);
}

int main(void)
{
    eyes_sprites_bake(&s_sprites, 1.0f);
    RUN(a_shape_that_moves_or_turns_moves_its_rim);
    RUN(a_softened_shape_fades_as_the_eyes_do);
    RUN(every_mask_is_dark_in_its_corners_and_lit_somewhere);
    RUN(every_mask_is_dark_beyond_its_reach);
    RUN(a_turned_spiral_declares_no_more_than_its_disc);
    RUN(the_heart_is_full_symmetric_and_notched);
    RUN(the_spiral_has_several_arms_along_a_radius);
    RUN(the_drop_is_round_below_and_pointed_above);
    RUN(the_cross_is_two_bars_through_the_middle);
    RUN(the_star_has_five_points_one_up);
    RUN(drawn_at_its_own_size_a_shape_is_its_mask);
    RUN(nothing_is_drawn_without_a_kind_or_a_size);
    RUN(drawing_adds_to_what_is_there_without_overflow);
    RUN(a_turned_shape_is_drawn_whole);
    RUN(a_shape_never_lights_a_pixel_outside_its_bounds);
    RUN(the_drawing_of_a_shape_matches_its_definition);
    RUN(a_mask_lit_to_its_edges_is_drawn_as_defined);
    return test_summary("test_sprite");
}

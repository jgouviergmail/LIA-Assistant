/* sources: components/eyes_core/src */
/* The outline of an eye once its corners are rounded: no point, no square corner, nothing added,
 * nothing erased that a disc could reach. */
#include "eyes/eyes_outline.h"

#include "eyes/eyes_shape.h"
#include "test.h"

static eyes_outline_t s_outline;

/* A 100 x 140 eye centred on (100, 200): it spans x 50..150 and y 130..270. */
static eyes_shape_t open_eye(void)
{
    return (eyes_shape_t){.cx = 100.0f, .cy = 200.0f, .hw = 50.0f, .hh = 70.0f, .radius = 24.0f};
}

static bool rounded(float x, float *top, float *bottom)
{
    return eyes_outline_column(&s_outline, x, top, bottom);
}

/* The highest and the lowest lit place of the outline. */
static void extent(float *highest, float *lowest)
{
    *highest = 1.0e9f;
    *lowest = -1.0e9f;
    for (int p = 0; p < s_outline.count; p++) {
        if (s_outline.bottom[p] > s_outline.top[p]) {
            *highest = s_outline.top[p] < *highest ? s_outline.top[p] : *highest;
            *lowest = s_outline.bottom[p] > *lowest ? s_outline.bottom[p] : *lowest;
        }
    }
}

/* Is the disc of centre (cx, cy) and of this radius wholly inside the shape? */
static bool disc_fits(const eyes_shape_t *shape, eyes_side_t side, float cx, float cy, float radius)
{
    for (float dx = -radius; dx <= radius; dx += 0.5f) {
        const float reach = sqrtf(radius * radius - dx * dx);
        float top;
        float bottom;
        if (!eyes_shape_column(shape, side, cx + dx, &top, &bottom) || cy - reach < top - 0.05f ||
            cy + reach > bottom + 0.05f) {
            return false;
        }
    }
    return true;
}

/* Can a disc of this radius, staying inside the shape, reach the point (x, y)? */
static bool a_disc_reaches(const eyes_shape_t *shape, eyes_side_t side, float x, float y,
                           float radius)
{
    for (float cy = y - radius; cy <= y + radius; cy += 0.5f) {
        for (float cx = x - radius; cx <= x + radius; cx += 0.5f) {
            const float dx = x - cx;
            const float dy = y - cy;
            if (dx * dx + dy * dy <= radius * radius && disc_fits(shape, side, cx, cy, radius)) {
                return true;
            }
        }
    }
    return false;
}

static void an_eye_rounder_than_the_fillet_keeps_its_outline(void)
{
    eyes_shape_t eye = open_eye();
    eye.fillet = 8.0f;
    eyes_outline_build(&eye, EYES_LEFT, &s_outline);
    CHECK(s_outline.count > 50);
    /* The first and the last pixel are left out: there the corner is nearly vertical, and a
     * straight line between two points is a pixel off in height for a quarter of one aside. */
    for (float x = 51.5f; x < 149.0f; x += 1.0f) {
        float top;
        float bottom;
        float expected_top;
        float expected_bottom;
        CHECK(rounded(x, &top, &bottom));
        CHECK(eyes_shape_column(&eye, EYES_LEFT, x, &expected_top, &expected_bottom));
        /* Between two points the outline is a straight line: the corner arcs are 0.3 px off
         * at their steepest. */
        CHECK_NEAR(top, expected_top, 0.35f);
        CHECK_NEAR(bottom, expected_bottom, 0.35f);
    }
    float highest;
    float lowest;
    extent(&highest, &lowest);
    CHECK_NEAR(highest, 130.0f, 0.05f);
    CHECK_NEAR(lowest, 270.0f, 0.05f);
}

static void the_outline_ends_where_the_eye_ends_to_a_fraction_of_a_pixel(void)
{
    eyes_shape_t eye = open_eye();
    eye.cx = 100.3f;
    eye.fillet = 8.0f;
    eye.lid_top = 0.3f; /* so that the corners are rounded, not copied */
    eyes_outline_build(&eye, EYES_LEFT, &s_outline);
    CHECK_NEAR(s_outline.x_first, 50.3f, 0.001f);
    CHECK_NEAR(s_outline.x_first + (float)(s_outline.count - 1) * s_outline.step, 150.3f, 0.001f);
    float top;
    float bottom;
    CHECK(rounded(50.31f, &top, &bottom));
    CHECK(rounded(150.29f, &top, &bottom));
    CHECK(!rounded(50.2f, &top, &bottom));
    CHECK(!rounded(150.4f, &top, &bottom));
}

static void the_sides_come_back_where_they_were_whatever_the_width(void)
{
    /* The rounding disc is nine pixels, the points of an eye a hair less than a pixel apart: it
     * comes against each side between two of them. The side is still the side, as tall as the
     * shape has it less its corners, on the right as on the left. */
    int wrong = 0;
    for (int i = 0; i < 60; i++) {
        eyes_shape_t eye = open_eye();
        eye.hw = 40.0f + 0.35f * (float)i;
        eye.lid_top = 0.2f; /* a lid: its corners are square */
        eye.fillet = 9.0f;
        eyes_outline_build(&eye, EYES_LEFT, &s_outline);
        const int ends[2] = {0, s_outline.count - 1};
        for (int e = 0; e < 2; e++) {
            const float tall = s_outline.bottom[ends[e]] - s_outline.top[ends[e]];
            const float flat = 2.0f * eye.hh * (1.0f - eye.lid_top) - eye.radius - eye.fillet;
            wrong += fabsf(tall - flat) < 0.5f ? 0 : 1;
        }
        wrong += fabsf(s_outline.x_from - (eye.cx - eye.hw)) < 0.001f ? 0 : 1;
        wrong += fabsf(s_outline.x_to - (eye.cx + eye.hw)) < 0.001f ? 0 : 1;
    }
    CHECK(wrong == 0);
}

static void a_square_corner_becomes_a_quarter_circle(void)
{
    eyes_shape_t eye = open_eye();
    eye.radius = 0.0f;
    eye.fillet = 10.0f;
    eyes_outline_build(&eye, EYES_LEFT, &s_outline);
    /* The corner's circle has its centre at (60, 140) and (60, 260). */
    for (float x = 50.0f; x <= 60.0f; x += 1.0f) {
        float top;
        float bottom;
        CHECK(rounded(x + 0.001f, &top, &bottom));
        const float reach = sqrtf(100.0f - (60.0f - x) * (60.0f - x));
        CHECK_NEAR(top, 140.0f - reach, 0.6f);
        CHECK_NEAR(bottom, 260.0f + reach, 0.6f);
    }
    float top;
    float bottom;
    CHECK(rounded(100.0f, &top, &bottom));
    CHECK_NEAR(top, 130.0f, 0.01f);
    CHECK_NEAR(bottom, 270.0f, 0.01f);
}

static void the_corners_a_lid_makes_are_rounded(void)
{
    eyes_shape_t eye = open_eye();
    eye.lid_top = 0.5f; /* a flat cut at y = 200, square against the sides */
    eye.fillet = 10.0f;
    eyes_outline_build(&eye, EYES_LEFT, &s_outline);
    float top;
    float bottom;
    /* On the side, the straight part starts a radius below the lid. */
    CHECK(rounded(50.001f, &top, &bottom));
    CHECK_NEAR(top, 210.0f, 0.6f);
    /* A radius inside, the lid is reached. */
    CHECK(rounded(60.0f, &top, &bottom));
    CHECK_NEAR(top, 200.0f, 0.3f);
    CHECK(rounded(100.0f, &top, &bottom));
    CHECK_NEAR(top, 200.0f, 0.01f);
    /* In between, the circle of centre (60, 210). */
    CHECK(rounded(53.0f, &top, &bottom));
    CHECK_NEAR(top, 210.0f - sqrtf(100.0f - 49.0f), 0.6f);
}

static void a_smile_ends_in_round_feet(void)
{
    /* The arch of the lower lid meets the eye's lower corners in two points; once rounded,
     * every place of the lower edge can be reached by a disc that stays inside the eye. */
    eyes_shape_t eye = open_eye();
    eye.lid_bottom = 0.5f;
    eye.lid_bottom_curve = 1.0f;
    eye.fillet = 8.0f;
    eyes_outline_build(&eye, EYES_LEFT, &s_outline);
    int pointed = 0;
    int lost = 0;
    float lowest = 0.0f;
    for (float x = 51.0f; x < 150.0f; x += 3.0f) {
        float top;
        float bottom;
        float plain_top;
        float plain_bottom;
        CHECK(rounded(x, &top, &bottom));
        CHECK(eyes_shape_column(&eye, EYES_LEFT, x, &plain_top, &plain_bottom));
        lowest = bottom > lowest ? bottom : lowest;
        /* Rounded: a disc of nearly the fillet's radius reaches just inside the lower edge. */
        pointed += a_disc_reaches(&eye, EYES_LEFT, x, bottom - 0.5f, 7.0f) ? 0 : 1;
        /* Complete: wherever such a disc reaches the plain shape's edge, nothing was removed. */
        if (a_disc_reaches(&eye, EYES_LEFT, x, plain_bottom - 0.3f, 8.5f)) {
            lost += bottom < plain_bottom - 0.8f ? 1 : 0;
        }
    }
    CHECK(pointed == 0);
    CHECK(lost == 0);
    /* The feet are shorter than the points were: the points reached y = 259. */
    CHECK(lowest < 248.0f && lowest > 225.0f);
}

static uint32_t s_rng = 0x0BADF00Du;

static float random_between(float low, float high)
{
    s_rng ^= s_rng << 13;
    s_rng ^= s_rng >> 17;
    s_rng ^= s_rng << 5;
    return low + (high - low) * ((float)(s_rng >> 8) / 16777216.0f);
}

static eyes_shape_t random_eye(void)
{
    return (eyes_shape_t){
        .cx = random_between(90.0f, 110.0f),
        .cy = random_between(190.0f, 210.0f),
        .hw = random_between(20.0f, 80.0f),
        .hh = random_between(10.0f, 100.0f),
        .radius = random_between(0.0f, 60.0f),
        .lid_top = random_between(-0.1f, 0.9f),
        .lid_top_tilt = random_between(-0.6f, 0.6f),
        .lid_bottom = random_between(-0.1f, 0.8f),
        .lid_bottom_curve = random_between(0.0f, 2.0f),
        .bend = random_between(-15.0f, 15.0f),
        .fillet = random_between(0.0f, 14.0f),
    };
}

/* Where the outline, from its left end or from its right one, is first `thick` pixels thick. */
static float where_thick(float thick, int from_left)
{
    const float last = s_outline.x_first + (float)(s_outline.count - 1) * s_outline.step;
    for (float in = 0.0f; in < last - s_outline.x_first; in += 0.05f) {
        const float x = from_left != 0 ? s_outline.x_first + in : last - in;
        float top;
        float bottom;
        if (rounded(x, &top, &bottom) && bottom - top >= thick) {
            return x;
        }
    }
    return NAN;
}

static void the_tips_follow_a_slow_lid_without_a_jump(void)
{
    /* A melted eye: bent, very round, a lid half way down; its tips are sharp, and the rounding
     * takes them back. The lid comes down by less than a tenth of a pixel at a time: so do the
     * tips, instead of waiting for a whole column to go. */
    for (int from_left = 0; from_left < 2; from_left++) {
        eyes_shape_t eye = {.cx = 115.0f, .cy = 274.0f, .hw = 53.75f, .hh = 37.0f,
                            .radius = 33.0f, .bend = 13.25f, .fillet = 9.0f};
        float before = NAN;
        float first = NAN;
        float biggest_jump = 0.0f;
        for (int i = 0; i <= 200; i++) {
            eye.lid_top = 0.40f + 0.001f * (float)i;
            eyes_outline_build(&eye, EYES_LEFT, &s_outline);
            const float tip = where_thick(4.0f, from_left);
            first = i == 0 ? tip : first;
            biggest_jump = i == 0 ? 0.0f : fmaxf(biggest_jump, fabsf(tip - before));
            before = tip;
        }
        printf("     a tip comes in by %.1f px, %.2f px at once at most\n",
               (double)fabsf(before - first), (double)biggest_jump);
        CHECK(fabsf(before - first) > 5.0f);
        CHECK(biggest_jump < 0.35f);
    }
}

static void rounding_never_adds_light(void)
{
    int added = 0;
    int shapes_with_light = 0;
    for (int i = 0; i < 400; i++) {
        const eyes_shape_t eye = random_eye();
        const eyes_side_t side = (i & 1) ? EYES_LEFT : EYES_RIGHT;
        eyes_outline_build(&eye, side, &s_outline);
        shapes_with_light += s_outline.count > 0 ? 1 : 0;
        for (float x = eye.cx - eye.hw - 2.0f; x <= eye.cx + eye.hw + 2.0f; x += 0.7f) {
            float top;
            float bottom;
            if (!rounded(x, &top, &bottom)) {
                continue;
            }
            /* The outline is straight between its points and the shape is not: on a steep
             * part, half a pixel sideways is a few pixels up or down. A column is inside if
             * the shape holds it there or a third of a pixel to either side. */
            bool inside = false;
            for (float nudge = -0.35f; nudge <= 0.36f && !inside; nudge += 0.35f) {
                float plain_top;
                float plain_bottom;
                inside = eyes_shape_column(&eye, side, x + nudge, &plain_top, &plain_bottom) &&
                         top >= plain_top - 0.3f && bottom <= plain_bottom + 0.3f;
            }
            added += inside ? 0 : 1;
        }
    }
    CHECK(added == 0);
    CHECK(shapes_with_light > 200);
}

static void rounding_says_what_it_took_off(void)
{
    /* Each point keeps what rounding moved its two edges inwards: the shape's own column, less
     * that, is the outline. Nothing moves where there is nothing to round. */
    int wrong = 0;
    int trimmed = 0;
    for (int i = 0; i < 400; i++) {
        const eyes_shape_t eye = random_eye();
        const eyes_side_t side = (i & 1) ? EYES_LEFT : EYES_RIGHT;
        eyes_outline_build(&eye, side, &s_outline);
        for (int p = 0; p < s_outline.count; p++) {
            if (!(s_outline.bottom[p] > s_outline.top[p])) {
                continue;
            }
            const float x = p == s_outline.count - 1 ? eye.cx + eye.hw
                                                    : s_outline.x_first + (float)p * s_outline.step;
            float plain_top;
            float plain_bottom;
            if (!eyes_shape_column(&eye, side, x, &plain_top, &plain_bottom)) {
                wrong++;
                continue;
            }
            wrong += !(s_outline.trim_top[p] >= 0.0f) || !(s_outline.trim_bottom[p] >= 0.0f) ? 1 : 0;
            wrong += fabsf(plain_top + s_outline.trim_top[p] - s_outline.top[p]) > 0.001f ? 1 : 0;
            wrong += fabsf(plain_bottom - s_outline.trim_bottom[p] - s_outline.bottom[p]) > 0.001f;
            trimmed += s_outline.trim_top[p] > 0.01f || s_outline.trim_bottom[p] > 0.01f ? 1 : 0;
        }
    }
    CHECK(wrong == 0);
    CHECK(trimmed > 1000);
    /* An eye rounder than the fillet, with no lid, is copied as it is. */
    eyes_shape_t round = open_eye();
    round.fillet = 8.0f;
    eyes_outline_build(&round, EYES_LEFT, &s_outline);
    float most = 0.0f;
    for (int p = 0; p < s_outline.count; p++) {
        most = fmaxf(most, fmaxf(s_outline.trim_top[p], s_outline.trim_bottom[p]));
    }
    CHECK(most == 0.0f);
}

static void an_outline_is_made_of_numbers_and_stays_in_its_box(void)
{
    int wrong = 0;
    for (int i = 0; i < 400; i++) {
        eyes_shape_t eye = random_eye();
        if (i % 7 == 0) {
            eye.hh = random_between(0.0f, 6.0f); /* nearly closed */
        }
        if (i % 11 == 0) {
            eye.hw = random_between(0.0f, 3.0f);
        }
        eyes_outline_build(&eye, EYES_LEFT, &s_outline);
        wrong += s_outline.count < 0 || s_outline.count > EYES_OUTLINE_MAX_POINTS ? 1 : 0;
        if (s_outline.count == 0) {
            continue;
        }
        const float reach = fabsf(eye.bend);
        float highest;
        float lowest;
        extent(&highest, &lowest);
        wrong += !isfinite(s_outline.x_first) || !(s_outline.step > 0.0f) ? 1 : 0;
        wrong += highest < eye.cy - eye.hh - reach - 0.01f ? 1 : 0;
        wrong += lowest > eye.cy + eye.hh + reach + 0.01f ? 1 : 0;
        for (int p = 0; p < s_outline.count; p++) {
            wrong += !isfinite(s_outline.top[p]) || !isfinite(s_outline.bottom[p]) ? 1 : 0;
        }
    }
    CHECK(wrong == 0);
}

static void a_thin_eye_is_not_erased(void)
{
    /* A closed eye is a line eight pixels thick: a fillet larger than it must not eat it. */
    eyes_shape_t eye = open_eye();
    eye.hh = 4.0f;
    eye.radius = 4.0f;
    eye.fillet = 10.0f;
    eye.lid_top = 0.1f;
    eyes_outline_build(&eye, EYES_LEFT, &s_outline);
    float top;
    float bottom;
    CHECK(rounded(100.0f, &top, &bottom));
    CHECK(bottom - top > 6.0f);
    CHECK(rounded(60.0f, &top, &bottom));
    CHECK(bottom - top > 5.0f);
}

static void an_eye_that_shows_nothing_has_no_outline(void)
{
    eyes_shape_t eye = open_eye();
    eye.lid_top = 1.0f;
    eyes_outline_build(&eye, EYES_LEFT, &s_outline);
    CHECK(s_outline.count == 0);
    eye = open_eye();
    eye.hw = 0.0f;
    eyes_outline_build(&eye, EYES_LEFT, &s_outline);
    CHECK(s_outline.count == 0);
    float top;
    float bottom;
    CHECK(!rounded(100.0f, &top, &bottom));
}

int main(void)
{
    RUN(an_eye_rounder_than_the_fillet_keeps_its_outline);
    RUN(the_outline_ends_where_the_eye_ends_to_a_fraction_of_a_pixel);
    RUN(the_sides_come_back_where_they_were_whatever_the_width);
    RUN(a_square_corner_becomes_a_quarter_circle);
    RUN(the_corners_a_lid_makes_are_rounded);
    RUN(a_smile_ends_in_round_feet);
    RUN(the_tips_follow_a_slow_lid_without_a_jump);
    RUN(rounding_never_adds_light);
    RUN(rounding_says_what_it_took_off);
    RUN(an_outline_is_made_of_numbers_and_stays_in_its_box);
    RUN(a_thin_eye_is_not_erased);
    RUN(an_eye_that_shows_nothing_has_no_outline);
    return test_summary("test_outline");
}

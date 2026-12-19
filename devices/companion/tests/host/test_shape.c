/* sources: components/eyes_core/src */
/* The shape of one eye, column by column, before its corners are rounded: the rounded
 * rectangle, the tilting upper lid, the lower lid and its arch, the bend. */
#include "eyes/eyes_shape.h"

#include "test.h"

/* A 100 x 140 eye centred on (100, 200): it spans x 50..150 and y 130..270. */
static eyes_shape_t open_eye(void)
{
    return (eyes_shape_t){.cx = 100.0f, .cy = 200.0f, .hw = 50.0f, .hh = 70.0f, .radius = 24.0f};
}

static bool column(const eyes_shape_t *shape, eyes_side_t side, float x, float *top, float *bottom)
{
    return eyes_shape_column(shape, side, x, top, bottom);
}

/* The lit area of a shape: its columns, one pixel apart, added up. */
static float lit_area(const eyes_shape_t *shape, eyes_side_t side)
{
    float area = 0.0f;
    for (float x = 0.5f; x < 300.0f; x += 1.0f) {
        float top;
        float bottom;
        if (column(shape, side, x, &top, &bottom)) {
            area += bottom - top;
        }
    }
    return area;
}

static void open_eye_spans_its_full_height_in_the_middle(void)
{
    const eyes_shape_t eye = open_eye();
    float top;
    float bottom;
    CHECK(column(&eye, EYES_LEFT, 100.0f, &top, &bottom));
    CHECK_NEAR(top, 130.0f, 0.001f);
    CHECK_NEAR(bottom, 270.0f, 0.001f);
}

static void open_eye_is_symmetric(void)
{
    const eyes_shape_t eye = open_eye();
    for (float offset = 0.5f; offset < 50.0f; offset += 1.0f) {
        float top_l;
        float bottom_l;
        float top_r;
        float bottom_r;
        CHECK(column(&eye, EYES_LEFT, 100.0f - offset, &top_l, &bottom_l));
        CHECK(column(&eye, EYES_LEFT, 100.0f + offset, &top_r, &bottom_r));
        CHECK_NEAR(top_l, top_r, 0.001f);                      /* left and right */
        CHECK_NEAR(200.0f - top_l, bottom_l - 200.0f, 0.001f); /* top and bottom */
        CHECK_NEAR(bottom_l, bottom_r, 0.001f);
    }
}

static void corner_columns_follow_the_corner_radius(void)
{
    const eyes_shape_t eye = open_eye();
    float top;
    float bottom;
    /* Half a pixel inside the left side: the corner circle is 23.5 px left of its centre. */
    CHECK(column(&eye, EYES_LEFT, 50.5f, &top, &bottom));
    CHECK_NEAR(bottom - top, 2.0f * (46.0f + sqrtf(24.0f * 24.0f - 23.5f * 23.5f)), 0.01f);
    /* At the end of the corner the eye has its full height. */
    CHECK(column(&eye, EYES_LEFT, 74.0f, &top, &bottom));
    CHECK_NEAR(bottom - top, 140.0f, 0.001f);
    /* On the side itself: the straight part between the two corners. */
    CHECK(column(&eye, EYES_LEFT, 50.0f, &top, &bottom));
    CHECK_NEAR(top, 154.0f, 0.01f);
    CHECK_NEAR(bottom, 246.0f, 0.01f);
}

static void columns_outside_the_eye_are_empty(void)
{
    const eyes_shape_t eye = open_eye();
    float top;
    float bottom;
    CHECK(!column(&eye, EYES_LEFT, 49.0f, &top, &bottom));
    CHECK(!column(&eye, EYES_LEFT, 151.0f, &top, &bottom));
}

static void closed_upper_lid_hides_everything(void)
{
    eyes_shape_t eye = open_eye();
    eye.lid_top = 1.0f;
    CHECK(lit_area(&eye, EYES_LEFT) == 0.0f);
}

static void half_closed_upper_lid_hides_the_top_half(void)
{
    eyes_shape_t eye = open_eye();
    eye.lid_top = 0.5f;
    float top;
    float bottom;
    CHECK(column(&eye, EYES_LEFT, 100.0f, &top, &bottom));
    CHECK_NEAR(top, 200.0f, 0.001f);
    CHECK_NEAR(bottom, 270.0f, 0.001f);
}

/*
 * The lid's closure is measured at its HIGHEST corner; a tilt lowers the other side by
 * `tilt` pixels per pixel. So a lid that is fully closed hides everything whatever its tilt.
 */
static void tilted_upper_lid_is_lower_on_the_nose_side(void)
{
    eyes_shape_t eye = open_eye();
    eye.lid_top = 0.5f; /* the high corner of the lid is at y = 200 */
    eye.lid_top_tilt = 0.5f;
    float top;
    float bottom;
    /* Left eye: the nose is to its right. The lid starts at y = 200 on the temple side
     * (x = 50) and comes down half a pixel per pixel. */
    CHECK(column(&eye, EYES_LEFT, 70.0f, &top, &bottom));
    CHECK_NEAR(top, 210.0f, 0.001f);
    CHECK(column(&eye, EYES_LEFT, 130.0f, &top, &bottom));
    CHECK_NEAR(top, 240.0f, 0.001f);
    /* Right eye: mirrored, the nose is to its left. */
    CHECK(column(&eye, EYES_RIGHT, 130.0f, &top, &bottom));
    CHECK_NEAR(top, 210.0f, 0.001f);
    CHECK(column(&eye, EYES_RIGHT, 70.0f, &top, &bottom));
    CHECK_NEAR(top, 240.0f, 0.001f);
}

static void negative_tilt_lowers_the_temple_side(void)
{
    eyes_shape_t eye = open_eye();
    eye.lid_top = 0.5f;
    eye.lid_top_tilt = -0.5f;
    float top;
    float bottom;
    /* Left eye: the high corner is now on the nose side (x = 150). */
    CHECK(column(&eye, EYES_LEFT, 130.0f, &top, &bottom));
    CHECK_NEAR(top, 210.0f, 0.001f);
    CHECK(column(&eye, EYES_LEFT, 70.0f, &top, &bottom));
    CHECK_NEAR(top, 240.0f, 0.001f);
}

static void a_tilted_lid_fully_closed_hides_everything(void)
{
    eyes_shape_t eye = open_eye();
    eye.lid_top = 1.0f;
    eye.lid_top_tilt = 0.5f;
    CHECK(lit_area(&eye, EYES_LEFT) == 0.0f);
    CHECK(lit_area(&eye, EYES_RIGHT) == 0.0f);
}

static void a_tilted_lid_closes_without_a_jump(void)
{
    /* Just before full closure only a sliver is left: closing never ends on a visible jump. */
    eyes_shape_t eye = open_eye();
    eye.lid_top = 0.99f;
    eye.lid_top_tilt = 0.5f;
    CHECK(lit_area(&eye, EYES_LEFT) < 10.0f);
}

static void a_flat_lower_lid_hides_the_bottom(void)
{
    eyes_shape_t eye = open_eye();
    eye.lid_bottom = 0.25f; /* a quarter of 140 px */
    float top;
    float bottom;
    CHECK(column(&eye, EYES_LEFT, 100.0f, &top, &bottom));
    CHECK_NEAR(top, 130.0f, 0.001f);
    CHECK_NEAR(bottom, 235.0f, 0.001f);
    CHECK(column(&eye, EYES_LEFT, 60.0f, &top, &bottom));
    CHECK_NEAR(bottom, 235.0f, 0.001f);
    eye.lid_bottom = 1.0f;
    CHECK(lit_area(&eye, EYES_LEFT) == 0.0f);
}

static void a_curved_lower_lid_is_an_arch_down_to_the_eye_s_bottom(void)
{
    eyes_shape_t eye = open_eye();
    eye.lid_bottom = 0.4f; /* the arch rises 56 px in the middle: its top is at y = 214 */
    eye.lid_bottom_curve = 1.0f;
    float top;
    float bottom;
    CHECK(column(&eye, EYES_LEFT, 100.0f, &top, &bottom));
    CHECK_NEAR(bottom, 214.0f, 0.001f);
    /* Half way to the side it has come down a quarter of its rise. */
    CHECK(column(&eye, EYES_LEFT, 75.0f, &top, &bottom));
    CHECK_NEAR(bottom, 228.0f, 0.001f);
    CHECK(column(&eye, EYES_LEFT, 125.0f, &top, &bottom));
    CHECK_NEAR(bottom, 228.0f, 0.001f);
    /* At the side it reaches the eye's bottom: the eye's own corner is what is left. */
    CHECK(column(&eye, EYES_LEFT, 50.0f, &top, &bottom));
    CHECK_NEAR(bottom, 246.0f, 0.01f);
    /* The top of the eye is not touched. */
    CHECK_NEAR(top, 154.0f, 0.01f);
}

static void a_lower_lid_curved_the_other_way_rises_towards_the_corners(void)
{
    /* A squinting lower lid: lowest in the middle, higher towards the corners, so that with the
     * upper lid the eye is an almond. */
    eyes_shape_t eye = open_eye();
    eye.lid_bottom = 0.2f; /* 28 px in the middle: its lowest place is at y = 242 */
    eye.lid_bottom_curve = -1.0f;
    float top;
    float bottom;
    CHECK(column(&eye, EYES_LEFT, 100.0f, &top, &bottom));
    CHECK_NEAR(bottom, 242.0f, 0.001f);
    /* Half way to a side, a quarter of the rise higher; at the side, twice the rise. */
    CHECK(column(&eye, EYES_LEFT, 75.0f, &top, &bottom));
    CHECK_NEAR(bottom, 235.0f, 0.001f);
    CHECK(column(&eye, EYES_RIGHT, 125.0f, &top, &bottom));
    CHECK_NEAR(bottom, 235.0f, 0.001f);
    CHECK(column(&eye, EYES_LEFT, 50.0f, &top, &bottom));
    CHECK_NEAR(bottom, 214.0f, 0.001f);
    /* Curved further than that it is taken as -1: never a lid that climbs over the eye. */
    eye.lid_bottom_curve = -3.0f;
    CHECK(column(&eye, EYES_LEFT, 75.0f, &top, &bottom));
    CHECK_NEAR(bottom, 235.0f, 0.001f);
}

static void an_arch_narrower_than_the_eye_leaves_its_lower_corners(void)
{
    eyes_shape_t eye = open_eye();
    eye.lid_bottom = 0.2f; /* 28 px in the middle */
    eye.lid_bottom_curve = 2.0f;
    float top;
    float bottom;
    CHECK(column(&eye, EYES_LEFT, 100.0f, &top, &bottom));
    CHECK_NEAR(bottom, 242.0f, 0.001f);
    /* Past 71 % of the half width the arch is below the eye: the eye's own outline. */
    CHECK(column(&eye, EYES_LEFT, 100.0f + 40.0f, &top, &bottom));
    const eyes_shape_t plain = open_eye();
    float plain_top;
    float plain_bottom;
    CHECK(column(&plain, EYES_LEFT, 140.0f, &plain_top, &plain_bottom));
    CHECK_NEAR(bottom, plain_bottom, 0.001f);
}

static void a_bent_eye_moves_its_middle_and_keeps_its_ends(void)
{
    eyes_shape_t eye = open_eye();
    eye.bend = 10.0f;
    float top;
    float bottom;
    CHECK(column(&eye, EYES_LEFT, 100.0f, &top, &bottom));
    CHECK_NEAR(top, 140.0f, 0.001f);
    CHECK_NEAR(bottom, 280.0f, 0.001f);
    CHECK(column(&eye, EYES_LEFT, 50.0f, &top, &bottom));
    CHECK_NEAR(top, 154.0f, 0.01f);
    CHECK_NEAR(bottom, 246.0f, 0.01f);
    /* Half way, three quarters of the bend. */
    CHECK(column(&eye, EYES_LEFT, 125.0f, &top, &bottom));
    CHECK_NEAR(top, 137.5f, 0.001f);
    /* A bend moves light, it does not add or remove any. */
    const eyes_shape_t plain = open_eye();
    CHECK_NEAR(lit_area(&eye, EYES_LEFT), lit_area(&plain, EYES_LEFT), 0.01f);
}

static void the_lids_follow_a_bent_eye(void)
{
    eyes_shape_t eye = open_eye();
    eye.lid_top = 0.5f;
    eye.bend = -8.0f;
    float top;
    float bottom;
    CHECK(column(&eye, EYES_LEFT, 100.0f, &top, &bottom));
    CHECK_NEAR(top, 192.0f, 0.001f);
    CHECK_NEAR(bottom, 262.0f, 0.001f);
}

/* A real lid is not a ruler: its edge is an arc, highest in its middle. */
static void an_arched_upper_lid_is_lower_at_its_ends(void)
{
    eyes_shape_t eye = open_eye();
    eye.lid_top = 0.5f;       /* the top of the arc is at y = 200 */
    eye.lid_top_arch = 12.0f; /* its two ends are 12 px lower */
    float top;
    float bottom;
    CHECK(column(&eye, EYES_LEFT, 100.0f, &top, &bottom));
    CHECK_NEAR(top, 200.0f, 0.001f);
    /* Half way to a side: a quarter of the drop, as an arc has it. */
    CHECK(column(&eye, EYES_LEFT, 75.0f, &top, &bottom));
    CHECK_NEAR(top, 203.0f, 0.001f);
    CHECK(column(&eye, EYES_RIGHT, 125.0f, &top, &bottom));
    CHECK_NEAR(top, 203.0f, 0.001f);
    /* At the side itself, the whole drop. */
    CHECK(column(&eye, EYES_LEFT, 50.0f, &top, &bottom));
    CHECK_NEAR(top, 212.0f, 0.001f);
    /* The lower half of the eye is untouched, and an arch never uncovers what a flat lid hid. */
    CHECK_NEAR(bottom, 246.0f, 0.01f);
    eyes_shape_t flat = open_eye();
    flat.lid_top = 0.5f;
    CHECK(lit_area(&eye, EYES_LEFT) < lit_area(&flat, EYES_LEFT));
}

static void an_arched_lid_tilts_like_a_flat_one(void)
{
    eyes_shape_t eye = open_eye();
    eye.lid_top = 0.2f;
    eye.lid_top_tilt = 0.3f;
    eyes_shape_t arched = eye;
    arched.lid_top_arch = 10.0f;
    float top;
    float arched_top;
    float bottom;
    /* The arch adds its drop to the tilted edge: nothing in the middle, all of it at the ends. */
    CHECK(column(&eye, EYES_LEFT, 100.0f, &top, &bottom));
    CHECK(column(&arched, EYES_LEFT, 100.0f, &arched_top, &bottom));
    CHECK_NEAR(arched_top, top, 0.001f);
    CHECK(column(&eye, EYES_LEFT, 140.0f, &top, &bottom));
    CHECK(column(&arched, EYES_LEFT, 140.0f, &arched_top, &bottom));
    CHECK_NEAR(arched_top - top, 10.0f * 0.8f * 0.8f, 0.001f);
}

static void radius_is_clamped_to_the_smaller_half_size(void)
{
    eyes_shape_t eye = open_eye();
    eye.hw = 30.0f;
    eye.radius = 999.0f;
    float top;
    float bottom;
    CHECK(column(&eye, EYES_LEFT, 100.0f, &top, &bottom));
    CHECK_NEAR(bottom - top, 140.0f, 0.001f);
    CHECK(column(&eye, EYES_LEFT, 70.5f, &top, &bottom));
    CHECK(isfinite(top) && isfinite(bottom) && bottom > top);
}

static void an_eye_without_size_has_no_column(void)
{
    eyes_shape_t eye = open_eye();
    float top;
    float bottom;
    eye.hw = 0.0f;
    CHECK(!column(&eye, EYES_LEFT, 100.0f, &top, &bottom));
    eye = open_eye();
    eye.hh = 0.0f;
    CHECK(!column(&eye, EYES_LEFT, 100.0f, &top, &bottom));
}

int main(void)
{
    RUN(open_eye_spans_its_full_height_in_the_middle);
    RUN(open_eye_is_symmetric);
    RUN(corner_columns_follow_the_corner_radius);
    RUN(columns_outside_the_eye_are_empty);
    RUN(closed_upper_lid_hides_everything);
    RUN(half_closed_upper_lid_hides_the_top_half);
    RUN(tilted_upper_lid_is_lower_on_the_nose_side);
    RUN(negative_tilt_lowers_the_temple_side);
    RUN(a_tilted_lid_fully_closed_hides_everything);
    RUN(a_tilted_lid_closes_without_a_jump);
    RUN(a_flat_lower_lid_hides_the_bottom);
    RUN(a_curved_lower_lid_is_an_arch_down_to_the_eye_s_bottom);
    RUN(an_arch_narrower_than_the_eye_leaves_its_lower_corners);
    RUN(a_lower_lid_curved_the_other_way_rises_towards_the_corners);
    RUN(a_bent_eye_moves_its_middle_and_keeps_its_ends);
    RUN(the_lids_follow_a_bent_eye);
    RUN(an_arched_upper_lid_is_lower_at_its_ends);
    RUN(an_arched_lid_tilts_like_a_flat_one);
    RUN(radius_is_clamped_to_the_smaller_half_size);
    RUN(an_eye_without_size_has_no_column);
    return test_summary("test_shape");
}

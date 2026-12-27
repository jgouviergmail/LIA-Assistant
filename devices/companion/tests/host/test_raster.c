/* sources: components/eyes_core/src */
/* Drawing a pose: the right amount of light, soft edges of the asked width, bands that match
 * the whole frame, and the property the display relies on - every pixel that changes lies in a
 * dirty rectangle. */
#include "eyes/eyes_raster.h"

#include <stdlib.h>
#include <string.h>

#include "eyes/eyes_shape.h"
#include "test.h"

#define SCREEN_W 368
#define SCREEN_H 448
#define PI 3.14159265f

static uint8_t s_frame_a[SCREEN_W * SCREEN_H];
static uint8_t s_frame_b[SCREEN_W * SCREEN_H];
static eyes_frame_t s_frame;

static const eyes_rect_t k_screen = {.x = 0, .y = 0, .w = SCREEN_W, .h = SCREEN_H};

static eyes_shape_t eye_at(float cx, float cy)
{
    return (eyes_shape_t){.cx = cx, .cy = cy, .hw = 50.0f, .hh = 70.0f, .radius = 24.0f};
}

/* Two open eyes side by side, crisp; the right one can be removed by a zero size. */
static eyes_pose_t two_eyes(void)
{
    eyes_pose_t pose = {.softness = 1.0f};
    pose.eye[EYES_LEFT] = eye_at(110.0f, 224.0f);
    pose.eye[EYES_RIGHT] = eye_at(258.0f, 224.0f);
    return pose;
}

static void render(const eyes_pose_t *pose, uint8_t *frame)
{
    memset(frame, 0xAA, SCREEN_W * SCREEN_H); /* the renderer must overwrite every pixel */
    eyes_frame_build(pose, &s_frame);
    eyes_raster_band(&s_frame, &k_screen, frame, SCREEN_W);
}

static uint8_t at(const uint8_t *frame, int x, int y)
{
    return frame[y * SCREEN_W + x];
}

static float lit_area(const uint8_t *frame)
{
    float sum = 0.0f;
    for (int i = 0; i < SCREEN_W * SCREEN_H; i++) {
        sum += (float)frame[i];
    }
    return sum / 255.0f;
}

static void the_light_drawn_is_the_area_of_the_eye(void)
{
    eyes_pose_t pose = two_eyes();
    pose.eye[EYES_LEFT] = eye_at(110.3f, 224.7f); /* off the pixel grid on purpose */
    pose.eye[EYES_RIGHT].hw = 0.0f;
    const float area = 4.0f * 50.0f * 70.0f - (4.0f - PI) * 24.0f * 24.0f;
    render(&pose, s_frame_a);
    CHECK_NEAR(lit_area(s_frame_a), area, area * 0.01f);
    /* A soft edge spreads the light across the outline; it neither adds nor removes any. */
    pose.softness = 4.0f;
    render(&pose, s_frame_a);
    CHECK_NEAR(lit_area(s_frame_a), area, area * 0.01f);
}

static void inside_is_lit_and_outside_is_black(void)
{
    const eyes_pose_t pose = two_eyes();
    render(&pose, s_frame_a);
    CHECK(at(s_frame_a, 110, 224) == 255); /* centre of the left eye */
    CHECK(at(s_frame_a, 258, 224) == 255); /* centre of the right eye */
    CHECK(at(s_frame_a, 184, 224) == 0);   /* between the eyes */
    CHECK(s_frame_a[0] == 0);
    CHECK(s_frame_a[SCREEN_W * SCREEN_H - 1] == 0);
}

static void a_crisp_edge_half_way_through_a_pixel_is_half_lit(void)
{
    eyes_pose_t pose = two_eyes();
    pose.eye[EYES_LEFT] = eye_at(110.5f, 224.5f); /* left edge at x = 60.5, top at y = 154.5 */
    render(&pose, s_frame_a);
    CHECK_NEAR(at(s_frame_a, 60, 224), 128.0f, 4.0f);
    CHECK(at(s_frame_a, 59, 224) == 0);
    CHECK(at(s_frame_a, 61, 224) == 255);
    CHECK_NEAR(at(s_frame_a, 110, 154), 128.0f, 4.0f);
    CHECK(at(s_frame_a, 110, 153) == 0);
    CHECK(at(s_frame_a, 110, 155) == 255);
}

static void a_soft_edge_fades_over_its_width_on_every_side(void)
{
    eyes_pose_t pose = two_eyes();
    pose.softness = 4.0f;
    pose.eye[EYES_LEFT] = eye_at(110.5f, 224.5f); /* edges at x = 60.5 / 160.5, y = 154.5 / 294.5 */
    render(&pose, s_frame_a);
    /* Across each edge, pixel centre by pixel centre: dark two pixels outside, lit two pixels
     * inside, half on the edge itself, and in between the gentle start and end of a blur, not
     * the straight ramp of a ruler (which would give a quarter and three quarters). */
    const int expected[5] = {0, 40, 128, 215, 255};
    for (int i = 0; i < 5; i++) {
        const int offset = i - 2;
        CHECK_NEAR(at(s_frame_a, 60 + offset, 224), (float)expected[i], 6.0f);  /* left */
        CHECK_NEAR(at(s_frame_a, 160 - offset, 224), (float)expected[i], 6.0f); /* right */
        CHECK_NEAR(at(s_frame_a, 110, 154 + offset), (float)expected[i], 6.0f); /* top */
        CHECK_NEAR(at(s_frame_a, 110, 294 - offset), (float)expected[i], 6.0f); /* bottom */
    }
    /* Along the rounded corner the fade is as wide: on the diagonal of the corner's circle,
     * the edge is at 24 px from the centre (84.5, 178.5); light falls from full to none between
     * 22 and 26 px. */
    const float centre_x = 84.5f;
    const float centre_y = 178.5f;
    const float diagonal = 0.70710678f;
    for (float distance = 19.0f; distance <= 29.0f; distance += 1.0f) {
        const int x = (int)(centre_x - distance * diagonal);
        const int y = (int)(centre_y - distance * diagonal);
        const float dx = (float)x + 0.5f - centre_x;
        const float dy = (float)y + 0.5f - centre_y;
        const float from_edge = 24.0f - sqrtf(dx * dx + dy * dy); /* positive inside */
        float across = 0.5f + from_edge / 4.0f;
        across = across < 0.0f ? 0.0f : (across > 1.0f ? 1.0f : across);
        const float expected_value = 255.0f * across * across * (3.0f - 2.0f * across);
        CHECK_NEAR(at(s_frame_a, x, y), expected_value, 40.0f);
    }
}

/* Distance from a place to the outline of a rounded rectangle, positive inside. */
static float inside_by(float x, float y, const eyes_shape_t *eye)
{
    const float qx = fabsf(x - eye->cx) - (eye->hw - eye->radius);
    const float qy = fabsf(y - eye->cy) - (eye->hh - eye->radius);
    const float ax = qx > 0.0f ? qx : 0.0f;
    const float ay = qy > 0.0f ? qy : 0.0f;
    const float deeper = qx > qy ? qx : qy;
    return eye->radius - sqrtf(ax * ax + ay * ay) - (deeper < 0.0f ? deeper : 0.0f);
}

static void a_soft_edge_is_as_soft_all_around_an_eye(void)
{
    /* The edge of a blur only depends on how far a place is from the outline: along the sides,
     * along the corners, and where a side becomes a corner. */
    const float radii[3] = {27.0f, 48.0f, 12.0f};
    for (int r = 0; r < 3; r++) {
        eyes_pose_t pose = {.softness = 4.5f};
        pose.eye[EYES_LEFT] = eye_at(110.25f, 224.0f);
        pose.eye[EYES_LEFT].radius = radii[r];
        render(&pose, s_frame_a);
        const eyes_shape_t *eye = &pose.eye[EYES_LEFT];
        int worst = 0;
        int worst_x = 0;
        int worst_y = 0;
        for (int y = 140; y < 310; y++) {
            for (int x = 50; x < 172; x++) {
                const float d = inside_by((float)x + 0.5f, (float)y + 0.5f, eye);
                float t = d / pose.softness + 0.5f;
                t = t < 0.0f ? 0.0f : (t > 1.0f ? 1.0f : t);
                const int ideal = (int)(255.0f * t * t * (3.0f - 2.0f * t) + 0.5f);
                const int off = at(s_frame_a, x, y) - ideal;
                const int size = off < 0 ? -off : off;
                if (size > worst) {
                    worst = size;
                    worst_x = x;
                    worst_y = y;
                }
            }
        }
        printf("     corners of %.0f px: at most %d levels from an even edge, at (%d, %d)\n",
               (double)radii[r], worst, worst_x, worst_y);
        /* A blur done along the columns then across them is not quite round: across a corner,
         * its edge differs from a perfectly round blur by some 15 levels at most. */
        CHECK(worst <= 20);
    }
}

static void the_inside_of_an_eye_is_white_whatever_the_softness(void)
{
    /* However soft the edges, the blur's weights add up to one exactly: inside, full white. */
    int grey = 0;
    for (float softness = 1.0f; softness <= 12.0f; softness += 0.25f) {
        eyes_pose_t pose = two_eyes();
        pose.softness = softness;
        render(&pose, s_frame_a);
        grey += at(s_frame_a, 110, 224) != 255 || at(s_frame_a, 258, 224) != 255 ? 1 : 0;
        grey += at(s_frame_a, 110, 180) != 255 || at(s_frame_a, 80, 224) != 255 ? 1 : 0;
    }
    CHECK(grey == 0);
}

static void a_soft_edge_never_brightens_outwards(void)
{
    /* From the middle of an eye to the dark, on every side and along a corner: the light only
     * goes down. A bump would be seen as a line around the eye. */
    eyes_pose_t pose = two_eyes();
    pose.softness = 5.0f;
    pose.eye[EYES_LEFT] = eye_at(110.3f, 224.6f);
    pose.eye[EYES_LEFT].lid_top = 0.3f;
    pose.eye[EYES_LEFT].lid_top_arch = 10.0f;
    pose.eye[EYES_LEFT].lid_bottom = 0.3f;
    pose.eye[EYES_LEFT].lid_bottom_curve = 1.0f;
    pose.eye[EYES_LEFT].fillet = 9.0f;
    render(&pose, s_frame_a);
    const int directions[8][2] = {{1, 0}, {-1, 0}, {0, 1}, {0, -1}, {1, 1}, {-1, 1}, {1, -1}, {-1, -1}};
    int bumps = 0;
    for (int d = 0; d < 8; d++) {
        int previous = 255;
        for (int step = 0; step < 90; step++) {
            const int value = at(s_frame_a, 110 + directions[d][0] * step, 216 + directions[d][1] * step);
            bumps += value > previous + 2 ? 1 : 0;
            previous = value;
        }
    }
    CHECK(at(s_frame_a, 110, 216) == 255);
    CHECK(bumps == 0);
}

static void a_line_thinner_than_its_soft_edge_keeps_its_light(void)
{
    /* A closed eye is a thin line; softened, it is dimmer and wider but sends the same light. */
    eyes_pose_t pose = two_eyes();
    pose.eye[EYES_RIGHT].hw = 0.0f;
    pose.eye[EYES_LEFT].hh = 2.0f;
    pose.eye[EYES_LEFT].radius = 2.0f;
    render(&pose, s_frame_a);
    const float crisp = lit_area(s_frame_a);
    pose.softness = 5.0f;
    render(&pose, s_frame_a);
    CHECK_NEAR(lit_area(s_frame_a), crisp, crisp * 0.03f);
    CHECK(at(s_frame_a, 110, 224) < 255);
    CHECK(at(s_frame_a, 110, 224) > 150);
}

static void a_band_equals_the_same_region_of_the_whole_frame(void)
{
    eyes_pose_t pose = two_eyes();
    pose.softness = 3.0f;
    pose.eye[EYES_LEFT].lid_bottom = 0.4f;
    pose.eye[EYES_LEFT].lid_bottom_curve = 1.0f;
    pose.eye[EYES_LEFT].fillet = 8.0f;
    render(&pose, s_frame_a);
    const eyes_rect_t bands[3] = {{40, 150, 120, 16}, {56, 262, 100, 48}, {0, 0, 368, 448}};
    static uint8_t strip[SCREEN_W * SCREEN_H];
    int differences = 0;
    for (int b = 0; b < 3; b++) {
        const eyes_rect_t band = bands[b];
        memset(strip, 0xAA, sizeof(strip));
        eyes_raster_band(&s_frame, &band, strip, band.w);
        for (int row = 0; row < band.h; row++) {
            for (int col = 0; col < band.w; col++) {
                if (strip[row * band.w + col] != at(s_frame_a, band.x + col, band.y + row)) {
                    differences++;
                }
            }
        }
    }
    CHECK(differences == 0);
}

static void two_eyes_on_the_same_place_are_one_eye(void)
{
    /* A cyclops, a periscope: the eyes come together into one. Its edge is an eye's, as soft: the
     * lights of the two do not add up. */
    eyes_pose_t one = two_eyes();
    one.softness = 4.5f;
    one.eye[EYES_LEFT].lid_top = 0.2f; /* flat rows, soft rows, a slope: every way to draw one */
    one.eye[EYES_LEFT].lid_top_tilt = 0.1f;
    eyes_pose_t both = one;
    one.eye[EYES_RIGHT].hw = 0.0f;
    both.eye[EYES_RIGHT] = both.eye[EYES_LEFT];
    both.eye[EYES_RIGHT].lid_top_tilt = -0.1f; /* a tilt is towards the nose: the same slope */
    render(&one, s_frame_a);
    render(&both, s_frame_b);
    CHECK(at(s_frame_b, 110, 224) == 255);
    int apart = 0;
    for (int i = 0; i < SCREEN_W * SCREEN_H; i++) {
        apart += s_frame_a[i] != s_frame_b[i] ? 1 : 0;
    }
    CHECK(apart == 0);
}

static void identical_poses_need_no_update(void)
{
    const eyes_pose_t pose = two_eyes();
    eyes_rect_t rects[EYES_MAX_DIRTY_RECTS];
    CHECK(eyes_pose_dirty_rects(&pose, &pose, SCREEN_W, SCREEN_H, rects) == 0);
}

static void one_moving_eye_dirties_one_rectangle(void)
{
    const eyes_pose_t before = two_eyes();
    eyes_pose_t after = two_eyes();
    after.eye[EYES_RIGHT].cy += 4.0f;
    eyes_rect_t rects[EYES_MAX_DIRTY_RECTS];
    CHECK(eyes_pose_dirty_rects(&before, &after, SCREEN_W, SCREEN_H, rects) == 1);
    CHECK(rects[0].x >= 200); /* the left eye is not touched */
}

static void a_change_of_softness_redraws_both_eyes(void)
{
    const eyes_pose_t before = two_eyes();
    eyes_pose_t after = two_eyes();
    after.softness = 3.0f;
    eyes_rect_t rects[EYES_MAX_DIRTY_RECTS];
    CHECK(eyes_pose_dirty_rects(&before, &after, SCREEN_W, SCREEN_H, rects) == 2);
}

static void a_lid_that_changes_its_arch_redraws_its_eye(void)
{
    eyes_pose_t before = two_eyes();
    before.eye[EYES_LEFT].lid_top = 0.4f;
    eyes_pose_t after = before;
    after.eye[EYES_LEFT].lid_top_arch = 6.0f;
    eyes_rect_t rects[EYES_MAX_DIRTY_RECTS];
    CHECK(eyes_pose_dirty_rects(&before, &after, SCREEN_W, SCREEN_H, rects) == 1);
    CHECK(rects[0].x < 200);
}

static void quantize_snaps_positions_and_sizes_to_the_grid(void)
{
    eyes_pose_t pose = two_eyes();
    pose.eye[EYES_LEFT].cx = 100.13f;
    pose.eye[EYES_LEFT].hw = 49.9f;
    pose.eye[EYES_LEFT].bend = 3.9f;
    pose.eye[EYES_LEFT].lid_top_arch = 7.6f;
    eyes_pose_quantize(&pose, 0.25f);
    CHECK_NEAR(pose.eye[EYES_LEFT].cx, 100.25f, 0.0001f);
    CHECK_NEAR(pose.eye[EYES_LEFT].hw, 50.0f, 0.0001f);
    CHECK_NEAR(pose.eye[EYES_LEFT].bend, 4.0f, 0.0001f);
    CHECK_NEAR(pose.eye[EYES_LEFT].lid_top_arch, 7.5f, 0.0001f);
}

/* xorshift32: the test must be reproducible. */
static uint32_t s_rng = 0x1234ABCDu;

static float random_between(float low, float high)
{
    s_rng ^= s_rng << 13;
    s_rng ^= s_rng >> 17;
    s_rng ^= s_rng << 5;
    return low + (high - low) * ((float)(s_rng >> 8) / 16777216.0f);
}

/* Any eye a director could ask for, and some it should not: off screen, closed, degenerate. */
static eyes_shape_t random_eye(void)
{
    eyes_shape_t eye = {
        .cx = random_between(-40.0f, SCREEN_W + 40.0f),
        .cy = random_between(-40.0f, SCREEN_H + 40.0f),
        .hw = random_between(0.0f, 90.0f),
        .hh = random_between(0.0f, 110.0f),
        .radius = random_between(0.0f, 60.0f),
        .lid_top = random_between(-0.1f, 1.1f),
        .lid_top_tilt = random_between(-0.6f, 0.6f),
        .lid_top_arch = random_between(0.0f, 16.0f),
        .lid_bottom = random_between(-0.1f, 1.1f),
        .lid_bottom_curve = random_between(0.0f, 2.0f),
        .bend = random_between(-20.0f, 20.0f),
        .fillet = random_between(0.0f, 14.0f),
    };
    return eye;
}

/*
 * The same drawing written to be read, not to be fast: floats, one pixel at a time. It is the
 * definition: the eye's shape, blurred. Down a column of pixels, the light is the span between
 * the outline's two edges, each edge softened by the blur's own curve; across columns, it is a
 * weighted average of the neighbouring columns, the weights those of the same blur. The renderer
 * is an optimisation of this for a processor without a double-precision unit, fed 60 times a
 * second, and must draw the same thing.
 */
static float ease(float share)
{
    const float t = share < 0.0f ? 0.0f : (share > 1.0f ? 1.0f : share);
    return t * t * (3.0f - 2.0f * t);
}

/* The light of the column of pixels `px` at the height `y`: its part inside the eye, times the
 * softened span at the middle of that part, read from the shape less what rounding took off. */
static float column_light(const eyes_shape_t *shape, eyes_side_t side,
                          const eyes_outline_t *outline, float softness, int px, float y)
{
    const float from = (float)px > outline->x_from ? (float)px : outline->x_from;
    const float to = (float)px + 1.0f < outline->x_to ? (float)px + 1.0f : outline->x_to;
    if (!(to > from)) {
        return 0.0f;
    }
    float share = to - from;
    float at = (0.5f * (from + to) - outline->x_first) / outline->step;
    at = at < 0.0f ? 0.0f : at;
    int i = (int)at;
    i = i > outline->count - 2 ? outline->count - 2 : i;
    float along = at - (float)i;
    along = along > 1.0f ? 1.0f : along;
    const bool here = outline->bottom[i] >= outline->top[i];
    const bool next = outline->bottom[i + 1] >= outline->top[i + 1];
    float top;
    float bottom;
    if (here && next) {
        float plain_top;
        float plain_bottom;
        if (!eyes_shape_column(shape, side, 0.5f * (from + to), &plain_top, &plain_bottom)) {
            return 0.0f;
        }
        top = plain_top + outline->trim_top[i] +
              (outline->trim_top[i + 1] - outline->trim_top[i]) * along;
        bottom = plain_bottom - outline->trim_bottom[i] -
                 (outline->trim_bottom[i + 1] - outline->trim_bottom[i]) * along;
        if (!(bottom > top)) {
            return 0.0f;
        }
    } else if (here || next) {
        /* The light ends between two points: the lit one, fading towards the other. */
        const int lit = here ? i : i + 1;
        top = outline->top[lit];
        bottom = outline->bottom[lit];
        share *= here ? 1.0f - along : along;
    } else {
        return 0.0f;
    }
    const float lit = ease((y - top) / softness + 0.5f) + ease((bottom - y) / softness + 0.5f) - 1.0f;
    return lit > 0.0f ? share * lit : 0.0f;
}

static int reference_pixel(const eyes_pose_t *pose, const eyes_outline_t outlines[EYES_COUNT],
                           int px, int py)
{
    const float softness = pose->softness;
    const int reach = (int)ceilf(0.5f * softness + 0.5f) - 1;
    int value = 0;
    for (int side = 0; side < EYES_COUNT; side++) {
        if (outlines[side].count < 2) {
            continue;
        }
        float light = 0.0f;
        for (int j = -reach; j <= reach; j++) {
            const float weight = ease(((float)j + 0.5f) / softness + 0.5f) -
                                 ease(((float)j - 0.5f) / softness + 0.5f);
            light += weight * column_light(&pose->eye[side], (eyes_side_t)side, &outlines[side],
                                           softness, px + j, (float)py + 0.5f);
        }
        const int lit = (int)(light * 255.0f + 0.5f);
        value = lit > value ? lit : value; /* where the two meet, the more lit of them */
    }
    return value > 255 ? 255 : value;
}

static void the_fast_drawing_matches_its_definition(void)
{
    int worst = 0;
    long far_off = 0;
    long compared = 0;
    for (int iteration = 0; iteration < 120; iteration++) {
        eyes_pose_t pose = {.softness = random_between(1.0f, 8.0f)};
        pose.eye[EYES_LEFT] = random_eye();
        pose.eye[EYES_RIGHT] = random_eye();
        if (iteration % 3 == 0) {
            /* The eyes a face shows: open, at their places, at sizes it uses. */
            pose.eye[EYES_LEFT] = eye_at(106.0f + random_between(-8.0f, 8.0f), 212.0f);
            pose.eye[EYES_RIGHT] = eye_at(262.0f + random_between(-8.0f, 8.0f), 212.0f);
            pose.eye[EYES_LEFT].lid_top = random_between(0.0f, 0.5f);
            pose.eye[EYES_LEFT].lid_top_arch = random_between(0.0f, 12.0f);
            pose.eye[EYES_RIGHT].lid_bottom = random_between(0.0f, 0.5f);
            pose.eye[EYES_RIGHT].lid_bottom_curve = random_between(0.0f, 1.0f);
        }
        eyes_pose_quantize(&pose, 0.25f);
        render(&pose, s_frame_a);
        static eyes_outline_t outlines[EYES_COUNT];
        for (int side = 0; side < EYES_COUNT; side++) {
            eyes_outline_build(&pose.eye[side], (eyes_side_t)side, &outlines[side]);
        }
        for (int y = 0; y < SCREEN_H; y++) {
            for (int x = 0; x < SCREEN_W; x++) {
                const int drawn = at(s_frame_a, x, y);
                const int defined = reference_pixel(&pose, outlines, x, y);
                const int off = drawn > defined ? drawn - defined : defined - drawn;
                worst = off > worst ? off : worst;
                far_off += off > 3 ? 1 : 0;
                compared += drawn > 0 ? 1 : 0;
            }
        }
    }
    printf("     the fast drawing is at most %d levels of 255 away from its definition\n", worst);
    CHECK(far_off == 0);
    CHECK(compared > 1000000);
}

/* A column whose soft rows are its neighbour's (a straight edge, a lid cut flat) is drawn from
 * what the neighbour kept, not worked out again: the same column. Drawn one column of pixels at
 * a time, no column has a neighbour to draw from, and the picture is the same, pixel for pixel. */
static void a_column_drawn_from_its_neighbour_is_the_same_column(void)
{
    long alike = 0;
    long differing = 0;
    for (int iteration = 0; iteration < 90; iteration++) {
        eyes_pose_t pose = {.softness = iteration % 4 == 3 ? random_between(1.0f, 9.0f) : 4.5f};
        pose.eye[EYES_LEFT] = eye_at(106.0f + random_between(-8.0f, 8.0f), 212.3f);
        pose.eye[EYES_RIGHT] = eye_at(262.0f + random_between(-8.0f, 8.0f), 211.6f);
        switch (iteration % 3) {
        case 0: /* lids cut flat: every column under them is its neighbour */
            pose.eye[EYES_LEFT].lid_top = random_between(0.1f, 0.8f);
            pose.eye[EYES_RIGHT].lid_bottom = random_between(0.1f, 0.5f);
            break;
        case 1: /* square corners, slanted and arched lids, a bend: few are */
            pose.eye[EYES_LEFT].radius = random_between(0.0f, 8.0f);
            pose.eye[EYES_LEFT].lid_top = random_between(0.0f, 0.5f);
            pose.eye[EYES_LEFT].lid_top_tilt = random_between(-0.4f, 0.4f);
            pose.eye[EYES_RIGHT].bend = random_between(-14.0f, 14.0f);
            pose.eye[EYES_RIGHT].lid_top_arch = random_between(0.0f, 12.0f);
            break;
        default: /* any eye */
            pose.eye[EYES_LEFT] = random_eye();
            pose.eye[EYES_RIGHT] = random_eye();
            break;
        }
        eyes_pose_quantize(&pose, 0.25f);
        render(&pose, s_frame_a);
        memset(s_frame_b, 0xAA, sizeof(s_frame_b));
        for (int x = 0; x < SCREEN_W; x++) {
            const eyes_rect_t column = {.x = (int16_t)x, .y = 0, .w = 1, .h = SCREEN_H};
            eyes_raster_band(&s_frame, &column, s_frame_b + x, SCREEN_W);
        }
        differing += memcmp(s_frame_a, s_frame_b, sizeof(s_frame_a)) != 0 ? 1 : 0;
        for (int side = 0; side < EYES_COUNT; side++) {
            const eyes_drawing_t *eye = &s_frame.eye[side];
            for (int k = 0; k < eye->cells + 2 * eye->reach; k++) {
                alike += eye->column[k].alike != 0 ? 1 : 0;
            }
        }
    }
    printf("     %ld columns drawn from their neighbour\n", alike);
    CHECK(differing == 0);
    CHECK(alike > 2000);
}

static bool inside_any(const eyes_rect_t *rects, int count, int x, int y);

static void eyes_that_leave_the_screen_are_drawn_as_far_as_it_goes(void)
{
    /* A scene may take the eyes off the screen: under it, or out by a side, from wholly on it to
     * far gone. At every place on the way the drawing is its definition on what the screen
     * holds, what changed lies in rectangles inside the screen, and eyes gone from it light
     * nothing and ask for nothing. */
    const float ways[3][2] = {{0.0f, 1.0f}, {1.0f, 0.0f}, {-1.0f, 0.0f}}; /* down, right, left */
    long far_off = 0;
    long escaped = 0;
    int outside_screen = 0;
    int lit_when_gone = 0;
    int asked_when_gone = 0;
    int gone = 0;
    for (int way = 0; way < 3; way++) {
        eyes_pose_t before = two_eyes();
        before.softness = 4.5f; /* the device's soft edge */
        eyes_pose_quantize(&before, 0.25f);
        render(&before, s_frame_b);
        for (int step = 1; step <= 26; step++) {
            eyes_pose_t pose = two_eyes();
            pose.softness = 4.5f;
            const float far = 23.0f * (float)step + 0.25f * (float)(step % 4);
            for (int side = 0; side < EYES_COUNT; side++) {
                pose.eye[side].cx += ways[way][0] * far;
                pose.eye[side].cy += ways[way][1] * far;
                pose.eye[side].bend = step % 2 == 0 ? -9.0f : 6.0f;
            }
            eyes_pose_quantize(&pose, 0.25f);
            render(&pose, s_frame_a);
            static eyes_outline_t outlines[EYES_COUNT];
            for (int side = 0; side < EYES_COUNT; side++) {
                eyes_outline_build(&pose.eye[side], (eyes_side_t)side, &outlines[side]);
            }
            eyes_rect_t rects[EYES_MAX_DIRTY_RECTS];
            const int count = eyes_pose_dirty_rects(&before, &pose, SCREEN_W, SCREEN_H, rects);
            for (int i = 0; i < count; i++) {
                const eyes_rect_t r = rects[i];
                outside_screen += r.x < 0 || r.y < 0 || r.x + r.w > SCREEN_W ||
                                          r.y + r.h > SCREEN_H || r.w <= 0 || r.h <= 0
                                      ? 1
                                      : 0;
            }
            long lit = 0;
            long lit_before = 0;
            for (int y = 0; y < SCREEN_H; y++) {
                for (int x = 0; x < SCREEN_W; x++) {
                    const int drawn = at(s_frame_a, x, y);
                    const int defined = reference_pixel(&pose, outlines, x, y);
                    far_off += abs(drawn - defined) > 3 ? 1 : 0;
                    lit += drawn > 0 ? 1 : 0;
                    lit_before += at(s_frame_b, x, y) > 0 ? 1 : 0;
                    if (drawn != at(s_frame_b, x, y)) {
                        escaped += inside_any(rects, count, x, y) ? 0 : 1;
                    }
                }
            }
            if (far > 420.0f) {
                gone++;
                lit_when_gone += lit > 0 ? 1 : 0;
                asked_when_gone += lit_before == 0 && count > 0 ? 1 : 0;
            }
            before = pose;
            memcpy(s_frame_b, s_frame_a, sizeof(s_frame_b));
        }
    }
    CHECK(far_off == 0);
    CHECK(escaped == 0);
    CHECK(outside_screen == 0);
    CHECK(gone >= 20);
    CHECK(lit_when_gone == 0);
    CHECK(asked_when_gone == 0);
}

static bool inside_any(const eyes_rect_t *rects, int count, int x, int y)
{
    for (int i = 0; i < count; i++) {
        if (x >= rects[i].x && x < rects[i].x + rects[i].w && y >= rects[i].y &&
            y < rects[i].y + rects[i].h) {
            return true;
        }
    }
    return false;
}

static void every_changed_pixel_lies_in_an_even_rectangle_inside_the_screen(void)
{
    int misaligned = 0;
    int outside_screen = 0;
    int escaped_pixels = 0;
    long changed_pixels = 0;
    for (int iteration = 0; iteration < 1500; iteration++) {
        eyes_pose_t before = {.softness = random_between(1.0f, 5.0f)};
        eyes_pose_t after;
        before.eye[EYES_LEFT] = random_eye();
        before.eye[EYES_RIGHT] = random_eye();
        after = before;
        /* Change one eye, the other, both, or the softness alone. */
        const int which = iteration % 4;
        if (which == 0 || which == 2) {
            after.eye[EYES_LEFT] = random_eye();
        }
        if (which == 1 || which == 2) {
            after.eye[EYES_RIGHT] = random_eye();
        }
        if (which == 3) {
            after.softness = random_between(1.0f, 5.0f);
        }
        eyes_pose_quantize(&before, 0.25f);
        eyes_pose_quantize(&after, 0.25f);
        render(&before, s_frame_a);
        render(&after, s_frame_b);
        eyes_rect_t rects[EYES_MAX_DIRTY_RECTS];
        const int count = eyes_pose_dirty_rects(&before, &after, SCREEN_W, SCREEN_H, rects);
        for (int i = 0; i < count; i++) {
            const eyes_rect_t r = rects[i];
            if ((r.x % 2) != 0 || (r.y % 2) != 0 || (r.w % 2) != 0 || (r.h % 2) != 0 ||
                r.w <= 0 || r.h <= 0) {
                misaligned++;
            }
            if (r.x < 0 || r.y < 0 || r.x + r.w > SCREEN_W || r.y + r.h > SCREEN_H) {
                outside_screen++;
            }
        }
        for (int y = 0; y < SCREEN_H; y++) {
            for (int x = 0; x < SCREEN_W; x++) {
                if (at(s_frame_a, x, y) != at(s_frame_b, x, y)) {
                    changed_pixels++;
                    escaped_pixels += inside_any(rects, count, x, y) ? 0 : 1;
                }
            }
        }
    }
    CHECK(misaligned == 0);
    CHECK(outside_screen == 0);
    CHECK(escaped_pixels == 0);
    CHECK(changed_pixels > 1000000);
}

/* --- How far the screen is from a pose (what the display holds a small change back on) ------ */

static void two_identical_poses_are_no_change(void)
{
    const eyes_pose_t pose = two_eyes();
    CHECK(eyes_pose_change_px(&pose, &pose) == 0.0f);
}

static void a_move_of_an_edge_is_its_distance(void)
{
    const eyes_pose_t before = two_eyes();
    eyes_pose_t after = before;
    after.eye[EYES_LEFT].cx += 3.0f;
    CHECK_NEAR(eyes_pose_change_px(&before, &after), 3.0f, 0.3f);
    after = before;
    after.eye[EYES_RIGHT].cy -= 2.5f;
    CHECK_NEAR(eyes_pose_change_px(&before, &after), 2.5f, 0.3f);
    after = before;
    after.eye[EYES_LEFT].hw += 2.0f;
    CHECK_NEAR(eyes_pose_change_px(&before, &after), 2.0f, 0.3f);
    after = before;
    after.eye[EYES_LEFT].hh += 4.0f;
    CHECK_NEAR(eyes_pose_change_px(&before, &after), 4.0f, 0.3f);
    /* A lid a tenth of the way down an eye 140 px tall; a cheek twice as far up. */
    after = before;
    after.eye[EYES_RIGHT].lid_top = 0.1f;
    CHECK_NEAR(eyes_pose_change_px(&before, &after), 14.0f, 0.3f);
    after = before;
    after.eye[EYES_RIGHT].lid_bottom = 0.2f;
    CHECK_NEAR(eyes_pose_change_px(&before, &after), 28.0f, 0.3f);
    after = before;
    after.eye[EYES_LEFT].bend = 6.0f;
    CHECK_NEAR(eyes_pose_change_px(&before, &after), 6.0f, 0.3f);
    /* The same either way round. */
    CHECK_NEAR(eyes_pose_change_px(&after, &before), 6.0f, 0.3f);
}

static void an_eye_that_appears_is_a_whole_change(void)
{
    eyes_pose_t without = two_eyes();
    without.eye[EYES_RIGHT].hw = 0.0f;
    const eyes_pose_t with = two_eyes();
    CHECK(eyes_pose_change_px(&without, &with) >= 100.0f); /* its width, at least */
    CHECK(eyes_pose_change_px(&with, &without) >= 100.0f);
}

static void a_softer_edge_is_a_change_of_half_its_softening(void)
{
    /* The edge spreads half its softness on each side of the outline: softened by three pixels,
     * its light reaches a pixel and a half further, a change one can see and that does not wait. */
    const eyes_pose_t before = two_eyes();
    eyes_pose_t after = before;
    after.softness = before.softness + 3.0f;
    CHECK_NEAR(eyes_pose_change_px(&before, &after), 1.5f, 0.01f);
    CHECK_NEAR(eyes_pose_change_px(&after, &before), 1.5f, 0.01f);
}

static void any_difference_is_a_change(void)
{
    /* What the comparison does not measure is still a change: zero is for two poses that are
     * drawn alike, and only for them. */
    const eyes_pose_t before = two_eyes();
    eyes_pose_t after = before;
    after.softness = 1.25f;
    CHECK(eyes_pose_change_px(&before, &after) > 0.0f);
    after = before;
    after.eye[EYES_LEFT].fillet = 4.0f;
    CHECK(eyes_pose_change_px(&before, &after) > 0.0f);
    after = before;
    after.eye[EYES_LEFT].radius = 24.25f;
    CHECK(eyes_pose_change_px(&before, &after) > 0.0f);
    after = before;
    after.eye[EYES_RIGHT].lid_top_tilt = 0.25f;
    CHECK(eyes_pose_change_px(&before, &after) > 0.0f);
}

/* An eye of the face's register (a rectangle cut straight by its lids, open by two fifths at
 * least where a slanted lid is lowest: expr_table.c), with a bend, as the device rounds it. */
static eyes_shape_t shown_eye(float cx)
{
    eyes_shape_t eye = eye_at(cx + random_between(-8.0f, 8.0f), 212.0f + random_between(-30.0f, 30.0f));
    eye.hw = random_between(30.0f, 60.0f);
    eye.hh = random_between(30.0f, 80.0f);
    eye.radius = random_between(0.4f, 1.0f) * (eye.hw < eye.hh ? eye.hw : eye.hh);
    eye.lid_top = random_between(0.0f, 0.25f);
    eye.lid_bottom = random_between(0.0f, 0.15f);
    /* The slant lowers one corner by up to a fifth of the eye's height more. */
    eye.lid_top_tilt = random_between(-0.2f, 0.2f) * eye.hh / eye.hw;
    eye.bend = random_between(-8.0f, 8.0f);
    eye.fillet = 9.0f;
    return eye;
}

/* An eye cut down to a point: it melts, or lies flat, its sides half circles, a lid across it. */
static eyes_shape_t melting_eye(float cx)
{
    eyes_shape_t eye =
        eye_at(cx + random_between(-8.0f, 8.0f), 300.0f + random_between(-60.0f, 60.0f));
    eye.hw = random_between(45.0f, 65.0f);
    eye.hh = random_between(14.0f, 45.0f);
    eye.radius = random_between(0.85f, 1.1f) * eye.hh;
    eye.lid_top = random_between(0.0f, 0.5f);
    eye.lid_bottom = random_between(0.0f, 0.1f);
    eye.bend = random_between(-4.0f, 16.0f);
    eye.fillet = 9.0f;
    return eye;
}

/* The most a pixel differs between two poses under half a pixel apart, of eyes of this kind. */
static int worst_of_small_changes(eyes_shape_t (*an_eye)(float), int *compared)
{
    int worst = 0;
    for (int iteration = 0; iteration < 600; iteration++) {
        eyes_pose_t before = {.softness = 4.5f};
        before.eye[EYES_LEFT] = an_eye(106.0f);
        before.eye[EYES_RIGHT] = an_eye(262.0f);
        eyes_pose_quantize(&before, 0.25f);
        eyes_pose_t after = before;
        for (int side = 0; side < EYES_COUNT; side++) {
            eyes_shape_t *eye = &after.eye[side];
            eye->cx += random_between(-0.35f, 0.35f);
            eye->cy += random_between(-0.35f, 0.35f);
            eye->hw += random_between(-0.2f, 0.2f);
            eye->hh += random_between(-0.2f, 0.2f);
            eye->lid_top += random_between(-0.002f, 0.002f);
            eye->bend += random_between(-0.2f, 0.2f);
        }
        eyes_pose_quantize(&after, 0.25f);
        if (eyes_pose_change_px(&before, &after) >= 0.5f) {
            continue;
        }
        render(&before, s_frame_a);
        render(&after, s_frame_b);
        for (int i = 0; i < SCREEN_W * SCREEN_H; i++) {
            const int off = s_frame_a[i] > s_frame_b[i] ? s_frame_a[i] - s_frame_b[i]
                                                        : s_frame_b[i] - s_frame_a[i];
            worst = off > worst ? off : worst;
        }
        (*compared)++;
    }
    return worst;
}

static void below_half_a_pixel_no_pixel_changes_much(void)
{
    /* A change under half a pixel may wait: what stays on screen is then close to what should
     * be there, pixel by pixel. Half a pixel across an edge 4.5 px soft is a sixth of the way
     * from dark to lit. An eye cut to a point is held to the same: its tips move with its lids,
     * never by a whole column at once. */
    int shown = 0;
    int melting = 0;
    const int worst_shown = worst_of_small_changes(shown_eye, &shown);
    const int worst_melting = worst_of_small_changes(melting_eye, &melting);
    printf("     under half a pixel of change, a pixel differs by %d levels at most (%d pairs), "
           "by %d on an eye cut to a point (%d pairs)\n",
           worst_shown, shown, worst_melting, melting);
    CHECK(shown > 150);
    CHECK(melting > 150);
    CHECK(worst_shown <= 64);
    CHECK(worst_melting <= 64);
}

int main(void)
{
    RUN(two_identical_poses_are_no_change);
    RUN(a_move_of_an_edge_is_its_distance);
    RUN(an_eye_that_appears_is_a_whole_change);
    RUN(a_softer_edge_is_a_change_of_half_its_softening);
    RUN(any_difference_is_a_change);
    RUN(below_half_a_pixel_no_pixel_changes_much);
    RUN(the_light_drawn_is_the_area_of_the_eye);
    RUN(inside_is_lit_and_outside_is_black);
    RUN(a_crisp_edge_half_way_through_a_pixel_is_half_lit);
    RUN(a_soft_edge_fades_over_its_width_on_every_side);
    RUN(a_soft_edge_is_as_soft_all_around_an_eye);
    RUN(the_inside_of_an_eye_is_white_whatever_the_softness);
    RUN(a_soft_edge_never_brightens_outwards);
    RUN(a_line_thinner_than_its_soft_edge_keeps_its_light);
    RUN(a_band_equals_the_same_region_of_the_whole_frame);
    RUN(two_eyes_on_the_same_place_are_one_eye);
    RUN(identical_poses_need_no_update);
    RUN(one_moving_eye_dirties_one_rectangle);
    RUN(a_change_of_softness_redraws_both_eyes);
    RUN(a_lid_that_changes_its_arch_redraws_its_eye);
    RUN(quantize_snaps_positions_and_sizes_to_the_grid);
    RUN(every_changed_pixel_lies_in_an_even_rectangle_inside_the_screen);
    RUN(eyes_that_leave_the_screen_are_drawn_as_far_as_it_goes);
    RUN(the_fast_drawing_matches_its_definition);
    RUN(a_column_drawn_from_its_neighbour_is_the_same_column);
    return test_summary("test_raster");
}

/* sources: components/display_out/src components/eyes_core/src components/texts/src */
/* What has a colour of its own on the face: the eyes' highlight, a small disc of the panel's
 * white high on the right of each eye, over the face's ink, as much as the eye covers there; the
 * hearts, red, each with its highlight; band by band as on the whole screen. */
#include "display_out/layer_colour.h"

#include <math.h>
#include <string.h>

#include "constants.h"
#include "display_out/frame_plan.h"
#include "eyes/eyes_shape.h"
#include "test.h"

#define W 368
#define H 448
/* The device's bands on this screen: as many pixels, in full lines. */
#define BAND_LINES (DISPLAY_BAND_PIXELS / W)
#define GAMMA 2.2f

static const frame_plan_ink_t k_ink = {DISPLAY_INK_RED, DISPLAY_INK_GREEN, DISPLAY_INK_BLUE};

static layer_colour_t s_colour;
static uint16_t s_ink[FRAME_PLAN_PALETTE_SIZE];
static uint16_t s_white[FRAME_PLAN_PALETTE_SIZE];
static uint8_t s_coverage[W * H];
static uint16_t s_pixels[W * H];
static uint16_t s_before[W * H];

static eyes_shape_t eye_at(float cx, float cy, float hw, float hh)
{
    return (eyes_shape_t){.cx = cx, .cy = cy, .hw = hw, .hh = hh, .radius = 12.0f};
}

static eyes_pose_t at_rest(void)
{
    return (eyes_pose_t){.eye = {eye_at(114.0f, 212.0f, 44.0f, 60.0f),
                                 eye_at(254.0f, 212.0f, 44.0f, 60.0f)},
                         .softness = 4.5f};
}

/* A face whose eyes are wholly lit where their shape lights them (eyes_shape.h: the corners, the
 * lids), turned into pixels with the ink. */
static void paint(const eyes_pose_t *pose)
{
    memset(s_coverage, 0, sizeof(s_coverage));
    for (int side = 0; side < EYES_COUNT; side++) {
        const eyes_shape_t *eye = &pose->eye[side];
        for (int x = 0; x < W; x++) {
            float top;
            float bottom;
            if (!eyes_shape_column(eye, (eyes_side_t)side, (float)x + 0.5f, &top, &bottom)) {
                continue;
            }
            for (int y = 0; y < H; y++) {
                if ((float)y + 0.5f > top && (float)y + 0.5f < bottom) {
                    s_coverage[y * W + x] = 255;
                }
            }
        }
    }
}

static void convert(void)
{
    for (int i = 0; i < W * H; i++) {
        s_pixels[i] = s_ink[s_coverage[i]];
    }
    memcpy(s_before, s_pixels, sizeof(s_pixels));
}

static void start(void)
{
    layer_colour_config_t cfg;
    layer_colour_config_default(&cfg);
    layer_colour_init(&s_colour, &cfg, GAMMA);
    frame_plan_build_palette(s_ink, GAMMA, k_ink);
    frame_plan_build_palette(s_white, GAMMA, FRAME_PLAN_WHITE);
}

static void draw_whole(const eyes_pose_t *pose)
{
    const eyes_rect_t screen = {0, 0, W, H};
    layer_colour_eyes(&s_colour, pose, &screen, s_coverage, s_pixels, W);
}

/* A panel pixel back in the order a program reads: red in the high bits. */
static unsigned in_reading_order(uint16_t panel_pixel)
{
    return (unsigned)((panel_pixel >> 8) | ((panel_pixel & 0xFFu) << 8));
}

static int changed(void)
{
    int count = 0;
    for (int i = 0; i < W * H; i++) {
        count += s_pixels[i] != s_before[i] ? 1 : 0;
    }
    return count;
}

/* Where the highlight of an eye is, from the configuration: on its column, a share of the lit
 * height below the lit top. */
static void centre_of(const eyes_shape_t *eye, eyes_side_t side, float *x, float *y,
                      float *radius)
{
    *x = eye->cx + s_colour.cfg.across * eye->hw;
    float top = 0.0f;
    float bottom = 0.0f;
    CHECK(eyes_shape_column(eye, side, *x, &top, &bottom));
    *y = top + s_colour.cfg.down * (bottom - top);
    *radius = s_colour.cfg.radius * fminf(eye->hw, 0.5f * (bottom - top));
}

static void a_highlight_lights_the_top_right_of_each_open_eye(void)
{
    start();
    const eyes_pose_t pose = at_rest();
    paint(&pose);
    convert();
    draw_whole(&pose);
    for (int side = 0; side < EYES_COUNT; side++) {
        const eyes_shape_t *eye = &pose.eye[side];
        float gx;
        float gy;
        float radius;
        centre_of(eye, (eyes_side_t)side, &gx, &gy, &radius);
        CHECK(radius > 6.0f && radius < 10.0f); /* a small disc: a ninth of the eye's width */
        /* Its middle is the panel's white; the eye's middle keeps the ink. */
        CHECK(s_pixels[(int)gy * W + (int)gx] == 0xFFFF);
        CHECK(s_pixels[(int)eye->cy * W + (int)eye->cx] == s_ink[255]);
        CHECK(s_ink[255] != 0xFFFF);
        /* Every pixel it lights is in the eye's top right quarter. */
        int lit = 0;
        int astray = 0;
        for (int y = 0; y < H; y++) {
            for (int x = 0; x < W; x++) {
                if (s_pixels[y * W + x] != s_before[y * W + x] &&
                    fabsf((float)x - eye->cx) < eye->hw + 1.0f) {
                    lit++;
                    astray += (float)x < eye->cx || (float)y > eye->cy ? 1 : 0;
                }
            }
        }
        const float disc = 3.14159f * radius * radius;
        CHECK((float)lit > 0.8f * disc && (float)lit < 1.4f * disc);
        CHECK(astray == 0);
    }
    /* Nothing out of the eyes: the black stays black. */
    int lit_outside = 0;
    for (int i = 0; i < W * H; i++) {
        lit_outside += s_coverage[i] == 0 && s_pixels[i] != 0 ? 1 : 0;
    }
    CHECK(lit_outside == 0);
}

static void its_edge_is_between_the_ink_and_the_white(void)
{
    start();
    const eyes_pose_t pose = at_rest();
    paint(&pose);
    convert();
    draw_whole(&pose);
    /* Some pixels of its rim are neither the ink nor the white: the disc is smooth, as the eyes
     * are; and each of them is between the two, colour by colour. */
    int between = 0;
    int astray = 0;
    const unsigned ink = in_reading_order(s_ink[255]);
    const unsigned white = in_reading_order(0xFFFF);
    const int shifts[3] = {11, 5, 0};
    const unsigned masks[3] = {0x1Fu, 0x3Fu, 0x1Fu};
    for (int i = 0; i < W * H; i++) {
        if (s_pixels[i] == s_before[i]) {
            continue;
        }
        between += s_pixels[i] != 0xFFFF ? 1 : 0;
        const unsigned pixel = in_reading_order(s_pixels[i]);
        for (int c = 0; c < 3; c++) {
            const unsigned value = (pixel >> shifts[c]) & masks[c];
            const unsigned low = (ink >> shifts[c]) & masks[c];
            const unsigned high = (white >> shifts[c]) & masks[c];
            astray += value < low || value > high ? 1 : 0;
        }
    }
    CHECK(between > 10);
    CHECK(astray == 0);
}

/* The light a highlight adds is a disc of its radius: where the disc's edge passes, its rim is
 * half lit, so the shares of its pixels add up to the disc's area. */
static void the_light_it_adds_is_a_disc_of_its_radius(void)
{
    start();
    const eyes_pose_t pose = at_rest();
    paint(&pose);
    convert();
    draw_whole(&pose);
    float gx;
    float gy;
    float radius;
    centre_of(&pose.eye[EYES_LEFT], EYES_LEFT, &gx, &gy, &radius);
    /* Green has the most levels between the ink and the white: each pixel's share is read
     * there. */
    const float ink_green = (float)((in_reading_order(s_ink[255]) >> 5) & 0x3Fu);
    const float white_green = 63.0f;
    float light = 0.0f;
    for (int y = 0; y < H; y++) {
        for (int x = 0; x < W / 2; x++) {
            const int i = y * W + x;
            if (s_pixels[i] != s_before[i]) {
                const float green = (float)((in_reading_order(s_pixels[i]) >> 5) & 0x3Fu);
                light += (green - ink_green) / (white_green - ink_green);
            }
        }
    }
    const float disc = 3.14159265f * radius * radius;
    CHECK(fabsf(light - disc) < 0.05f * disc);
}

/* Where the eye is not whole (a lid's edge, a blink passing), the highlight is as lit as the eye
 * is there; where there is no eye, there is none. */
static void where_the_eye_is_not_whole_the_highlight_fades_with_it(void)
{
    start();
    const eyes_pose_t pose = at_rest();
    paint(&pose);
    float gx;
    float gy;
    float radius;
    centre_of(&pose.eye[EYES_RIGHT], EYES_RIGHT, &gx, &gy, &radius);
    const int middle = (int)gy * W + (int)gx;
    const int beside = (int)gy * W + (int)gx + 2;
    s_coverage[middle] = 128;
    s_coverage[beside] = 0;
    convert();
    draw_whole(&pose);
    CHECK(s_pixels[middle] == s_white[128]);
    CHECK(s_pixels[beside] == 0x0000);
    /* A lid down over the top half of the eye: the highlight is under it, and does not show. */
    start();
    paint(&pose);
    for (int y = 0; y < 212; y++) {
        for (int x = 184; x < W; x++) {
            s_coverage[y * W + x] = 0;
        }
    }
    convert();
    draw_whole(&pose);
    int right_lit = 0;
    for (int y = 0; y < H; y++) {
        for (int x = 184; x < W; x++) {
            right_lit += s_pixels[y * W + x] != s_before[y * W + x] ? 1 : 0;
        }
    }
    CHECK(right_lit == 0);
    CHECK(changed() > 0); /* the left eye's is still there */
}

/* A closed eye is a line, a hidden one nothing: no highlight. A tiny eye has a tiny one. */
static void a_closed_or_hidden_eye_has_none_and_a_tiny_one_a_small_one(void)
{
    start();
    eyes_pose_t pose = at_rest();
    pose.eye[EYES_LEFT].hh = 4.5f;  /* closed */
    pose.eye[EYES_RIGHT].hw = 0.0f; /* hidden */
    pose.eye[EYES_RIGHT].hh = 0.0f;
    paint(&pose);
    convert();
    draw_whole(&pose);
    CHECK(changed() == 0);
    start();
    const eyes_pose_t open = at_rest();
    paint(&open);
    convert();
    draw_whole(&open);
    const int open_lit = changed();
    eyes_pose_t tiny = at_rest();
    for (int side = 0; side < EYES_COUNT; side++) {
        tiny.eye[side].hw = 17.6f;
        tiny.eye[side].hh = 18.0f;
    }
    paint(&tiny);
    convert();
    draw_whole(&tiny);
    const int tiny_lit = changed();
    CHECK(tiny_lit > 0 && tiny_lit < open_lit / 3);
}

/* A lid that comes down takes the highlight down with it, smaller, into what it leaves lit:
 * never cut by it, whatever its tilt. */
static void a_lowered_lid_takes_the_highlight_down_with_it(void)
{
    start();
    const eyes_pose_t open = at_rest();
    paint(&open);
    convert();
    draw_whole(&open);
    const int open_lit = changed();
    float lids[][2] = {{0.5f, 0.0f}, {0.3f, 0.4f}, {0.3f, -0.4f}, {0.6f, 0.2f}};
    for (unsigned k = 0; k < sizeof(lids) / sizeof(lids[0]); k++) {
        eyes_pose_t pose = at_rest();
        for (int side = 0; side < EYES_COUNT; side++) {
            pose.eye[side].lid_top = lids[k][0];
            pose.eye[side].lid_top_tilt = lids[k][1];
        }
        paint(&pose);
        convert();
        draw_whole(&pose);
        int lit = 0;
        int over_the_lid = 0;
        for (int i = 0; i < W * H; i++) {
            if (s_pixels[i] != s_before[i]) {
                lit++;
                over_the_lid += s_coverage[i] != 255 ? 1 : 0;
            }
        }
        CHECK(lit > 0 && lit < open_lit);
        CHECK(over_the_lid == 0);
        /* Where it is: under the lid, on its column. */
        for (int side = 0; side < EYES_COUNT; side++) {
            float gx;
            float gy;
            float radius;
            centre_of(&pose.eye[side], (eyes_side_t)side, &gx, &gy, &radius);
            CHECK(gy > pose.eye[side].cy - pose.eye[side].hh + 2.0f * pose.eye[side].hh *
                                                                  lids[k][0] - 1.0f);
            CHECK(s_pixels[(int)gy * W + (int)gx] == 0xFFFF);
        }
    }
}

/* The highlight goes where its eye goes. */
static void the_highlight_follows_its_eye(void)
{
    start();
    eyes_pose_t pose = at_rest();
    float sums[2][2] = {{0}};
    int counts[2] = {0};
    for (int moved = 0; moved < 2; moved++) {
        if (moved) {
            pose.eye[EYES_LEFT].cx += 30.0f;
            pose.eye[EYES_LEFT].cy -= 20.0f;
        }
        paint(&pose);
        convert();
        draw_whole(&pose);
        for (int y = 0; y < H; y++) {
            for (int x = 0; x < 184; x++) {
                if (s_pixels[y * W + x] != s_before[y * W + x]) {
                    sums[moved][0] += (float)x;
                    sums[moved][1] += (float)y;
                    counts[moved]++;
                }
            }
        }
    }
    CHECK(counts[0] > 0 && counts[1] == counts[0]);
    CHECK(fabsf(sums[1][0] / (float)counts[1] - sums[0][0] / (float)counts[0] - 30.0f) < 0.5f);
    CHECK(fabsf(sums[1][1] / (float)counts[1] - sums[0][1] / (float)counts[0] + 20.0f) < 0.5f);
}

/* Drawn band by band, each band in a buffer of its own as the device does, it is the same as on
 * the whole screen at once; and it never writes out of its band. */
static void band_by_band_it_is_the_same_as_the_whole(void)
{
    start();
    const eyes_pose_t pose = at_rest();
    paint(&pose);
    convert();
    draw_whole(&pose);
    static uint16_t whole[W * H];
    memcpy(whole, s_pixels, sizeof(whole));
    convert();
    static uint8_t band_coverage[W * BAND_LINES];
    static uint16_t band_pixels[W * BAND_LINES + 8];
    int different = 0;
    int spilled = 0;
    /* Bands of the device's height, and rectangles narrower than the screen. */
    const int widths[] = {W, 37};
    for (unsigned k = 0; k < sizeof(widths) / sizeof(widths[0]); k++) {
        const int w = widths[k];
        for (int x0 = 0; x0 < W; x0 += w) {
            const int bw = x0 + w <= W ? w : W - x0;
            for (int y0 = 0; y0 < H; y0 += BAND_LINES) {
                const int bh = y0 + BAND_LINES <= H ? BAND_LINES : H - y0;
                for (int r = 0; r < bh; r++) {
                    for (int c = 0; c < bw; c++) {
                        band_coverage[r * bw + c] = s_coverage[(y0 + r) * W + x0 + c];
                        band_pixels[r * bw + c] = s_before[(y0 + r) * W + x0 + c];
                    }
                }
                for (int s = 0; s < 8; s++) {
                    band_pixels[bw * bh + s] = 0x1234; /* a canary past the band */
                }
                const eyes_rect_t band = {(int16_t)x0, (int16_t)y0, (int16_t)bw, (int16_t)bh};
                layer_colour_eyes(&s_colour, &pose, &band, band_coverage, band_pixels, bw);
                for (int r = 0; r < bh; r++) {
                    for (int c = 0; c < bw; c++) {
                        different += band_pixels[r * bw + c] != whole[(y0 + r) * W + x0 + c];
                    }
                }
                for (int s = 0; s < 8; s++) {
                    spilled += band_pixels[bw * bh + s] != 0x1234 ? 1 : 0;
                }
            }
        }
    }
    CHECK(different == 0);
    CHECK(spilled == 0);
}

/* A pose that is no number, or that goes past any screen, draws nothing it should not and
 * nothing out of the band. */
static void a_pose_that_is_no_number_draws_nothing(void)
{
    start();
    const eyes_pose_t pose = at_rest();
    paint(&pose);
    convert();
    const float odd[] = {NAN, INFINITY, -INFINITY, 1e30f, -1e30f};
    for (unsigned k = 0; k < sizeof(odd) / sizeof(odd[0]); k++) {
        for (int field = 0; field < 4; field++) {
            eyes_pose_t bent = pose;
            float *values[4] = {&bent.eye[EYES_LEFT].cx, &bent.eye[EYES_LEFT].cy,
                                &bent.eye[EYES_LEFT].hw, &bent.eye[EYES_LEFT].hh};
            *values[field] = odd[k];
            memcpy(s_pixels, s_before, sizeof(s_pixels));
            draw_whole(&bent);
            /* The right eye's highlight is drawn as ever; the left eye's pixels change only
             * where it is lit. */
            int out_of_the_eyes = 0;
            for (int i = 0; i < W * H; i++) {
                out_of_the_eyes += s_coverage[i] == 0 && s_pixels[i] != s_before[i] ? 1 : 0;
            }
            CHECK(out_of_the_eyes == 0);
        }
    }
}

/* --- The hearts -------------------------------------------------------------------------- */

static eyes_sprites_t s_masks;
static uint16_t s_red[FRAME_PLAN_PALETTE_SIZE];

/* Two hearts where the eyes are, leaning outwards as the face draws them (eyes.c). */
static void two_hearts(eyes_sprite_instance_t shapes[2], float scale)
{
    shapes[0] = (eyes_sprite_instance_t){
        .kind = EYES_SPRITE_HEART, .x = 114.0f, .y = 212.0f, .scale = scale, .angle = -0.14f};
    shapes[1] = (eyes_sprite_instance_t){
        .kind = EYES_SPRITE_HEART, .x = 254.0f, .y = 212.0f, .scale = scale, .angle = 0.14f};
}

/* Shapes drawn as the face draws them, turned into pixels with the ink. */
static void paint_shapes(const eyes_sprite_instance_t *shapes, int count)
{
    memset(s_coverage, 0, sizeof(s_coverage));
    const eyes_rect_t screen = {0, 0, W, H};
    for (int i = 0; i < count; i++) {
        eyes_sprite_draw(&s_masks, &shapes[i], &screen, s_coverage, W);
    }
    convert();
    frame_plan_build_palette(s_red, GAMMA, s_colour.cfg.heart_ink);
}

static void colour_whole(const eyes_sprite_instance_t *shapes, int count)
{
    const eyes_rect_t screen = {0, 0, W, H};
    layer_colour_hearts(&s_colour, shapes, count, &s_masks, &screen, s_coverage, s_pixels, W);
}

/* The pixels lighter than a heart's red (its highlight), between two columns: how many, and
 * where their middle is. */
static int highlight_between(int from_x, int to_x, float *mid_x, float *mid_y)
{
    int count = 0;
    float sum_x = 0.0f;
    float sum_y = 0.0f;
    for (int y = 0; y < H; y++) {
        for (int x = from_x; x < to_x; x++) {
            const int i = y * W + x;
            if (s_coverage[i] != 0 && s_pixels[i] != s_red[s_coverage[i]]) {
                count++;
                sum_x += (float)x + 0.5f;
                sum_y += (float)y + 0.5f;
            }
        }
    }
    *mid_x = count > 0 ? sum_x / (float)count : 0.0f;
    *mid_y = count > 0 ? sum_y / (float)count : 0.0f;
    return count;
}

/* Whatever a heart lights is red, as much as it is lit; black stays black. */
static void the_hearts_are_red_and_black_stays_black(void)
{
    start();
    eyes_sprite_instance_t shapes[2];
    two_hearts(shapes, 1.15f);
    paint_shapes(shapes, 2);
    colour_whole(shapes, 2);
    int still_ink = 0;
    int lit_black = 0;
    for (int i = 0; i < W * H; i++) {
        const uint8_t c = s_coverage[i];
        still_ink += c != 0 && s_pixels[i] == s_ink[c] && s_ink[c] != s_red[c] ? 1 : 0;
        lit_black += c == 0 && s_pixels[i] != 0 ? 1 : 0;
    }
    CHECK(still_ink == 0);
    CHECK(lit_black == 0);
    CHECK(s_pixels[212 * W + 114] == s_red[255]);
    /* A red: its red full, the two others low. */
    CHECK(in_reading_order(s_red[255]) >> 11 == 31);
    CHECK(((in_reading_order(s_red[255]) >> 5) & 0x3F) < 16);
    CHECK((in_reading_order(s_red[255]) & 0x1F) < 10);
    /* Without the masks no shape is drawn (eyes.h): there is no heart to colour. */
    paint_shapes(shapes, 2);
    const eyes_rect_t screen = {0, 0, W, H};
    layer_colour_hearts(&s_colour, shapes, 2, NULL, &screen, s_coverage, s_pixels, W);
    CHECK(changed() == 0);
}

/* What else is lit near a heart, beyond its reach (the corner of its box), keeps the ink. */
static void beyond_a_hearts_reach_the_ink_stays(void)
{
    start();
    const eyes_sprite_instance_t heart = {
        .kind = EYES_SPRITE_HEART, .x = 184.0f, .y = 224.0f, .scale = 1.0f, .angle = 0.0f};
    memset(s_coverage, 0, sizeof(s_coverage));
    const eyes_rect_t screen = {0, 0, W, H};
    eyes_sprite_draw(&s_masks, &heart, &screen, s_coverage, W);
    /* Lit squares in the four corners of the square its reach fits in. */
    const int reach = (int)ceilf(s_masks.reach[EYES_SPRITE_HEART - 1]) + 2;
    const int corners[4][2] = {{-1, -1}, {1, -1}, {-1, 1}, {1, 1}};
    for (int k = 0; k < 4; k++) {
        for (int dy = 0; dy < 4; dy++) {
            for (int dx = 0; dx < 4; dx++) {
                const int x = 184 + corners[k][0] * (reach - 4) + (corners[k][0] < 0 ? dx : -dx);
                const int y = 224 + corners[k][1] * (reach - 4) + (corners[k][1] < 0 ? dy : -dy);
                s_coverage[y * W + x] = 255;
            }
        }
    }
    convert();
    frame_plan_build_palette(s_red, GAMMA, s_colour.cfg.heart_ink);
    colour_whole(&heart, 1);
    for (int k = 0; k < 4; k++) {
        const int x = 184 + corners[k][0] * (reach - 4);
        const int y = 224 + corners[k][1] * (reach - 4);
        CHECK(s_pixels[y * W + x] == s_ink[255]);
    }
    CHECK(s_pixels[224 * W + 184] == s_red[255]);
}

/* Each heart catches the light high on its right lobe, inside it: a small disc of white. */
static void each_heart_catches_the_light_high_on_its_right_lobe(void)
{
    start();
    eyes_sprite_instance_t shapes[2];
    two_hearts(shapes, 1.15f);
    paint_shapes(shapes, 2);
    colour_whole(shapes, 2);
    const float side = (float)EYES_SPRITE_SIZE * 1.15f;
    const float radius = s_colour.cfg.heart_radius * side;
    for (int k = 0; k < 2; k++) {
        float mid_x;
        float mid_y;
        const int count = highlight_between(k == 0 ? 0 : W / 2, k == 0 ? W / 2 : W, &mid_x,
                                            &mid_y);
        const float disc = 3.14159f * radius * radius;
        CHECK((float)count > 0.6f * disc && (float)count < 1.6f * disc);
        CHECK(mid_x - shapes[k].x > 0.15f * side); /* on the right lobe */
        CHECK(mid_y - shapes[k].y < -0.15f * side); /* high on it */
    }
    /* White at its middle, and all of it within the heart. */
    int outside = 0;
    int whitest = 0;
    for (int i = 0; i < W * H; i++) {
        if (s_coverage[i] != 0 && s_pixels[i] != s_red[s_coverage[i]]) {
            outside += s_coverage[i] < 250 ? 1 : 0;
            whitest += s_pixels[i] == 0xFFFF ? 1 : 0;
        }
    }
    CHECK(outside == 0);
    CHECK(whitest > 10);
}

/* The highlight turns and grows with its heart, as the mask does. */
static void the_highlight_turns_and_grows_with_its_heart(void)
{
    start();
    const eyes_sprite_instance_t plain = {
        .kind = EYES_SPRITE_HEART, .x = 184.0f, .y = 224.0f, .scale = 1.0f, .angle = 0.0f};
    float x0;
    float y0;
    paint_shapes(&plain, 1);
    colour_whole(&plain, 1);
    CHECK(highlight_between(0, W, &x0, &y0) > 0);
    const float ox = x0 - plain.x;
    const float oy = y0 - plain.y;
    eyes_sprite_instance_t grown = plain;
    grown.scale = 1.3f;
    float x1;
    float y1;
    paint_shapes(&grown, 1);
    colour_whole(&grown, 1);
    CHECK(highlight_between(0, W, &x1, &y1) > 0);
    CHECK(fabsf(x1 - grown.x - 1.3f * ox) < 1.0f && fabsf(y1 - grown.y - 1.3f * oy) < 1.0f);
    eyes_sprite_instance_t turned = plain;
    turned.angle = 0.5f;
    float x2;
    float y2;
    paint_shapes(&turned, 1);
    colour_whole(&turned, 1);
    CHECK(highlight_between(0, W, &x2, &y2) > 0);
    const float tx = ox * cosf(0.5f) - oy * sinf(0.5f);
    const float ty = ox * sinf(0.5f) + oy * cosf(0.5f);
    CHECK(fabsf(x2 - turned.x - tx) < 1.2f && fabsf(y2 - turned.y - ty) < 1.2f);
    /* A heart too small to show one, coming or going: red, no highlight. */
    eyes_sprite_instance_t small = plain;
    small.scale = 0.2f;
    paint_shapes(&small, 1);
    colour_whole(&small, 1);
    CHECK(highlight_between(0, W, &x2, &y2) == 0);
    CHECK(changed() > 0);
}

/* The other shapes keep the ink: a spiral, a drop, a cross. */
static void the_other_shapes_keep_the_ink(void)
{
    start();
    const uint8_t kinds[] = {EYES_SPRITE_SPIRAL, EYES_SPRITE_DROP, EYES_SPRITE_CROSS};
    for (unsigned k = 0; k < sizeof(kinds) / sizeof(kinds[0]); k++) {
        const eyes_sprite_instance_t shape = {
            .kind = kinds[k], .x = 184.0f, .y = 224.0f, .scale = 1.0f, .angle = 0.3f};
        paint_shapes(&shape, 1);
        colour_whole(&shape, 1);
        CHECK(changed() == 0);
    }
}

/* Band by band, each band in a buffer of its own, the hearts are as on the whole screen. */
static void the_hearts_band_by_band_are_the_same_as_the_whole(void)
{
    start();
    eyes_sprite_instance_t shapes[2];
    two_hearts(shapes, 1.15f);
    paint_shapes(shapes, 2);
    colour_whole(shapes, 2);
    static uint16_t whole[W * H];
    memcpy(whole, s_pixels, sizeof(whole));
    static uint8_t band_coverage[W * BAND_LINES];
    static uint16_t band_pixels[W * BAND_LINES + 8];
    int different = 0;
    int spilled = 0;
    const int widths[] = {W, 37};
    for (unsigned k = 0; k < sizeof(widths) / sizeof(widths[0]); k++) {
        const int w = widths[k];
        for (int x0 = 0; x0 < W; x0 += w) {
            const int bw = x0 + w <= W ? w : W - x0;
            for (int y0 = 0; y0 < H; y0 += BAND_LINES) {
                const int bh = y0 + BAND_LINES <= H ? BAND_LINES : H - y0;
                for (int r = 0; r < bh; r++) {
                    for (int c = 0; c < bw; c++) {
                        band_coverage[r * bw + c] = s_coverage[(y0 + r) * W + x0 + c];
                        band_pixels[r * bw + c] = s_before[(y0 + r) * W + x0 + c];
                    }
                }
                for (int s = 0; s < 8; s++) {
                    band_pixels[bw * bh + s] = 0x1234;
                }
                const eyes_rect_t band = {(int16_t)x0, (int16_t)y0, (int16_t)bw, (int16_t)bh};
                layer_colour_hearts(&s_colour, shapes, 2, &s_masks, &band, band_coverage,
                                    band_pixels, bw);
                for (int r = 0; r < bh; r++) {
                    for (int c = 0; c < bw; c++) {
                        different += band_pixels[r * bw + c] != whole[(y0 + r) * W + x0 + c];
                    }
                }
                for (int s = 0; s < 8; s++) {
                    spilled += band_pixels[bw * bh + s] != 0x1234 ? 1 : 0;
                }
            }
        }
    }
    CHECK(different == 0);
    CHECK(spilled == 0);
}

/* A heart that is no number, of no size or nowhere on the screen colours nothing; a huge one or
 * one turned any number of times colours what it covers, and never black. */
static void a_heart_that_is_no_number_colours_nothing(void)
{
    start();
    eyes_sprite_instance_t shapes[2];
    two_hearts(shapes, 1.15f);
    paint_shapes(shapes, 2);
    typedef struct {
        int field; /* 0 x, 1 y, 2 scale, 3 angle */
        float value;
        bool nothing;
    } case_t;
    const case_t cases[] = {
        {0, NAN, true},       {0, INFINITY, true},  {0, -INFINITY, true}, {0, 1e30f, true},
        {0, -1e30f, true},    {1, NAN, true},       {1, INFINITY, true},  {1, -1e30f, true},
        {2, NAN, true},       {2, INFINITY, true},  {2, 0.0f, true},      {2, -1.0f, true},
        {3, NAN, true},       {3, INFINITY, true},  {3, -INFINITY, true}, {2, 1e30f, false},
        {3, 1e30f, false},
    };
    for (unsigned k = 0; k < sizeof(cases) / sizeof(cases[0]); k++) {
        eyes_sprite_instance_t bent = shapes[0];
        float *values[4] = {&bent.x, &bent.y, &bent.scale, &bent.angle};
        *values[cases[k].field] = cases[k].value;
        memcpy(s_pixels, s_before, sizeof(s_pixels));
        colour_whole(&bent, 1);
        int lit_black = 0;
        for (int i = 0; i < W * H; i++) {
            lit_black += s_coverage[i] == 0 && s_pixels[i] != 0 ? 1 : 0;
        }
        CHECK(lit_black == 0);
        if (cases[k].nothing) {
            CHECK(changed() == 0);
        }
    }
}

int main(void)
{
    eyes_sprites_bake(&s_masks, EYES_EDGE_SOFTNESS_PX);
    RUN(the_hearts_are_red_and_black_stays_black);
    RUN(beyond_a_hearts_reach_the_ink_stays);
    RUN(each_heart_catches_the_light_high_on_its_right_lobe);
    RUN(the_highlight_turns_and_grows_with_its_heart);
    RUN(the_other_shapes_keep_the_ink);
    RUN(the_hearts_band_by_band_are_the_same_as_the_whole);
    RUN(a_heart_that_is_no_number_colours_nothing);
    RUN(a_highlight_lights_the_top_right_of_each_open_eye);
    RUN(its_edge_is_between_the_ink_and_the_white);
    RUN(the_light_it_adds_is_a_disc_of_its_radius);
    RUN(where_the_eye_is_not_whole_the_highlight_fades_with_it);
    RUN(a_closed_or_hidden_eye_has_none_and_a_tiny_one_a_small_one);
    RUN(a_lowered_lid_takes_the_highlight_down_with_it);
    RUN(the_highlight_follows_its_eye);
    RUN(band_by_band_it_is_the_same_as_the_whole);
    RUN(a_pose_that_is_no_number_draws_nothing);
    return test_summary("test_layer_colour");
}

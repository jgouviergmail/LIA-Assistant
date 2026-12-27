/* sources: components/display_out/src components/eyes_core/src components/texts/src */
/* sources: components/companion_app/src components/lia_client/src components/json_lite/src */
/* sources: components/voice_link/src */
/* The round screen (the 1.75C's, 466 x 466, the disc inscribed in it): nothing the face or its
 * layers light is ever off the disc, whatever the face plays, wherever gravity or a finger takes
 * it (the scenes that take the eyes off the screen aside, while they do). The eyes fall onto the
 * arc, the light the face looks at is where the dot is, and every text fits. The 1.8's rectangle is
 * held by the other tests, unchanged. */
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "constants.h"
#include "display_out/layer_card.h"
#include "display_out/layer_clock.h"
#include "display_out/layer_dot.h"
#include "display_out/layer_notice.h"
#include "display_out/screen_layout.h"
#include "display_out/text.h"
#include "eyes/eyes.h"
#include "eyes_internal.h"
#include "scenarios.h"
#include "test.h"
#include "texts/texts.h"

#define W 466
#define H 466
#define RADIUS 233.0f
#define FRAME_US 16667u
#define FRAME_MS ((float)FRAME_US / 1000.0f)
#define BAND_LINES (DISPLAY_BAND_PIXELS / W)
#define SEED 20261221u

static eyes_t s_eyes;
static uint8_t s_band[W * BAND_LINES];
static uint8_t s_cover[W * H];

/* The whole pixel within the disc: its farthest corner from the disc's centre. */
static bool whole_in_disc(int x, int y)
{
    const float dx = fmaxf(fabsf((float)x - RADIUS), fabsf((float)(x + 1) - RADIUS));
    const float dy = fmaxf(fabsf((float)y - RADIUS), fabsf((float)(y + 1) - RADIUS));
    return dx * dx + dy * dy <= RADIUS * RADIUS;
}

/* The layers' configurations, laid out as the device lays them (screen_layout.h). */
static void lay_out(bool round, eyes_config_t *eyes, layer_dot_config_t *dot,
                    layer_notice_config_t *notice, layer_card_config_t *card)
{
    eyes_config_default(eyes, W, H);
    layer_dot_config_default(dot);
    layer_notice_config_default(notice);
    layer_card_config_default(card);
    screen_layout_for(round, eyes, dot, notice, card);
}

static void start_face(bool round)
{
    eyes_config_t cfg;
    layer_dot_config_t dot;
    layer_notice_config_t notice;
    layer_card_config_t card;
    lay_out(round, &cfg, &dot, &notice, &card);
    cfg.sprites = NULL; /* the eyes alone: a gag's shape may stray past an edge, as on the 1.8 */
    eyes_init(&s_eyes, &cfg, SEED);
}

/* The device, the simulator and these tests lay a screen out through one door: a rectangle keeps
 * every default, a round screen moves the dot to its top, the face's light with it, the notice up
 * where the disc holds it and the status card into the disc, the eyes kept to the disc. */
static void a_screen_is_laid_out_for_its_shape(void)
{
    eyes_config_t eyes;
    layer_dot_config_t dot;
    layer_notice_config_t notice;
    layer_card_config_t card;
    lay_out(false, &eyes, &dot, &notice, &card);
    CHECK(!eyes.screen_round && !eyes.light_on_top);
    CHECK(!dot.top);
    CHECK(!notice.round);
    CHECK(!card.round);
    CHECK(notice.baseline_px == DISPLAY_NOTICE_BASELINE_PX);
    CHECK(notice.margin_px == DISPLAY_NOTICE_MARGIN_PX);
    lay_out(true, &eyes, &dot, &notice, &card);
    CHECK(eyes.screen_round && eyes.light_on_top);
    CHECK(dot.top);
    CHECK(notice.round);
    CHECK(card.round);
    CHECK(notice.baseline_px == DISPLAY_NOTICE_ROUND_BASELINE_PX);
    CHECK(notice.margin_px == DISPLAY_NOTICE_ROUND_MARGIN_PX);
    /* Nothing else moves: the dot's size and walk, the face's geometry. */
    eyes_config_t square;
    eyes_config_default(&square, W, H);
    CHECK(eyes.center_y_px == square.center_y_px && eyes.spacing_px == square.spacing_px);
    CHECK(dot.radius_px == DISPLAY_DOT_RADIUS_PX && dot.margin_px == DISPLAY_DOT_MARGIN_PX);
}

/* Lit pixels of the face's frame off the disc. */
static long lit_off_the_disc(void)
{
    long off = 0;
    for (int y = 0; y < H; y += BAND_LINES) {
        const int lines = H - y < BAND_LINES ? H - y : BAND_LINES;
        const eyes_rect_t band = {0, (int16_t)y, W, (int16_t)lines};
        eyes_render_band(&s_eyes, &band, s_band, W);
        for (int row = 0; row < lines; row++) {
            for (int x = 0; x < W; x++) {
                off += s_band[row * W + x] != 0 && !whole_in_disc(x, y + row) ? 1 : 0;
            }
        }
    }
    return off;
}

/* A frame of the face: updated, looked at every `every` frames unless a scene has taken the eyes
 * off the screen. */
static long frame(int index, int every)
{
    eyes_update(&s_eyes, FRAME_US);
    if (index % every != 0 || eyes_stage_away(&s_eyes)) {
        eyes_presented(&s_eyes);
        return 0;
    }
    const long off = lit_off_the_disc();
    eyes_presented(&s_eyes);
    return off;
}

static void the_eyes_rest_as_far_above_the_middle_on_every_screen(void)
{
    eyes_config_t cfg;
    eyes_config_default(&cfg, 368, 448);
    CHECK(cfg.center_y_px == 212.0f); /* the 1.8's, as it was */
    CHECK(!cfg.screen_round && !cfg.light_on_top);
    eyes_config_default(&cfg, W, H);
    CHECK(cfg.center_y_px == 221.0f);
}

static void every_film_stays_in_the_disc(void)
{
    for (int kind = 0; kind < FILM_COUNT; kind++) {
        start_face(true);
        film_t film;
        film_start(&film, (film_kind_t)kind);
        long off = 0;
        for (int i = 0; i < 60 * 45; i++) {
            film_step(&film, &s_eyes, (float)i * FRAME_MS);
            off += frame(i, 9);
        }
        if (off != 0) {
            printf("  film %s: %ld pixels off the disc\n", film_name((film_kind_t)kind), off);
        }
        CHECK(off == 0);
    }
}

/* The face fed one way for `seconds`. */
static long hold(const eyes_inputs_t *inputs, float seconds, int every)
{
    long off = 0;
    const int frames = (int)(seconds * 60.0f);
    for (int i = 0; i < frames; i++) {
        eyes_feed(&s_eyes, inputs);
        off += frame(i, every);
    }
    return off;
}

static void turned_any_way_the_eyes_stay_in_the_disc(void)
{
    start_face(true);
    long off = 0;
    /* Each side, upside down, lying flat, then round and round, slowly and fast. */
    const eyes_inputs_t ways[] = {
        {.gravity_x = 1.0f}, {.gravity_x = -1.0f}, {.gravity_y = -1.0f}, {.gravity_y = 0.0f},
        {.gravity_x = 0.7071f, .gravity_y = -0.7071f}, {.gravity_x = -0.7071f, .gravity_y = 0.7071f},
    };
    for (size_t i = 0; i < sizeof ways / sizeof ways[0]; i++) {
        off += hold(&ways[i], 3.0f, 3);
    }
    for (int turn = 0; turn < 2; turn++) {
        const float seconds = turn == 0 ? 8.0f : 2.0f;
        const int frames = (int)(seconds * 60.0f);
        for (int i = 0; i < frames; i++) {
            const float angle = 6.2831853f * (float)i / (float)frames;
            const eyes_inputs_t way = {.gravity_x = sinf(angle), .gravity_y = cosf(angle)};
            eyes_feed(&s_eyes, &way);
            off += frame(i, 2);
        }
    }
    if (off != 0) {
        printf("  turned: %ld pixels off the disc\n", off);
    }
    CHECK(off == 0);
}

/* The closest a lit pixel of the frame to draw comes to the arc, along gravity (gx, gy). */
static float closest_to_the_arc(float gx, float gy)
{
    memset(s_cover, 0, sizeof(s_cover));
    for (int y = 0; y < H; y += BAND_LINES) {
        const int lines = H - y < BAND_LINES ? H - y : BAND_LINES;
        const eyes_rect_t band = {0, (int16_t)y, W, (int16_t)lines};
        eyes_render_band(&s_eyes, &band, &s_cover[y * W], W);
    }
    float closest = 1e9f;
    for (int y = 0; y < H; y++) {
        for (int x = 0; x < W; x++) {
            if (s_cover[y * W + x] == 0) {
                continue;
            }
            const float dx = (float)x + 0.5f - RADIUS;
            const float dy = (float)y + 0.5f - RADIUS;
            const float along = dx * gx + dy * gy; /* towards the low edge */
            const float across = sqrtf(fmaxf(dx * dx + dy * dy - along * along, 0.0f));
            const float edge = sqrtf(fmaxf(RADIUS * RADIUS - across * across, 0.0f));
            closest = fminf(closest, edge - along);
        }
    }
    return closest;
}

/* Turned on a side or upside down, the eyes fall onto the arc and rest there, within its floor,
 * never past it. Held so, the face also reacts (upside down, it rolls its eyes: react.c), its
 * gaze moving them about their resting place: the closest they come over the hold is measured. */
static void on_a_side_the_eyes_land_on_the_arc(void)
{
    const struct {
        float gx, gy;
    } sides[] = {{1.0f, 0.0f}, {-1.0f, 0.0f}, {0.0f, -1.0f}};
    for (size_t s = 0; s < sizeof sides / sizeof sides[0]; s++) {
        start_face(true);
        const eyes_inputs_t way = {.gravity_x = sides[s].gx, .gravity_y = sides[s].gy};
        CHECK(hold(&way, 1.0f, 1000000) == 0); /* fallen */
        float closest = 1e9f;
        for (int i = 0; i < 4 * 60; i++) {
            eyes_feed(&s_eyes, &way);
            eyes_update(&s_eyes, FRAME_US);
            if (i % 6 == 0) {
                closest = fminf(closest, closest_to_the_arc(sides[s].gx, sides[s].gy));
            }
            eyes_presented(&s_eyes);
        }
        if (!(closest >= 0.0f && closest <= EYES_GRAVITY_FLOOR_PX + EYES_EDGE_SOFTNESS_PX + 4.0f)) {
            printf("  gravity (%.0f, %.0f): closest to the arc %.1f px\n", (double)sides[s].gx,
                   (double)sides[s].gy, (double)closest);
        }
        CHECK(closest >= 0.0f);
        CHECK(closest <= EYES_GRAVITY_FLOOR_PX + EYES_EDGE_SOFTNESS_PX + 4.0f);
    }
}

/* How far the farthest point of an eye at rest (its rounded box: EYES_HALF_*_PX, its corners
 * EYES_RADIUS_RATIO of the smaller) centred on (x, y) is from the disc's centre. */
static float rest_eye_reach(float x, float y)
{
    const float corner = EYES_RADIUS_RATIO * fminf(EYES_HALF_WIDTH_PX, EYES_HALF_HEIGHT_PX);
    const float dx = fabsf(x - RADIUS) + EYES_HALF_WIDTH_PX - corner;
    const float dy = fabsf(y - RADIUS) + EYES_HALF_HEIGHT_PX - corner;
    return sqrtf(dx * dx + dy * dy) + corner;
}

/* The place gravity sends the eyes to is on the arc itself, at the floor from it (as an edge of
 * the 1.8 is): not past it, with the stage holding the eyes back at its narrower margin. Read
 * where each eye falls (its fall's target, gravity's own) with the eyes at rest there. */
static void the_place_of_a_fall_touches_the_arc_at_its_floor(void)
{
    const struct {
        float gx, gy;
    } sides[] = {{1.0f, 0.0f}, {-1.0f, 0.0f}, {0.0f, -1.0f}};
    for (size_t s = 0; s < sizeof sides / sizeof sides[0]; s++) {
        start_face(true);
        const eyes_inputs_t way = {.gravity_x = sides[s].gx, .gravity_y = sides[s].gy};
        hold(&way, 1.0f, 1000000);
        float farthest = 0.0f;
        for (int side = 0; side < EYES_COUNT; side++) {
            const float rest_x = 0.5f * (float)W + (side == EYES_LEFT ? -0.5f : 0.5f) *
                                                       EYES_SPACING_PX;
            const float rest_y = 0.5f * (float)H - EYES_CENTER_ABOVE_MIDDLE_PX;
            farthest = fmaxf(farthest, rest_eye_reach(rest_x + s_eyes.drop_x[side].target,
                                                      rest_y + s_eyes.drop_y[side].target));
        }
        CHECK_NEAR(farthest, RADIUS - EYES_GRAVITY_FLOOR_PX, 0.5f);
    }
}

/* Whether the pair at rest, moved by (dx, dy), fits the disc at a floor: the engine's own answer
 * for any pose, not a formula of this file's. */
static bool rest_pair_fits(float spread, float floor_px, float dx, float dy)
{
    eyes_pose_t pose;
    eyes_stage_rest_pair(&s_eyes, spread, &pose);
    for (int side = 0; side < EYES_COUNT; side++) {
        pose.eye[side].cx += dx;
        pose.eye[side].cy += dy;
    }
    return eyes_stage_in_disc(&s_eyes, &pose, floor_px);
}

/* The rooms of a fall, whatever the pair's spread and the floor: each is where the disc stops
 * holding the pair, by the disc's own answer (the one that holds any pose): moved by its room
 * less two hundredths of a pixel the pair fits, by as much more it does not. And a pair that does
 * not fit the disc where it rests has no room at all. */
static void the_rooms_of_a_fall_end_on_the_arc(void)
{
    start_face(true);
    const float near = 0.02f;
    for (float spread = 100.0f; spread <= 180.0f; spread += 8.0f) {
        for (float floor_px = 0.0f; floor_px <= 30.0f; floor_px += 6.0f) {
            float room_x = -1.0f;
            float room_up = -1.0f;
            eyes_stage_round_rooms(&s_eyes, spread, floor_px, &room_x, &room_up);
            CHECK(room_x > 0.0f && room_up > 0.0f);
            CHECK(rest_pair_fits(spread, floor_px, 0.0f, 0.0f));
            /* To either side. */
            CHECK(rest_pair_fits(spread, floor_px, room_x - near, 0.0f));
            CHECK(!rest_pair_fits(spread, floor_px, room_x + near, 0.0f));
            CHECK(rest_pair_fits(spread, floor_px, -room_x + near, 0.0f));
            CHECK(!rest_pair_fits(spread, floor_px, -room_x - near, 0.0f));
            /* Up. */
            CHECK(rest_pair_fits(spread, floor_px, 0.0f, -room_up + near));
            CHECK(!rest_pair_fits(spread, floor_px, 0.0f, -room_up - near));
        }
    }
    /* A floor so deep that the pair is past the arc where it rests: nowhere to fall to. */
    float room_x = -1.0f;
    float room_up = -1.0f;
    eyes_stage_round_rooms(&s_eyes, EYES_SPACING_PX, RADIUS - 100.0f, &room_x, &room_up);
    CHECK(room_x == 0.0f && room_up == 0.0f);
    /* A spread or a floor that is not a number: no room, and never a room that is none. */
    const float no_number = nanf("");
    room_x = room_up = -1.0f;
    eyes_stage_round_rooms(&s_eyes, no_number, 0.0f, &room_x, &room_up);
    CHECK(room_x == 0.0f && room_up == 0.0f);
    room_x = room_up = -1.0f;
    eyes_stage_round_rooms(&s_eyes, EYES_SPACING_PX, no_number, &room_x, &room_up);
    CHECK(room_x == 0.0f && room_up == 0.0f);
    /* A pair written the other way round is the same pair. */
    float mirrored_x = -1.0f;
    float mirrored_up = -1.0f;
    eyes_stage_round_rooms(&s_eyes, EYES_SPACING_PX, 0.0f, &room_x, &room_up);
    eyes_stage_round_rooms(&s_eyes, -EYES_SPACING_PX, 0.0f, &mirrored_x, &mirrored_up);
    CHECK(room_x > 0.0f && mirrored_x == room_x && mirrored_up == room_up);
}

/* Held off the disc, the pair comes back towards its middle by the least move that puts it in:
 * onto the arc, never further in (moved a pixel further out, it comes back to the same place). */
static void off_the_disc_the_pair_comes_back_onto_the_arc(void)
{
    const float ways[][2] = {{0.6f, 0.8f}, {-0.6f, 0.8f}, {0.6f, -0.8f}, {-0.8f, -0.6f},
                             {0.0f, 1.0f}, {0.0f, -1.0f}};
    for (size_t w = 0; w < sizeof(ways) / sizeof(ways[0]); w++) {
        start_face(true);
        eyes_pose_t pose = *eyes_pose(&s_eyes);
        for (int side = 0; side < EYES_COUNT; side++) {
            pose.eye[side].cx += 400.0f * ways[w][0];
            pose.eye[side].cy += 400.0f * ways[w][1];
        }
        eyes_stage_keep(&s_eyes, &pose, false);
        const float out_x = 0.5f * (pose.eye[EYES_LEFT].cx + pose.eye[EYES_RIGHT].cx) - RADIUS;
        const float out_y = 0.5f * (pose.eye[EYES_LEFT].cy + pose.eye[EYES_RIGHT].cy) - RADIUS;
        const float out = sqrtf(out_x * out_x + out_y * out_y);
        CHECK(out > 50.0f); /* by the arc, not back in the middle */
        if (!(out > 0.0f)) {
            continue;
        }
        eyes_pose_t further = pose;
        for (int side = 0; side < EYES_COUNT; side++) {
            further.eye[side].cx += out_x / out;
            further.eye[side].cy += out_y / out;
        }
        eyes_stage_keep(&s_eyes, &further, false);
        for (int side = 0; side < EYES_COUNT; side++) {
            CHECK_NEAR(further.eye[side].cx, pose.eye[side].cx, 0.1f);
            CHECK_NEAR(further.eye[side].cy, pose.eye[side].cy, 0.1f);
        }
    }
}

/* A finger at the edge of the disc, all round, draws the gaze there: never past the edge. */
static void a_finger_anywhere_keeps_the_eyes_in_the_disc(void)
{
    start_face(true);
    long off = 0;
    for (int k = 0; k < 16; k++) {
        const float angle = 6.2831853f * (float)k / 16.0f;
        const eyes_inputs_t finger = {.gravity_y = 1.0f,
                                      .finger_down = true,
                                      .finger_x = RADIUS + 228.0f * cosf(angle),
                                      .finger_y = RADIUS + 228.0f * sinf(angle)};
        off += hold(&finger, 1.2f, 4);
    }
    if (off != 0) {
        printf("  finger: %ld pixels off the disc\n", off);
    }
    CHECK(off == 0);
}

/* Every scene played to its end (a loop for as long), its frames on the screen looked at. */
static void every_scene_stays_in_the_disc(void)
{
    long off = 0;
    for (int scene = 0; scene < EYES_SCENE_COUNT; scene++) {
        start_face(true);
        const eyes_inputs_t upright = {.gravity_y = 1.0f};
        eyes_feed(&s_eyes, &upright);
        eyes_play_scene(&s_eyes, (eyes_scene_id_t)scene);
        long scene_off = 0;
        eyes_status_t playing = {.reaction_scene = scene};
        int over = 0; /* frames since its end: the eyes on their way back to rest */
        for (int i = 0; i < 60 * 15 && over < 60; i++) {
            scene_off += frame(i, 3);
            eyes_get_status(&s_eyes, &playing);
            over += playing.reaction_scene != scene ? 1 : 0;
        }
        CHECK(over == 60);
        if (scene_off != 0) {
            printf("  scene %d: %ld pixels off the disc\n", scene, scene_off);
        }
        off += scene_off;
    }
    CHECK(off == 0);
}

/* The face looks at its light where the dot is: up, on a round screen. Whichever its screen, the
 * face says it plays the scene it was asked for (its variant for the screen is its own affair). */
static void the_light_is_looked_at_where_it_is(void)
{
    for (int top = 0; top < 2; top++) {
        start_face(top != 0);
        const eyes_inputs_t upright = {.gravity_y = 1.0f};
        eyes_feed(&s_eyes, &upright);
        eyes_play_scene(&s_eyes, EYES_SCENE_CHECK_LIGHT);
        for (int i = 0; i < 45; i++) { /* 0.75 s: into its first look */
            eyes_update(&s_eyes, FRAME_US);
            eyes_presented(&s_eyes);
        }
        eyes_status_t status;
        eyes_get_status(&s_eyes, &status);
        CHECK(status.reaction_scene == EYES_SCENE_CHECK_LIGHT);
        if (top != 0) {
            CHECK(fabsf(status.look_x) < 0.1f && status.look_y < -0.8f);
        } else {
            CHECK(status.look_x > 0.7f && status.look_y < -0.8f); /* the top right corner */
        }
    }
}

/* --- Layers ----------------------------------------------------------------------------------- */

static long lit_off(const uint8_t *cover)
{
    long off = 0;
    for (int y = 0; y < H; y++) {
        for (int x = 0; x < W; x++) {
            off += cover[y * W + x] != 0 && !whole_in_disc(x, y) ? 1 : 0;
        }
    }
    return off;
}

/* How far in the disc's edge is along a strip of the screen: at the farther of its top and its
 * bottom from the disc's middle, where the disc is the narrowest between them. */
static float disc_edge_along(float top, float bottom)
{
    const float far = fmaxf(fabsf(top - RADIUS), fabsf(bottom - RADIUS));
    return RADIUS - sqrtf(RADIUS * RADIUS - far * far);
}

static void the_dot_sits_at_the_top_and_in_the_disc(void)
{
    eyes_config_t eyes_cfg;
    layer_dot_config_t cfg;
    layer_notice_config_t notice_cfg;
    layer_card_config_t card_cfg;
    lay_out(true, &eyes_cfg, &cfg, &notice_cfg, &card_cfg);
    static layer_dot_t dot;
    layer_dot_init(&dot, &cfg, W, H, DISPLAY_GAMMA);
    layer_dot_set(&dot, true, true);
    static uint16_t pixels[W * H];
    long off = 0;
    for (int minute = 0; minute < 12; minute++) { /* every place of its walk */
        layer_dot_update(&dot, (float)DISPLAY_DOT_MOVE_MS);
        const layer_dot_look_t *look = layer_dot_look(&dot);
        CHECK(abs(look->cx - W / 2) <= DISPLAY_DOT_WANDER_PX);
        CHECK(look->cy <= DISPLAY_DOT_MARGIN_PX + DISPLAY_DOT_WANDER_PX);
        memset(pixels, 0, sizeof(pixels));
        const eyes_rect_t all = {0, 0, W, H};
        layer_dot_draw(&dot, &all, pixels, W);
        for (int y = 0; y < H; y++) {
            for (int x = 0; x < W; x++) {
                off += pixels[y * W + x] != 0 && !whole_in_disc(x, y) ? 1 : 0;
            }
        }
        layer_dot_presented(&dot);
    }
    CHECK(off == 0);
    eyes_rect_t box;
    CHECK(layer_dot_reach(&dot, &box) && abs(box.x + box.w / 2 - W / 2) <= 2);
}

static void the_clock_beside_the_top_dot_stays_in_the_disc(void)
{
    eyes_config_t eyes_cfg;
    layer_dot_config_t dot_cfg;
    layer_notice_config_t notice_cfg;
    layer_card_config_t card_cfg;
    lay_out(true, &eyes_cfg, &dot_cfg, &notice_cfg, &card_cfg);
    static layer_dot_t dot;
    layer_dot_init(&dot, &dot_cfg, W, H, DISPLAY_GAMMA);
    layer_dot_set(&dot, true, true);
    layer_dot_update(&dot, FRAME_MS);
    layer_clock_config_t cfg;
    layer_clock_config_default(&cfg);
    static layer_clock_t clock;
    layer_clock_init(&clock, &cfg, &text_font_small, W, H);
    layer_clock_set(&clock, true);
    layer_clock_set_note(&clock, "99,99 €"); /* the person's meter, under it */
    /* The widest it gets: hours. */
    for (float t = 0.0f; t < 3.0f * 3600.0f * 1000.0f; t += 997.0f * 60.0f) {
        layer_clock_update(&clock, 997.0f * 60.0f, layer_dot_look(&dot));
    }
    layer_clock_update(&clock, 1000.0f, layer_dot_look(&dot));
    memset(s_cover, 0, sizeof(s_cover));
    const eyes_rect_t all = {0, 0, W, H};
    layer_clock_draw(&clock, &all, s_cover, W);
    CHECK(layer_clock_look(&clock)->shown);
    CHECK(lit_off(s_cover) == 0);
}

/* While nothing is counted, the hour stands at the top dot's left and the date at its right:
 * every month of every language, at every place of the dot's walk, whole and in the disc. */
static void the_hour_and_every_date_beside_the_top_dot_stay_in_the_disc(void)
{
    eyes_config_t eyes_cfg;
    layer_dot_config_t dot_cfg;
    layer_notice_config_t notice_cfg;
    layer_card_config_t card_cfg;
    lay_out(true, &eyes_cfg, &dot_cfg, &notice_cfg, &card_cfg);
    static layer_dot_t dot;
    layer_dot_init(&dot, &dot_cfg, W, H, DISPLAY_GAMMA);
    layer_dot_set(&dot, true, false);
    layer_clock_config_t cfg;
    layer_clock_config_default(&cfg);
    static layer_clock_t clock;
    layer_clock_init(&clock, &cfg, &text_font_small, W, H);
    const eyes_rect_t all = {0, 0, W, H};
    long off = 0;
    int cut = 0;
    int not_at_its_right = 0;
    int unlit = 0;
    for (int place = 0; place < 9; place++) { /* its nine places, one a minute */
        layer_dot_update(&dot, (float)DISPLAY_DOT_MOVE_MS);
        for (int language = 0; language < TEXTS_LANGUAGE_COUNT; language++) {
            for (int month = 1; month <= 12; month++) {
                char date[LAYER_CLOCK_DATE_BYTES + 8];
                texts_date((texts_language_t)language, month, 28, date, sizeof(date));
                layer_clock_set_wall(&clock, "20:08", date);
                layer_clock_update(&clock, 1000.0f, layer_dot_look(&dot));
                const layer_clock_look_t *look = layer_clock_look(&clock);
                cut += strcmp(look->date, date) != 0 ? 1 : 0;
                not_at_its_right += look->date_x > layer_dot_look(&dot)->cx ? 0 : 1;
                memset(s_cover, 0, sizeof(s_cover));
                layer_clock_draw(&clock, &all, s_cover, W);
                off += lit_off(s_cover);
                long lit = 0;
                for (int i = 0; i < W * H; i++) {
                    lit += s_cover[i] != 0 ? 1 : 0;
                }
                unlit += lit < 100 ? 1 : 0;
            }
        }
    }
    CHECK(off == 0);
    CHECK(cut == 0 && not_at_its_right == 0 && unlit == 0);
}

static void every_notice_fits_the_disc_whole(void)
{
    eyes_config_t eyes_cfg;
    layer_dot_config_t dot_cfg;
    layer_notice_config_t cfg;
    layer_card_config_t card_cfg;
    lay_out(true, &eyes_cfg, &dot_cfg, &cfg, &card_cfg);
    static layer_notice_t notice;
    long off = 0;
    int cut = 0;
    for (int id = 0; id < TEXT_COUNT; id++) {
        for (int language = 0; language < TEXTS_LANGUAGE_COUNT; language++) {
            layer_notice_init(&notice, &cfg, &text_font, W, H);
            const char *text = texts_get((text_id_t)id, (texts_language_t)language);
            layer_notice_show(&notice, text);
            layer_notice_update(&notice, DISPLAY_NOTICE_FADE_IN_MS + 100.0f);
            cut += strcmp(layer_notice_text(&notice), text) == 0 ? 0 : 1;
            memset(s_cover, 0, sizeof(s_cover));
            const eyes_rect_t all = {0, 0, W, H};
            layer_notice_draw(&notice, &all, s_cover, W);
            off += lit_off(s_cover);
        }
    }
    CHECK(off == 0);
    CHECK(cut == 0);
    /* A line longer than any is cut to the disc, still whole on it. */
    layer_notice_init(&notice, &cfg, &text_font, W, H);
    layer_notice_show(&notice, "Une notice bien trop longue pour tenir sur la corde de ce disque");
    layer_notice_update(&notice, DISPLAY_NOTICE_FADE_IN_MS + 100.0f);
    memset(s_cover, 0, sizeof(s_cover));
    const eyes_rect_t all = {0, 0, W, H};
    layer_notice_draw(&notice, &all, s_cover, W);
    CHECK(lit_off(s_cover) == 0);
}

/** The card's bars on the device: the volume, the microphone's level, the panel's light. */
#define CARD_BARS 3

/* The device's bars in a language, each at its widest value. */
static void card_bars(layer_card_bar_t bars[CARD_BARS], texts_language_t lang)
{
    const text_id_t labels[CARD_BARS] = {TEXT_CARD_VOLUME, TEXT_CARD_MIC, TEXT_CARD_LIGHT};
    for (int b = 0; b < CARD_BARS; b++) {
        bars[b] = (layer_card_bar_t){.value = 100};
        snprintf(bars[b].label, sizeof(bars[b].label), "%s", texts_get(labels[b], lang));
        snprintf(bars[b].pattern, sizeof(bars[b].pattern), "%s",
                 texts_get(TEXT_VOLUME_VALUE, lang));
    }
    bars[CARD_BARS - 1].lowest = DISPLAY_BRIGHTNESS_LEVEL_MIN_PERCENT;
}

/* The card drawn whole into s_cover; how many pixels it lights. */
static long draw_card(const layer_card_t *card)
{
    memset(s_cover, 0, sizeof(s_cover));
    const eyes_rect_t all = {0, 0, W, H};
    layer_card_draw(card, &all, s_cover, W);
    long lit = 0;
    for (int i = 0; i < W * H; i++) {
        lit += s_cover[i] != 0 ? 1 : 0;
    }
    return lit;
}

/* The status card's two pages, in every language: its rows with their widest values (the power
 * while it charges, a long network name), then its bars at theirs, whole in the disc, the two
 * dots that say the page with them. On the bars each line holds its name and its value apart, and
 * each track is long enough to slide a finger along. */
static void the_status_card_fits_the_disc(void)
{
    eyes_config_t eyes_cfg;
    layer_dot_config_t dot_cfg;
    layer_notice_config_t notice_cfg;
    layer_card_config_t cfg;
    lay_out(true, &eyes_cfg, &dot_cfg, &notice_cfg, &cfg);
    static layer_card_t card;
    for (int language = 0; language < TEXTS_LANGUAGE_COUNT; language++) {
        const texts_language_t lang = (texts_language_t)language;
        layer_card_init(&card, &cfg, &text_font_small, W, H);
        layer_card_row_t rows[5];
        const text_id_t labels[5] = {TEXT_CARD_WIFI, TEXT_CARD_LIA, TEXT_CARD_SESSION,
                                     TEXT_CARD_POWER, TEXT_CARD_VERSION};
        for (int r = 0; r < 5; r++) {
            snprintf(rows[r].label, sizeof(rows[r].label), "%s", texts_get(labels[r], lang));
            snprintf(rows[r].value, sizeof(rows[r].value), "%s", texts_get(TEXT_NOT_YET, lang));
        }
        snprintf(rows[0].value, sizeof(rows[0].value), "%s", "Livebox-Maison-5G-Salon");
        snprintf(rows[3].value, sizeof(rows[3].value), "%s 100 %%",
                 texts_get(TEXT_POWER_CHARGING, lang));
        layer_card_bar_t bars[CARD_BARS];
        card_bars(bars, lang);
        layer_card_show(&card, rows, 5, bars, CARD_BARS);
        layer_card_update(&card, FRAME_MS, true);
        CHECK(layer_card_hides_face(&card) && card.page == LAYER_CARD_ROWS);
        CHECK(draw_card(&card) > 1000);
        CHECK(lit_off(s_cover) == 0);
        const int dots_y = H - DISPLAY_CARD_PAGE_DOT_BOTTOM_PX;
        CHECK(s_cover[dots_y * W + W / 2 - DISPLAY_CARD_PAGE_DOT_GAP_PX / 2] == 255);
        /* Asked on: its bars, once the dark is given. */
        layer_card_next(&card);
        layer_card_update(&card, FRAME_MS, true);
        CHECK(layer_card_hides_face(&card) && card.page == LAYER_CARD_BARS);
        CHECK(draw_card(&card) > 1000);
        CHECK(lit_off(s_cover) == 0);
        CHECK(s_cover[dots_y * W + W / 2 + DISPLAY_CARD_PAGE_DOT_GAP_PX / 2] == 255);
        for (int b = 0; b < CARD_BARS; b++) {
            const layer_card_bar_state_t *bar = &card.bars[b];
            char value[LAYER_CARD_MAX_BYTES];
            texts_with_number(bar->pattern, bar->value, value, sizeof(value));
            const int line = bar->track_x1 - bar->track_x0 + 2 * DISPLAY_CARD_KNOB_PX;
            CHECK(text_width(&text_font_small, bar->label) + DISPLAY_CARD_GAP_PX +
                      text_width(&text_font_small, value) <=
                  line);
            CHECK(bar->track_x1 - bar->track_x0 >= W / 3);
            /* One under the other and as long as each other, though the disc is wider in its
             * middle: the same slide moves each of them by as much. */
            CHECK(bar->track_x0 == card.bars[0].track_x0 && bar->track_x1 == card.bars[0].track_x1);
            /* Each keeps its margin from the disc's edge, from its name's top to its knob's
             * bottom. */
            const float edge = disc_edge_along((float)(bar->baseline - text_font_small.ascent),
                                               (float)(bar->track_y + DISPLAY_CARD_KNOB_PX));
            CHECK((float)(bar->track_x0 - DISPLAY_CARD_KNOB_PX) >=
                  edge + (float)DISPLAY_CARD_BAR_MARGIN_PX - 2.0f);
        }
        /* ... and no more than it needs: the first and the last take all the room they have. */
        const layer_card_bar_state_t *first = &card.bars[0];
        const float first_edge = disc_edge_along((float)(first->baseline - text_font_small.ascent),
                                                 (float)(first->track_y + DISPLAY_CARD_KNOB_PX));
        CHECK((float)(first->track_x0 - DISPLAY_CARD_KNOB_PX) <=
              first_edge + (float)DISPLAY_CARD_BAR_MARGIN_PX + 4.0f);
    }
}

/* The card's labels are whole on either screen, in every language, its bars on the page after:
 * each row is laid in its own room (on the disc, its chord), so the narrow top does not cut the
 * labels of the wider rows under it; a value too long is what gives way, in its own row, and on
 * the disc nothing it lights is off it, a network name of the longest Wi-Fi allows (32 bytes)
 * included. */
static void the_card_s_labels_are_whole_on_either_screen(void)
{
    for (int round = 0; round < 2; round++) {
        eyes_config_t eyes_cfg;
        layer_dot_config_t dot_cfg;
        layer_notice_config_t notice_cfg;
        layer_card_config_t cfg;
        lay_out(round == 1, &eyes_cfg, &dot_cfg, &notice_cfg, &cfg);
        const int w = round == 1 ? W : 368;
        const int h = round == 1 ? H : 448;
        static layer_card_t card;
        for (int language = 0; language < TEXTS_LANGUAGE_COUNT; language++) {
            const texts_language_t lang = (texts_language_t)language;
            for (int longest = 0; longest < 3; longest++) {
                layer_card_init(&card, &cfg, &text_font_small, w, h);
                layer_card_row_t rows[5];
                const text_id_t labels[5] = {TEXT_CARD_WIFI, TEXT_CARD_LIA, TEXT_CARD_SESSION,
                                             TEXT_CARD_POWER, TEXT_CARD_VERSION};
                for (int r = 0; r < 5; r++) {
                    snprintf(rows[r].label, sizeof(rows[r].label), "%s", texts_get(labels[r], lang));
                    snprintf(rows[r].value, sizeof(rows[r].value), "%s",
                             texts_get(TEXT_NOT_YET, lang));
                }
                snprintf(rows[3].value, sizeof(rows[3].value), "%s",
                         texts_get(TEXT_POWER_MAINS, lang));
                snprintf(rows[4].value, sizeof(rows[4].value), "%s", "0.2.0");
                if (longest) {
                    snprintf(rows[0].value, sizeof(rows[0].value), "%s",
                             longest == 2 ? "Livebox-Maison-5G-Salon-Etage-2B"
                                          : "Livebox-Maison-5G-Salon");
                    snprintf(rows[1].value, sizeof(rows[1].value), "%s",
                             texts_get(TEXT_ADDRESS_REFUSED, lang));
                    snprintf(rows[2].value, sizeof(rows[2].value), "2:07 %s %s", "\xe2\x80\x94",
                             texts_get(TEXT_NOTICE_CONNECTION_LOST, lang));
                    snprintf(rows[3].value, sizeof(rows[3].value), "%s 100 %%",
                             texts_get(TEXT_POWER_CHARGING, lang));
                }
                layer_card_bar_t bars[CARD_BARS];
                card_bars(bars, lang);
                layer_card_show(&card, rows, 5, bars, CARD_BARS);
                for (int r = 0; r < 5; r++) {
                    if (strcmp(card.rows[r].label, rows[r].label) != 0) {
                        printf("    cut on the %s screen, language %d%s: \"%s\" for \"%s\"\n",
                               round ? "round" : "1.8", language, longest ? ", longest values" : "",
                               card.rows[r].label, rows[r].label);
                    }
                    CHECK(strcmp(card.rows[r].label, rows[r].label) == 0);
                }
                if (round == 1) {
                    layer_card_update(&card, FRAME_MS, true);
                    CHECK(layer_card_hides_face(&card));
                    memset(s_cover, 0, sizeof(s_cover));
                    const eyes_rect_t all = {0, 0, W, H};
                    layer_card_draw(&card, &all, s_cover, W);
                    CHECK(lit_off(s_cover) == 0);
                }
            }
        }
    }
}

/* A card of as many rows as it holds, each with a label that takes a little more than half the
 * widest row's room and a value too long for any row. Alone on their page the device's own rows
 * sit in the wide middle of the disc; these reach where it narrows. Each row is laid in its own
 * room, the first and the last too: the line between the two columns moves right as far as their
 * labels need, every label stays whole (its limit is the widest row's, not the first's), each
 * value gives way in its own row, and nothing reaches into a row's margin. */
static void every_row_keeps_to_its_own_room_on_the_disc(void)
{
    eyes_config_t eyes_cfg;
    layer_dot_config_t dot_cfg;
    layer_notice_config_t notice_cfg;
    layer_card_config_t cfg;
    lay_out(true, &eyes_cfg, &dot_cfg, &notice_cfg, &cfg);
    static layer_card_t card;
    layer_card_init(&card, &cfg, &text_font_small, W, H);
    const int count = LAYER_CARD_MAX_ROWS;
    const int line = text_font_small.ascent + text_font_small.descent;
    const float margin = (float)DISPLAY_CARD_MARGIN_PX;
    layer_card_row_t rows[LAYER_CARD_MAX_ROWS];
    for (int r = 0; r < count; r++) {
        snprintf(rows[r].label, sizeof(rows[r].label), "%s", "n");
        snprintf(rows[r].value, sizeof(rows[r].value), "%s", "Livebox-Maison-5G-Salon-Etage-2B");
    }
    /* Where the rows are, read off a first showing: centred, the middle ones the widest. */
    layer_card_show(&card, rows, count, NULL, 0);
    float edges[LAYER_CARD_MAX_ROWS];
    float widest = 0.0f;
    float narrowest = (float)W;
    for (int r = 0; r < count; r++) {
        const float top = (float)(card.first_baseline - text_font_small.ascent +
                                  r * DISPLAY_CARD_ROW_PX);
        edges[r] = disc_edge_along(top, top + (float)line);
        const float room = (float)W - 2.0f * (edges[r] + margin);
        widest = room > widest ? room : widest;
        narrowest = room < narrowest ? room : narrowest;
    }
    CHECK(narrowest < widest - 20.0f); /* the disc does narrow the first and the last */
    char label[LAYER_CARD_MAX_BYTES] = "";
    for (size_t n = 0; n + 2 < sizeof(label) &&
                       (float)text_width(&text_font_small, label) < 0.52f * widest;
         n++) {
        label[n] = 'n';
        label[n + 1] = '\0';
    }
    CHECK((float)text_width(&text_font_small, label) > 0.55f * narrowest);
    for (int r = 0; r < count; r++) {
        snprintf(rows[r].label, sizeof(rows[r].label), "%s", label);
    }
    layer_card_show(&card, rows, count, NULL, 0);
    layer_card_update(&card, FRAME_MS, true);
    CHECK(layer_card_hides_face(&card));
    for (int r = 0; r < count; r++) {
        CHECK(strcmp(card.rows[r].label, label) == 0);
        CHECK((float)card.label_x[r] >= edges[r] + margin - 2.0f);
        CHECK((float)(card.value_x + text_width(&text_font_small, card.rows[r].value)) <=
              (float)W - edges[r] - margin + 2.0f);
        CHECK(strstr(card.rows[r].value, "\xE2\x80\xA6") != NULL);
    }
    /* Each in its own row: where the disc is narrower, the value is cut shorter. */
    CHECK(text_width(&text_font_small, card.rows[0].value) <
          text_width(&text_font_small, card.rows[count / 2].value));
    CHECK(draw_card(&card) > 1000);
    CHECK(lit_off(s_cover) == 0);
}

int main(void)
{
    RUN(a_screen_is_laid_out_for_its_shape);
    RUN(the_eyes_rest_as_far_above_the_middle_on_every_screen);
    RUN(every_film_stays_in_the_disc);
    RUN(turned_any_way_the_eyes_stay_in_the_disc);
    RUN(on_a_side_the_eyes_land_on_the_arc);
    RUN(the_place_of_a_fall_touches_the_arc_at_its_floor);
    RUN(the_rooms_of_a_fall_end_on_the_arc);
    RUN(off_the_disc_the_pair_comes_back_onto_the_arc);
    RUN(a_finger_anywhere_keeps_the_eyes_in_the_disc);
    RUN(every_scene_stays_in_the_disc);
    RUN(the_light_is_looked_at_where_it_is);
    RUN(the_dot_sits_at_the_top_and_in_the_disc);
    RUN(the_clock_beside_the_top_dot_stays_in_the_disc);
    RUN(the_hour_and_every_date_beside_the_top_dot_stay_in_the_disc);
    RUN(every_notice_fits_the_disc_whole);
    RUN(the_status_card_fits_the_disc);
    RUN(the_card_s_labels_are_whole_on_either_screen);
    RUN(every_row_keeps_to_its_own_room_on_the_disc);
    return test_summary("test_round_screen");
}

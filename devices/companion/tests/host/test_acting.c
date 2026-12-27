/* sources: components/eyes_core/src */
/* The acting: what makes two rectangles move like something alive rather than like a picture
 * that is slid about. A fast look draws the eyes out along it and squeezes them across, their
 * area kept; an eye that lands, or that a finger pokes, flattens and wobbles like jelly; an eye
 * opens a little too far after a blink; the eye on the side a look goes to arrives first, and the
 * lids after the eye; eyes that grow move apart; a look the face decides on its own winds up
 * first and travels on a curve, which a look that answers something never does, nor any look of
 * a conversation. */
#include "eyes/eyes.h"

#include <string.h>

#include "../../components/eyes_core/src/eyes_internal.h" /* the stage's own rule */
#include "constants.h"
#include "test.h"

#define SCREEN_W 368
#define SCREEN_H 448
#define FRAME_US 16667u
#define EYES_Y (0.5f * (float)SCREEN_H - EYES_CENTER_ABOVE_MIDDLE_PX)

static eyes_sprites_t s_sprites;
static eyes_t s_eyes;
static eyes_t s_other;

/* A face with no scene of its own and no sleep. `plain` holds what has its own tests and would
 * blur a measure of shape: the breath, the sizes the gaze gives each eye, and the blinks that
 * stop short or come twice. */
static void start(eyes_t *eyes, uint32_t seed, bool plain)
{
    eyes_config_t cfg;
    eyes_config_default(&cfg, SCREEN_W, SCREEN_H);
    cfg.sprites = &s_sprites;
    cfg.idle_scene_min_ms = -1.0f;
    cfg.sleep_after_ms = -1.0f;
    if (plain) {
        cfg.breath_scale = 0.0f;
        cfg.gaze_perspective = 0.0f;
        cfg.gaze_open_follow = 0.0f;
        cfg.blink_partial_percent = 0.0f;
        cfg.blink_double_percent = 0.0f;
    }
    eyes_init(eyes, &cfg, seed);
}

static void frame(eyes_t *eyes)
{
    eyes_update(eyes, FRAME_US);
    eyes_presented(eyes);
}

static void advance(eyes_t *eyes, float seconds)
{
    const int frames = (int)(seconds * 1000000.0f / (float)FRAME_US);
    for (int i = 0; i < frames; i++) {
        frame(eyes);
    }
}

static eyes_status_t status(const eyes_t *eyes)
{
    eyes_status_t out;
    eyes_get_status(eyes, &out);
    return out;
}

static bool blinks(const eyes_t *eyes)
{
    const eyes_status_t now = status(eyes);
    return now.blinking[EYES_LEFT] || now.blinking[EYES_RIGHT];
}

static void wait_for_open_eyes(eyes_t *eyes)
{
    for (int waited = 0; blinks(eyes) && waited < 120; waited++) {
        frame(eyes);
    }
}

static void finger_at(eyes_t *eyes, float x, float y)
{
    const eyes_inputs_t finger = {.finger_down = true, .finger_x = x, .finger_y = y,
                                  .gravity_y = 1.0f};
    eyes_feed(eyes, &finger);
}

static void no_finger(eyes_t *eyes)
{
    const eyes_inputs_t none = {.gravity_y = 1.0f};
    eyes_feed(eyes, &none);
}

static float area_of(const eyes_shape_t *eye)
{
    return eye->hw * eye->hh;
}

static float spacing(const eyes_t *eyes)
{
    const eyes_pose_t *pose = eyes_pose(eyes);
    return pose->eye[EYES_RIGHT].cx - pose->eye[EYES_LEFT].cx;
}

/* --- Stretch -------------------------------------------------------------------------------- */

/* A face whose shape only the gaze changes: a blink's pop, which has its own test, is held (it
 * outlasts the blink, and would be read as a stretch). */
static void start_gazing(eyes_t *eyes, uint32_t seed)
{
    start(eyes, seed, true);
    eyes_tunables(eyes)->jelly_blink_pop = 0.0f;
}

static void a_fast_look_stretches_the_eyes_and_keeps_their_area(void)
{
    start_gazing(&s_eyes, 1);
    finger_at(&s_eyes, 0.0f, EYES_Y);
    advance(&s_eyes, 1.5f);
    wait_for_open_eyes(&s_eyes);
    const eyes_shape_t *eye = &eyes_pose(&s_eyes)->eye[EYES_LEFT];
    const float still = eye->hw / eye->hh;
    const float area = area_of(eye);
    finger_at(&s_eyes, 368.0f, EYES_Y);
    float widest = 0.0f;
    float area_off = 0.0f;
    for (int i = 0; i < 24; i++) {
        frame(&s_eyes);
        if (blinks(&s_eyes)) {
            continue; /* a blink flattens the eye a little: its own matter */
        }
        widest = fmaxf(widest, eye->hw / eye->hh);
        area_off = fmaxf(area_off, fabsf(area_of(eye) / area - 1.0f));
    }
    printf("     a sweep of the gaze makes an eye up to %.0f %% wider for its height\n",
           (double)(100.0f * (widest / still - 1.0f)));
    /* Seen: the smear an animator draws on a fast move. Not so much that the eye is another. */
    CHECK(widest > still * 1.15f && widest < still * 1.45f);
    /* What it gains in width it gives up in height: the same eye, pulled. */
    CHECK(area_off < 0.03f);
    advance(&s_eyes, 1.5f);
    wait_for_open_eyes(&s_eyes);
    CHECK_NEAR(eye->hw / eye->hh, still, 0.02f);
}

static void a_look_upwards_stretches_them_the_other_way(void)
{
    start_gazing(&s_eyes, 2);
    finger_at(&s_eyes, 184.0f, 448.0f);
    advance(&s_eyes, 1.5f);
    wait_for_open_eyes(&s_eyes);
    const eyes_shape_t *eye = &eyes_pose(&s_eyes)->eye[EYES_LEFT];
    const float still = eye->hw / eye->hh;
    finger_at(&s_eyes, 184.0f, 0.0f);
    float tallest = 1000.0f;
    for (int i = 0; i < 24; i++) {
        frame(&s_eyes);
        if (!blinks(&s_eyes)) {
            tallest = fminf(tallest, eye->hw / eye->hh);
        }
    }
    CHECK(tallest < still * 0.88f);
}

static void a_slow_look_stretches_nothing(void)
{
    /* The finger crosses the screen in four seconds: the eyes follow, undeformed. */
    start_gazing(&s_eyes, 3);
    finger_at(&s_eyes, 0.0f, EYES_Y);
    advance(&s_eyes, 1.5f);
    wait_for_open_eyes(&s_eyes);
    const eyes_shape_t *eye = &eyes_pose(&s_eyes)->eye[EYES_LEFT];
    const float still = eye->hw / eye->hh;
    float off = 0.0f;
    for (int i = 0; i < 240; i++) {
        finger_at(&s_eyes, 368.0f * (float)i / 240.0f, EYES_Y);
        frame(&s_eyes);
        if (!blinks(&s_eyes)) {
            off = fmaxf(off, fabsf(eye->hw / eye->hh / still - 1.0f));
        }
    }
    CHECK(off < 0.04f);
}

/* --- Jelly ---------------------------------------------------------------------------------- */

/* A face standing upright, eyes open, whose gaze moves nothing and stretches nothing (it has its
 * own tests): what changes an eye's shape here is what happens to it. */
static void stand(eyes_t *eyes, uint32_t seed)
{
    start(eyes, seed, true);
    eyes_tunables(eyes)->gaze_range_x_px = 0.0f;
    eyes_tunables(eyes)->gaze_range_y_px = 0.0f;
    eyes_tunables(eyes)->squash_gain = 0.0f;
    no_finger(eyes);
    advance(eyes, 1.5f);
    wait_for_open_eyes(eyes);
}

/* The device is turned: gravity pulls along the screen's width by `pull` (1: a quarter turn, the
 * right edge down). */
static void turn(eyes_t *eyes, float pull)
{
    const eyes_inputs_t turned = {.gravity_x = pull, .gravity_y = sqrtf(1.0f - pull * pull)};
    eyes_feed(eyes, &turned);
}

/* The width of one eye over the time that follows something, as shares of its width at rest. */
typedef struct {
    float least;
    float most_after_least;
    float area_off;
} wobble_t;

static wobble_t watch_width(eyes_t *eyes, eyes_side_t side, int frames, uint32_t frame_us)
{
    const eyes_shape_t *eye = &eyes_pose(eyes)->eye[side];
    const float rest = eye->hw;
    const float rest_area = area_of(eye);
    wobble_t wobble = {.least = 1.0e9f, .most_after_least = 0.0f};
    for (int i = 0; i < frames; i++) {
        eyes_update(eyes, frame_us);
        eyes_presented(eyes);
        if (blinks(eyes)) {
            continue;
        }
        const float width = eye->hw / rest;
        if (width < wobble.least) {
            wobble.least = width;
            wobble.most_after_least = width;
        }
        wobble.most_after_least = fmaxf(wobble.most_after_least, width);
        wobble.area_off = fmaxf(wobble.area_off, fabsf(area_of(eye) / rest_area - 1.0f));
    }
    return wobble;
}

static void an_eye_that_lands_flattens_and_wobbles(void)
{
    /* The right edge down: the right eye falls to it, flattens against it as it lands (narrower
     * along its fall, taller across), springs back past its shape, and settles. */
    stand(&s_eyes, 4);
    const eyes_shape_t *eye = &eyes_pose(&s_eyes)->eye[EYES_RIGHT];
    const float rest = eye->hw;
    turn(&s_eyes, 1.0f);
    const wobble_t wobble = watch_width(&s_eyes, EYES_RIGHT, 60, FRAME_US);
    printf("     landing, an eye goes down to %.0f %% of its width, back up to %.0f %%\n",
           (double)(100.0f * wobble.least), (double)(100.0f * wobble.most_after_least));
    CHECK(wobble.least < 0.93f);             /* flattened: seen */
    CHECK(wobble.least > 0.70f);             /* not crushed */
    CHECK(wobble.most_after_least > 1.015f); /* past its shape, once: jelly, not putty */
    CHECK(wobble.area_off < 0.05f);          /* what it loses one way it gains the other */
    advance(&s_eyes, 1.5f);
    wait_for_open_eyes(&s_eyes);
    CHECK_NEAR(eye->hw, rest, 0.5f);
}

static void a_landed_eye_flattens_against_the_edge_it_fell_to(void)
{
    /* Flattened, the eye keeps its side on the edge it landed on: it is pressed against it, not
     * shrunk in mid-air. Beside a twin whose eyes are of stone: frame for frame, the side of the
     * low eye that is on the edge is where the stone one's is. */
    eyes_t *faces[2] = {&s_eyes, &s_other};
    for (int i = 0; i < 2; i++) {
        stand(faces[i], 5);
    }
    eyes_tunables(&s_other)->jelly_landing = 0.0f;
    const eyes_shape_t *eye = &eyes_pose(&s_eyes)->eye[EYES_RIGHT];
    const eyes_shape_t *stone = &eyes_pose(&s_other)->eye[EYES_RIGHT];
    turn(&s_eyes, 1.0f);
    turn(&s_other, 1.0f);
    float flattest = 1.0f;
    float edge_off = 0.0f;
    float centre_off = 0.0f;
    for (int i = 0; i < 40; i++) {
        frame(&s_eyes);
        frame(&s_other);
        flattest = fminf(flattest, eye->hw / stone->hw);
        edge_off = fmaxf(edge_off, fabsf((eye->cx + eye->hw) - (stone->cx + stone->hw)));
        centre_off = fmaxf(centre_off, fabsf(eye->cx - stone->cx));
    }
    CHECK(flattest < 0.93f);
    CHECK(edge_off < 0.4f);   /* a step of the drawing's grid at most */
    CHECK(centre_off > 2.0f); /* its centre moved: it is the edge that held */
}

static void upside_down_an_eye_flattens_against_the_top(void)
{
    /* The device turned over: the eyes fall to the top of the screen and flatten against it,
     * shorter and wider this time, their upper side where a stone eye's is. */
    eyes_t *faces[2] = {&s_eyes, &s_other};
    for (int i = 0; i < 2; i++) {
        stand(faces[i], 24);
    }
    eyes_tunables(&s_other)->jelly_landing = 0.0f;
    const eyes_shape_t *eye = &eyes_pose(&s_eyes)->eye[EYES_LEFT];
    const eyes_shape_t *stone = &eyes_pose(&s_other)->eye[EYES_LEFT];
    const eyes_inputs_t over = {.gravity_y = -1.0f};
    eyes_feed(&s_eyes, &over);
    eyes_feed(&s_other, &over);
    float flattest = 1.0f;
    float widest = 1.0f;
    float edge_off = 0.0f;
    float centre_off = 0.0f;
    for (int i = 0; i < 40; i++) {
        frame(&s_eyes);
        frame(&s_other);
        flattest = fminf(flattest, eye->hh / stone->hh);
        widest = fmaxf(widest, eye->hw / stone->hw);
        edge_off = fmaxf(edge_off, fabsf((eye->cy - eye->hh) - (stone->cy - stone->hh)));
        centre_off = fmaxf(centre_off, fabsf(eye->cy - stone->cy));
    }
    CHECK(flattest < 0.93f && widest > 1.07f);
    CHECK(edge_off < 0.4f);
    CHECK(centre_off > 2.0f);
}

static void bouncing_and_wobbling_an_eye_never_goes_through_the_edge_it_fell_to(void)
{
    /* The whole landing as it is played: the eye bounces off the edge and its shape wobbles, and
     * its side on the edge is never further than where it comes to rest. */
    stand(&s_eyes, 16);
    const eyes_shape_t *eye = &eyes_pose(&s_eyes)->eye[EYES_RIGHT];
    turn(&s_eyes, 1.0f);
    float furthest = 0.0f;
    for (int i = 0; i < 60; i++) {
        frame(&s_eyes);
        furthest = fmaxf(furthest, eye->cx + eye->hw);
    }
    advance(&s_eyes, 3.0f);
    CHECK(furthest <= eye->cx + eye->hw + 0.6f);
    CHECK(furthest > (float)SCREEN_W - 40.0f); /* it did fall to the edge */
}

static void an_eye_lands_the_flatter_the_faster_it_falls(void)
{
    float least[2];
    const float pulls[2] = {0.45f, 1.0f};
    for (int i = 0; i < 2; i++) {
        stand(&s_eyes, 6);
        turn(&s_eyes, pulls[i]);
        least[i] = watch_width(&s_eyes, EYES_RIGHT, 60, FRAME_US).least;
    }
    CHECK(least[0] < 0.985f); /* a tilt is felt too */
    CHECK(least[1] < least[0] - 0.02f);
}

static void a_poked_eye_spreads_and_the_other_does_not(void)
{
    /* Two faces alike, but one has eyes of stone under a finger. The poked eye of the other
     * spreads under it, and wobbles; its other eye does what stone does. */
    eyes_t *faces[2] = {&s_eyes, &s_other};
    for (int i = 0; i < 2; i++) {
        start(faces[i], 7, true);
        finger_at(faces[i], 184.0f, EYES_Y);
        advance(faces[i], 1.5f);
        no_finger(faces[i]);
        advance(faces[i], 0.5f);
    }
    eyes_tunables(&s_other)->jelly_poke = 0.0f;
    const eyes_pose_t *pose = eyes_pose(&s_eyes);
    const eyes_pose_t *stone = eyes_pose(&s_other);
    const eyes_event_t poke = {
        .kind = EYES_EV_TAP, .x = pose->eye[EYES_LEFT].cx, .y = pose->eye[EYES_LEFT].cy};
    eyes_post_event(&s_eyes, &poke);
    eyes_post_event(&s_other, &poke);
    float spread = 0.0f;
    float squeezed = 0.0f;
    float other = 0.0f;
    for (int i = 0; i < 40; i++) {
        frame(&s_eyes);
        frame(&s_other);
        const float wider = pose->eye[EYES_LEFT].hw - stone->eye[EYES_LEFT].hw;
        spread = fmaxf(spread, wider);
        squeezed = fminf(squeezed, wider);
        other = fmaxf(other, fabsf(pose->eye[EYES_RIGHT].hw - stone->eye[EYES_RIGHT].hw));
    }
    printf("     under a finger an eye spreads by %.1f px, then narrows by %.1f\n",
           (double)spread, (double)-squeezed);
    CHECK(spread > 0.05f * EYES_HALF_WIDTH_PX);
    CHECK(spread < 0.20f * EYES_HALF_WIDTH_PX);
    CHECK(squeezed < -0.01f * EYES_HALF_WIDTH_PX); /* it wobbles back past its shape */
    CHECK(other == 0.0f);
    advance(&s_eyes, 2.0f);
    advance(&s_other, 2.0f);
    CHECK_NEAR(pose->eye[EYES_LEFT].hw, stone->eye[EYES_LEFT].hw, 0.3f);
}

/* The next blink of an eye, from its start to a third of a second after its end: the tallest the
 * eye gets, as a share of its height before, and how far its centre is from that of its twin, a
 * face alike that blinks without a pop (NULL: not looked at). */
typedef struct {
    float taller;
    float moved_px;
} pop_t;

static pop_t pop_of(eyes_t *eyes, eyes_t *twin, uint32_t frame_us)
{
    const eyes_shape_t *eye = &eyes_pose(eyes)->eye[EYES_LEFT];
    const float open = eye->hh;
    const int a_third = (int)(333333u / frame_us);
    pop_t pop = {0.0f, 0.0f};
    int after = 0;
    bool blinked = false;
    for (int waited = 0; after < a_third && waited < 2400; waited++) {
        eyes_update(eyes, frame_us);
        eyes_presented(eyes);
        if (twin != NULL) {
            eyes_update(twin, frame_us);
            eyes_presented(twin);
            pop.moved_px =
                fmaxf(pop.moved_px, fabsf(eye->cy - eyes_pose(twin)->eye[EYES_LEFT].cy));
        }
        const bool blinking = status(eyes).blinking[EYES_LEFT];
        blinked = blinked || blinking;
        if (blinked) {
            pop.taller = fmaxf(pop.taller, eye->hh / open);
            after += blinking ? 0 : 1;
        }
    }
    return pop;
}

/* A face whose gaze a finger holds at its middle, eyes open, between two blinks. */
static void start_looking_ahead(eyes_t *eyes, uint32_t seed)
{
    start(eyes, seed, true);
    finger_at(eyes, 184.0f, EYES_Y);
    advance(eyes, 1.5f);
    wait_for_open_eyes(eyes);
    advance(eyes, 0.5f);
}

static void an_eye_opens_a_little_too_far_after_a_blink(void)
{
    start_looking_ahead(&s_eyes, 8);
    start_looking_ahead(&s_other, 8);
    eyes_tunables(&s_other)->jelly_blink_pop = 0.0f;
    const eyes_shape_t *eye = &eyes_pose(&s_eyes)->eye[EYES_LEFT];
    const float open = eye->hh;
    const pop_t pop = pop_of(&s_eyes, &s_other, FRAME_US);
    printf("     reopening after a blink, an eye is up to %.1f %% taller than open\n",
           (double)(100.0f * (pop.taller - 1.0f)));
    CHECK(pop.taller > 1.02f); /* a pop: seen */
    CHECK(pop.taller < 1.10f); /* a pop, not a start */
    /* Standing, nothing holds the eye by a side: it opens around its middle, where the eye of a
     * face that does not pop is. The face does not bob (a face that bobs is one that speaks). */
    CHECK(pop.moved_px < 0.05f);
    advance(&s_eyes, 0.8f);
    wait_for_open_eyes(&s_eyes);
    advance(&s_eyes, 0.5f);
    CHECK_NEAR(eye->hh, open, 0.5f);
}

static void however_it_is_handled_an_eye_keeps_a_shape(void)
{
    /* Poked without end while the device is turned over and back: blows add up, and the eye is
     * still an eye. Against a face of stone handled the same: no eye more than its bound away
     * from the stone one, none of another area, nothing that is not a number. */
    eyes_t *faces[2] = {&s_eyes, &s_other};
    for (int i = 0; i < 2; i++) {
        stand(faces[i], 9);
    }
    eyes_config_t *stone_cfg = eyes_tunables(&s_other);
    stone_cfg->jelly_poke = 0.0f;
    stone_cfg->jelly_landing = 0.0f;
    stone_cfg->jelly_blink_pop = 0.0f;
    const eyes_pose_t *pose = eyes_pose(&s_eyes);
    const eyes_pose_t *stone = eyes_pose(&s_other);
    float furthest = 0.0f;
    float area_off = 0.0f;
    int unsound = 0;
    long compared = 0;
    for (int i = 0; i < 20 * 60; i++) {
        if (i % 3 == 0) {
            const eyes_event_t poke = {.kind = EYES_EV_TAP, .x = pose->eye[i % 2].cx,
                                       .y = pose->eye[i % 2].cy};
            eyes_post_event(&s_eyes, &poke);
            eyes_post_event(&s_other, &poke);
        }
        if (i % 9 == 0) {
            const float pull = (i / 9) % 2 == 0 ? 1.0f : -1.0f;
            turn(&s_eyes, pull);
            turn(&s_other, pull);
        }
        frame(&s_eyes);
        frame(&s_other);
        for (int side = 0; side < EYES_COUNT; side++) {
            const eyes_shape_t *eye = &pose->eye[side];
            const eyes_shape_t *of_stone = &stone->eye[side];
            unsound += isfinite(eye->hw) && isfinite(eye->hh) && isfinite(eye->cx) &&
                               isfinite(eye->cy)
                           ? 0
                           : 1;
            if (of_stone->hw < 8.0f || of_stone->hh < 8.0f) {
                continue; /* shut, or hidden: a few pixels say nothing of a share */
            }
            compared++;
            furthest = fmaxf(furthest, fabsf(eye->hw / of_stone->hw - 1.0f));
            area_off = fmaxf(area_off, fabsf(area_of(eye) / area_of(of_stone) - 1.0f));
        }
    }
    printf("     handled without end, an eye is at most %.0f %% from its shape\n",
           (double)(100.0f * furthest));
    CHECK(unsound == 0);
    CHECK(compared > 1000);
    CHECK(furthest > 0.10f);  /* it was handled: the bound below bounds something */
    CHECK(furthest < 0.30f);
    CHECK(area_off < 0.06f);
}

static void a_setting_out_of_all_measure_leaves_no_eye_flat_for_long(void)
{
    /* A tool may set anything while the face runs. A blow a thousand million times too hard is a
     * hard blow: the eye is back to its shape within a second, as after any other. And a spring
     * that is no number leaves the eye a shape. */
    eyes_t *faces[2] = {&s_eyes, &s_other};
    for (int i = 0; i < 2; i++) {
        stand(faces[i], 17);
    }
    eyes_tunables(&s_eyes)->jelly_poke = 1.0e9f;
    eyes_tunables(&s_other)->jelly_poke = 0.0f;
    const eyes_pose_t *pose = eyes_pose(&s_eyes);
    const eyes_pose_t *stone = eyes_pose(&s_other);
    const eyes_event_t poke = {
        .kind = EYES_EV_TAP, .x = pose->eye[EYES_LEFT].cx, .y = pose->eye[EYES_LEFT].cy};
    eyes_post_event(&s_eyes, &poke);
    eyes_post_event(&s_other, &poke);
    float spread = 0.0f;
    for (int i = 0; i < 60; i++) {
        frame(&s_eyes);
        frame(&s_other);
        spread = fmaxf(spread, pose->eye[EYES_LEFT].hw - stone->eye[EYES_LEFT].hw);
    }
    CHECK(spread > 0.15f * EYES_HALF_WIDTH_PX); /* a hard blow it was */
    CHECK_NEAR(pose->eye[EYES_LEFT].hw, stone->eye[EYES_LEFT].hw, 0.02f * EYES_HALF_WIDTH_PX);

    eyes_tunables(&s_eyes)->jelly_poke = EYES_JELLY_POKE;
    eyes_tunables(&s_eyes)->jelly_spring.damping_ratio = NAN;
    advance(&s_eyes, (float)EYES_TAP_MEMORY_MS / 1000.0f + 1.0f);
    eyes_post_event(&s_eyes, &poke);
    int unsound = 0;
    for (int i = 0; i < 90; i++) {
        frame(&s_eyes);
        for (int side = 0; side < EYES_COUNT; side++) {
            const eyes_shape_t *eye = &pose->eye[side];
            unsound += isfinite(eye->hw) && isfinite(eye->hh) && isfinite(eye->cx) &&
                               isfinite(eye->cy)
                           ? 0
                           : 1;
        }
    }
    CHECK(unsound == 0);
    CHECK(pose->eye[EYES_LEFT].hw > 0.5f * EYES_HALF_WIDTH_PX);
}

static void the_tremor_of_a_hand_wobbles_nothing(void)
{
    /* Held on its side by a hand that is never quite still: gravity wavers by a few hundredths
     * of a g, the eyes' place by a few pixels, and they settle on it each time. A landing that
     * soft flattens nothing: an eye that wobbled at every tremor would never be still, and each
     * wobble is frames to draw. */
    stand(&s_eyes, 18);
    turn(&s_eyes, 1.0f);
    advance(&s_eyes, 3.0f);
    wait_for_open_eyes(&s_eyes);
    eyes_tunables(&s_eyes)->jelly_blink_pop = 0.0f; /* a blink's pop is its own matter */
    advance(&s_eyes, 1.0f);
    const eyes_shape_t *eye = &eyes_pose(&s_eyes)->eye[EYES_RIGHT];
    const float rest = eye->hw;
    float furthest = 0.0f;
    float moved = 0.0f;
    float before = eye->cx;
    uint32_t draw = 2463534242u;
    for (int i = 0; i < 5 * 60; i++) {
        draw = draw * 1664525u + 1013904223u;
        const float across = 1.0f - 0.03f * (float)(draw >> 24) / 255.0f;
        const float down = 0.03f * ((float)(draw >> 16 & 0xFFu) / 127.5f - 1.0f);
        const eyes_inputs_t held = {.gravity_x = across, .gravity_y = down};
        eyes_feed(&s_eyes, &held);
        frame(&s_eyes);
        if (!blinks(&s_eyes)) {
            furthest = fmaxf(furthest, fabsf(eye->hw / rest - 1.0f));
        }
        moved += fabsf(eye->cx - before);
        before = eye->cx;
    }
    CHECK(moved > 5.0f); /* the tremor did move them */
    CHECK(furthest < 0.005f);
}

static void tilted_a_little_an_eye_still_opens_around_its_middle(void)
{
    /* Leaning fifteen degrees on its stand, the device has let no eye fall against an edge:
     * nothing holds an eye by a side, and the pop of a blink does not push it sideways. */
    const float angle = 15.0f * 3.14159265f / 180.0f;
    eyes_t *faces[2] = {&s_eyes, &s_other};
    for (int i = 0; i < 2; i++) {
        start(faces[i], 19, true);
        const eyes_inputs_t leaning = {.finger_down = true, .finger_x = 184.0f, .finger_y = EYES_Y,
                                       .gravity_x = sinf(angle), .gravity_y = cosf(angle)};
        eyes_feed(faces[i], &leaning);
        advance(faces[i], 3.0f);
        wait_for_open_eyes(faces[i]);
        advance(faces[i], 0.5f);
    }
    eyes_tunables(&s_other)->jelly_blink_pop = 0.0f;
    const eyes_shape_t *eye = &eyes_pose(&s_eyes)->eye[EYES_LEFT];
    const eyes_shape_t *plain = &eyes_pose(&s_other)->eye[EYES_LEFT];
    float popped = 0.0f;
    float aside = 0.0f;
    bool blinked = false;
    int after = 0; /* frames since the blink ended */
    for (int i = 0; i < 12 * 60 && after < 20; i++) {
        frame(&s_eyes);
        frame(&s_other);
        const bool blinking = blinks(&s_eyes);
        blinked = blinked || blinking;
        if (blinked) {
            popped = fmaxf(popped, eye->hh / plain->hh - 1.0f);
            aside = fmaxf(aside, fabsf(eye->cx - plain->cx));
            after += blinking ? 0 : 1;
        }
    }
    CHECK(popped > 0.02f); /* it blinked, and popped */
    CHECK(aside < 0.4f);   /* a step of the drawing's grid at most: held, it would be over a pixel */

    /* Leaning far (forty degrees), an eye is held by the low side a little; never by the bottom
     * of the screen, which nothing falls to: the pop does not push it up or down. */
    const float far_angle = 40.0f * 3.14159265f / 180.0f;
    for (int i = 0; i < 2; i++) {
        start(faces[i], 19, true);
        const eyes_inputs_t leaning = {.finger_down = true, .finger_x = 184.0f, .finger_y = EYES_Y,
                                       .gravity_x = sinf(far_angle), .gravity_y = cosf(far_angle)};
        eyes_feed(faces[i], &leaning);
        advance(faces[i], 3.0f);
        wait_for_open_eyes(faces[i]);
        advance(faces[i], 0.5f);
    }
    eyes_tunables(&s_other)->jelly_blink_pop = 0.0f;
    float up_or_down = 0.0f;
    popped = 0.0f;
    blinked = false;
    after = 0;
    for (int i = 0; i < 12 * 60 && after < 20; i++) {
        frame(&s_eyes);
        frame(&s_other);
        const bool blinking = blinks(&s_eyes);
        blinked = blinked || blinking;
        if (blinked) {
            popped = fmaxf(popped, eye->hh / plain->hh - 1.0f);
            up_or_down = fmaxf(up_or_down, fabsf(eye->cy - plain->cy));
            after += blinking ? 0 : 1;
        }
    }
    CHECK(popped > 0.02f);
    CHECK(up_or_down < 0.4f);
}

static void lying_a_little_head_down_an_eye_still_opens_around_its_middle(void)
{
    /* Lying on a desk that leans towards its top edge, short of upside down, the device has let
     * no eye fall against the top: nothing holds an eye by it, and the pop of a blink does not
     * push it up or down. */
    eyes_t *faces[2] = {&s_eyes, &s_other};
    for (int i = 0; i < 2; i++) {
        start(faces[i], 19, true);
        const float short_of_it = -0.9f * eyes_tunables(faces[i])->upside_down_from_g;
        const eyes_inputs_t lying = {.finger_down = true, .finger_x = 184.0f, .finger_y = EYES_Y,
                                     .gravity_y = short_of_it};
        eyes_feed(faces[i], &lying);
        advance(faces[i], 3.0f);
        wait_for_open_eyes(faces[i]);
        advance(faces[i], 0.5f);
    }
    eyes_tunables(&s_other)->jelly_blink_pop = 0.0f;
    const eyes_shape_t *eye = &eyes_pose(&s_eyes)->eye[EYES_LEFT];
    const eyes_shape_t *plain = &eyes_pose(&s_other)->eye[EYES_LEFT];
    float popped = 0.0f;
    float up_or_down = 0.0f;
    bool blinked = false;
    int after = 0; /* frames since the blink ended */
    for (int i = 0; i < 12 * 60 && after < 20; i++) {
        frame(&s_eyes);
        frame(&s_other);
        const bool blinking = blinks(&s_eyes);
        blinked = blinked || blinking;
        if (blinked) {
            popped = fmaxf(popped, eye->hh / plain->hh - 1.0f);
            up_or_down = fmaxf(up_or_down, fabsf(eye->cy - plain->cy));
            after += blinking ? 0 : 1;
        }
    }
    CHECK(popped > 0.02f); /* it blinked, and popped */
    CHECK(up_or_down < 0.4f);
}

static void a_slow_blink_or_a_half_one_pops_less(void)
{
    /* The pop is the lid's own momentum: a blink that stops half way has half of it, and the
     * heavy lids of a face falling asleep, which take their time, hardly any. */
    start_looking_ahead(&s_eyes, 20);
    const float whole = pop_of(&s_eyes, NULL, FRAME_US).taller - 1.0f;

    start(&s_eyes, 20, true);
    eyes_tunables(&s_eyes)->blink_partial_percent = 100.0f;
    finger_at(&s_eyes, 184.0f, EYES_Y);
    advance(&s_eyes, 1.5f);
    wait_for_open_eyes(&s_eyes);
    advance(&s_eyes, 0.5f);
    const float half = pop_of(&s_eyes, NULL, FRAME_US).taller - 1.0f;

    /* Drowsy from its second second on, for a minute: its blinks are slow. */
    eyes_config_t cfg;
    eyes_config_default(&cfg, SCREEN_W, SCREEN_H);
    cfg.idle_scene_min_ms = -1.0f;
    cfg.sleep_after_ms = 1000.0f;
    cfg.drowsy_ms = 60000.0f;
    cfg.breath_scale = 0.0f;
    cfg.blink_partial_percent = 0.0f;
    cfg.blink_double_percent = 0.0f;
    eyes_init(&s_eyes, &cfg, 20);
    no_finger(&s_eyes);
    advance(&s_eyes, 4.0f);
    wait_for_open_eyes(&s_eyes);
    advance(&s_eyes, 0.5f);
    CHECK(status(&s_eyes).drowsy);
    const float slow = pop_of(&s_eyes, NULL, FRAME_US).taller - 1.0f;

    printf("     a blink pops by %.1f %%, half a blink by %.1f %%, a slow one by %.1f %%\n",
           (double)(100.0f * whole), (double)(100.0f * half), (double)(100.0f * slow));
    CHECK(whole > 0.03f);
    CHECK(half > 0.01f && half < 0.75f * whole);
    CHECK(slow < 0.6f * whole);
}

/* --- Who arrives first ---------------------------------------------------------------------- */

static void the_eye_on_the_side_a_look_goes_to_arrives_first(void)
{
    start(&s_eyes, 10, true);
    finger_at(&s_eyes, 20.0f, EYES_Y);
    advance(&s_eyes, 1.5f);
    wait_for_open_eyes(&s_eyes);
    const float still = spacing(&s_eyes);
    /* To the right: the right eye leaves first, the two are further apart for a moment. */
    finger_at(&s_eyes, 348.0f, EYES_Y);
    float widest = 0.0f;
    float narrowest = 1000.0f;
    for (int i = 0; i < 24; i++) {
        frame(&s_eyes);
        widest = fmaxf(widest, spacing(&s_eyes));
        narrowest = fminf(narrowest, spacing(&s_eyes));
    }
    printf("     in a sweep of the gaze the leading eye is up to %.1f px ahead\n",
           (double)(widest - still));
    /* Seen, and bounded: the fastest sweep leaves the other eye its bound behind, no more (to a
     * step of the drawing's grid on each eye). */
    CHECK(widest > still + 1.5f && widest < still + EYES_GAZE_LEAD_MAX_PX + 0.6f);
    CHECK(narrowest > still - 0.6f); /* the other never leads */
    advance(&s_eyes, 1.5f);
    CHECK_NEAR(spacing(&s_eyes), still, 0.5f);
    /* And back to the left: the left eye leads, apart again. */
    finger_at(&s_eyes, 20.0f, EYES_Y);
    widest = 0.0f;
    for (int i = 0; i < 24; i++) {
        frame(&s_eyes);
        widest = fmaxf(widest, spacing(&s_eyes));
    }
    CHECK(widest > still + 1.5f && widest < still + EYES_GAZE_LEAD_MAX_PX + 0.6f);
}

static void the_lids_arrive_after_the_eye(void)
{
    /* Looking down, the eye goes and its upper lid comes down after it: when the eye is nearly
     * there, the lid is still on its way. */
    start(&s_eyes, 11, true);
    finger_at(&s_eyes, 184.0f, EYES_Y);
    advance(&s_eyes, 1.5f);
    wait_for_open_eyes(&s_eyes);
    const eyes_shape_t *eye = &eyes_pose(&s_eyes)->eye[EYES_LEFT];
    const float from_y = eye->cy;
    const float from_lid = eye->lid_top;
    finger_at(&s_eyes, 184.0f, 448.0f);
    float trace_y[90];
    float trace_lid[90];
    bool blinked = false;
    for (int i = 0; i < 90; i++) {
        frame(&s_eyes);
        trace_y[i] = eye->cy;
        trace_lid[i] = eye->lid_top;
        blinked = blinked || (i < 30 && blinks(&s_eyes));
    }
    const float to_y = trace_y[89];
    const float to_lid = trace_lid[89];
    CHECK(!blinked); /* a blink closes the lid by itself: the seed gives none on the way */
    CHECK(to_lid > from_lid + 0.1f);
    float lid_when_there = -1.0f;
    for (int i = 0; i < 90 && lid_when_there < 0.0f; i++) {
        if (trace_y[i] - from_y >= 0.85f * (to_y - from_y)) {
            lid_when_there = (trace_lid[i] - from_lid) / (to_lid - from_lid);
        }
    }
    printf("     when the eye is nearly down, its lid has made %.0f %% of its way\n",
           (double)(100.0f * lid_when_there));
    CHECK(lid_when_there >= 0.0f && lid_when_there < 0.75f);
}

/* --- Depth ---------------------------------------------------------------------------------- */

static void eyes_that_grow_move_apart(void)
{
    start(&s_eyes, 12, true);
    eyes_tunables(&s_eyes)->gaze_range_x_px = 0.0f; /* the gaze moves nothing: only the face */
    no_finger(&s_eyes);
    advance(&s_eyes, 1.5f);
    wait_for_open_eyes(&s_eyes);
    const float still = spacing(&s_eyes);
    CHECK_NEAR(still, EYES_SPACING_PX, 1.0f);
    /* Surprise: big eyes, as if the face had come closer. */
    eyes_play_scene(&s_eyes, EYES_SCENE_SURPRISED);
    advance(&s_eyes, 0.6f);
    CHECK(spacing(&s_eyes) > still + 5.0f);
    advance(&s_eyes, 3.0f);
    wait_for_open_eyes(&s_eyes);
    CHECK_NEAR(spacing(&s_eyes), still, 1.0f);
    /* Fear: tiny eyes, close together, far away. */
    eyes_play_scene(&s_eyes, EYES_SCENE_PANIC);
    advance(&s_eyes, 1.2f);
    CHECK(spacing(&s_eyes) < still - 12.0f);
    advance(&s_eyes, 5.0f);
    wait_for_open_eyes(&s_eyes);
    CHECK_NEAR(spacing(&s_eyes), still, 1.0f);
    /* Eyes a gag hides are not far away: the shapes that take their place stand where the eyes
     * were, and the eyes shrink where they are. */
    eyes_play_scene(&s_eyes, EYES_SCENE_LOVE);
    float moved = 0.0f;
    for (int i = 0; i < 60; i++) {
        frame(&s_eyes);
        moved = fmaxf(moved, fabsf(spacing(&s_eyes) - still));
    }
    CHECK(status(&s_eyes).sprite == EYES_SPRITE_HEART);
    CHECK(moved < 1.0f);
}

/* --- A look of its own ---------------------------------------------------------------------- */

/* The wide looks across the gaze makes on its own over a while: how many went the other way
 * first, how many dipped under the straight line on their way. */
typedef struct {
    int looks;
    int wound_up;
    int bowed;
    int still; /* frames on which the gaze does not move at all */
} looks_t;

/** Frames of one move kept, to read its path once it has settled. */
#define PATH_FRAMES 256

static looks_t watch_looks(eyes_t *eyes, int frames)
{
    static float path_x[PATH_FRAMES];
    static float path_y[PATH_FRAMES];
    looks_t seen = {0};
    int path = 0;
    float rest_x = status(eyes).look_x;
    float rest_y = status(eyes).look_y;
    float last_x = rest_x;
    float last_y = rest_y;
    int still_for = 0;
    for (int i = 0; i < frames; i++) {
        frame(eyes);
        const eyes_status_t now = status(eyes);
        still_for = fabsf(now.look_x - last_x) < 0.0015f ? still_for + 1 : 0;
        seen.still += still_for > 0 && fabsf(now.look_y - last_y) < 0.0015f ? 1 : 0;
        last_x = now.look_x;
        last_y = now.look_y;
        if (path < PATH_FRAMES) {
            path_x[path] = now.look_x;
            path_y[path] = now.look_y;
            path++;
        }
        if (still_for < 12) {
            continue;
        }
        /* Settled: what the move that ends here was. */
        const float across = now.look_x - rest_x;
        const float down = now.look_y - rest_y;
        if (fabsf(across) > 0.3f && fabsf(down) < 0.08f) {
            float behind = 0.0f; /* how far it went on the side it was not going to */
            float dip = 0.0f;    /* how far under the straight line to where it went */
            for (int p = 0; p < path; p++) {
                const float along = (path_x[p] - rest_x) / across;
                behind = fmaxf(behind, -along * fabsf(across));
                dip = fmaxf(dip, path_y[p] - (rest_y + along * down));
            }
            seen.looks++;
            seen.wound_up += behind > 0.012f && behind < 0.2f * fabsf(across) ? 1 : 0;
            seen.bowed += dip > 0.03f ? 1 : 0;
        }
        rest_x = now.look_x;
        rest_y = now.look_y;
        path = 0;
    }
    return seen;
}

/* A face at rest that never comes back to the person: wide looks, often. */
static void start_looking_around(eyes_t *eyes, uint32_t seed)
{
    eyes_config_t cfg;
    eyes_config_default(&cfg, SCREEN_W, SCREEN_H);
    cfg.sprites = &s_sprites;
    cfg.idle_scene_min_ms = -1.0f;
    cfg.sleep_after_ms = -1.0f;
    cfg.gaze_home_percent = 0.0f;
    eyes_init(eyes, &cfg, seed);
    advance(eyes, 1.5f);
}

static void a_look_of_its_own_winds_up_and_travels_on_a_curve(void)
{
    /* Before a wide look of its own the gaze goes a little the other way (the anticipation that
     * says a move is coming), and it dips on its way instead of sliding along a ruler. */
    start_looking_around(&s_eyes, 13);
    const looks_t seen = watch_looks(&s_eyes, 600 * 60);
    printf("     %d wide looks across in ten minutes: %d after a wind-up, %d on a curve\n",
           seen.looks, seen.wound_up, seen.bowed);
    CHECK(seen.looks > 20);
    CHECK(seen.wound_up > seen.looks * 3 / 4);
    CHECK(seen.bowed > seen.looks * 3 / 4);
    /* Arrived, a look is over: the gaze rests between two looks, most of the time. */
    CHECK(seen.still > 600 * 60 / 2);
}

static void a_change_of_state_drops_a_look_under_way(void)
{
    /* A conversation opens while the face winds up for a look of its own. Its gaze goes to the
     * state's place as that of a face that acts no look does: what separated the two is gone in
     * a moment, where the rest of the old look would have kept them apart. */
    eyes_t *faces[2] = {&s_eyes, &s_other};
    float across_off = 0.0f; /* how far apart the two gazes are while the wind-up would last */
    float down_off = 0.0f;   /* and while its curve would */
    for (uint32_t seed = 23; seed < 29; seed++) {
        for (int i = 0; i < 2; i++) {
            start_looking_around(faces[i], seed);
        }
        eyes_config_t *plain = eyes_tunables(&s_other);
        plain->glance_wind_up = 0.0f;
        plain->glance_arc = 0.0f;
        /* The first frame the two differ: one winds up, the other does not. */
        int waited = 0;
        while (fabsf(status(&s_eyes).look_x - status(&s_other).look_x) < 0.004f &&
               waited++ < 3600) {
            frame(&s_eyes);
            frame(&s_other);
        }
        CHECK(waited < 3600);
        eyes_set_state(&s_eyes, EYES_ATTENTIVE);
        eyes_set_state(&s_other, EYES_ATTENTIVE);
        for (int i = 0; i < 15; i++) {
            frame(&s_eyes);
            frame(&s_other);
            if (i == 7) {
                across_off = fmaxf(across_off,
                                   fabsf(status(&s_eyes).look_x - status(&s_other).look_x));
            }
        }
        down_off = fmaxf(down_off, fabsf(status(&s_eyes).look_y - status(&s_other).look_y));
    }
    CHECK(across_off < 0.1f);
    CHECK(down_off < 0.004f);
}

static void a_small_look_is_played_as_it_was(void)
{
    /* A face that always comes back to the person makes small looks only: none is worth a
     * wind-up or a curve. It plays the same film as one that acts no look at all. */
    eyes_t *faces[2] = {&s_eyes, &s_other};
    for (int i = 0; i < 2; i++) {
        eyes_config_t cfg;
        eyes_config_default(&cfg, SCREEN_W, SCREEN_H);
        cfg.idle_scene_min_ms = -1.0f;
        cfg.sleep_after_ms = -1.0f;
        cfg.gaze_home_percent = 100.0f;
        if (i == 1) {
            cfg.glance_wind_up = 0.0f;
            cfg.glance_arc = 0.0f;
        }
        eyes_init(faces[i], &cfg, 21);
    }
    int different = 0;
    float furthest = 0.0f;
    for (int i = 0; i < 120 * 60; i++) {
        frame(&s_eyes);
        frame(&s_other);
        different += memcmp(eyes_pose(&s_eyes), eyes_pose(&s_other), sizeof(eyes_pose_t)) != 0
                         ? 1
                         : 0;
        furthest = fmaxf(furthest, fabsf(status(&s_eyes).look_x));
    }
    CHECK(furthest > 0.02f && furthest < 0.2f); /* it did look, never far */
    CHECK(different == 0);
}

static void a_look_a_finger_takes_is_dropped_not_played_late(void)
{
    /* The face starts a wide look of its own; a finger comes in its first frames and stays a
     * second. Once the finger is gone the gaze goes back where it was going, as the gaze of a
     * face that acts no look does: nothing of the old look (the rest of its wind-up, its dip) is
     * played late. */
    eyes_t *faces[2] = {&s_eyes, &s_other};
    for (int i = 0; i < 2; i++) {
        start_looking_around(faces[i], 22);
    }
    eyes_config_t *plain = eyes_tunables(&s_other);
    plain->glance_wind_up = 0.0f;
    plain->glance_arc = 0.0f;
    /* The first frame the two differ: one winds up, the other does not. */
    int waited = 0;
    while (fabsf(status(&s_eyes).look_x - status(&s_other).look_x) < 0.004f && waited++ < 3600) {
        frame(&s_eyes);
        frame(&s_other);
    }
    CHECK(waited < 3600);
    for (int i = 0; i < 2; i++) {
        finger_at(faces[i], 20.0f, EYES_Y); /* at the far left: further than any look of its own */
        advance(faces[i], 1.0f);
        no_finger(faces[i]);
    }
    float apart = 0.0f;
    float travelled = 0.0f;
    const float from = status(&s_eyes).look_x;
    for (int i = 0; i < 45; i++) { /* before the next look of its own */
        frame(&s_eyes);
        frame(&s_other);
        const eyes_status_t acted = status(&s_eyes);
        const eyes_status_t straight = status(&s_other);
        apart = fmaxf(apart, fmaxf(fabsf(acted.look_x - straight.look_x),
                                   fabsf(acted.look_y - straight.look_y)));
        travelled = fmaxf(travelled, fabsf(acted.look_x - from));
    }
    CHECK(travelled > 0.25f); /* the gaze did go back to its look */
    CHECK(apart < 0.004f);
}

static void an_answer_to_a_touch_goes_straight_there(void)
{
    /* A tap beside the eyes: the glance goes straight to it. Anticipation is for what the face
     * decides, never for what it is called to. */
    int behind = 0;
    float bow = 0.0f;
    for (uint32_t seed = 0; seed < 6; seed++) {
        start(&s_eyes, 20u + seed, true);
        finger_at(&s_eyes, 184.0f, EYES_Y);
        advance(&s_eyes, 1.5f);
        no_finger(&s_eyes);
        advance(&s_eyes, 0.3f);
        const float from_x = status(&s_eyes).look_x;
        const float from_y = status(&s_eyes).look_y;
        /* Beside the eyes, at their height: a look across. */
        const eyes_event_t tap = {.kind = EYES_EV_TAP, .x = 360.0f, .y = EYES_Y};
        eyes_post_event(&s_eyes, &tap);
        for (int i = 0; i < 20; i++) {
            frame(&s_eyes);
            behind += status(&s_eyes).look_x < from_x - 0.004f ? 1 : 0;
            bow = fmaxf(bow, fabsf(status(&s_eyes).look_y - from_y));
        }
        CHECK(status(&s_eyes).look_x > from_x + 0.5f); /* it did look */
    }
    CHECK(behind == 0);
    CHECK(bow < 0.03f);
}

static void a_conversation_is_played_without_the_ornaments(void)
{
    /* What the acting adds for its own sake costs frames, and a conversation's frames are kept
     * for the conversation: there the gaze moves by the state's own rule (no wind-up, no curve)
     * and a blink is a blink (no pop). A face in a conversation and one that has none of the
     * three play the same film, frame for frame. */
    int played = 0;
    for (int s = 0; s < EYES_STATE_COUNT; s++) {
        /* As the engine tells a conversation from the rest (test_director holds that telling
         * state by state): one more state is played here at once. */
        if (!eyes_state_converses((eyes_state_t)s)) {
            continue;
        }
        played++;
        start(&s_eyes, 30u + (uint32_t)s, false);
        start(&s_other, 30u + (uint32_t)s, false);
        /* Both are told that every look is worth acting, however small: the small looks of a
         * conversation are left as they are because it is one, not because they are small. */
        eyes_tunables(&s_eyes)->glance_min = 0.0f;
        eyes_config_t *plain = eyes_tunables(&s_other);
        plain->glance_min = 0.0f;
        plain->glance_wind_up = 0.0f;
        plain->glance_arc = 0.0f;
        plain->jelly_blink_pop = 0.0f;
        eyes_set_state(&s_eyes, (eyes_state_t)s);
        eyes_set_state(&s_other, (eyes_state_t)s);
        int different = 0;
        int blinked = 0;
        bool was_blinking = false;
        for (int i = 0; i < 30 * 60; i++) {
            frame(&s_eyes);
            frame(&s_other);
            different += memcmp(eyes_pose(&s_eyes), eyes_pose(&s_other), sizeof(eyes_pose_t)) != 0
                             ? 1
                             : 0;
            blinked += blinks(&s_eyes) && !was_blinking ? 1 : 0;
            was_blinking = blinks(&s_eyes);
        }
        CHECK(blinked >= 3); /* there were blinks to pop on */
        CHECK(different == 0);
    }
    CHECK(played >= 12); /* from the opening to the answer, every family of lookup */
}

static void outside_a_conversation_the_ornaments_are_played_whatever_the_state(void)
{
    /* The ornaments are left out of a conversation; they are not kept for a face at rest. One
     * that says something failed is in no conversation: beside a twin that acts no look, then
     * beside one whose blinks do not pop, its film differs. */
    for (int ornament = 0; ornament < 2; ornament++) {
        eyes_t *faces[2] = {&s_eyes, &s_other};
        for (int i = 0; i < 2; i++) {
            start(faces[i], 56, false);
            eyes_tunables(faces[i])->glance_min = 0.0f; /* every look is worth acting */
            eyes_set_state(faces[i], EYES_ERROR);
        }
        eyes_config_t *plain = eyes_tunables(&s_other);
        if (ornament == 0) {
            plain->glance_wind_up = 0.0f;
            plain->glance_arc = 0.0f;
        } else {
            plain->jelly_blink_pop = 0.0f;
        }
        int different = 0;
        for (int i = 0; i < 30 * 60; i++) {
            frame(&s_eyes);
            frame(&s_other);
            different += memcmp(eyes_pose(&s_eyes), eyes_pose(&s_other), sizeof(eyes_pose_t)) != 0
                             ? 1
                             : 0;
        }
        CHECK(different > 30);
    }
}

/* --- The whole screen, and what else is on it ----------------------------------------------- */

/* The highest and the lowest row an eye reaches: its box, and its bend (a bent eye has its middle
 * higher, or lower, than its box). */
static float top_of(const eyes_shape_t *eye)
{
    return eye->cy - eye->hh + (eye->bend < 0.0f ? eye->bend : 0.0f);
}

static float bottom_of(const eyes_shape_t *eye)
{
    return eye->cy + eye->hh + (eye->bend > 0.0f ? eye->bend : 0.0f);
}

static bool wholly_out(const eyes_shape_t *eye)
{
    return eye->cx + eye->hw <= 0.0f || eye->cx - eye->hw >= (float)SCREEN_W ||
           bottom_of(eye) <= 0.0f || top_of(eye) >= (float)SCREEN_H;
}

static bool wholly_in(const eyes_shape_t *eye)
{
    return eye->cx - eye->hw >= 0.0f && eye->cx + eye->hw <= (float)SCREEN_W &&
           top_of(eye) >= 0.0f && bottom_of(eye) <= (float)SCREEN_H;
}

/* What a while of a face shows of where its eyes are. */
typedef struct {
    int frames;
    int gone;         /* frames with no eye on the screen at all */
    int peeking;      /* frames with an eye partly on the screen */
    int unsound;      /* an eye that is not made of numbers */
    int unannounced;  /* an eye not wholly on the screen, and the face does not say so */
    float highest;    /* the highest row an eye reached, and the lowest */
    float lowest;
    float biggest_step_px; /* the furthest an eye's centre went in one frame */
} stage_watch_t;

static void watch_stage(eyes_t *eyes, stage_watch_t *watch)
{
    const eyes_pose_t *pose = eyes_pose(eyes);
    float before[EYES_COUNT][2];
    for (int side = 0; side < EYES_COUNT; side++) {
        before[side][0] = pose->eye[side].cx;
        before[side][1] = pose->eye[side].cy;
    }
    frame(eyes);
    watch->frames++;
    const bool said = status(eyes).offstage;
    int out = 0;
    bool partly = false;
    for (int side = 0; side < EYES_COUNT; side++) {
        const eyes_shape_t *eye = &pose->eye[side];
        watch->unsound += isfinite(eye->cx) && isfinite(eye->cy) && isfinite(eye->hw) &&
                                  isfinite(eye->hh) && isfinite(eye->lid_top)
                              ? 0
                              : 1;
        out += wholly_out(eye) ? 1 : 0;
        partly = partly || (!wholly_out(eye) && !wholly_in(eye));
        watch->unannounced += !wholly_in(eye) && !said ? 1 : 0;
        if (eye->hw > 0.0f && eye->hh > 0.0f) {
            watch->highest = fminf(watch->highest, top_of(eye));
            watch->lowest = fmaxf(watch->lowest, bottom_of(eye));
        }
        watch->biggest_step_px =
            fmaxf(watch->biggest_step_px,
                  fmaxf(fabsf(eye->cx - before[side][0]), fabsf(eye->cy - before[side][1])));
    }
    watch->gone += out == EYES_COUNT ? 1 : 0;
    watch->peeking += partly ? 1 : 0;
}

static stage_watch_t new_watch(void)
{
    return (stage_watch_t){.highest = 1.0e9f, .lowest = -1.0e9f};
}

static void the_eyes_keep_out_of_what_else_is_on_the_screen(void)
{
    /* A line of text at the top, another at the bottom (drawn « the lighter wins »: an eye over
     * one would erase it). Wherever the eyes are sent, no part of an eye enters either band. */
    const float top = 64.0f;
    const float bottom = 84.0f;
    start(&s_eyes, 40, false);
    eyes_set_occupied(&s_eyes, top, bottom);
    advance(&s_eyes, 1.0f);
    stage_watch_t watch = new_watch();
    for (int i = 0; i < 16 * 60; i++) {
        const int beat = i / 120;
        eyes_inputs_t held = {.gravity_y = 1.0f};
        if (beat == 0 || beat == 2) { /* a finger at the top edge, then with big eyes */
            held = (eyes_inputs_t){.finger_down = true, .finger_x = 184.0f, .finger_y = 0.0f,
                                   .gravity_y = 1.0f};
        } else if (beat == 1 || beat == 3) { /* at the bottom edge */
            held = (eyes_inputs_t){.finger_down = true, .finger_x = 184.0f, .finger_y = 448.0f,
                                   .gravity_y = 1.0f};
        } else if (beat == 4 || beat == 5) { /* upside down: the eyes fall to the top */
            held = (eyes_inputs_t){.gravity_y = -1.0f};
        }
        eyes_feed(&s_eyes, &held);
        if (i == 2 * 120 || i == 3 * 120 || i == 6 * 120) {
            eyes_play_scene(&s_eyes, EYES_SCENE_SURPRISED);
        }
        if (i == 4 * 120 + 60) { /* a laugh against the top: eyes bent upwards */
            eyes_play_scene(&s_eyes, EYES_SCENE_LAUGH);
        }
        if (i == 7 * 120) { /* and a scene that would take them under the screen */
            eyes_play_scene(&s_eyes, EYES_SCENE_HIDE_AND_SEEK);
        }
        watch_stage(&s_eyes, &watch);
    }
    printf("     between two lines of text the eyes go from row %.0f to row %.0f\n",
           (double)watch.highest, (double)watch.lowest);
    CHECK(watch.unsound == 0);
    CHECK(watch.highest >= top - 0.5f);
    CHECK(watch.lowest <= (float)SCREEN_H - bottom + 0.5f);
    /* They went as far as they may: the bands bounded something. */
    CHECK(watch.highest < top + 3.0f);
    CHECK(watch.lowest > (float)SCREEN_H - bottom - 3.0f);
    CHECK(watch.gone == 0 && watch.peeking == 0);
}

static void a_line_that_comes_where_the_eyes_are_moves_them_out_without_a_jump(void)
{
    /* The eyes look down; a tall notice comes at the bottom, where they are: they rise out of
     * it in a moment, gliding. Beside a twin that no line ever troubles. */
    eyes_t *faces[2] = {&s_eyes, &s_other};
    for (int i = 0; i < 2; i++) {
        start(faces[i], 41, true);
        finger_at(faces[i], 184.0f, 448.0f);
        advance(faces[i], 1.5f);
        wait_for_open_eyes(faces[i]);
    }
    const eyes_shape_t *eye = &eyes_pose(&s_eyes)->eye[EYES_LEFT];
    const eyes_shape_t *free_eye = &eyes_pose(&s_other)->eye[EYES_LEFT];
    const float bottom = 140.0f;
    const float was = eye->cy + eye->hh;
    CHECK(was > (float)SCREEN_H - bottom + 30.0f); /* they are in it */
    eyes_set_occupied(&s_eyes, 0.0f, bottom);
    stage_watch_t watch = new_watch();
    for (int i = 0; i < 60; i++) {
        watch_stage(&s_eyes, &watch);
        frame(&s_other);
    }
    const float rose = (free_eye->cy + free_eye->hh) - (eye->cy + eye->hh);
    CHECK(eye->cy + eye->hh <= (float)SCREEN_H - bottom + 0.5f);
    CHECK(rose > 30.0f);
    CHECK(watch.biggest_step_px > 1.0f);
    CHECK(watch.biggest_step_px < 0.25f * rose);
    /* The line goes: the eyes look down again, where their twin never stopped looking. */
    eyes_set_occupied(&s_eyes, 0.0f, 0.0f);
    advance(&s_eyes, 1.0f);
    advance(&s_other, 1.0f);
    CHECK_NEAR(eye->cy + eye->hh, free_eye->cy + free_eye->hh, 0.5f);
}

static void what_is_said_to_be_occupied_is_made_sound(void)
{
    /* No number, less than nothing: nothing is occupied. More than the screen: a third of it
     * at most, and the eyes still have a place. */
    const float strange[][2] = {{NAN, -5.0f}, {-INFINITY, NAN}, {0.0f, 0.0f}};
    for (unsigned i = 0; i < sizeof(strange) / sizeof(strange[0]); i++) {
        start(&s_eyes, 42, true);
        eyes_set_occupied(&s_eyes, strange[i][0], strange[i][1]);
        finger_at(&s_eyes, 184.0f, 0.0f);
        advance(&s_eyes, 1.5f);
        const eyes_shape_t *eye = &eyes_pose(&s_eyes)->eye[EYES_LEFT];
        CHECK(eye->cy - eye->hh < 70.0f); /* as high as a face with nothing above it goes */
    }
    start(&s_eyes, 42, true);
    eyes_set_occupied(&s_eyes, 200.0f, INFINITY); /* a little over a third, and without end */
    advance(&s_eyes, 1.0f); /* the bands are in place */
    stage_watch_t watch = new_watch();
    for (int i = 0; i < 180; i++) {
        finger_at(&s_eyes, 184.0f, i < 90 ? 0.0f : 448.0f);
        watch_stage(&s_eyes, &watch);
    }
    const eyes_shape_t *eye = &eyes_pose(&s_eyes)->eye[EYES_LEFT];
    CHECK(watch.unsound == 0);
    CHECK(eye->hw > 20.0f && eye->hh > 20.0f);
    CHECK(watch.highest >= 0.33f * (float)SCREEN_H - 1.0f);
    CHECK(watch.lowest <= 0.67f * (float)SCREEN_H + 1.0f);
    /* What made no sense is forgotten: a band said afterwards holds as any other. */
    start(&s_eyes, 42, true);
    eyes_set_occupied(&s_eyes, NAN, NAN);
    advance(&s_eyes, 0.5f);
    eyes_set_occupied(&s_eyes, 90.0f, 0.0f);
    advance(&s_eyes, 1.0f);
    watch = new_watch();
    for (int i = 0; i < 90; i++) {
        finger_at(&s_eyes, 184.0f, 0.0f);
        watch_stage(&s_eyes, &watch);
    }
    CHECK(watch.highest >= 90.0f - 0.5f && watch.highest < 93.0f);
}

static void an_eye_larger_than_its_room_is_cut_to_it(void)
{
    /* Eyes set taller than the screen, then bent: each is cut to the room it has, between the
     * screen's edges or between two bands, and stays there whole. */
    start(&s_eyes, 52, false);
    eyes_tunables(&s_eyes)->half_height_px = 400.0f;
    eyes_tunables(&s_eyes)->half_width_px = 300.0f;
    stage_watch_t watch = new_watch();
    for (int i = 0; i < 240; i++) {
        if (i == 60) {
            eyes_play_scene(&s_eyes, EYES_SCENE_LAUGH); /* bent upwards */
        }
        if (i == 120) {
            eyes_set_occupied(&s_eyes, 80.0f, 100.0f);
        }
        watch_stage(&s_eyes, &watch);
        if (i == 119 || i == 239) {
            const eyes_shape_t *eye = &eyes_pose(&s_eyes)->eye[EYES_LEFT];
            CHECK(eye->hh > 50.0f && eye->hw > 50.0f); /* cut, not gone */
        }
    }
    CHECK(watch.unsound == 0 && watch.unannounced == 0);
    CHECK(watch.gone == 0 && watch.peeking == 0);
    CHECK(watch.highest >= 0.0f && watch.lowest <= (float)SCREEN_H);
}

static void a_scene_takes_the_eyes_under_the_screen_and_brings_them_back(void)
{
    /* Hide and seek: gone under the screen, then the top of the eyes over its edge, then back.
     * While an eye is not wholly on the screen the face says so, and at no other time. */
    start(&s_eyes, 43, false);
    advance(&s_eyes, 1.0f);
    eyes_play_scene(&s_eyes, EYES_SCENE_HIDE_AND_SEEK);
    const eyes_pose_t *peeking = eyes_pose(&s_eyes);
    stage_watch_t watch = new_watch();
    int both_look_over = 0; /* frames with each eye showing over the lower edge, under its lid */
    while (status(&s_eyes).reaction_scene == EYES_SCENE_HIDE_AND_SEEK && watch.frames < 1200) {
        watch_stage(&s_eyes, &watch);
        int showing = 0;
        for (int side = 0; side < EYES_COUNT; side++) {
            const eyes_shape_t *eye = &peeking->eye[side];
            const float lit_from = top_of(eye) + eye->lid_top * 2.0f * eye->hh;
            showing += bottom_of(eye) > (float)SCREEN_H && (float)SCREEN_H - lit_from > 15.0f ? 1
                                                                                              : 0;
        }
        both_look_over += showing == EYES_COUNT ? 1 : 0;
    }
    printf("     hide and seek: %d frames gone, %d looking over the edge (%d with both eyes)\n",
           watch.gone, watch.peeking, both_look_over);
    CHECK(watch.unsound == 0);
    CHECK(watch.gone > 30);     /* half a second with nothing on the screen */
    CHECK(watch.peeking > 90);  /* a second and a half looking over the edge */
    /* Both eyes look over it, open: a look that takes the eyes off the screen is a place, not
     * a gaze, and their lids do not come down with it. */
    CHECK(both_look_over > 75);
    CHECK(watch.unannounced == 0);
    CHECK(watch.highest > 100.0f); /* it left by the bottom, and nowhere else */
    for (int i = 0; i < 90; i++) {
        watch_stage(&s_eyes, &watch);
    }
    const eyes_pose_t *pose = eyes_pose(&s_eyes);
    CHECK(wholly_in(&pose->eye[EYES_LEFT]) && wholly_in(&pose->eye[EYES_RIGHT]));
    CHECK(!status(&s_eyes).offstage);
    CHECK(watch.unannounced == 0);
}

static void out_by_one_side_the_eyes_come_back_by_the_other(void)
{
    /* Off for a walk: once the eyes have left by a side nothing is seen of them until they come
     * in by the other one: they went round, they did not turn back, and never crossed the
     * screen in a flash. */
    int went_round = 0;
    for (uint32_t seed = 0; seed < 6; seed++) { /* some leave by the left, some by the right */
        start(&s_eyes, 44u + seed, false);
        advance(&s_eyes, 1.0f);
        eyes_play_scene(&s_eyes, EYES_SCENE_WALK_AROUND);
        const eyes_pose_t *pose = eyes_pose(&s_eyes);
        stage_watch_t watch = new_watch();
        float left_by = 0.0f;  /* which side they left by: -1 left, 1 right */
        float back_by = 0.0f;
        int away = 0;
        int misshapen = 0; /* an eye that is no longer the eye it was at the edge */
        int parted = 0;    /* the two eyes no longer the pair they are */
        while (status(&s_eyes).reaction_scene == EYES_SCENE_WALK_AROUND && watch.frames < 1200) {
            watch_stage(&s_eyes, &watch);
            for (int side = 0; side < EYES_COUNT; side++) {
                const float wide = pose->eye[side].hw / EYES_HALF_WIDTH_PX;
                misshapen += !blinks(&s_eyes) && (wide > 1.7f || wide < 0.5f) ? 1 : 0;
            }
            parted += fabsf(spacing(&s_eyes) - EYES_SPACING_PX) > 16.0f ? 1 : 0;
            const bool gone =
                wholly_out(&pose->eye[EYES_LEFT]) && wholly_out(&pose->eye[EYES_RIGHT]);
            const float side = pose->eye[EYES_LEFT].cx + pose->eye[EYES_RIGHT].cx >
                                       (float)SCREEN_W
                                   ? 1.0f
                                   : -1.0f;
            if (gone && left_by == 0.0f) {
                left_by = side;
            }
            away += gone ? 1 : 0;
            if (!gone && left_by != 0.0f && back_by == 0.0f) {
                back_by = side;
            }
        }
        CHECK(watch.unsound == 0 && watch.unannounced == 0);
        CHECK(away > 30);
        /* Far off the screen the gaze is a place: it makes neither eye bigger nor smaller than a
         * look to that side does. */
        CHECK(misshapen == 0);
        /* Out of sight or not, the two stay a pair: the one that trails is never left further
         * behind than its bound, even as they go round the back at once. */
        CHECK(parted == 0);
        CHECK(left_by != 0.0f && back_by == -left_by);
        went_round += left_by != 0.0f && back_by == -left_by ? 1 : 0;
        advance(&s_eyes, 1.5f);
        CHECK(wholly_in(&pose->eye[EYES_LEFT]) && wholly_in(&pose->eye[EYES_RIGHT]));
        CHECK(!status(&s_eyes).offstage);
    }
    CHECK(went_round == 6);
}

static void a_reach_out_of_all_measure_still_brings_the_eyes_back(void)
{
    /* A tool sets the reach of a look off the screen to a figure with thirty noughts: the eyes
     * go no further than gone, and are back at their place when the scene ends. */
    start(&s_eyes, 49, false);
    advance(&s_eyes, 1.0f);
    const eyes_pose_t *pose = eyes_pose(&s_eyes);
    const float place = 0.5f * (pose->eye[EYES_LEFT].cx + pose->eye[EYES_RIGHT].cx);
    eyes_tunables(&s_eyes)->offstage_reach = 1.0e30f;
    eyes_play_scene(&s_eyes, EYES_SCENE_WALK_AROUND);
    stage_watch_t watch = new_watch();
    while (status(&s_eyes).reaction_scene == EYES_SCENE_WALK_AROUND && watch.frames < 1200) {
        watch_stage(&s_eyes, &watch);
    }
    for (int i = 0; i < 60; i++) {
        watch_stage(&s_eyes, &watch);
    }
    CHECK(watch.unsound == 0 && watch.unannounced == 0);
    CHECK(watch.gone > 30);
    CHECK(!status(&s_eyes).offstage);
    CHECK_NEAR(0.5f * (pose->eye[EYES_LEFT].cx + pose->eye[EYES_RIGHT].cx), place, 70.0f);
}

static void a_scene_leaves_only_by_an_edge_nothing_occupies(void)
{
    /* The stage's own rule, on poses a scene could ask for. With nothing at the top nor at the
     * bottom, eyes sent above or under the screen are let go; a band at either is a wall there,
     * for an eye bent that way too. */
    start(&s_eyes, 53, false);
    advance(&s_eyes, 1.0f);
    eyes_pose_t above = *eyes_pose(&s_eyes);
    eyes_pose_t under = above;
    for (int side = 0; side < EYES_COUNT; side++) {
        above.eye[side].cy = -300.0f;
        above.eye[side].bend = -9.0f;
        under.eye[side].cy = (float)SCREEN_H + 300.0f;
        under.eye[side].bend = 9.0f;
    }
    eyes_pose_t asked = above;
    eyes_stage_keep(&s_eyes, &asked, true);
    CHECK(asked.eye[EYES_LEFT].cy == above.eye[EYES_LEFT].cy);
    asked = under;
    eyes_stage_keep(&s_eyes, &asked, true);
    CHECK(asked.eye[EYES_RIGHT].cy == under.eye[EYES_RIGHT].cy);

    const float top = 70.0f;
    const float bottom = 90.0f;
    eyes_set_occupied(&s_eyes, top, bottom);
    advance(&s_eyes, 1.0f);
    asked = above;
    eyes_stage_keep(&s_eyes, &asked, true);
    CHECK_NEAR(top_of(&asked.eye[EYES_LEFT]), top, 0.1f);
    asked = under;
    eyes_stage_keep(&s_eyes, &asked, true);
    CHECK_NEAR(bottom_of(&asked.eye[EYES_RIGHT]), (float)SCREEN_H - bottom, 0.1f);
    /* And by a side, band or no band. */
    asked = *eyes_pose(&s_eyes);
    asked.eye[EYES_LEFT].cx = -400.0f;
    asked.eye[EYES_RIGHT].cx = -260.0f;
    eyes_stage_keep(&s_eyes, &asked, true);
    CHECK(asked.eye[EYES_LEFT].cx == -400.0f && asked.eye[EYES_RIGHT].cx == -260.0f);
}

static void a_look_leaves_the_screen_only_where_the_eyes_may(void)
{
    /* The stage's own rule for a look. On the screen it stays in the gaze's range; a scene that
     * takes the eyes off it goes as far as it says, never further than gone; and never through
     * a top or a bottom where something is, or is still going. */
    start(&s_eyes, 57, false);
    advance(&s_eyes, 1.0f);
    float x = 5.0f;
    float y = -5.0f;
    eyes_stage_look(&s_eyes, false, &x, &y);
    CHECK(x == 1.0f && y == -1.0f);
    x = -5.0f;
    y = 5.0f;
    eyes_stage_look(&s_eyes, true, &x, &y);
    CHECK(x == -5.0f && y == 5.0f);
    x = 1.0e30f;
    y = -1.0e30f;
    eyes_stage_look(&s_eyes, true, &x, &y);
    CHECK(x > 5.0f && x < 100.0f && y < -5.0f && y > -100.0f);
    /* Something at the top, from the next frame on: no look leaves that way; by a side and by
     * the bottom, as before. */
    eyes_set_occupied(&s_eyes, 70.0f, 0.0f);
    frame(&s_eyes);
    x = -5.0f;
    y = -5.0f;
    eyes_stage_look(&s_eyes, true, &x, &y);
    CHECK(x == -5.0f && y == -1.0f);
    y = 5.0f;
    eyes_stage_look(&s_eyes, true, &x, &y);
    CHECK(y == 5.0f);
    /* It goes: that way stays shut while it is going, and is free once it is gone. */
    advance(&s_eyes, 1.0f);
    eyes_set_occupied(&s_eyes, 0.0f, 0.0f);
    frame(&s_eyes);
    y = -5.0f;
    eyes_stage_look(&s_eyes, true, &x, &y);
    CHECK(y == -1.0f);
    advance(&s_eyes, 3.0f);
    y = -5.0f;
    eyes_stage_look(&s_eyes, true, &x, &y);
    CHECK(y == -5.0f);
    /* And at the bottom alike. */
    eyes_set_occupied(&s_eyes, 0.0f, 90.0f);
    frame(&s_eyes);
    y = 5.0f;
    eyes_stage_look(&s_eyes, true, &x, &y);
    CHECK(y == 1.0f);
    y = -5.0f;
    eyes_stage_look(&s_eyes, true, &x, &y);
    CHECK(y == -5.0f);
}

static void cut_while_the_eyes_are_away_a_scene_gives_them_back_without_a_jump(void)
{
    /* A finger comes while the eyes are under the screen: they come back up to look at it, on
     * their spring, and are held on the screen again only once they are wholly on it. */
    start(&s_eyes, 50, false);
    advance(&s_eyes, 1.0f);
    eyes_play_scene(&s_eyes, EYES_SCENE_HIDE_AND_SEEK);
    const eyes_pose_t *pose = eyes_pose(&s_eyes);
    int waited = 0;
    while (!(wholly_out(&pose->eye[EYES_LEFT]) && wholly_out(&pose->eye[EYES_RIGHT])) &&
           waited++ < 120) {
        frame(&s_eyes);
    }
    CHECK(waited < 120);
    const float from = pose->eye[EYES_LEFT].cy;
    const eyes_event_t tap = {.kind = EYES_EV_TAP, .x = 184.0f, .y = 40.0f};
    eyes_post_event(&s_eyes, &tap);
    stage_watch_t watch = new_watch();
    for (int i = 0; i < 90; i++) {
        watch_stage(&s_eyes, &watch);
    }
    const float way = from - pose->eye[EYES_LEFT].cy;
    CHECK(way > 200.0f); /* from under the screen back to the face's place */
    CHECK(watch.biggest_step_px < 0.34f * way);
    CHECK(watch.unannounced == 0);
    CHECK(wholly_in(&pose->eye[EYES_LEFT]) && wholly_in(&pose->eye[EYES_RIGHT]));
    CHECK(!status(&s_eyes).offstage);
}

static void a_line_that_comes_while_the_eyes_are_under_the_screen_brings_them_up_gliding(void)
{
    /* Hide and seek, the eyes gone under the screen; a tall notice comes at the bottom. The way
     * out shuts there as a scene's end shuts it: the eyes come back up over the line on their
     * own motion, and nothing puts them on the screen in one frame. They keep out of the line
     * for the rest of the scene. */
    start(&s_eyes, 54, false);
    advance(&s_eyes, 1.0f);
    eyes_play_scene(&s_eyes, EYES_SCENE_HIDE_AND_SEEK);
    const eyes_pose_t *pose = eyes_pose(&s_eyes);
    int waited = 0;
    while (!(wholly_out(&pose->eye[EYES_LEFT]) && wholly_out(&pose->eye[EYES_RIGHT])) &&
           waited++ < 120) {
        frame(&s_eyes);
    }
    CHECK(waited < 120);
    const float bottom = 120.0f;
    const float line = (float)SCREEN_H - bottom;
    const float from = bottom_of(&pose->eye[EYES_LEFT]);
    eyes_set_occupied(&s_eyes, 0.0f, bottom);
    stage_watch_t watch = new_watch();
    int in_the_line = 0; /* frames, a second later and on, with an eye in the line */
    while (status(&s_eyes).reaction_scene == EYES_SCENE_HIDE_AND_SEEK && watch.frames < 600) {
        watch_stage(&s_eyes, &watch);
        const float lowest =
            fmaxf(bottom_of(&pose->eye[EYES_LEFT]), bottom_of(&pose->eye[EYES_RIGHT]));
        in_the_line += watch.frames > 60 && lowest > line + 0.5f ? 1 : 0;
    }
    const float way = from - bottom_of(&pose->eye[EYES_LEFT]);
    CHECK(way > 200.0f); /* from under the screen to the face's place */
    CHECK(watch.biggest_step_px < 0.25f * way);
    CHECK(in_the_line == 0);
    CHECK(watch.unsound == 0 && watch.unannounced == 0);
}

static void a_line_that_goes_lets_the_eyes_leave_on_their_own_motion(void)
{
    /* A notice is at the bottom as hide and seek starts: no way out there, the eyes look down as
     * far as a look goes and no further. The notice goes: once its place is wholly free the look
     * goes on under the screen and the eyes with it, by their own motion: nothing that held them
     * lets them go in one frame. */
    start(&s_eyes, 55, false);
    eyes_set_occupied(&s_eyes, 0.0f, 100.0f);
    advance(&s_eyes, 1.0f);
    eyes_play_scene(&s_eyes, EYES_SCENE_HIDE_AND_SEEK);
    const eyes_pose_t *pose = eyes_pose(&s_eyes);
    stage_watch_t watch = new_watch();
    float furthest = 0.0f; /* how far down the look went in the scene's first second */
    float let_go = 0.0f;   /* the most an eye moved in a frame beyond what its gaze did */
    while (status(&s_eyes).reaction_scene == EYES_SCENE_HIDE_AND_SEEK && watch.frames < 600) {
        if (watch.frames == 12) {
            eyes_set_occupied(&s_eyes, 0.0f, 0.0f);
        }
        const float look_before = status(&s_eyes).look_y;
        const float y_before = pose->eye[EYES_LEFT].cy;
        watch_stage(&s_eyes, &watch);
        const float look = status(&s_eyes).look_y;
        if (watch.frames <= 60) {
            furthest = fmaxf(furthest, look);
        }
        if (watch.frames <= 200) { /* before the hop that ends the scene */
            const float by_the_gaze = fabsf(look - look_before) * EYES_GAZE_RANGE_Y_PX;
            let_go = fmaxf(let_go, fabsf(pose->eye[EYES_LEFT].cy - y_before) - by_the_gaze);
        }
    }
    printf("     a way out that opens late: the look held at %.2f, then %d frames looking over\n",
           (double)furthest, watch.peeking);
    CHECK(furthest > 0.9f && furthest < 1.2f);
    CHECK(watch.peeking > 30); /* they did go out, once the way was free */
    CHECK(let_go < 20.0f);
    CHECK(watch.unsound == 0 && watch.unannounced == 0);
}

static void a_band_that_comes_shuts_a_way_out_in_a_moment_not_at_once(void)
{
    /* The stage's own rule, at the top: eyes a scene holds above the screen, and something
     * comes there. That way shuts over a moment, bringing the eyes down to the band; never in
     * one frame. */
    start(&s_eyes, 58, false);
    advance(&s_eyes, 1.0f);
    eyes_pose_t above = *eyes_pose(&s_eyes);
    for (int side = 0; side < EYES_COUNT; side++) {
        above.eye[side].cy = -300.0f;
    }
    eyes_pose_t asked = above;
    eyes_stage_keep(&s_eyes, &asked, true);
    CHECK(asked.eye[EYES_LEFT].cy == -300.0f); /* they are up there */
    const float top = 70.0f;
    eyes_set_occupied(&s_eyes, top, 0.0f);
    float before = asked.eye[EYES_LEFT].cy;
    float biggest_step = 0.0f;
    for (int i = 0; i < 120; i++) {
        frame(&s_eyes);
        asked = above;
        eyes_stage_keep(&s_eyes, &asked, true); /* the scene still asks for up there */
        biggest_step = fmaxf(biggest_step, fabsf(asked.eye[EYES_LEFT].cy - before));
        before = asked.eye[EYES_LEFT].cy;
    }
    const float way = asked.eye[EYES_LEFT].cy + 300.0f;
    CHECK_NEAR(top_of(&asked.eye[EYES_LEFT]), top, 0.5f);
    CHECK(biggest_step > 1.0f && biggest_step < 0.25f * way);
}

/* The scenes in which an eye leaves the screen, whole or in part. */
static const int k_leavers[] = {EYES_SCENE_HIDE_AND_SEEK, EYES_SCENE_WALK_AROUND,
                                EYES_SCENE_PERISCOPE, EYES_SCENE_GHOST};
#define LEAVERS ((int)(sizeof(k_leavers) / sizeof(k_leavers[0])))

static int leaver_of(int scene)
{
    for (int i = 0; i < LEAVERS; i++) {
        if (k_leavers[i] == scene) {
            return i;
        }
    }
    return -1;
}

static void the_scenes_that_leave_the_screen_are_scenes_of_rest_and_nothing_else_leaves(void)
{
    /* An hour of rest with every scene, pokes and tilts: an eye is off the screen only while
     * one of the scenes that leave it plays, or just after; and each of them is played. */
    eyes_config_t cfg;
    eyes_config_default(&cfg, SCREEN_W, SCREEN_H);
    cfg.sprites = &s_sprites;
    cfg.idle_scene_min_ms = 500.0f;
    cfg.idle_scene_max_ms = 900.0f;
    cfg.sleep_after_ms = -1.0f;
    eyes_init(&s_eyes, &cfg, 51);
    eyes_mood_t at_peace;
    eyes_get_mood(&s_eyes, &at_peace);
    stage_watch_t watch = new_watch();
    int played[LEAVERS] = {0};
    int hid = 0;       /* performances of hide and seek in which the eyes were gone a while */
    int gone_for = 0;  /* frames with no eye on the screen, in the one that plays */
    int elsewhere = 0; /* off the screen with none of them playing nor just played */
    int since_leaver = 1000;
    int before = EYES_SCENE_NONE;
    const eyes_pose_t *resting = eyes_pose(&s_eyes);
    for (int i = 0; i < 3600 * 60; i++) {
        if (i % 30 == 0) {
            eyes_set_mood(&s_eyes, &at_peace); /* the pokes sour it: every scene keeps its turn */
        }
        if (i % 1700 == 0) {
            const eyes_pose_t *pose = eyes_pose(&s_eyes);
            const eyes_event_t poke = {.kind = EYES_EV_TAP, .x = pose->eye[EYES_LEFT].cx,
                                       .y = pose->eye[EYES_LEFT].cy};
            eyes_post_event(&s_eyes, &poke);
        }
        watch_stage(&s_eyes, &watch);
        const int scene = status(&s_eyes).rest_scene;
        const int leaver = leaver_of(scene);
        if (leaver >= 0 && scene != before) {
            played[leaver]++;
        }
        if (scene == EYES_SCENE_HIDE_AND_SEEK) {
            gone_for += wholly_out(&resting->eye[EYES_LEFT]) && wholly_out(&resting->eye[EYES_RIGHT])
                            ? 1
                            : 0;
        } else if (before == EYES_SCENE_HIDE_AND_SEEK) {
            hid += gone_for >= 20 ? 1 : 0;
            gone_for = 0;
        }
        before = scene;
        since_leaver = leaver >= 0 ? 0 : since_leaver + 1;
        elsewhere += status(&s_eyes).offstage && since_leaver > 90 ? 1 : 0;
    }
    printf("     in an hour of rest: hide and seek %d times, a walk round %d, a periscope %d, "
           "a ghost %d\n", played[0], played[1], played[2], played[3]);
    CHECK(watch.unsound == 0 && watch.unannounced == 0);
    for (int i = 0; i < LEAVERS; i++) {
        CHECK(played[i] > 5);
    }
    CHECK(elsewhere == 0);
    /* However a performance is drawn (shorter looks, a quicker pace), hiding hides: but for one
     * a poke cut short, perhaps, and the one the hour ends in. */
    CHECK(hid >= played[0] - 3);
}

/* --- At any frame rate ---------------------------------------------------------------------- */

static void the_acting_is_the_same_at_half_the_frame_rate(void)
{
    /* A landing and a blink at sixty frames a second and at thirty: the same flattening and the
     * same pop, to what a frame samples of them. */
    wobble_t landing[2];
    float pop[2];
    const uint32_t steps[2] = {FRAME_US, 2u * FRAME_US};
    for (int i = 0; i < 2; i++) {
        stand(&s_eyes, 14);
        turn(&s_eyes, 1.0f);
        landing[i] = watch_width(&s_eyes, EYES_RIGHT, (int)(1000000u / steps[i]), steps[i]);
        start_looking_ahead(&s_eyes, 15);
        pop[i] = pop_of(&s_eyes, NULL, steps[i]).taller;
    }
    CHECK_NEAR(landing[0].least, landing[1].least, 0.045f);
    CHECK_NEAR(landing[0].most_after_least, landing[1].most_after_least, 0.03f);
    CHECK_NEAR(pop[0], pop[1], 0.02f);
    CHECK(landing[1].least < 0.95f && pop[1] > 1.015f); /* both were seen at thirty too */
}

int main(void)
{
    eyes_sprites_bake(&s_sprites, 1.0f);
    RUN(a_fast_look_stretches_the_eyes_and_keeps_their_area);
    RUN(a_look_upwards_stretches_them_the_other_way);
    RUN(a_slow_look_stretches_nothing);
    RUN(an_eye_that_lands_flattens_and_wobbles);
    RUN(a_landed_eye_flattens_against_the_edge_it_fell_to);
    RUN(upside_down_an_eye_flattens_against_the_top);
    RUN(bouncing_and_wobbling_an_eye_never_goes_through_the_edge_it_fell_to);
    RUN(an_eye_lands_the_flatter_the_faster_it_falls);
    RUN(a_poked_eye_spreads_and_the_other_does_not);
    RUN(an_eye_opens_a_little_too_far_after_a_blink);
    RUN(a_slow_blink_or_a_half_one_pops_less);
    RUN(tilted_a_little_an_eye_still_opens_around_its_middle);
    RUN(lying_a_little_head_down_an_eye_still_opens_around_its_middle);
    RUN(however_it_is_handled_an_eye_keeps_a_shape);
    RUN(a_setting_out_of_all_measure_leaves_no_eye_flat_for_long);
    RUN(the_tremor_of_a_hand_wobbles_nothing);
    RUN(the_eye_on_the_side_a_look_goes_to_arrives_first);
    RUN(the_lids_arrive_after_the_eye);
    RUN(eyes_that_grow_move_apart);
    RUN(a_look_of_its_own_winds_up_and_travels_on_a_curve);
    RUN(a_small_look_is_played_as_it_was);
    RUN(a_look_a_finger_takes_is_dropped_not_played_late);
    RUN(a_change_of_state_drops_a_look_under_way);
    RUN(an_answer_to_a_touch_goes_straight_there);
    RUN(a_conversation_is_played_without_the_ornaments);
    RUN(outside_a_conversation_the_ornaments_are_played_whatever_the_state);
    RUN(the_eyes_keep_out_of_what_else_is_on_the_screen);
    RUN(a_line_that_comes_where_the_eyes_are_moves_them_out_without_a_jump);
    RUN(what_is_said_to_be_occupied_is_made_sound);
    RUN(an_eye_larger_than_its_room_is_cut_to_it);
    RUN(a_scene_takes_the_eyes_under_the_screen_and_brings_them_back);
    RUN(out_by_one_side_the_eyes_come_back_by_the_other);
    RUN(a_reach_out_of_all_measure_still_brings_the_eyes_back);
    RUN(a_scene_leaves_only_by_an_edge_nothing_occupies);
    RUN(a_look_leaves_the_screen_only_where_the_eyes_may);
    RUN(cut_while_the_eyes_are_away_a_scene_gives_them_back_without_a_jump);
    RUN(a_line_that_comes_while_the_eyes_are_under_the_screen_brings_them_up_gliding);
    RUN(a_line_that_goes_lets_the_eyes_leave_on_their_own_motion);
    RUN(a_band_that_comes_shuts_a_way_out_in_a_moment_not_at_once);
    RUN(the_scenes_that_leave_the_screen_are_scenes_of_rest_and_nothing_else_leaves);
    RUN(the_acting_is_the_same_at_half_the_frame_rate);
    return test_summary("test_acting");
}

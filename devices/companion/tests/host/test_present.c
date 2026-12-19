/* sources: components/display_out/src components/eyes_core/src components/texts/src */
/* Presenting: a change of the face nobody could see waits, never for long, and never when it
 * must go; the other layers go meanwhile, and take an eye they are drawn over with them. */
#include "display_out/present.h"

#include <math.h>
#include <stdint.h>

#include "constants.h"
#include "display_out/text.h"
#include "eyes/eyes.h"
#include "test.h"

#define FRAME_MS (1000.0f / 60.0f)
/** A change under the threshold: half of it. */
#define UNSEEN_PX (0.5f * DISPLAY_PRESENT_THRESHOLD_PX)
/** Room for what a frame may bring in these tests. */
#define ROOM 8

static const eyes_rect_t k_left_eye = {70, 150, 90, 150};
static const eyes_rect_t k_right_eye = {210, 150, 90, 150};
static const eyes_rect_t k_dot = {324, 32, 12, 12};      /* in its corner, away from the eyes */
static const eyes_rect_t k_notice = {40, 260, 280, 30};  /* a line of text across both eyes */

static present_t s_present;

static void start(void)
{
    present_config_t cfg;
    present_config_default(&cfg);
    present_init(&s_present, &cfg);
}

static bool same_rect(const eyes_rect_t *a, const eyes_rect_t *b)
{
    return a->x == b->x && a->y == b->y && a->w == b->w && a->h == b->h;
}

/* One frame where one eye changed by `pending_px` and no layer did: whether the eye is sent. */
static bool eye_goes(float pending_px, float frame_ms, bool tight)
{
    eyes_rect_t rects[ROOM] = {k_left_eye};
    bool current = false;
    const int count = present_plan(&s_present, rects, 1, 0, pending_px, frame_ms, tight, &current);
    CHECK(count == (current ? 1 : 0));
    CHECK(!current || same_rect(&rects[0], &k_left_eye));
    return current;
}

/* How many frames a change of `pending_px` waits before it goes, the frame it goes at not
 * counted. */
static int frames_held(float pending_px, float frame_ms, bool tight)
{
    int held = 0;
    while (!eye_goes(pending_px, frame_ms, tight) && held < 10000) {
        held++;
    }
    return held;
}

static void a_face_that_did_not_change_sends_nothing(void)
{
    start();
    for (int i = 0; i < 600; i++) {
        eyes_rect_t rects[ROOM];
        bool current = false;
        CHECK(present_plan(&s_present, rects, 0, 0, 0.0f, FRAME_MS, false, &current) == 0);
        CHECK(current); /* what is on screen is the face of the moment */
    }
}

static void a_change_one_can_see_goes_at_once(void)
{
    start();
    CHECK(eye_goes(DISPLAY_PRESENT_THRESHOLD_PX, FRAME_MS, false));
    CHECK(eye_goes(12.0f, FRAME_MS, false));
}

static void a_change_too_small_to_see_waits_but_not_for_long(void)
{
    /* It goes at the first frame that would otherwise leave it on screen past the bound, at the
     * full rate as at the slow one. */
    const float frames_ms[] = {FRAME_MS, 2.0f * FRAME_MS};
    for (unsigned i = 0; i < sizeof(frames_ms) / sizeof(frames_ms[0]); i++) {
        start();
        const int held = frames_held(UNSEEN_PX, frames_ms[i], false);
        const float waited_ms = (float)(held + 1) * frames_ms[i];
        CHECK(held >= 1);
        CHECK(waited_ms >= (float)DISPLAY_PRESENT_HOLD_MAX_MS - 0.01f);
        CHECK(waited_ms < (float)DISPLAY_PRESENT_HOLD_MAX_MS + frames_ms[i] + 0.01f);
    }
}

static void once_sent_the_wait_starts_over(void)
{
    start();
    const int whole = frames_held(UNSEEN_PX, FRAME_MS, false);
    CHECK(frames_held(UNSEEN_PX, FRAME_MS, false) == whole);
    /* Part of a wait, a change one can see, then a small one again: a whole wait. */
    CHECK(!eye_goes(UNSEEN_PX, FRAME_MS, false));
    CHECK(!eye_goes(UNSEEN_PX, FRAME_MS, false));
    CHECK(eye_goes(5.0f, FRAME_MS, false));
    CHECK(frames_held(UNSEEN_PX, FRAME_MS, false) == whole);
}

static void a_change_that_goes_away_stops_waiting(void)
{
    start();
    const int whole = frames_held(UNSEEN_PX, FRAME_MS, false);
    CHECK(!eye_goes(UNSEEN_PX, FRAME_MS, false));
    CHECK(!eye_goes(UNSEEN_PX, FRAME_MS, false));
    /* The face came back to what is on screen: nothing waits any more. */
    eyes_rect_t rects[ROOM];
    bool current = false;
    CHECK(present_plan(&s_present, rects, 0, 0, 0.0f, FRAME_MS, false, &current) == 0);
    CHECK(current);
    CHECK(frames_held(UNSEEN_PX, FRAME_MS, false) == whole);
}

static void short_of_time_a_larger_change_waits(void)
{
    const float between =
        0.5f * (DISPLAY_PRESENT_THRESHOLD_PX + DISPLAY_PRESENT_TIGHT_THRESHOLD_PX);
    start();
    CHECK(eye_goes(between, FRAME_MS, false));
    start();
    CHECK(!eye_goes(between, FRAME_MS, true));
    start();
    CHECK(eye_goes(DISPLAY_PRESENT_TIGHT_THRESHOLD_PX, FRAME_MS, true));
    /* Short of time or not, the same bound on the wait. */
    start();
    const int at_ease = frames_held(UNSEEN_PX, FRAME_MS, false);
    start();
    CHECK(frames_held(between, FRAME_MS, true) == at_ease);
}

static void a_reading_that_makes_no_sense_never_holds_a_frame_back(void)
{
    /* Rectangles to redraw with no measure of their change, or one that is not a number. */
    const float no_measure[] = {0.0f, -1.0f, NAN, INFINITY};
    for (unsigned i = 0; i < sizeof(no_measure) / sizeof(no_measure[0]); i++) {
        start();
        CHECK(eye_goes(no_measure[i], FRAME_MS, false));
    }
    /* A clock that makes no sense cannot count a wait: nothing waits on it. */
    const float no_time[] = {0.0f, -5.0f, NAN};
    for (unsigned i = 0; i < sizeof(no_time) / sizeof(no_time[0]); i++) {
        start();
        CHECK(eye_goes(UNSEEN_PX, no_time[i], false));
    }
}

static void without_a_threshold_every_change_goes_at_once(void)
{
    /* How a tool compares with and without: no threshold, nothing ever waits. */
    present_config_t cfg;
    present_config_default(&cfg);
    cfg.threshold_px = 0.0f;
    cfg.tight_threshold_px = 0.0f;
    present_init(&s_present, &cfg);
    CHECK(eye_goes(0.01f, FRAME_MS, false));
    CHECK(eye_goes(0.01f, FRAME_MS, true));
}

static void a_layer_beside_a_waiting_eye_goes_alone(void)
{
    /* The listening dot breathes in its corner while the eyes' change waits: the dot is sent,
     * the eyes are not, and their wait goes on. */
    start();
    const int whole = frames_held(UNSEEN_PX, FRAME_MS, false);
    int held = 0;
    for (;; held++) {
        eyes_rect_t rects[ROOM] = {k_left_eye, k_right_eye, k_dot};
        bool current = false;
        const int count =
            present_plan(&s_present, rects, 2, 1, UNSEEN_PX, FRAME_MS, false, &current);
        if (current) {
            CHECK(count == 3);
            break;
        }
        CHECK(count == 1);
        CHECK(same_rect(&rects[0], &k_dot));
        if (held > 10000) {
            break;
        }
    }
    CHECK(held == whole);
}

static void a_layer_over_a_waiting_eye_takes_the_face_with_it(void)
{
    /* A band never shows two faces at once: a line of text sent across an eye whose change
     * waits sends the face's change too, in rectangles that do not overlap. */
    start();
    CHECK(!eye_goes(UNSEEN_PX, FRAME_MS, false));
    eyes_rect_t rects[ROOM] = {k_left_eye, k_right_eye, k_notice};
    bool current = false;
    const int count = present_plan(&s_present, rects, 2, 1, UNSEEN_PX, FRAME_MS, false, &current);
    CHECK(current);
    CHECK(count == 1); /* the text crosses both eyes: one rectangle holds the three */
    CHECK(rects[0].x == 40 && rects[0].y == 150 && rects[0].w == 280 && rects[0].h == 150);
    /* And the wait starts over. */
    CHECK(frames_held(UNSEEN_PX, FRAME_MS, false) >= 1);
}

static void layers_whose_merged_rectangle_crosses_an_eye_take_the_face_too(void)
{
    /* Neither touches the eye, they overlap each other, and the one rectangle that holds both
     * crosses the eye's corner: sent as it is, it would show that corner alone anew. */
    start();
    const eyes_rect_t above = {20, 100, 70, 46};  /* ends above the eye, overlaps `beside` */
    const eyes_rect_t beside = {20, 140, 46, 60}; /* ends left of the eye */
    eyes_rect_t rects[ROOM] = {k_left_eye, above, beside};
    bool current = false;
    const int count = present_plan(&s_present, rects, 1, 2, UNSEEN_PX, FRAME_MS, false, &current);
    CHECK(current);
    CHECK(count == 1);
}

static void layers_come_out_merged_whatever_the_face_does(void)
{
    start();
    const eyes_rect_t first = {300, 20, 30, 20};
    const eyes_rect_t second = {320, 30, 30, 20};
    eyes_rect_t rects[ROOM] = {k_left_eye, first, second};
    bool current = true;
    const int count = present_plan(&s_present, rects, 1, 2, UNSEEN_PX, FRAME_MS, false, &current);
    CHECK(!current);
    CHECK(count == 1);
    CHECK(rects[0].x == 300 && rects[0].y == 20 && rects[0].w == 50 && rects[0].h == 30);
}

/* --- With a face ---------------------------------------------------------------------------- */

#define SCREEN_W 368
#define SCREEN_H 448
#define FRAME_US 16667u

static eyes_t s_eyes;

static void start_face(void)
{
    eyes_config_t cfg;
    eyes_config_default(&cfg, SCREEN_W, SCREEN_H);
    cfg.idle_scene_min_ms = -1.0f; /* no little scene: the face breathes, blinks and glances */
    eyes_init(&s_eyes, &cfg, 7u);
    start();
}

static void a_frame_tells_the_face_exactly_what_is_on_screen(void)
{
    /* The face is told its frame is on screen when its change was sent or it had none, and at
     * no other time: told too soon, the pixels of a change never sent would stay on the panel
     * for good. */
    start_face();
    int held = 0;
    int sent = 0;
    int untold = 0;
    int told_too_soon = 0;
    int confused = 0;
    for (int i = 0; i < 20 * 60; i++) {
        eyes_update(&s_eyes, FRAME_US);
        eyes_rect_t before[EYES_MAX_FRAME_RECTS];
        const int changed = eyes_dirty_rects(&s_eyes, before);
        eyes_rect_t rects[EYES_MAX_FRAME_RECTS + 1];
        const present_frame_t frame =
            present_frame(&s_present, &s_eyes, false, &k_dot, 1, FRAME_MS, false, rects);
        eyes_rect_t after[EYES_MAX_FRAME_RECTS];
        const int left = eyes_dirty_rects(&s_eyes, after);
        held += frame.face_held ? 1 : 0;
        sent += frame.face_sent ? 1 : 0;
        confused += frame.face_held && frame.face_sent ? 1 : 0;
        confused += frame.face_sent != (changed > 0 && !frame.face_held) ? 1 : 0;
        confused += frame.count < 1 ? 1 : 0; /* the dot at least */
        untold += !frame.face_held && left != 0 ? 1 : 0;
        told_too_soon += frame.face_held && left != changed ? 1 : 0;
    }
    CHECK(held > 100 && sent > 100);
    CHECK(confused == 0);
    CHECK(untold == 0);
    CHECK(told_too_soon == 0);
}

static void a_hidden_face_sends_nothing_and_counts_as_shown(void)
{
    /* The status card is in its place: the layers go, the face's rectangles do not, and its
     * frame counts as shown (when it comes back, the whole screen is redrawn). */
    start_face();
    for (int i = 0; i < 120; i++) {
        eyes_update(&s_eyes, FRAME_US);
        eyes_rect_t rects[EYES_MAX_FRAME_RECTS + 1];
        const present_frame_t frame =
            present_frame(&s_present, &s_eyes, true, &k_dot, 1, FRAME_MS, false, rects);
        CHECK(frame.count == 1 && same_rect(&rects[0], &k_dot));
        CHECK(!frame.face_sent && !frame.face_held);
        CHECK(eyes_pending_px(&s_eyes) == 0.0f);
    }
}

static void a_frame_with_no_layer_sends_the_face_alone(void)
{
    start_face();
    int sent = 0;
    int wrong = 0;
    for (int i = 0; i < 10 * 60; i++) {
        eyes_update(&s_eyes, FRAME_US);
        eyes_rect_t expected[EYES_MAX_FRAME_RECTS];
        const int changed = eyes_dirty_rects(&s_eyes, expected);
        eyes_rect_t rects[EYES_MAX_FRAME_RECTS];
        const present_frame_t frame =
            present_frame(&s_present, &s_eyes, false, NULL, 0, FRAME_MS, false, rects);
        sent += frame.face_sent ? 1 : 0;
        wrong += frame.count != (frame.face_sent ? changed : 0) ? 1 : 0;
    }
    CHECK(sent > 100);
    CHECK(wrong == 0);
}

/* --- What else is on the screen ------------------------------------------------------------- */

static layer_dot_t s_dot;
static layer_clock_t s_clock;
static layer_notice_t s_notice;
static uint8_t s_box_pixels[SCREEN_W * 64];

static void start_layers(bool listening)
{
    layer_dot_config_t dot_cfg;
    layer_dot_config_default(&dot_cfg);
    layer_dot_init(&s_dot, &dot_cfg, SCREEN_W, SCREEN_H, DISPLAY_GAMMA);
    layer_dot_set(&s_dot, true, listening);
    layer_clock_config_t clock_cfg;
    layer_clock_config_default(&clock_cfg);
    layer_clock_init(&s_clock, &clock_cfg, &text_font_small, SCREEN_W, SCREEN_H);
    layer_clock_set(&s_clock, listening);
    layer_notice_config_t notice_cfg;
    layer_notice_config_default(&notice_cfg);
    layer_notice_init(&s_notice, &notice_cfg, &text_font, SCREEN_W, SCREEN_H);
}

/* The layers advanced by a frame, as the drawing task advances them. */
static void layers_frame(void)
{
    layer_dot_update(&s_dot, FRAME_MS);
    layer_clock_update(&s_clock, FRAME_MS, layer_dot_look(&s_dot));
    layer_notice_update(&s_notice, FRAME_MS);
}

static void the_bands_hold_every_layer_and_a_gap(void)
{
    /* At rest the dot alone, wherever its walk takes it; in a session the clock and the line
     * under it; a notice at the bottom for as long as it shows. */
    start_layers(false);
    layers_frame();
    eyes_rect_t dot;
    CHECK(layer_dot_reach(&s_dot, &dot));
    present_occupied_t bands = present_occupied(&s_dot, &s_clock, &s_notice, SCREEN_H);
    CHECK(bands.top_px == (float)(dot.y + dot.h + DISPLAY_KEEP_OUT_GAP_PX));
    CHECK(bands.bottom_px == 0.0f);
    /* The dot walks for ten minutes: every place it takes is inside what was said of it. */
    int outside = 0;
    for (int i = 0; i < 600 * 60; i++) {
        layers_frame();
        const layer_dot_look_t *look = layer_dot_look(&s_dot);
        const float reach = DISPLAY_DOT_RADIUS_PX + 0.5f;
        outside += (float)look->cx - reach < (float)dot.x ||
                           (float)look->cx + reach > (float)(dot.x + dot.w) ||
                           (float)look->cy - reach < (float)dot.y ||
                           (float)look->cy + reach > (float)(dot.y + dot.h)
                       ? 1
                       : 0;
    }
    CHECK(outside == 0);
    CHECK(present_occupied(&s_dot, &s_clock, &s_notice, SCREEN_H).top_px == bands.top_px);

    start_layers(true);
    layer_clock_set_note(&s_clock, "0,0450 \xe2\x82\xac / 2,00 \xe2\x82\xac");
    for (int i = 0; i < 120; i++) {
        layers_frame();
    }
    const layer_clock_look_t *clock = layer_clock_look(&s_clock);
    CHECK(clock->shown && clock->box.h > 0);
    bands = present_occupied(&s_dot, &s_clock, &s_notice, SCREEN_H);
    CHECK(bands.top_px >= (float)(clock->box.y + clock->box.h + DISPLAY_KEEP_OUT_GAP_PX));
    CHECK(bands.top_px < 0.33f * (float)SCREEN_H); /* the face still has its place */

    layer_notice_show(&s_notice, "\xc3\x89" "coute activ\xc3\xa9" "e");
    layers_frame();
    eyes_rect_t notice;
    CHECK(layer_notice_box(&s_notice, &notice));
    bands = present_occupied(&s_dot, &s_clock, &s_notice, SCREEN_H);
    CHECK(bands.bottom_px == (float)(SCREEN_H - notice.y + DISPLAY_KEEP_OUT_GAP_PX));
    for (int i = 0; i < 5 * 60; i++) {
        layers_frame(); /* the line fades away */
    }
    CHECK(!layer_notice_box(&s_notice, &notice));
    CHECK(present_occupied(&s_dot, &s_clock, &s_notice, SCREEN_H).bottom_px == 0.0f);

    /* The session ends: the clock fades away, and its band with it; the dot keeps its own. A
     * dot that is hidden keeps none. */
    const float with_clock = present_occupied(&s_dot, &s_clock, &s_notice, SCREEN_H).top_px;
    layer_clock_set(&s_clock, false);
    for (int i = 0; i < 120; i++) {
        layers_frame();
    }
    CHECK(!layer_clock_look(&s_clock)->shown);
    bands = present_occupied(&s_dot, &s_clock, &s_notice, SCREEN_H);
    CHECK(bands.top_px < with_clock);
    CHECK(bands.top_px == (float)(dot.y + dot.h + DISPLAY_KEEP_OUT_GAP_PX));
    layer_dot_set(&s_dot, false, false);
    layers_frame();
    CHECK(!layer_dot_reach(&s_dot, &dot));
    CHECK(present_occupied(&s_dot, &s_clock, &s_notice, SCREEN_H).top_px == 0.0f);

    /* A display without one of them: nothing of its own is counted. */
    bands = present_occupied(NULL, NULL, NULL, SCREEN_H);
    CHECK(bands.top_px == 0.0f && bands.bottom_px == 0.0f);
}

/* The most light the face puts in a box of the screen, 0..255. */
static int face_light_in(const eyes_rect_t *box)
{
    int most = 0;
    for (int done = 0; done < box->h;) {
        const int lines = box->h - done < 64 ? box->h - done : 64;
        const eyes_rect_t band = {box->x, (int16_t)(box->y + done), box->w, (int16_t)lines};
        eyes_render_band(&s_eyes, &band, s_box_pixels, band.w);
        for (int p = 0; p < band.w * band.h; p++) {
            most = s_box_pixels[p] > most ? s_box_pixels[p] : most;
        }
        done += lines;
    }
    return most;
}

static void the_face_never_lights_a_pixel_of_the_dot_the_clock_or_a_notice(void)
{
    /* The whole loop of the drawing task, for four minutes: a face that plays its scenes (the
     * one that goes under the screen among them), fingers at the top and at the bottom, the
     * device turned upside down, a notice every twenty seconds. Not a pixel of an eye in the
     * box of the dot, of the clock, or of a notice once it has come. */
    eyes_config_t cfg;
    eyes_config_default(&cfg, SCREEN_W, SCREEN_H);
    cfg.idle_scene_min_ms = 500.0f;
    cfg.idle_scene_max_ms = 900.0f;
    cfg.sleep_after_ms = -1.0f;
    eyes_init(&s_eyes, &cfg, 11u);
    start_layers(true);
    layer_clock_set_note(&s_clock, "0,0450 \xe2\x82\xac / 2,00 \xe2\x82\xac");
    int over_dot = 0;
    int over_clock = 0;
    int over_notice = 0;
    int notices_checked = 0;
    float notice_for_ms = 0.0f;
    for (int i = 0; i < 240 * 60; i++) {
        const int beat = (i / 300) % 6;
        eyes_inputs_t held = {.gravity_y = 1.0f};
        if (beat == 1) {
            held = (eyes_inputs_t){.finger_down = true, .finger_x = 330.0f, .finger_y = 0.0f,
                                   .gravity_y = 1.0f};
        } else if (beat == 3) {
            held = (eyes_inputs_t){.finger_down = true, .finger_x = 184.0f, .finger_y = 448.0f,
                                   .gravity_y = 1.0f};
        } else if (beat == 5) {
            held = (eyes_inputs_t){.gravity_y = -1.0f};
        }
        eyes_feed(&s_eyes, &held);
        if (i % 1200 == 600) {
            layer_notice_show(&s_notice, "\xc3\x89" "coute activ\xc3\xa9" "e");
        }
        if (i % 1500 == 700) {
            eyes_play_scene(&s_eyes, EYES_SCENE_HIDE_AND_SEEK);
        }
        /* The frame, in the drawing task's order. */
        eyes_update(&s_eyes, FRAME_US);
        layers_frame();
        const present_occupied_t bands = present_occupied(&s_dot, &s_clock, &s_notice, SCREEN_H);
        eyes_set_occupied(&s_eyes, bands.top_px, bands.bottom_px);
        eyes_presented(&s_eyes);
        if (i < 60) {
            continue; /* the eyes open, the clock comes */
        }
        eyes_rect_t box;
        if (layer_dot_reach(&s_dot, &box)) {
            over_dot += face_light_in(&box) > 0 ? 1 : 0;
        }
        if (layer_clock_look(&s_clock)->shown) {
            over_clock += face_light_in(&layer_clock_look(&s_clock)->box) > 0 ? 1 : 0;
        }
        /* A notice comes where an eye may be: it is kept out of once the band has come. */
        notice_for_ms = layer_notice_box(&s_notice, &box) ? notice_for_ms + FRAME_MS : 0.0f;
        if (notice_for_ms > 600.0f) {
            notices_checked++;
            over_notice += face_light_in(&box) > 0 ? 1 : 0;
        }
    }
    CHECK(over_dot == 0);
    CHECK(over_clock == 0);
    CHECK(notices_checked > 500);
    CHECK(over_notice == 0);
}

int main(void)
{
    RUN(the_bands_hold_every_layer_and_a_gap);
    RUN(the_face_never_lights_a_pixel_of_the_dot_the_clock_or_a_notice);
    RUN(a_frame_tells_the_face_exactly_what_is_on_screen);
    RUN(a_hidden_face_sends_nothing_and_counts_as_shown);
    RUN(a_frame_with_no_layer_sends_the_face_alone);
    RUN(a_face_that_did_not_change_sends_nothing);
    RUN(a_change_one_can_see_goes_at_once);
    RUN(a_change_too_small_to_see_waits_but_not_for_long);
    RUN(once_sent_the_wait_starts_over);
    RUN(a_change_that_goes_away_stops_waiting);
    RUN(short_of_time_a_larger_change_waits);
    RUN(a_reading_that_makes_no_sense_never_holds_a_frame_back);
    RUN(without_a_threshold_every_change_goes_at_once);
    RUN(a_layer_beside_a_waiting_eye_goes_alone);
    RUN(a_layer_over_a_waiting_eye_takes_the_face_with_it);
    RUN(layers_whose_merged_rectangle_crosses_an_eye_take_the_face_too);
    RUN(layers_come_out_merged_whatever_the_face_does);
    return test_summary("test_present");
}

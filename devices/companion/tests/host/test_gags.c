/* sources: components/eyes_core/src */
/* The gags: a cartoon's timing (a burst past its place, a pose held without a breath, a shape that
 * takes seconds to melt), what starts each one, and where none may play: over a conversation. */
#include "eyes/eyes.h"

#include <math.h>
#include <string.h>

#include "../../components/eyes_core/src/eyes_internal.h" /* the scenes' steps */
#include "constants.h"
#include "test.h"

#define SCREEN_W 368
#define SCREEN_H 448
#define ROUND_SIDE 466
/** What the light and the hour take at the top of either screen, at the most (present_occupied). */
#define TOP_BAND_PX 66.0f
#define FRAME_US 16667u
#define FRAME_MS ((float)FRAME_US / 1000.0f)

static eyes_sprites_t s_sprites;
static eyes_t s_eyes;

/* A face at rest that plays nothing of its own accord; it dozes off after this long, or never
 * (below zero). */
static void start_with(eyes_config_t cfg, uint32_t seed, float sleep_after_ms)
{
    cfg.sprites = &s_sprites;
    cfg.idle_scene_min_ms = -1.0f;
    cfg.sleep_after_ms = sleep_after_ms;
    eyes_init(&s_eyes, &cfg, seed);
}

static void start(uint32_t seed, float sleep_after_ms)
{
    eyes_config_t cfg;
    eyes_config_default(&cfg, SCREEN_W, SCREEN_H);
    start_with(cfg, seed, sleep_after_ms);
}

/* The same on the round screen: its disc is the one inscribed in it. */
static void start_round(uint32_t seed)
{
    eyes_config_t cfg;
    eyes_config_default(&cfg, ROUND_SIDE, ROUND_SIDE);
    cfg.screen_round = true;
    cfg.light_on_top = true;
    start_with(cfg, seed, -1.0f);
}

static void frame(void)
{
    eyes_update(&s_eyes, FRAME_US);
    eyes_presented(&s_eyes);
}

static void advance(float seconds)
{
    const int frames = (int)(seconds * 1000000.0f / (float)FRAME_US);
    for (int i = 0; i < frames; i++) {
        frame();
    }
}

static eyes_status_t status(void)
{
    eyes_status_t out;
    eyes_get_status(&s_eyes, &out);
    return out;
}

static void set_pleasure(float pleasure)
{
    eyes_mood_t given;
    eyes_get_mood(&s_eyes, &given);
    given.pleasure = pleasure;
    eyes_set_mood(&s_eyes, &given);
}

/* Something happens, nowhere on the face; returns the scene that answers. */
static int happen(eyes_event_kind_t kind)
{
    const eyes_event_t event = {.kind = kind, .x = NAN, .y = NAN, .dx = 1.0f};
    eyes_post_event(&s_eyes, &event);
    frame();
    return status().reaction_scene;
}

static float tall(void)
{
    return eyes_pose(&s_eyes)->eye[EYES_LEFT].hh;
}

static float tall_of(eyes_expr_id_t expression)
{
    return s_eyes.cfg.half_height_px * eyes_expr_get(expression)->eye[EYES_LEFT].sy;
}

/* When a scene comes to its first step with this face and these flags, in milliseconds; -1 when
 * it has none. */
static float step_at(int scene, eyes_expr_id_t expression, uint16_t flags)
{
    const eyes_scene_t *steps = eyes_scene_get(scene);
    float at_ms = 0.0f;
    for (int i = 0; i < steps->count; i++) {
        if (steps->steps[i].expression == expression && (steps->steps[i].flags & flags) == flags) {
            return at_ms;
        }
        at_ms += (float)steps->steps[i].duration_ms;
    }
    return -1.0f;
}

/* --- A cartoon's timing --------------------------------------------------------------------- */

static void a_burst_is_wound_up_goes_past_its_place_and_rings(void)
{
    start(700, -1.0f);
    advance(2.0f);
    eyes_play_scene(&s_eyes, EYES_SCENE_BIG_TAKE);
    const float burst_ms = step_at(EYES_SCENE_BIG_TAKE, EYES_EXPR_TAKE, 0);
    const float over_ms = step_at(EYES_SCENE_BIG_TAKE, EYES_EXPR_TINY, 0);
    CHECK(burst_ms > 0.0f && over_ms > burst_ms);
    float pressed = 1.0e9f;
    float most = 0.0f;
    float back = 1.0e9f; /* the shortest once it has been its tallest */
    float at_ms = 0.0f;
    for (; at_ms < burst_ms; at_ms += FRAME_MS) {
        frame();
        pressed = fminf(pressed, tall());
    }
    for (; at_ms < over_ms - 2.0f * FRAME_MS; at_ms += FRAME_MS) {
        frame();
        back = tall() > most ? 1.0e9f : fminf(back, tall());
        most = fmaxf(most, tall());
    }
    const float place = tall(); /* where it is held, once it has stopped ringing */
    CHECK(fabsf(place - tall_of(EYES_EXPR_TAKE)) < 0.1f * tall_of(EYES_EXPR_TAKE));
    CHECK(pressed < 0.6f * s_eyes.cfg.half_height_px); /* the wind-up: pressed down first */
    CHECK(most > 1.08f * place);                       /* the burst: past its place ... */
    CHECK(back < 0.98f * place);                       /* ... and back under it: it rings */
}

static void melting_takes_seconds(void)
{
    start(701, -1.0f);
    advance(2.0f);
    eyes_play_scene(&s_eyes, EYES_SCENE_MELT);
    advance(0.001f * step_at(EYES_SCENE_MELT, EYES_EXPR_PUDDLE, 0));
    const float pool = tall_of(EYES_EXPR_PUDDLE);
    const float from = tall() - pool;
    CHECK(from > 0.25f * s_eyes.cfg.half_height_px);
    advance(0.5f);
    CHECK(tall() - pool > 0.5f * from); /* half a second later, hardly on its way ... */
    advance(2.0f);
    CHECK(tall() - pool < 0.15f * from); /* ... two more, a pool ... */
    const eyes_shape_t *left = &eyes_pose(&s_eyes)->eye[EYES_LEFT];
    CHECK(left->cy > 0.75f * (float)SCREEN_H); /* ... at the bottom of the screen */
}

/* A held pose: from the moment it has stopped ringing to its end, nothing of it moves, whatever
 * breath the face was in. (The whole face drifts, a quarter of a pixel in that time at most.) */
static void a_held_pose_does_not_breathe(void)
{
    const float from_ms = step_at(EYES_SCENE_BIG_TAKE, EYES_EXPR_TINY, EYES_STEP_HOLD);
    CHECK(from_ms > 0.0f);
    for (uint32_t seed = 710; seed < 722; seed++) {
        start(seed, -1.0f);
        advance(2.0f + 0.35f * (float)(seed - 710));
        eyes_play_scene(&s_eyes, EYES_SCENE_BIG_TAKE);
        advance(0.001f * (from_ms + 250.0f));
        const eyes_shape_t held = eyes_pose(&s_eyes)->eye[EYES_LEFT];
        float moved = 0.0f;
        for (int i = 0; i < 20; i++) {
            frame();
            const eyes_shape_t *now = &eyes_pose(&s_eyes)->eye[EYES_LEFT];
            moved = fmaxf(moved, fabsf(now->cy - held.cy));
            moved = fmaxf(moved, fabsf(now->hh - held.hh));
        }
        CHECK(moved < 0.3f);
    }
}

/* --- What starts them ----------------------------------------------------------------------- */

typedef struct {
    eyes_event_kind_t event;
    int times;      /* in a row: the last answer is the one looked at */
    float pleasure; /* the mood it finds the face in */
    int answers[4]; /* every scene that may answer; EYES_SCENE_NONE ends the list */
} start_case_t;

static void each_gag_has_what_starts_it(void)
{
    const start_case_t cases[] = {
        /* Taken in hand: a start, or out of its skin. */
        {EYES_EV_PICKUP, 1, 0.1f,
         {EYES_SCENE_STARTLED, EYES_SCENE_BIG_TAKE, EYES_SCENE_NONE, EYES_SCENE_NONE}},
        /* Shaken on and on: dead, one way or the other. */
        {EYES_EV_SHAKE, 2, 0.1f,
         {EYES_SCENE_PLAY_DEAD, EYES_SCENE_GHOST, EYES_SCENE_NONE, EYES_SCENE_NONE}},
        /* Knocked twice, a face that plays along sees stars. */
        {EYES_EV_FLICK, 2, 0.5f,
         {EYES_SCENE_STARS, EYES_SCENE_NONE, EYES_SCENE_NONE, EYES_SCENE_NONE}},
        /* On the ground after a fall: a long breath, or the damage. */
        {EYES_EV_LANDED, 1, 0.1f,
         {EYES_SCENE_PHEW, EYES_SCENE_PLAY_DEAD, EYES_SCENE_STARS, EYES_SCENE_GHOST}},
        /* Someone it missed and is glad to see: joy, or the wolf. */
        {EYES_EV_REUNION, 1, 0.3f,
         {EYES_SCENE_REUNION, EYES_SCENE_WOLF, EYES_SCENE_NONE, EYES_SCENE_NONE}},
        {EYES_EV_SURPRISE, 1, 0.4f,
         {EYES_SCENE_LOVE, EYES_SCENE_WOLF, EYES_SCENE_NONE, EYES_SCENE_NONE}},
        {EYES_EV_BATTERY_LOW, 1, 0.1f,
         {EYES_SCENE_AGONY, EYES_SCENE_NONE, EYES_SCENE_NONE, EYES_SCENE_NONE}},
    };
    enum { SEEDS = 60 };
    for (unsigned c = 0; c < sizeof(cases) / sizeof(cases[0]); c++) {
        int seen[4] = {0};
        int strangers = 0;
        for (uint32_t seed = 0; seed < SEEDS; seed++) {
            start(730u + 100u * c + seed, -1.0f);
            advance(1.0f);
            set_pleasure(cases[c].pleasure);
            int scene = EYES_SCENE_NONE;
            for (int time = 0; time < cases[c].times; time++) {
                advance(time > 0 ? 0.5f : 0.0f);
                scene = happen(cases[c].event);
            }
            bool known = false;
            for (int a = 0; a < 4 && cases[c].answers[a] != EYES_SCENE_NONE; a++) {
                if (scene == cases[c].answers[a]) {
                    seen[a]++;
                    known = true;
                }
            }
            strangers += known ? 0 : 1;
        }
        CHECK(strangers == 0);
        for (int a = 0; a < 4 && cases[c].answers[a] != EYES_SCENE_NONE; a++) {
            CHECK(seen[a] > SEEDS / 12); /* each of them, often enough to be met */
        }
    }
}

static bool is_a_gag(int scene)
{
    static const int gags[] = {EYES_SCENE_PLAY_DEAD, EYES_SCENE_BIG_TAKE, EYES_SCENE_WOLF,
                               EYES_SCENE_STARS,     EYES_SCENE_GHOST,    EYES_SCENE_MELT,
                               EYES_SCENE_AGONY};
    for (unsigned i = 0; i < sizeof(gags) / sizeof(gags[0]); i++) {
        if (scene == gags[i]) {
            return true;
        }
    }
    return false;
}

/* Whatever happens to the device while someone talks with it, once or on and on, in any mood: no
 * gag. */
static void no_gag_plays_over_a_conversation(void)
{
    int answered = 0;
    int gags = 0;
    for (int state = 0; state < EYES_STATE_COUNT; state++) {
        if (!eyes_state_converses((eyes_state_t)state)) {
            continue;
        }
        for (int kind = 0; kind < EYES_EV_KIND_COUNT; kind++) {
            for (int glad = 0; glad < 2; glad++) {
                start(1500u + (uint32_t)kind, -1.0f);
                advance(0.5f);
                eyes_set_state(&s_eyes, (eyes_state_t)state);
                advance(0.5f);
                set_pleasure(glad == 1 ? 0.6f : -0.6f);
                for (int time = 0; time < 5; time++) {
                    const int scene = happen((eyes_event_kind_t)kind);
                    answered += scene != EYES_SCENE_NONE ? 1 : 0;
                    gags += is_a_gag(scene) ? 1 : 0;
                    advance(0.3f);
                }
            }
        }
    }
    CHECK(answered > 500);
    CHECK(gags == 0);
}

/* --- The battery's agony -------------------------------------------------------------------- */

/* Frames until this reaction is on, or -1 when it does not come within ten seconds. */
static int frames_until(int scene)
{
    for (int i = 0; i < 600; i++) {
        if (status().reaction_scene == scene) {
            return i;
        }
        frame();
    }
    return -1;
}

static void sleeping_eyes_keep_their_agony_for_who_wakes_them(void)
{
    /* A battery runs low while nobody looks, more often than not: nobody is woken for it ... */
    start(1600, 1000.0f);
    advance(0.001f * (1000.0f + (float)EYES_DROWSY_MS) * 1.4f + 1.0f);
    CHECK(status().asleep);
    CHECK(happen(EYES_EV_BATTERY_LOW) == EYES_SCENE_NONE);
    advance(2.0f);
    CHECK(status().asleep && status().reaction_scene == EYES_SCENE_NONE);
    /* ... and whoever wakes them has it, once they are awake, and once. */
    CHECK(happen(EYES_EV_TAP) == EYES_SCENE_WAKE_UP);
    CHECK(frames_until(EYES_SCENE_AGONY) > 30);
    CHECK(frames_until(EYES_SCENE_NONE) > 300);
    CHECK(frames_until(EYES_SCENE_AGONY) == -1);
}

static void a_battery_low_in_a_conversation_or_at_night_is_no_joke(void)
{
    const eyes_state_t states[] = {EYES_ATTENTIVE, EYES_SPEAKING, EYES_ERROR, EYES_SLEEP};
    for (unsigned s = 0; s < sizeof(states) / sizeof(states[0]); s++) {
        start(1610u + s, -1.0f);
        advance(0.5f);
        eyes_set_state(&s_eyes, states[s]);
        advance(4.0f); /* what the state itself plays as it starts is over */
        CHECK(happen(EYES_EV_BATTERY_LOW) == EYES_SCENE_NONE);
        CHECK(frames_until(EYES_SCENE_AGONY) == -1);
        eyes_set_state(&s_eyes, EYES_IDLE); /* nor kept for later */
        CHECK(frames_until(EYES_SCENE_AGONY) == -1);
    }
}

/* --- Where they are drawn ------------------------------------------------------------------- */

/* The stars go round over the eyes: under the light and the hour, on the disc of a round screen,
 * and over the eyes rather than on them. */
static void the_stars_keep_to_their_place(void)
{
    for (int round = 0; round < 2; round++) {
        float highest = 1.0e9f;
        float farthest = 0.0f;
        int on_an_eye = 0;
        int stars = 0;
        for (uint32_t seed = 1630; seed < 1642; seed++) {
            round != 0 ? start_round(seed) : start(seed, -1.0f);
            eyes_set_occupied(&s_eyes, TOP_BAND_PX, 0.0f);
            advance(2.0f);
            eyes_play_scene(&s_eyes, EYES_SCENE_STARS);
            for (int i = 0; i < 420 && status().reaction_scene == EYES_SCENE_STARS; i++) {
                frame();
                const eyes_shape_t *eye = eyes_pose(&s_eyes)->eye;
                for (int s = 0; s < EYES_MAX_SPRITES; s++) {
                    const eyes_sprite_instance_t *star = &eyes_shapes(&s_eyes)[s];
                    if (star->kind != EYES_SPRITE_STAR || !(star->scale > 0.0f)) {
                        continue;
                    }
                    stars++;
                    const float reach = s_sprites.reach[EYES_SPRITE_STAR - 1] * star->scale;
                    const float middle = 0.5f * (float)ROUND_SIDE;
                    highest = fminf(highest, star->y - reach);
                    farthest = fmaxf(farthest,
                                     hypotf(star->x - middle, star->y - middle) + reach);
                    for (int side = 0; side < EYES_COUNT; side++) {
                        on_an_eye += fabsf(star->x - eye[side].cx) < eye[side].hw &&
                                             star->y > eye[side].cy - eye[side].hh
                                         ? 1
                                         : 0;
                    }
                }
            }
        }
        printf("     %s screen: the stars up to row %.0f, %.0f px from the middle, %.1f %% over"
               " an eye\n",
               round != 0 ? "round" : "flat", (double)highest, (double)farthest,
               (double)(100.0f * (float)on_an_eye / (float)(stars > 0 ? stars : 1)));
        CHECK(stars > 12 * 3 * 150);
        CHECK(highest >= TOP_BAND_PX);
        CHECK(round == 0 || farthest <= 0.5f * (float)ROUND_SIDE);
        CHECK(20 * on_an_eye < stars);
    }
}

/* Whatever a gag does to the eyes (out of their skin, a soul on its way up), no part of an eye
 * enters the band of the light and the hour, on either screen. */
static void no_gag_covers_the_light_nor_the_hour(void)
{
    const int scenes[] = {EYES_SCENE_BIG_TAKE,    EYES_SCENE_WOLF,  EYES_SCENE_STARS,
                          EYES_SCENE_GHOST,       EYES_SCENE_AGONY, EYES_SCENE_MELT,
                          EYES_SCENE_COUNT_SHEEP, EYES_SCENE_TENNIS};
    for (int round = 0; round < 2; round++) {
        for (unsigned s = 0; s < sizeof(scenes) / sizeof(scenes[0]); s++) {
            round != 0 ? start_round(1650u + s) : start(1650u + s, -1.0f);
            eyes_set_occupied(&s_eyes, TOP_BAND_PX, 0.0f);
            advance(2.0f);
            eyes_play_scene(&s_eyes, scenes[s]);
            float highest = 1.0e9f;
            for (int i = 0; i < 900 && status().reaction_scene == scenes[s]; i++) {
                frame();
                for (int side = 0; side < EYES_COUNT; side++) {
                    const eyes_shape_t *eye = &eyes_pose(&s_eyes)->eye[side];
                    if (eye->hw > 0.5f && eye->hh > 0.5f) {
                        const float bend = eye->bend < 0.0f ? -eye->bend : 0.0f;
                        highest = fminf(highest, eye->cy - eye->hh - bend);
                    }
                }
            }
            CHECK(status().reaction_scene == EYES_SCENE_NONE); /* seen to its end */
            CHECK(highest >= TOP_BAND_PX - 0.5f);
        }
    }
}

/* --- What the new scenes of rest show ------------------------------------------------------- */

static void a_rally_crosses_the_screen_faster_and_faster(void)
{
    start(1620, -1.0f);
    advance(1.0f);
    eyes_play_scene(&s_eyes, EYES_SCENE_TENNIS);
    float crossed_at_ms = -1.0f;
    float before = 0.0f;
    float last_ms = 1.0e9f;
    int crossings = 0;
    int slower = 0;
    for (float at_ms = 0.0f; at_ms < 5000.0f; at_ms += FRAME_MS) { /* to the daze it ends in */
        frame();
        const float look = status().look_x;
        if (fabsf(look) > 0.3f) {
            if (look * before < 0.0f) {
                const float rally_ms = at_ms - crossed_at_ms;
                if (crossed_at_ms >= 0.0f) {
                    slower += rally_ms > last_ms + 1.5f * FRAME_MS ? 1 : 0;
                    last_ms = rally_ms;
                }
                crossed_at_ms = at_ms;
                crossings++;
            }
            before = look;
        }
    }
    CHECK(crossings == 7);
    CHECK(slower == 0);
    CHECK(last_ms < 320.0f); /* no longer possible to follow: it ends in a daze */
}

static void a_periscope_is_one_eye_over_the_lower_edge(void)
{
    start(1621, -1.0f);
    advance(1.0f);
    eyes_play_scene(&s_eyes, EYES_SCENE_PERISCOPE);
    const float length_ms = 5930.0f;
    int gone = 0;
    int alone = 0;
    float left_most = 1.0e9f;
    float right_most = 0.0f;
    for (float at_ms = 0.0f; at_ms < length_ms - 1000.0f; at_ms += FRAME_MS) {
        frame();
        const eyes_shape_t *left = &eyes_pose(&s_eyes)->eye[EYES_LEFT];
        const eyes_shape_t *right = &eyes_pose(&s_eyes)->eye[EYES_RIGHT];
        const float top = fminf(left->cy - left->hh, right->cy - right->hh);
        if (top >= (float)SCREEN_H) {
            gone++;
        } else if (top > 0.55f * (float)SCREEN_H && fabsf(left->cx - right->cx) < left->hw) {
            alone++; /* the two are one, and it is over the edge */
            left_most = fminf(left_most, left->cx);
            right_most = fmaxf(right_most, left->cx);
        }
    }
    CHECK(gone > 30);
    CHECK(alone > 120);
    CHECK(right_most - left_most > 40.0f); /* it looks round */
}

static void sheep_put_the_eyes_to_sleep_for_a_moment(void)
{
    start(1622, -1.0f);
    advance(1.0f);
    eyes_play_scene(&s_eyes, EYES_SCENE_COUNT_SHEEP);
    int hops = 0;
    int shut = 0;
    bool in_a_hop = false;
    while (status().reaction_scene == EYES_SCENE_COUNT_SHEEP && hops < 100) {
        frame();
        const bool hopping = s_eyes.motion == EYES_MOTION_HOP;
        hops += hopping && !in_a_hop ? 1 : 0;
        in_a_hop = hopping;
        shut += status().expression == EYES_EXPR_CLOSED ? 1 : 0;
    }
    CHECK(hops == 4);
    CHECK(shut > 60); /* over a second: asleep on its feet */
    CHECK(status().expression != EYES_EXPR_CLOSED);
}

/* --- Their names ---------------------------------------------------------------------------- */

static void every_scene_has_a_name_of_its_own(void)
{
    for (int scene = 0; scene < EYES_SCENE_TOTAL; scene++) {
        const char *name = eyes_scene_name(scene);
        CHECK(strlen(name) > 2 && strncmp(name, "k_", 2) != 0);
        for (int other = 0; other < scene; other++) {
            CHECK(strcmp(name, eyes_scene_name(other)) != 0);
        }
    }
    CHECK(strcmp(eyes_scene_name(EYES_SCENE_YAWN), "yawn") == 0);
    CHECK(strcmp(eyes_scene_name(EYES_SCENE_WINK_RIGHT), "wink_right") == 0);
    CHECK(strcmp(eyes_scene_name(EYES_SCENE_NONE), "none") == 0);
    CHECK(strcmp(eyes_scene_name(EYES_SCENE_TOTAL), "none") == 0);
}

int main(void)
{
    eyes_sprites_bake(&s_sprites, 1.0f);
    RUN(a_burst_is_wound_up_goes_past_its_place_and_rings);
    RUN(melting_takes_seconds);
    RUN(a_held_pose_does_not_breathe);
    RUN(each_gag_has_what_starts_it);
    RUN(no_gag_plays_over_a_conversation);
    RUN(sleeping_eyes_keep_their_agony_for_who_wakes_them);
    RUN(a_battery_low_in_a_conversation_or_at_night_is_no_joke);
    RUN(the_stars_keep_to_their_place);
    RUN(no_gag_covers_the_light_nor_the_hour);
    RUN(a_rally_crosses_the_screen_faster_and_faster);
    RUN(a_periscope_is_one_eye_over_the_lower_edge);
    RUN(sheep_put_the_eyes_to_sleep_for_a_moment);
    RUN(every_scene_has_a_name_of_its_own);
    return test_summary("test_gags");
}

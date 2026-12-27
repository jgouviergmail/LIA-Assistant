/* sources: components/eyes_core/src */
/* What the face makes of what happens to it: tenderness warms it and roughness sours it, what
 * repeats wears off, its mood chooses how it answers, and in a conversation a touch is an
 * interruption it yields to, never an occasion for a gag. */
#include "eyes/eyes.h"

#include <math.h>
#include <string.h>

#include "../../components/eyes_core/src/eyes_internal.h" /* the scenes' steps */
#include "constants.h"
#include "test.h"

#define SCREEN_W 368
#define SCREEN_H 448
#define FRAME_US 16667u

static eyes_sprites_t s_sprites;
static eyes_t s_eyes;

static void start(uint32_t seed)
{
    eyes_config_t cfg;
    eyes_config_default(&cfg, SCREEN_W, SCREEN_H);
    cfg.sprites = &s_sprites;
    cfg.idle_scene_min_ms = -1.0f; /* no scene of its own: only what answers an event */
    cfg.sleep_after_ms = -1.0f;
    eyes_init(&s_eyes, &cfg, seed);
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

static eyes_mood_t mood(void)
{
    eyes_mood_t out;
    eyes_get_mood(&s_eyes, &out);
    return out;
}

static void set_pleasure(float pleasure)
{
    eyes_mood_t given = mood();
    given.pleasure = pleasure;
    eyes_set_mood(&s_eyes, &given);
}

typedef enum {
    ON_LEFT_EYE,
    ON_RIGHT_EYE,
    BETWEEN,
    ELSEWHERE,
} place_t;

/* Something happens at a place of the face as it is now; returns the scene that answers. */
static int happen(eyes_event_kind_t kind, place_t place)
{
    const eyes_pose_t *pose = eyes_pose(&s_eyes);
    const eyes_shape_t *left = &pose->eye[EYES_LEFT];
    const eyes_shape_t *right = &pose->eye[EYES_RIGHT];
    eyes_event_t event = {.kind = kind};
    switch (place) {
    case ON_LEFT_EYE:
        event.x = left->cx;
        event.y = left->cy;
        break;
    case ON_RIGHT_EYE:
        event.x = right->cx;
        event.y = right->cy;
        break;
    case BETWEEN:
        event.x = 0.5f * (left->cx + right->cx);
        event.y = 0.5f * (left->cy + right->cy);
        break;
    default:
        event.x = 0.5f * (left->cx + right->cx);
        event.y = 24.0f;
        break;
    }
    eyes_post_event(&s_eyes, &event);
    frame();
    return status().reaction_scene;
}

/* --- The mood feels what happens ------------------------------------------------------------ */

static void tenderness_warms_and_roughness_sours(void)
{
    const struct {
        eyes_event_kind_t kind;
        place_t place;
        int pleasure; /* its sign */
        int arousal;
    } cases[] = {
        {EYES_EV_STROKE, BETWEEN, 1, -1},     /* soothing */
        {EYES_EV_LONG_PRESS, BETWEEN, 1, -1}, /* held: soothing too, and warmer */
        {EYES_EV_DOUBLE_TAP, BETWEEN, 1, 1},  /* a tickle */
        {EYES_EV_TAP, ON_LEFT_EYE, -1, 1},    /* a poke in the eye */
        {EYES_EV_SHAKE, BETWEEN, -1, 1},
        {EYES_EV_FREEFALL, BETWEEN, -1, 1},
    };
    float fall = 0.0f;
    float shake = 0.0f;
    float held = 0.0f;
    float stroked = 0.0f;
    for (unsigned i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
        start(20u + i);
        advance(1.0f);
        const eyes_mood_t before = mood();
        (void)happen(cases[i].kind, cases[i].place);
        const eyes_mood_t after = mood();
        const float pleasure = after.pleasure - before.pleasure;
        const float arousal = after.arousal - before.arousal;
        CHECK((float)cases[i].pleasure * pleasure > 0.01f);
        CHECK((float)cases[i].arousal * arousal > 0.01f);
        CHECK(after.engagement > before.engagement); /* someone is there */
        fall = cases[i].kind == EYES_EV_FREEFALL ? pleasure : fall;
        shake = cases[i].kind == EYES_EV_SHAKE ? pleasure : shake;
        held = cases[i].kind == EYES_EV_LONG_PRESS ? pleasure : held;
        stroked = cases[i].kind == EYES_EV_STROKE ? pleasure : stroked;
    }
    CHECK(fall < shake);    /* a fall is worse than a shake */
    CHECK(held > stroked);  /* being held is warmer than one stroke */
}

static void a_fall_cows_the_face(void)
{
    start(30);
    advance(1.0f);
    const float before = mood().dominance;
    (void)happen(EYES_EV_FREEFALL, BETWEEN);
    CHECK(mood().dominance < before - 0.1f);
}

static void what_repeats_wears_off_and_is_forgotten(void)
{
    /* The fifth poke in a row weighs less on the mood than the first; left alone past its
     * memory, a poke weighs whole again. */
    start(31);
    advance(1.0f);
    float felt[5];
    for (int i = 0; i < 5; i++) {
        const float before = mood().pleasure;
        (void)happen(EYES_EV_TAP, ON_LEFT_EYE);
        felt[i] = before - mood().pleasure;
        advance(0.3f);
    }
    CHECK(felt[0] > 0.02f);
    CHECK(felt[4] > 0.0f);
    CHECK(felt[4] < 0.8f * felt[0]);
    for (int i = 1; i < 5; i++) {
        CHECK(felt[i] <= felt[i - 1] + 0.001f);
    }
    advance((float)EYES_TAP_MEMORY_MS / 1000.0f + 1.0f);
    const float before = mood().pleasure;
    (void)happen(EYES_EV_TAP, ON_LEFT_EYE);
    CHECK_NEAR(before - mood().pleasure, felt[0], 0.005f);
}

static void a_face_pushed_to_anger_sulks_until_it_is_made_up_with(void)
{
    /* Poked until it is angry, the face is left sour: its mood, not a timer. Three strokes and
     * it is no longer. */
    start(32);
    advance(1.0f);
    for (int i = 0; i < EYES_TAPS_TO_ANGER + 1; i++) {
        (void)happen(EYES_EV_TAP, ON_LEFT_EYE);
        advance(0.4f);
    }
    CHECK(mood().pleasure < -0.3f);
    advance(8.0f);
    CHECK(mood().pleasure < -0.25f); /* it lasts: minutes, not seconds */
    for (int i = 0; i < 3; i++) {
        (void)happen(EYES_EV_STROKE, BETWEEN);
        advance(1.5f);
    }
    CHECK(mood().pleasure > -0.15f);
}

/* --- The mood chooses the answer ------------------------------------------------------------ */

static void a_sour_mood_skips_the_wink(void)
{
    start(33);
    advance(1.0f);
    set_pleasure(0.5f);
    CHECK(happen(EYES_EV_TAP, ON_LEFT_EYE) == EYES_SCENE_WINK_LEFT);
    start(33);
    advance(1.0f);
    set_pleasure(0.5f);
    CHECK(happen(EYES_EV_TAP, ON_RIGHT_EYE) == EYES_SCENE_WINK_RIGHT);
    start(33);
    advance(1.0f);
    set_pleasure(-0.6f);
    CHECK(happen(EYES_EV_TAP, ON_LEFT_EYE) == EYES_SCENE_SIDE_EYE);
    /* Called from beside the eyes, a face at peace glances over; a sour one looks askance. */
    start(33);
    advance(1.0f);
    CHECK(happen(EYES_EV_TAP, ELSEWHERE) == EYES_SCENE_GLANCE);
    start(33);
    advance(1.0f);
    set_pleasure(-0.6f);
    CHECK(happen(EYES_EV_TAP, ELSEWHERE) == EYES_SCENE_SIDE_EYE);
}

static void the_mood_a_gesture_finds_answers_it(void)
{
    /* A face a poke would tip into sourness still winks at that poke: it is answered by the
     * mood it found, and felt afterwards. The next one gets the look askance. */
    start(37);
    advance(1.0f);
    set_pleasure(-0.20f);
    CHECK(happen(EYES_EV_TAP, ON_LEFT_EYE) == EYES_SCENE_WINK_LEFT);
    CHECK(mood().pleasure < -0.25f);
    advance((float)EYES_TAP_MEMORY_MS / 1000.0f + 1.0f);
    CHECK(happen(EYES_EV_TAP, ON_LEFT_EYE) == EYES_SCENE_SIDE_EYE);
}

static void a_shake_is_rougher_than_a_twirl(void)
{
    /* Both leave the eyes dizzy; a circle drawn with a finger is a game, a shake is not. */
    float soured[2];
    const eyes_event_kind_t kinds[2] = {EYES_EV_CIRCLE, EYES_EV_SHAKE};
    for (int i = 0; i < 2; i++) {
        start(38);
        advance(1.0f);
        const float before = mood().pleasure;
        CHECK(happen(kinds[i], BETWEEN) == EYES_SCENE_DIZZY);
        soured[i] = before - mood().pleasure;
    }
    CHECK(soured[1] > 3.0f * soured[0]);
    CHECK(soured[0] >= 0.0f);
}

static void a_sulk_laughs_at_nothing_and_takes_no_hearts(void)
{
    /* Tickled, a sour face rolls its eyes; held, it lets itself be soothed, and gives its hearts
     * only once it has come round. */
    start(34);
    advance(1.0f);
    set_pleasure(-0.6f);
    CHECK(happen(EYES_EV_DOUBLE_TAP, BETWEEN) == EYES_SCENE_EYE_ROLL);
    start(34);
    advance(1.0f);
    set_pleasure(-0.6f);
    const float before = mood().pleasure;
    CHECK(happen(EYES_EV_LONG_PRESS, BETWEEN) == EYES_SCENE_PLEASED);
    CHECK(mood().pleasure > before + 0.1f);
    start(34);
    advance(1.0f);
    set_pleasure(0.2f);
    CHECK(happen(EYES_EV_LONG_PRESS, BETWEEN) == EYES_SCENE_LOVE);
}

static void the_same_gesture_twice_is_not_answered_the_same_way(void)
{
    /* Where a gesture has more than one answer, the last one is not played again at once. */
    int same = 0;
    int answers[2] = {0, 0};
    for (uint32_t seed = 0; seed < 40; seed++) {
        start(100u + seed);
        advance(1.0f);
        set_pleasure(0.4f);
        int last = EYES_SCENE_NONE;
        for (int i = 0; i < 4; i++) {
            const int scene = happen(EYES_EV_DOUBLE_TAP, BETWEEN);
            same += scene == last ? 1 : 0;
            answers[0] += scene == EYES_SCENE_LAUGH ? 1 : 0;
            answers[1] += scene == EYES_SCENE_HAPPY_BOUNCE ? 1 : 0;
            last = scene;
            /* Past the gesture's memory: what is held here is the variety, not the wear. */
            advance((float)EYES_TAP_MEMORY_MS / 1000.0f + 3.0f);
            set_pleasure(0.4f);
        }
    }
    CHECK(same == 0);
    CHECK(answers[0] == 80 && answers[1] == 80);
}

static void the_ladders_of_old_still_stand(void)
{
    /* Three taps on an eye annoy, six anger; three strokes bring hearts, and the count starts
     * over. */
    start(35);
    advance(1.0f);
    const int taps[6] = {EYES_SCENE_WINK_LEFT, EYES_SCENE_WINK_LEFT, EYES_SCENE_ANNOYED,
                         EYES_SCENE_ANNOYED,   EYES_SCENE_ANNOYED,   EYES_SCENE_ANGRY};
    for (int i = 0; i < 6; i++) {
        CHECK(happen(EYES_EV_TAP, ON_LEFT_EYE) == taps[i]);
        advance(0.4f);
    }
    start(36);
    advance(1.0f);
    const int strokes[6] = {EYES_SCENE_PLEASED, EYES_SCENE_PLEASED, EYES_SCENE_LOVE,
                            EYES_SCENE_PLEASED, EYES_SCENE_PLEASED, EYES_SCENE_LOVE};
    for (int i = 0; i < 6; i++) {
        CHECK(happen(EYES_EV_STROKE, BETWEEN) == strokes[i]);
        advance(0.4f);
    }
}

/* --- In a conversation ---------------------------------------------------------------------- */

/* The states of a conversation, as the engine tells them (test_director holds that telling state
 * by state): one more is put through what follows at once. */
static unsigned conversing(eyes_state_t out[EYES_STATE_COUNT])
{
    unsigned count = 0;
    for (int state = 0; state < EYES_STATE_COUNT; state++) {
        if (eyes_state_converses((eyes_state_t)state)) {
            out[count++] = (eyes_state_t)state;
        }
    }
    return count;
}

static void a_touch_in_a_conversation_yields_and_plays_no_gag(void)
{
    /* The person touches the screen to cut in: the eyes give them the floor, with a nod over the
     * face of the state. No wink, no hearts over the eyes, no laugh, whatever the mood. */
    const struct {
        eyes_event_kind_t kind;
        place_t place;
    } touches[] = {
        {EYES_EV_TAP, ON_LEFT_EYE}, {EYES_EV_TAP, BETWEEN},        {EYES_EV_TAP, ELSEWHERE},
        {EYES_EV_DOUBLE_TAP, BETWEEN}, {EYES_EV_LONG_PRESS, BETWEEN}, {EYES_EV_STROKE, BETWEEN},
    };
    const float moods[] = {-0.8f, 0.1f, 0.8f};
    eyes_state_t states[EYES_STATE_COUNT];
    const unsigned count = conversing(states);
    CHECK(count >= 12); /* from the opening to the answer, every family of lookup */
    for (unsigned s = 0; s < count; s++) {
        for (unsigned t = 0; t < sizeof(touches) / sizeof(touches[0]); t++) {
            start(200u + s * 10u + t);
            advance(0.5f);
            eyes_set_state(&s_eyes, states[s]);
            advance(1.5f);
            set_pleasure(moods[(s + t) % 3]);
            const eyes_mood_t before = mood();
            CHECK(happen(touches[t].kind, touches[t].place) == EYES_SCENE_YIELD);
            /* Nothing takes the place of the state's face while it plays, and no shape. */
            int hidden = 0;
            int shapes = 0;
            for (int i = 0; i < 90; i++) {
                frame();
                const eyes_status_t now = status();
                hidden += now.expression == EYES_EXPR_HIDDEN || now.expression == EYES_EXPR_JOY ||
                                  now.expression == EYES_EXPR_UNIMPRESSED
                              ? 1
                              : 0;
                shapes += now.sprite != EYES_SPRITE_NONE ? 1 : 0;
            }
            CHECK(hidden == 0 && shapes == 0);
            CHECK(status().reaction_scene == EYES_SCENE_NONE);
            CHECK(status().state == states[s]);
            /* A command, not a caress: the pleasure it would be at rest is not felt. */
            CHECK_NEAR(mood().pleasure, before.pleasure, 0.03f);
        }
    }
}

static void six_touches_in_a_conversation_never_anger(void)
{
    start(40);
    eyes_set_state(&s_eyes, EYES_SPEAKING);
    advance(1.0f);
    for (int i = 0; i < 8; i++) {
        CHECK(happen(EYES_EV_TAP, ON_LEFT_EYE) == EYES_SCENE_YIELD);
        advance(0.3f);
    }
}

static void what_moves_the_device_still_shows_in_a_conversation(void)
{
    /* A shake is not a way to cut in: the eyes are as dizzy as at rest, then the state's face
     * is back. */
    start(41);
    eyes_set_state(&s_eyes, EYES_SPEAKING);
    advance(1.0f);
    CHECK(happen(EYES_EV_SHAKE, BETWEEN) == EYES_SCENE_DIZZY);
    advance(8.0f);
    CHECK(status().reaction_scene == EYES_SCENE_NONE);
    CHECK(status().expression == EYES_EXPR_SPEAKING);
    start(42);
    eyes_set_state(&s_eyes, EYES_HEARING);
    advance(1.0f);
    CHECK(happen(EYES_EV_FREEFALL, BETWEEN) == EYES_SCENE_PANIC);
}

static void a_conversation_takes_the_face_up_and_leaves_it_glad(void)
{
    start(43);
    advance(1.0f);
    const eyes_mood_t alone = mood();
    eyes_set_state(&s_eyes, EYES_CONNECTING);
    frame();
    CHECK(mood().engagement > alone.engagement + 0.3f); /* at once: someone wants to talk */
    eyes_set_state(&s_eyes, EYES_ATTENTIVE);
    advance(60.0f);
    const eyes_mood_t talking = mood();
    CHECK(talking.engagement > 0.6f); /* and for as long as it lasts */
    CHECK(talking.arousal > alone.arousal + 0.05f);
    eyes_set_state(&s_eyes, EYES_ENDING);
    frame();
    CHECK(mood().pleasure > talking.pleasure + 0.05f);
    eyes_set_state(&s_eyes, EYES_IDLE);
    advance(240.0f);
    CHECK(mood().engagement < 0.1f); /* alone again */
}

static void an_error_is_felt(void)
{
    start(44);
    advance(1.0f);
    const eyes_mood_t before = mood();
    eyes_set_state(&s_eyes, EYES_ERROR);
    frame();
    CHECK(mood().pleasure < before.pleasure - 0.05f);
    CHECK(mood().dominance < before.dominance - 0.05f);
}

static void changes_of_state_within_a_conversation_feel_nothing(void)
{
    /* Hearing, thinking, speaking, a hundred times: one conversation, greeted once. */
    start(45);
    eyes_set_state(&s_eyes, EYES_ATTENTIVE);
    advance(120.0f);
    const eyes_mood_t settled = mood();
    for (int i = 0; i < 100; i++) {
        eyes_set_state(&s_eyes, EYES_HEARING);
        frame();
        eyes_set_state(&s_eyes, EYES_THINKING);
        frame();
        eyes_set_state(&s_eyes, EYES_SPEAKING);
        frame();
    }
    CHECK_NEAR(mood().pleasure, settled.pleasure, 0.02f);
    CHECK_NEAR(mood().arousal, settled.arousal, 0.05f);
}

/* --- A joke never looks like an alarm ------------------------------------------------------- */

static bool shows_the_face_of_an_error(int scene_id)
{
    const eyes_scene_t *scene = eyes_scene_get(scene_id);
    if (scene == NULL) {
        return false;
    }
    for (int i = 0; i < scene->count; i++) {
        if (scene->steps[i].expression == EYES_EXPR_SAD) {
            return true;
        }
    }
    return false;
}

static void no_answer_wears_the_face_of_an_error(void)
{
    /* The sad face and its shake of the head say « something failed »: nothing that happens to
     * the face, in no mood, is answered with them. Every event there is, and any there will be. */
    const place_t places[] = {ON_LEFT_EYE, ON_RIGHT_EYE, BETWEEN, ELSEWHERE};
    int alarms = 0;
    int answered = 0;
    for (unsigned k = 0; k < EYES_EV_KIND_COUNT; k++) {
        for (unsigned p = 0; p < sizeof(places) / sizeof(places[0]); p++) {
            for (int pleasure = -10; pleasure <= 10; pleasure += 2) {
                start(300u + k);
                advance(0.6f);
                set_pleasure(0.1f * (float)pleasure);
                for (int again = 0; again < 7; again++) {
                    const int scene = happen((eyes_event_kind_t)k, places[p]);
                    answered += scene != EYES_SCENE_NONE ? 1 : 0;
                    alarms += scene == EYES_SCENE_REFUSE || shows_the_face_of_an_error(scene) ? 1
                                                                                             : 0;
                    advance(0.3f);
                }
            }
        }
    }
    CHECK(answered > 2000);
    CHECK(alarms == 0);
}

/* --- The senses that came later: a flick, a scrub, a finger that stays, a fall that ends ----- */

static int flick(float dx, float dy)
{
    const eyes_pose_t *pose = eyes_pose(&s_eyes);
    const eyes_event_t event = {.kind = EYES_EV_FLICK,
                                .x = 0.5f * (pose->eye[EYES_LEFT].cx + pose->eye[EYES_RIGHT].cx),
                                .y = pose->eye[EYES_LEFT].cy,
                                .dx = dx,
                                .dy = dy};
    eyes_post_event(&s_eyes, &event);
    frame();
    return status().reaction_scene;
}

static void a_flick_knocks_the_eyes_the_way_it_goes(void)
{
    /* A glad face, flicked: its eyes are knocked the way the finger went, whichever way, then
     * shake it off. Where the finger touched does not matter: a flick is a push. */
    const float ways[][2] = {{1.0f, 0.0f}, {-1.0f, 0.0f}, {0.0f, -1.0f}, {0.707f, 0.707f}};
    for (unsigned w = 0; w < sizeof(ways) / sizeof(ways[0]); w++) {
        start(400u + w);
        advance(1.0f);
        set_pleasure(0.3f);
        CHECK(flick(ways[w][0], ways[w][1]) == EYES_SCENE_FLICKED);
        float along = 0.0f; /* how far the gaze went that way */
        for (int i = 0; i < 14; i++) {
            frame();
            const eyes_status_t now = status();
            along = fmaxf(along, now.look_x * ways[w][0] + now.look_y * ways[w][1]);
        }
        CHECK(along > 0.6f);
        advance(2.0f);
        CHECK(status().reaction_scene == EYES_SCENE_NONE);
    }
    /* A way that is no number knocks them nowhere, and breaks nothing. */
    start(404);
    advance(1.0f);
    set_pleasure(0.3f);
    CHECK(flick(NAN, INFINITY) == EYES_SCENE_FLICKED);
    float strayed = 0.0f;
    for (int i = 0; i < 14; i++) {
        frame();
        const eyes_status_t now = status();
        CHECK(isfinite(now.look_x) && isfinite(now.look_y));
        strayed = fmaxf(strayed, fmaxf(fabsf(now.look_x), fabsf(now.look_y)));
    }
    CHECK(strayed < 0.3f);
    /* A sour face is not amused; and in a conversation a flick is a touch like another. */
    start(405);
    advance(1.0f);
    set_pleasure(-0.6f);
    CHECK(flick(1.0f, 0.0f) == EYES_SCENE_ANNOYED);
    start(406);
    advance(0.5f);
    eyes_set_state(&s_eyes, EYES_SPEAKING);
    advance(1.0f);
    CHECK(flick(1.0f, 0.0f) == EYES_SCENE_YIELD);
}

static void flick_after_flick_annoys_then_angers(void)
{
    /* The ladder of the pokes: a game at first, stars at the second, then enough is enough. */
    start(407);
    advance(1.0f);
    set_pleasure(0.5f);
    const eyes_config_t *cfg = eyes_tunables(&s_eyes);
    const int annoy = (int)cfg->taps_to_annoy;
    const int anger = (int)cfg->taps_to_anger;
    CHECK(annoy > 1 && anger > annoy);
    for (int times = 1; times <= anger; times++) {
        const int scene = flick(times % 2 == 0 ? 1.0f : -1.0f, 0.0f);
        if (times < annoy) {
            CHECK(scene == (times == 1 ? EYES_SCENE_FLICKED : EYES_SCENE_STARS));
        } else if (times < anger) {
            CHECK(scene == EYES_SCENE_ANNOYED);
        } else {
            CHECK(scene == EYES_SCENE_ANGRY);
        }
        advance(0.35f);
    }
}

static void a_finger_that_stays_after_the_hearts_is_a_cuddle(void)
{
    /* Glad: the hearts for the long press, then, the finger still there, eyes shut on a smile
     * that purr; no shape over them. */
    start(408);
    advance(1.0f);
    set_pleasure(0.4f);
    CHECK(happen(EYES_EV_LONG_PRESS, BETWEEN) == EYES_SCENE_LOVE);
    advance(4.0f);
    CHECK(happen(EYES_EV_LONG_HOLD, BETWEEN) == EYES_SCENE_CUDDLE);
    int shut = 0;
    int shapes = 0;
    float least = 1000.0f;
    float most = 0.0f;
    for (int i = 0; i < 120; i++) {
        frame();
        const eyes_status_t now = status();
        const float tall = eyes_pose(&s_eyes)->eye[EYES_LEFT].hh;
        shut += now.expression == EYES_EXPR_JOY ? 1 : 0;
        shapes += now.sprite != EYES_SPRITE_NONE ? 1 : 0;
        if (i > 30) {
            least = fminf(least, tall);
            most = fmaxf(most, tall);
        }
    }
    CHECK(shut == 120 && shapes == 0);
    CHECK(most > 1.15f * least); /* the purr: they swell and sink */
    const float before = mood().pleasure;
    advance(2.0f);
    CHECK(status().reaction_scene == EYES_SCENE_NONE);
    CHECK(before > 0.4f); /* it was felt */
    /* Sour: the hold soothes first, and the hearts come once the face has come round. */
    start(409);
    advance(1.0f);
    set_pleasure(-0.6f);
    CHECK(happen(EYES_EV_LONG_PRESS, BETWEEN) == EYES_SCENE_PLEASED);
    advance(3.0f);
    set_pleasure(-0.6f);
    CHECK(happen(EYES_EV_LONG_HOLD, BETWEEN) == EYES_SCENE_LOVE);
}

static void a_fast_scrub_tickles_as_a_double_tap_does(void)
{
    for (int mood_sign = -1; mood_sign <= 1; mood_sign += 2) {
        start(410u + (unsigned)(mood_sign + 1));
        advance(1.0f);
        set_pleasure(0.6f * (float)mood_sign);
        const int scrubbed = happen(EYES_EV_TICKLE, BETWEEN);
        start(410u + (unsigned)(mood_sign + 1));
        advance(1.0f);
        set_pleasure(0.6f * (float)mood_sign);
        CHECK(happen(EYES_EV_DOUBLE_TAP, BETWEEN) == scrubbed);
        if (mood_sign > 0) {
            CHECK(scrubbed == EYES_SCENE_LAUGH || scrubbed == EYES_SCENE_HAPPY_BOUNCE);
        } else {
            CHECK(scrubbed == EYES_SCENE_EYE_ROLL);
        }
    }
}

static void what_the_device_goes_through_is_answered(void)
{
    /* Kept upside down: a glad face laughs, any other rolls its eyes. */
    start(412);
    advance(1.0f);
    set_pleasure(0.5f);
    CHECK(happen(EYES_EV_UPSIDE_DOWN, ELSEWHERE) == EYES_SCENE_LAUGH);
    start(413);
    advance(1.0f);
    set_pleasure(0.0f);
    CHECK(happen(EYES_EV_UPSIDE_DOWN, ELSEWHERE) == EYES_SCENE_EYE_ROLL);
    /* At rest again after a fall: the fright goes, a long breath, glad of it. (Or a gag, which
     * has its own tests: the breath is then the answer to one of the next landings.) */
    start(414);
    advance(1.0f);
    CHECK(happen(EYES_EV_FREEFALL, ELSEWHERE) == EYES_SCENE_PANIC);
    advance(1.5f);
    const eyes_mood_t frightened = mood();
    int landed = happen(EYES_EV_LANDED, ELSEWHERE);
    CHECK(mood().pleasure > frightened.pleasure && mood().arousal < frightened.arousal);
    for (int again = 0; again < 20 && landed != EYES_SCENE_PHEW; again++) {
        advance(12.0f);
        landed = happen(EYES_EV_LANDED, ELSEWHERE);
    }
    CHECK(landed == EYES_SCENE_PHEW);
    int shut = 0;
    for (int i = 0; i < 200; i++) {
        frame();
        shut += status().expression == EYES_EXPR_CLOSED ? 1 : 0;
    }
    CHECK(shut > 30 && shut < 80); /* the breath out, eyes shut most of a second */
    CHECK(status().reaction_scene == EYES_SCENE_NONE);
    /* Neither is a touch: in a conversation they still show. */
    start(416);
    advance(0.5f);
    eyes_set_state(&s_eyes, EYES_ATTENTIVE);
    advance(1.0f);
    CHECK(happen(EYES_EV_UPSIDE_DOWN, ELSEWHERE) != EYES_SCENE_YIELD);
    CHECK(happen(EYES_EV_LANDED, ELSEWHERE) == EYES_SCENE_PHEW);
}

/* --- The bond: who comes is greeted ---------------------------------------------------------- */

/* Something that happens nowhere on the face (a greeting, the day's surprise); returns the scene
 * that answers. */
static int greet(eyes_event_kind_t kind)
{
    const eyes_event_t event = {.kind = kind, .x = NAN, .y = NAN};
    eyes_post_event(&s_eyes, &event);
    frame();
    return status().reaction_scene;
}

static void who_comes_is_greeted_as_the_mood_has_it(void)
{
    /* The first visit of a day, to a glad face: a hello, and it is the gladder for it. */
    start(420);
    advance(1.0f);
    set_pleasure(0.3f);
    const eyes_mood_t before = mood();
    CHECK(greet(EYES_EV_HELLO) == EYES_SCENE_HELLO);
    CHECK(mood().pleasure > before.pleasure && mood().engagement > before.engagement);
    /* A sour one gives a look askance: it has not forgotten. */
    start(421);
    advance(1.0f);
    set_pleasure(-0.5f);
    CHECK(greet(EYES_EV_HELLO) == EYES_SCENE_SIDE_EYE);
    /* Back after days away: joy, or the wolf's (test_gags.c). To a face that missed them: a huff
     * first. Either way it is far gladder for it. */
    start(422);
    advance(1.0f);
    set_pleasure(0.2f);
    const int joy = greet(EYES_EV_REUNION);
    CHECK(joy == EYES_SCENE_REUNION || joy == EYES_SCENE_WOLF);
    start(423);
    advance(1.0f);
    set_pleasure(EYES_MOOD_REST_PLEASURE - EYES_MOOD_BOND_SWING); /* where a week alone leaves it */
    const eyes_mood_t missed = mood();
    CHECK(greet(EYES_EV_REUNION) == EYES_SCENE_HUFF);
    CHECK(mood().pleasure > missed.pleasure + 0.2f);
    /* A long weekend leaves it glad enough for joy (bond.h: still warm after three days). */
    start(424);
    advance(1.0f);
    set_pleasure(EYES_MOOD_REST_PLEASURE + 0.2f * EYES_MOOD_BOND_SWING);
    const int weekend = greet(EYES_EV_REUNION);
    CHECK(weekend == EYES_SCENE_REUNION || weekend == EYES_SCENE_WOLF);
    /* The day's surprise: hearts out of nowhere from a glad face, or the wolf; a trick from any
     * other. */
    start(425);
    advance(1.0f);
    set_pleasure(0.4f);
    const int surprise = greet(EYES_EV_SURPRISE);
    CHECK(surprise == EYES_SCENE_LOVE || surprise == EYES_SCENE_WOLF);
    start(426);
    advance(1.0f);
    set_pleasure(0.0f);
    CHECK(greet(EYES_EV_SURPRISE) == EYES_SCENE_SHOW_OFF);
}

static void a_greeting_is_of_rest_never_of_a_conversation(void)
{
    /* Said during a conversation (a caller gone wrong): nothing is played over the face of the
     * state, nothing is felt, and nothing is owed for later. */
    const eyes_event_kind_t kinds[] = {EYES_EV_HELLO, EYES_EV_REUNION, EYES_EV_SURPRISE,
                                       EYES_EV_BATTERY_LOW};
    for (unsigned k = 0; k < sizeof(kinds) / sizeof(kinds[0]); k++) {
        start(430u + k);
        advance(0.5f);
        eyes_set_state(&s_eyes, EYES_SPEAKING);
        advance(1.5f);
        const eyes_mood_t talking = mood();
        CHECK(greet(kinds[k]) == EYES_SCENE_NONE);
        CHECK(fabsf(mood().pleasure - talking.pleasure) < 0.005f);
        CHECK(fabsf(mood().engagement - talking.engagement) < 0.005f);
        int played = 0;
        for (int i = 0; i < 300; i++) {
            frame();
            played += status().reaction_scene != EYES_SCENE_NONE ? 1 : 0;
        }
        CHECK(played == 0);
    }
}

/* Eyes that fell asleep on their own, a few seconds after the start; left alone they do so
 * again, later than any scene played to them here lasts. */
static void start_asleep(uint32_t seed)
{
    eyes_config_t cfg;
    eyes_config_default(&cfg, SCREEN_W, SCREEN_H);
    cfg.sprites = &s_sprites;
    cfg.idle_scene_min_ms = -1.0f;
    cfg.sleep_after_ms = 5000.0f;
    cfg.drowsy_ms = 500.0f;
    eyes_init(&s_eyes, &cfg, seed);
    advance(14.0f);
}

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

static void a_greeting_to_sleeping_eyes_waits_until_they_are_awake(void)
{
    /* Who comes wakes them (the touch is spent on that, as ever), and is greeted once they are
     * awake: the first visit of a day is often to sleeping eyes. */
    start_asleep(440);
    CHECK(status().asleep);
    CHECK(happen(EYES_EV_TAP, ELSEWHERE) == EYES_SCENE_WAKE_UP);
    CHECK(greet(EYES_EV_HELLO) == EYES_SCENE_WAKE_UP);
    const int greeted = frames_until(EYES_SCENE_HELLO);
    CHECK(greeted > 30); /* after the waking up, not over it */
    CHECK(!status().asleep);
    /* Once: it is over in the time one hello takes, and nothing more is owed. */
    const int over = frames_until(EYES_SCENE_NONE);
    CHECK(over > 60 && over < 150);
    int again = 0;
    for (int i = 0; i < 40; i++) {
        frame();
        again += status().reaction_scene == EYES_SCENE_HELLO ? 1 : 0;
    }
    CHECK(again == 0);
    /* A reunion waits the same way, and is answered by the mood it finds then. */
    start_asleep(441);
    CHECK(greet(EYES_EV_REUNION) == EYES_SCENE_WAKE_UP);
    CHECK(frames_until(EYES_SCENE_REUNION) > 30);
    /* A touch alone wakes them and nothing comes after: nothing is owed for a tap. */
    start_asleep(442);
    CHECK(happen(EYES_EV_TAP, ELSEWHERE) == EYES_SCENE_WAKE_UP);
    int after = 0;
    for (int i = 0; i < 240; i++) {
        frame();
        after += status().reaction_scene != EYES_SCENE_NONE &&
                         status().reaction_scene != EYES_SCENE_WAKE_UP
                     ? 1
                     : 0;
    }
    CHECK(after == 0);
    CHECK(status().reaction_scene == EYES_SCENE_NONE && !status().asleep);
    /* The day's surprise is not for sleeping eyes: it wakes nobody and is not kept. */
    start_asleep(443);
    CHECK(greet(EYES_EV_SURPRISE) == EYES_SCENE_NONE);
    CHECK(status().asleep);
    /* A greeting owed is dropped when a conversation begins before it is said: the
     * conversation is the greeting. */
    start_asleep(444);
    CHECK(greet(EYES_EV_HELLO) == EYES_SCENE_WAKE_UP);
    eyes_set_state(&s_eyes, EYES_CONNECTING);
    CHECK(frames_until(EYES_SCENE_HELLO) == -1);
    eyes_set_state(&s_eyes, EYES_IDLE);
    CHECK(frames_until(EYES_SCENE_HELLO) == -1);
    /* ... and when something else happens to the face first: that is answered instead. */
    start_asleep(445);
    CHECK(greet(EYES_EV_HELLO) == EYES_SCENE_WAKE_UP);
    advance(0.3f);
    CHECK(happen(EYES_EV_STROKE, BETWEEN) == EYES_SCENE_PLEASED);
    CHECK(frames_until(EYES_SCENE_HELLO) == -1);
}

/* --- Waking up ------------------------------------------------------------------------------ */

/* What eyes that fell asleep on their own show as they wake. */
typedef struct {
    int scene;      /* the way they woke */
    int frames;     /* how long it took */
    int one_eye;    /* the longest one eye alone stayed shut, in frames (in a blink of both, one
                       trails the other by two or three) */
    int wide_first; /* the first frame with the eyes wide open, or -1 */
    int both_shut;  /* times both eyes shut again, once open: blinks */
    float rose;     /* how far up they looked, at most */
    int after;      /* what plays once they are awake */
} waking_t;

/* Asleep, in this mood, and this happens to them. */
static waking_t wake(eyes_event_kind_t kind, float pleasure, float arousal, uint32_t seed)
{
    start_asleep(seed);
    eyes_mood_t given = mood();
    given.pleasure = pleasure;
    given.arousal = arousal;
    eyes_set_mood(&s_eyes, &given);
    waking_t seen = {.scene = happen(kind, ELSEWHERE), .wide_first = -1};
    bool shut_before = false;
    int alone = 0;
    while (status().reaction_scene == seen.scene && seen.scene != EYES_SCENE_NONE &&
           seen.frames < 1200) {
        const eyes_status_t now = status();
        const bool shut = now.blinking[EYES_LEFT] && now.blinking[EYES_RIGHT];
        alone = now.blinking[EYES_LEFT] != now.blinking[EYES_RIGHT] ? alone + 1 : 0;
        seen.one_eye = alone > seen.one_eye ? alone : seen.one_eye;
        if (now.expression == EYES_EXPR_SURPRISED && seen.wide_first < 0) {
            seen.wide_first = seen.frames;
        }
        seen.both_shut += shut && !shut_before ? 1 : 0;
        shut_before = shut;
        seen.rose = fmaxf(seen.rose, -now.look_y);
        seen.frames++;
        frame();
    }
    seen.after = status().reaction_scene;
    return seen;
}

/* A face at peace or glad wakes with a stretch and two blinks; a sour one, or a tired one (the
 * small hours tire it: mood.c), opens one eye on whoever it is before the other. */
static void sleeping_eyes_wake_as_their_mood_is(void)
{
    const waking_t glad = wake(EYES_EV_TAP, 0.5f, 0.2f, 460);
    CHECK(glad.scene == EYES_SCENE_WAKE_UP);
    CHECK(glad.wide_first > 0); /* the stretch, after a first sleepy look */
    CHECK(glad.rose > 0.25f);   /* upwards */
    CHECK(glad.both_shut == 2);
    CHECK(glad.one_eye < 6);
    const waking_t at_peace = wake(EYES_EV_TAP, EYES_MOOD_REST_PLEASURE, 0.0f, 461);
    CHECK(at_peace.scene == EYES_SCENE_WAKE_UP);
    const waking_t sour = wake(EYES_EV_TAP, -0.6f, 0.2f, 462);
    CHECK(sour.scene == EYES_SCENE_WAKE_GRUMPY);
    CHECK(sour.one_eye > 30);     /* half a second: it is seen */
    CHECK(sour.wide_first == -1); /* nothing wide about it */
    CHECK(sour.frames - sour.one_eye > 20); /* then the other opens, and that is seen too */
    const waking_t tired = wake(EYES_EV_TAP, 0.5f, -0.6f, 463);
    CHECK(tired.scene == EYES_SCENE_WAKE_GRUMPY);
    /* The thresholds are the resting faces' own: sour as the face that sulks, tired as the one
     * that is weary. */
    CHECK(wake(EYES_EV_TAP, EYES_MOOD_SULK_BELOW - 0.02f, 0.2f, 464).scene ==
          EYES_SCENE_WAKE_GRUMPY);
    CHECK(wake(EYES_EV_TAP, EYES_MOOD_SULK_BELOW + 0.05f, 0.2f, 465).scene == EYES_SCENE_WAKE_UP);
    CHECK(wake(EYES_EV_TAP, 0.5f, EYES_MOOD_WEARY_BELOW - 0.02f, 466).scene ==
          EYES_SCENE_WAKE_GRUMPY);
    CHECK(wake(EYES_EV_TAP, 0.5f, EYES_MOOD_WEARY_BELOW + 0.05f, 467).scene ==
          EYES_SCENE_WAKE_UP);
}

/* Moved roughly, they start awake, wide open from the first frame, whatever the mood; a touch
 * never does that, however it is made. */
static void a_rough_waking_is_a_start(void)
{
    const eyes_event_kind_t rough[] = {EYES_EV_SHAKE, EYES_EV_PICKUP, EYES_EV_FREEFALL,
                                       EYES_EV_SPIN};
    for (unsigned i = 0; i < sizeof(rough) / sizeof(rough[0]); i++) {
        const waking_t glad = wake(rough[i], 0.5f, 0.2f, 470u + i);
        CHECK(glad.scene == EYES_SCENE_WAKE_START);
        CHECK(glad.wide_first == 0);
        CHECK(glad.one_eye < 6);
        CHECK(wake(rough[i], -0.6f, -0.6f, 480u + i).scene == EYES_SCENE_WAKE_START);
    }
    const eyes_event_kind_t touches[] = {EYES_EV_TAP,    EYES_EV_DOUBLE_TAP, EYES_EV_LONG_PRESS,
                                         EYES_EV_STROKE, EYES_EV_CIRCLE,     EYES_EV_FLICK,
                                         EYES_EV_TICKLE, EYES_EV_LONG_HOLD,  EYES_EV_BUTTON};
    for (unsigned i = 0; i < sizeof(touches) / sizeof(touches[0]); i++) {
        CHECK(wake(touches[i], 0.5f, 0.2f, 490u + i).scene == EYES_SCENE_WAKE_UP);
        CHECK(wake(touches[i], -0.6f, 0.2f, 500u + i).scene == EYES_SCENE_WAKE_GRUMPY);
    }
}

/* However they wake, it takes the time waking always took (within a fifth), what woke them is
 * spent on it, and nothing plays after. */
static void every_waking_takes_as_long_and_ends_awake(void)
{
    const waking_t ways[] = {
        wake(EYES_EV_TAP, 0.5f, 0.2f, 510),
        wake(EYES_EV_TAP, -0.6f, 0.2f, 511),
        wake(EYES_EV_SHAKE, 0.5f, 0.2f, 512),
    };
    const int usual = (int)(1400.0f * 1000.0f / (float)FRAME_US); /* the waking up of old */
    for (unsigned i = 0; i < sizeof(ways) / sizeof(ways[0]); i++) {
        CHECK(ways[i].frames > usual * 4 / 5 && ways[i].frames < usual * 6 / 5);
        CHECK(ways[i].after == EYES_SCENE_NONE);
    }
    CHECK(ways[0].scene != ways[1].scene && ways[1].scene != ways[2].scene &&
          ways[0].scene != ways[2].scene);
    /* A shake that wakes is not felt as a shake: no dizziness comes after, and the mood is the
     * one they slept in. */
    start_asleep(513);
    const float before = mood().pleasure;
    CHECK(happen(EYES_EV_SHAKE, ELSEWHERE) == EYES_SCENE_WAKE_START);
    CHECK(fabsf(mood().pleasure - before) < 0.005f);
    CHECK(frames_until(EYES_SCENE_DIZZY) == -1);
}

/* Who comes while they wake, in whichever way, is owed their greeting. */
static void a_greeting_waits_for_any_waking(void)
{
    start_asleep(520);
    set_pleasure(-0.6f);
    CHECK(happen(EYES_EV_TAP, ELSEWHERE) == EYES_SCENE_WAKE_GRUMPY);
    CHECK(greet(EYES_EV_HELLO) == EYES_SCENE_WAKE_GRUMPY);
    set_pleasure(0.4f); /* by the time it is said, it has come round */
    CHECK(frames_until(EYES_SCENE_HELLO) > 30);
    start_asleep(521);
    CHECK(happen(EYES_EV_SHAKE, ELSEWHERE) == EYES_SCENE_WAKE_START);
    CHECK(greet(EYES_EV_HELLO) == EYES_SCENE_WAKE_START);
    CHECK(frames_until(EYES_SCENE_HELLO) > 30);
}

/* The mood shows at rest only: eyes a conversation wakes, or that are turned face up in one,
 * open the plain way whatever the mood. */
static void out_of_rest_they_wake_the_plain_way(void)
{
    start_asleep(530);
    eyes_mood_t sour = mood();
    sour.pleasure = -0.6f;
    sour.arousal = -0.6f;
    eyes_set_mood(&s_eyes, &sour);
    eyes_set_state(&s_eyes, EYES_ATTENTIVE);
    frame();
    CHECK(status().reaction_scene == EYES_SCENE_WAKE_UP);
    /* Asked to sleep (the night), then to rest again: the mood chooses. */
    start(531);
    advance(0.5f);
    eyes_set_state(&s_eyes, EYES_SLEEP);
    advance(3.0f);
    CHECK(status().asleep);
    eyes_set_mood(&s_eyes, &sour);
    eyes_set_state(&s_eyes, EYES_IDLE);
    frame();
    CHECK(status().reaction_scene == EYES_SCENE_WAKE_GRUMPY);
}

/* What a scene shows from its first frame to its last, played to a face at rest. */
typedef struct {
    int frames;
    int faces[EYES_EXPR_COUNT]; /* frames spent on each expression */
    int left_shut;              /* frames with the left eye alone shut (a wink) */
    int right_shut;
    int hearts;
    int crosses;
    float rose_px;              /* how high a hop or a bounce took the face */
    float aside;                /* how far to a side they looked, at most */
    float right;                /* ... to the right */
    float left;                 /* ... to the left */
    float up;                   /* ... upwards */
    int closures;               /* times the face shut its eyes (a slow blink is a face) */
    uint8_t last_face;
} seen_t;

static seen_t watch(int scene, uint32_t seed)
{
    seen_t seen = {0};
    start(seed);
    advance(1.5f);
    eyes_play_scene(&s_eyes, (eyes_scene_id_t)scene);
    frame();
    while (status().reaction_scene == scene && seen.frames < 1200) {
        const eyes_status_t now = status();
        seen.faces[now.expression]++;
        seen.left_shut += now.blinking[EYES_LEFT] && !now.blinking[EYES_RIGHT] ? 1 : 0;
        seen.right_shut += now.blinking[EYES_RIGHT] && !now.blinking[EYES_LEFT] ? 1 : 0;
        seen.hearts += now.sprite == EYES_SPRITE_HEART ? 1 : 0;
        seen.crosses += now.sprite == EYES_SPRITE_CROSS ? 1 : 0;
        /* A hop or a bounce is a motion of the whole face (its offset), told apart from a look
         * upwards, which moves the eyes too. */
        seen.rose_px = fmaxf(seen.rose_px, -s_eyes.offset_y.value);
        seen.aside = fmaxf(seen.aside, fabsf(now.look_x));
        seen.right = fmaxf(seen.right, now.look_x);
        seen.left = fmaxf(seen.left, -now.look_x);
        seen.up = fmaxf(seen.up, -now.look_y);
        seen.closures += now.expression == EYES_EXPR_CLOSED && seen.frames > 0 &&
                                 seen.last_face != EYES_EXPR_CLOSED
                             ? 1
                             : 0;
        seen.last_face = now.expression;
        seen.frames++;
        frame();
    }
    return seen;
}

/* A look far away: to one side, at nothing in the room, and held; two slow blinks without
 * leaving it; a sigh, and back. Five seconds and more, most of them without a move. */
static void the_look_far_away_is_long_and_held(void)
{
    const seen_t far = watch(EYES_SCENE_FAR_AWAY, 540);
    CHECK(far.frames > 300 && far.frames < 400);
    CHECK(far.aside > 0.6f);
    CHECK(far.closures == 2);
    CHECK(far.faces[EYES_EXPR_CLOSED] > 30 && far.faces[EYES_EXPR_CLOSED] < 70);
    CHECK(far.faces[EYES_EXPR_WEARY] > 30); /* the sigh */
    CHECK(far.rose_px < 1.0f);
    CHECK(far.left_shut + far.right_shut < 12); /* no wink: both eyes, always */
    /* To either side, from one performance to another, and to one side only in each. */
    int to_the_left = 0;
    int to_the_right = 0;
    for (uint32_t seed = 541; seed < 553; seed++) {
        const seen_t again = watch(EYES_SCENE_FAR_AWAY, seed);
        to_the_left += again.left > 0.6f ? 1 : 0;
        to_the_right += again.right > 0.6f ? 1 : 0;
        CHECK((again.left > 0.6f) != (again.right > 0.6f));
    }
    CHECK(to_the_left > 0 && to_the_right > 0);
}

/* An eye on its own light: the device's dot glows in the top right corner of the screen
 * (display_out/layer_dot.h), and that is where the look goes on every performance; held as one
 * reads a dial, narrowed; and back. */
static void an_eye_on_its_light_looks_up_to_the_corner_where_it_is(void)
{
    for (uint32_t seed = 560; seed < 572; seed++) {
        const seen_t light = watch(EYES_SCENE_CHECK_LIGHT, seed);
        CHECK(light.right > 0.6f && light.up > 0.6f);
        CHECK(light.left < 0.1f);
        CHECK(light.frames > 100 && light.frames < 180);
        CHECK(light.faces[EYES_EXPR_SUSPICIOUS] > 30);
        CHECK(light.closures == 0);
    }
}

/* --- Playing dead --------------------------------------------------------------------------- */

static bool plays_dead(int scene)
{
    return scene == EYES_SCENE_PLAY_DEAD || scene == EYES_SCENE_GHOST;
}

/* One shake dizzies, as ever. Shaken again before that is forgotten, the face plays dead (one way,
 * then the other), and does so for as long as the shaking goes on; a twirl never comes to that. */
static void shaken_on_and_on_it_plays_dead(void)
{
    start(580);
    advance(1.0f);
    const float remembered_s = 0.001f * s_eyes.cfg.tap_memory_ms;
    CHECK(happen(EYES_EV_SHAKE, BETWEEN) == EYES_SCENE_DIZZY);
    advance(0.75f * remembered_s);
    const int once = happen(EYES_EV_SHAKE, BETWEEN);
    advance(0.75f * remembered_s);
    const int again = happen(EYES_EV_SHAKE, BETWEEN);
    CHECK(plays_dead(once) && plays_dead(again) && once != again);
    /* Left alone until it is forgotten, a shake is a first shake again. */
    advance(remembered_s + 12.0f);
    CHECK(happen(EYES_EV_SHAKE, BETWEEN) == EYES_SCENE_DIZZY);
    const eyes_event_kind_t twirls[] = {EYES_EV_SPIN, EYES_EV_CIRCLE};
    for (unsigned k = 0; k < sizeof(twirls) / sizeof(twirls[0]); k++) {
        start(581u + k);
        advance(1.0f);
        for (int i = 0; i < 4; i++) {
            CHECK(happen(twirls[k], BETWEEN) == EYES_SCENE_DIZZY);
            advance(0.5f * remembered_s);
        }
    }
}

/* At rest again after a fall: a long breath of relief, or the damage (test_gags.c has them each
 * play); drawn, and never the same twice running. The relief is felt either way. */
static void after_a_fall_it_sighs_or_counts_the_damage(void)
{
    int sighed = 0;
    for (uint32_t seed = 590; seed < 638; seed++) {
        start(seed);
        advance(1.0f);
        CHECK(happen(EYES_EV_FREEFALL, ELSEWHERE) == EYES_SCENE_PANIC);
        advance(1.5f);
        const eyes_mood_t frightened = mood();
        const int first = happen(EYES_EV_LANDED, ELSEWHERE);
        CHECK(first != EYES_SCENE_NONE);
        CHECK(mood().pleasure > frightened.pleasure && mood().arousal < frightened.arousal);
        sighed += first == EYES_SCENE_PHEW ? 1 : 0;
        advance(12.0f);
        (void)happen(EYES_EV_FREEFALL, ELSEWHERE);
        advance(1.5f);
        const int second = happen(EYES_EV_LANDED, ELSEWHERE);
        CHECK(second != EYES_SCENE_NONE && second != first);
    }
    CHECK(sighed > 4 && sighed < 24);
}

/* A gag is of rest: in a conversation a face shaken on and on is dizzy and no more, and one
 * that lands after a fall breathes out, every time. */
static void a_conversation_is_no_time_to_play_dead(void)
{
    for (uint32_t seed = 620; seed < 632; seed++) {
        start(seed);
        advance(0.5f);
        eyes_set_state(&s_eyes, EYES_ATTENTIVE);
        advance(1.0f);
        const float remembered_s = 0.001f * s_eyes.cfg.tap_memory_ms;
        CHECK(happen(EYES_EV_SHAKE, BETWEEN) == EYES_SCENE_DIZZY);
        advance(0.75f * remembered_s);
        CHECK(happen(EYES_EV_SHAKE, BETWEEN) == EYES_SCENE_DIZZY);
        advance(0.75f * remembered_s);
        CHECK(happen(EYES_EV_SHAKE, BETWEEN) == EYES_SCENE_DIZZY);
        CHECK(happen(EYES_EV_LANDED, ELSEWHERE) == EYES_SCENE_PHEW);
        advance(3.0f);
        CHECK(happen(EYES_EV_LANDED, ELSEWHERE) == EYES_SCENE_PHEW);
    }
}

/* Playing dead: crosses for eyes and not a move, two seconds of it; then one eye opens, alone,
 * to see whether anyone is looking; and the face is back. */
static void playing_dead_is_crosses_then_one_eye_that_looks(void)
{
    const seen_t dead = watch(EYES_SCENE_PLAY_DEAD, 640);
    CHECK(dead.crosses > 110 && dead.crosses < 150);
    CHECK(dead.hearts == 0);
    CHECK(dead.aside < 0.05f && dead.up < 0.05f && dead.rose_px < 1.0f);
    const int peeked = dead.left_shut > dead.right_shut ? dead.left_shut : dead.right_shut;
    const int other = dead.left_shut > dead.right_shut ? dead.right_shut : dead.left_shut;
    CHECK(peeked > 30); /* one eye alone, half a second and more */
    CHECK(other < 8);   /* the other one never opens first */
    CHECK(dead.frames > 190 && dead.frames < 250);
    /* Either eye, from one performance to another. */
    int left = 0;
    int right = 0;
    for (uint32_t seed = 641; seed < 653; seed++) {
        const seen_t again = watch(EYES_SCENE_PLAY_DEAD, seed);
        left += again.left_shut > again.right_shut ? 1 : 0;
        right += again.right_shut > again.left_shut ? 1 : 0;
    }
    CHECK(left > 0 && right > 0);
    /* Dead things do not move: once the crosses are there, nothing of the screen changes. */
    start(660);
    advance(1.5f);
    eyes_play_scene(&s_eyes, EYES_SCENE_PLAY_DEAD);
    advance(0.9f);
    CHECK(status().sprite == EYES_SPRITE_CROSS);
    /* A cross for each eye, where each eye is, as the face tells whoever draws it. */
    const eyes_sprite_instance_t *on_left = &eyes_shapes(&s_eyes)[0];
    const eyes_sprite_instance_t *on_right = &eyes_shapes(&s_eyes)[1];
    CHECK(on_left == &s_eyes.sprites_next[0]);
    CHECK(on_left->kind == EYES_SPRITE_CROSS && on_right->kind == EYES_SPRITE_CROSS);
    CHECK(on_left->x < 0.5f * (float)SCREEN_W - 30.0f &&
          on_right->x > 0.5f * (float)SCREEN_W + 30.0f);
    int changed = 0;
    for (int i = 0; i < 60; i++) {
        eyes_update(&s_eyes, FRAME_US);
        eyes_rect_t rects[EYES_MAX_FRAME_RECTS];
        changed += eyes_dirty_rects(&s_eyes, rects) > 0 ? 1 : 0;
        eyes_presented(&s_eyes);
    }
    CHECK(status().sprite == EYES_SPRITE_CROSS);
    CHECK(changed <= 2);
}

static void the_scenes_of_the_bond_show_what_they_say(void)
{
    /* A hello: « oh! », a glad hop, a wink; over in two seconds. */
    const seen_t hello = watch(EYES_SCENE_HELLO, 450);
    CHECK(hello.frames > 70 && hello.frames < 130);
    CHECK(hello.faces[EYES_EXPR_SURPRISED] > 10);
    CHECK(hello.faces[EYES_EXPR_HAPPY] > 40);
    CHECK(hello.rose_px > 8.0f);
    CHECK(hello.left_shut + hello.right_shut > 15);
    /* A reunion: wide eyes, a bounce of joy, hearts, and a glad face after. */
    const seen_t reunion = watch(EYES_SCENE_REUNION, 451);
    CHECK(reunion.faces[EYES_EXPR_SURPRISED] > 10);
    CHECK(reunion.faces[EYES_EXPR_JOY] > 60);
    CHECK(reunion.hearts > 60);
    CHECK(reunion.faces[EYES_EXPR_HAPPY] > 20);
    CHECK(reunion.rose_px > 8.0f);
    /* A huff: turned away with a sour face for most of it, then it gives in and is glad. No
     * hearts: it is not there yet. */
    const seen_t huff = watch(EYES_SCENE_HUFF, 452);
    CHECK(huff.faces[EYES_EXPR_SULKY] > 100);
    CHECK(huff.aside > 0.5f);
    CHECK(huff.faces[EYES_EXPR_JOY] + huff.faces[EYES_EXPR_HAPPY] > 60);
    CHECK(huff.hearts == 0);
    CHECK(huff.frames > 200 && huff.frames < 360);
    /* Showing off: a wink of one eye, a wink of the other, then a bow. */
    const seen_t show = watch(EYES_SCENE_SHOW_OFF, 453);
    CHECK(show.left_shut > 12 && show.right_shut > 12);
    CHECK(show.faces[EYES_EXPR_JOY] > 20);
    CHECK(show.rose_px > 8.0f);
    /* A fond look: straight at the person, and one slow blink, a second long. */
    const seen_t fond = watch(EYES_SCENE_FOND, 454);
    CHECK(fond.faces[EYES_EXPR_CONTENT] > 40);
    CHECK(fond.faces[EYES_EXPR_CLOSED] > 50 && fond.faces[EYES_EXPR_CLOSED] < 90);
    CHECK(fond.faces[EYES_EXPR_HAPPY] > 30);
    CHECK(fond.aside < 0.15f);
    /* Good night: a yawn, and the eyes do not open wide again after it: it ends drowsy, for the
     * sleep that follows. */
    const seen_t night = watch(EYES_SCENE_GOOD_NIGHT, 455);
    CHECK(night.faces[EYES_EXPR_CLOSED] > 60);
    CHECK(night.last_face == EYES_EXPR_SLEEPY);
    CHECK(night.faces[EYES_EXPR_NEUTRAL] == 0 && night.faces[EYES_EXPR_SURPRISED] == 0);
}

static void good_night_is_played_over_the_sleep_that_begins(void)
{
    /* The caller asks for the night's sleep, then plays the yawn: it shows over the sleeping
     * state (which is the state from that instant: the panel dims with it), and the eyes are
     * shut once it is over. Nothing of it wakes them. */
    start(460);
    advance(2.0f);
    eyes_set_state(&s_eyes, EYES_SLEEP);
    eyes_play_scene(&s_eyes, EYES_SCENE_GOOD_NIGHT);
    int yawning = 0;
    int drowsy = 0;
    int asleep = 0;
    int frames = 0;
    frame();
    while (status().reaction_scene == EYES_SCENE_GOOD_NIGHT && frames < 600) {
        yawning += status().expression == EYES_EXPR_CLOSED ? 1 : 0;
        drowsy += status().expression == EYES_EXPR_SLEEPY ? 1 : 0;
        asleep += status().asleep ? 1 : 0;
        frames++;
        frame();
    }
    CHECK(frames > 120 && frames < 200);
    CHECK(yawning > 60 && drowsy > 60);
    CHECK(asleep == frames);
    advance(1.0f);
    CHECK(status().reaction_scene == EYES_SCENE_NONE);
    CHECK(status().expression == EYES_EXPR_CLOSED && status().asleep);
    /* A greeting or a surprise said to the night's sleep is nothing: nobody is woken for it. */
    CHECK(greet(EYES_EV_HELLO) == EYES_SCENE_NONE);
    CHECK(greet(EYES_EV_SURPRISE) == EYES_SCENE_NONE);
    advance(3.0f);
    CHECK(status().asleep && status().reaction_scene == EYES_SCENE_NONE);
    /* ... nor owed for the morning. */
    eyes_set_state(&s_eyes, EYES_IDLE);
    CHECK(frames_until(EYES_SCENE_HELLO) == -1);
}

/* --- The little scenes of rest -------------------------------------------------------------- */

/* How many little scenes one visit shows: a touch, then the minutes until the face dozes off (one
 * scene every 12 to 30 s, some of them in twos; measured on 1,200 visits, 2026-12-25: 13.6). */
enum { A_VISIT = 14 };

/* The scenes of a face at rest one after the other, counted by scene. */
typedef struct {
    int played[EYES_SCENE_IDLE_COUNT];
    int total;
    int strangers;  /* scenes that are not scenes of rest */
    int too_recent; /* one of the three played before it */
    int again;      /* one seen already in the same visit: A_VISIT scenes in a row are a visit */
    int last[3];    /* the three before, the latest first */
    bool seen[EYES_SCENE_IDLE_COUNT]; /* in the visit under way */
} cast_t;

static const cast_t k_no_cast = {.last = {EYES_SCENE_NONE, EYES_SCENE_NONE, EYES_SCENE_NONE}};

static void count_scene(cast_t *cast, int scene)
{
    if (cast->total % A_VISIT == 0) {
        memset(cast->seen, 0, sizeof(cast->seen)); /* another visit: nothing is seen of it yet */
    }
    cast->total++;
    if (scene < 0 || scene >= EYES_SCENE_IDLE_COUNT) {
        cast->strangers++;
        return;
    }
    cast->played[scene]++;
    cast->again += cast->seen[scene] ? 1 : 0;
    cast->seen[scene] = true;
    cast->too_recent +=
        scene == cast->last[0] || scene == cast->last[1] || scene == cast->last[2] ? 1 : 0;
    cast->last[2] = cast->last[1];
    cast->last[1] = cast->last[0];
    cast->last[0] = scene;
}

/* A face at rest that plays its little scenes every half second or so. */
static void start_at_rest(const eyes_mood_t *held, float bond, uint32_t seed)
{
    eyes_config_t cfg;
    eyes_config_default(&cfg, SCREEN_W, SCREEN_H);
    cfg.sprites = &s_sprites;
    cfg.idle_scene_min_ms = 500.0f;
    cfg.idle_scene_max_ms = 900.0f;
    cfg.sleep_after_ms = -1.0f;
    eyes_init(&s_eyes, &cfg, seed);
    eyes_set_bond(&s_eyes, bond);
    eyes_set_mood(&s_eyes, held);
}

/* What the draw gives in a mood, a great many times over, nothing played: a share is exact to a
 * few hundredths of itself, whatever the scenes last. */
static cast_t drawn_with(const eyes_mood_t *held, float bond, uint32_t seed)
{
    enum { DRAWS = 100000 };
    cast_t cast = k_no_cast;
    start_at_rest(held, bond, seed);
    for (int i = 0; i < DRAWS; i++) {
        const int scene = eyes_cast_scene(&s_eyes);
        eyes_cast_played(&s_eyes, scene);
        count_scene(&cast, scene);
    }
    return cast;
}

/* The same for a face that knows nobody. */
static cast_t drawn_under(const eyes_mood_t *held, uint32_t seed)
{
    return drawn_with(held, 0.0f, seed);
}

/* What the face plays, its mood held where it is given. */
static cast_t played_with(const eyes_mood_t *held, float bond, uint32_t seed, int frames)
{
    cast_t cast = k_no_cast;
    start_at_rest(held, bond, seed);
    int before = EYES_SCENE_NONE;
    for (int i = 0; i < frames; i++) {
        if (i % 15 == 0) {
            eyes_set_mood(&s_eyes, held);
        }
        eyes_update(&s_eyes, 2u * FRAME_US);
        eyes_presented(&s_eyes);
        const int scene = status().rest_scene;
        if (scene != EYES_SCENE_NONE && scene != before) {
            count_scene(&cast, scene);
        }
        before = scene;
    }
    return cast;
}

static float share_of(const cast_t *cast, int scene)
{
    return cast->total > 0 ? (float)cast->played[scene] / (float)cast->total : 0.0f;
}

static eyes_mood_t at_rest(void)
{
    return (eyes_mood_t){EYES_MOOD_REST_PLEASURE, EYES_MOOD_REST_AROUSAL, EYES_MOOD_REST_DOMINANCE,
                         EYES_MOOD_REST_CURIOSITY, EYES_MOOD_REST_ENGAGEMENT};
}

static void a_mood_draws_its_scenes(void)
{
    /* A glad and lively face hops and hums, a sour one rolls its eyes and sulks, a tired one
     * yawns, nods off and daydreams, a curious one peeks and follows flies. A face at peace plays
     * none of the scenes that take a mood. */
    eyes_mood_t glad = at_rest();
    glad.pleasure = 0.8f;
    glad.arousal = 0.4f;
    eyes_mood_t sour = at_rest();
    sour.pleasure = -0.8f;
    eyes_mood_t tired = at_rest();
    tired.arousal = -0.8f;
    eyes_mood_t curious = at_rest();
    curious.curiosity = 1.0f;
    const eyes_mood_t peace = at_rest();
    const cast_t when_glad = drawn_under(&glad, 50);
    const cast_t when_sour = drawn_under(&sour, 50);
    const cast_t when_tired = drawn_under(&tired, 50);
    const cast_t when_curious = drawn_under(&curious, 50);
    const cast_t at_peace = drawn_under(&peace, 50);
    const cast_t *all[] = {&when_glad, &when_sour, &when_tired, &when_curious, &at_peace};
    for (unsigned i = 0; i < sizeof(all) / sizeof(all[0]); i++) {
        CHECK(all[i]->strangers == 0);
        CHECK(all[i]->too_recent == 0); /* never one of the last three, in any mood */
    }
    CHECK(share_of(&when_glad, EYES_SCENE_HAPPY_BOUNCE) >
          2.0f * share_of(&when_sour, EYES_SCENE_HAPPY_BOUNCE));
    CHECK(share_of(&when_glad, EYES_SCENE_HUM) > 0.05f);
    CHECK(share_of(&when_sour, EYES_SCENE_EYE_ROLL) >
          2.0f * share_of(&when_glad, EYES_SCENE_EYE_ROLL));
    CHECK(share_of(&when_sour, EYES_SCENE_SULK) > 0.05f);
    CHECK(share_of(&when_sour, EYES_SCENE_SIGH) > 0.03f);
    CHECK(share_of(&when_tired, EYES_SCENE_YAWN) > 2.0f * share_of(&when_glad, EYES_SCENE_YAWN));
    CHECK(share_of(&when_tired, EYES_SCENE_NOD_OFF) > 0.05f);
    CHECK(share_of(&when_curious, EYES_SCENE_CURIOUS_PEEK) >
          1.5f * share_of(&at_peace, EYES_SCENE_CURIOUS_PEEK));
    CHECK(share_of(&when_curious, EYES_SCENE_FOLLOW_FLY) >
          1.3f * share_of(&at_peace, EYES_SCENE_FOLLOW_FLY));
    /* The scenes that leave the screen have their moods too: a curious face goes to see what is
     * round the back, a glad one plays hide and seek, a sour one does not feel like it. */
    CHECK(share_of(&when_curious, EYES_SCENE_WALK_AROUND) >
          1.5f * share_of(&at_peace, EYES_SCENE_WALK_AROUND));
    CHECK(share_of(&when_glad, EYES_SCENE_HIDE_AND_SEEK) >
          2.0f * share_of(&when_sour, EYES_SCENE_HIDE_AND_SEEK));
    /* A look far away is a quiet face's (a tired one has it far more than a lively one), an eye
     * on its own light a curious one's. */
    CHECK(share_of(&when_tired, EYES_SCENE_FAR_AWAY) >
          1.5f * share_of(&when_glad, EYES_SCENE_FAR_AWAY));
    CHECK(share_of(&when_curious, EYES_SCENE_CHECK_LIGHT) >
          1.3f * share_of(&at_peace, EYES_SCENE_CHECK_LIGHT));
    /* At peace: every scene that takes no mood, none that takes one; a sneeze now and then. */
    for (int scene = 0; scene < EYES_SCENE_IDLE_COUNT; scene++) {
        if (scene < EYES_SCENE_MOOD_FIRST) {
            CHECK(at_peace.played[scene] > 0);
        } else {
            CHECK(at_peace.played[scene] == 0);
        }
    }
    CHECK(share_of(&at_peace, EYES_SCENE_SNEEZE) < 0.04f);
    /* Every scene that takes a mood has a mood that plays it: one written and never cast would
     * be a scene nobody sees. (Those kept for someone the face knows: their own test.) */
    for (int scene = EYES_SCENE_MOOD_FIRST; scene < EYES_SCENE_BOND_FIRST; scene++) {
        int played = 0;
        for (unsigned i = 0; i < sizeof(all) / sizeof(all[0]); i++) {
            played += all[i]->played[scene];
        }
        CHECK(played > 0);
    }
    /* No mood plays the wrong ones: a glad face does not sulk, a sour one does not hum. */
    CHECK(when_glad.played[EYES_SCENE_SULK] == 0 && when_glad.played[EYES_SCENE_SIGH] == 0);
    CHECK(when_sour.played[EYES_SCENE_HUM] == 0);
}

static void a_visit_seldom_shows_the_same_scene_twice(void)
{
    /* The owner, 2026-12-25: « toujours les mêmes qui reviennent ». A week with the device, at
     * peace: of the scenes of one visit less than one is a scene already seen in it (it was three
     * and a half: only the last three played were held back) ... */
    eyes_mood_t peace = at_rest();
    peace.pleasure += 0.33f * EYES_MOOD_BOND_SWING;
    const cast_t cast = drawn_with(&peace, 0.33f, 53);
    const int visits = cast.total / A_VISIT;
    /* The face plays what is drawn, and the draw remembers what the face played. */
    const cast_t shown = played_with(&peace, 0.33f, 53, 4000 * 90);
    const int visits_shown = shown.total / A_VISIT;
    printf("     scenes seen again in a visit: %.2f as drawn, %.2f as played (%d visits)\n",
           (double)cast.again / (double)visits, (double)shown.again / (double)visits_shown,
           visits_shown);
    CHECK(cast.again < visits);
    CHECK(visits_shown > 100 && shown.again < visits_shown);
    CHECK(shown.strangers == 0 && shown.too_recent == 0);
    /* ... and every scene a face at peace plays is met every three visits at the least, but for
     * the two that are seldom by nature: a sneeze, a ghost. */
    for (int scene = 0; scene < EYES_SCENE_MOOD_FIRST; scene++) {
        if (scene == EYES_SCENE_SNEEZE || scene == EYES_SCENE_GHOST) {
            CHECK(cast.played[scene] > 0 && 2 * cast.played[scene] < visits);
        } else {
            CHECK(3 * cast.played[scene] >= visits);
        }
    }
    CHECK(3 * cast.played[EYES_SCENE_SHOW_OFF] >= visits);
}

static void the_scenes_kept_for_someone_wait_for_the_days_it_takes(void)
{
    /* A face that knows nobody plays none of them, whatever its mood ... */
    eyes_mood_t glad = at_rest();
    glad.pleasure = 0.6f;
    glad.arousal = 0.2f;
    const cast_t alone = drawn_with(&glad, 0.0f, 51);
    for (int scene = EYES_SCENE_BOND_FIRST; scene < EYES_SCENE_IDLE_COUNT; scene++) {
        CHECK(alone.played[scene] == 0);
    }
    /* ... one that knows them a little shows off, and no more ... */
    const cast_t a_little = drawn_with(&glad, 0.3f, 51);
    CHECK(a_little.played[EYES_SCENE_SHOW_OFF] > 0);
    CHECK(a_little.played[EYES_SCENE_FOND] == 0);
    /* ... one that knows them well has its fond looks too. Now and then: the face still does
     * everything else it did. */
    const cast_t well = drawn_with(&glad, 1.0f, 51);
    CHECK(well.played[EYES_SCENE_SHOW_OFF] > 0 && well.played[EYES_SCENE_FOND] > 0);
    CHECK(share_of(&well, EYES_SCENE_SHOW_OFF) < 0.08f);
    CHECK(share_of(&well, EYES_SCENE_FOND) < 0.10f);
    for (int scene = 0; scene < EYES_SCENE_MOOD_FIRST; scene++) {
        CHECK(well.played[scene] > 0);
    }
    /* At peace too, once it knows them well (the scenes of a mood take a mood; these take
     * someone). */
    eyes_mood_t peace = at_rest();
    peace.pleasure = EYES_MOOD_REST_PLEASURE + EYES_MOOD_BOND_SWING; /* where the bond rests it */
    const cast_t peaceful = drawn_with(&peace, 1.0f, 52);
    CHECK(peaceful.played[EYES_SCENE_SHOW_OFF] > 0 && peaceful.played[EYES_SCENE_FOND] > 0);
    /* One it knows and misses does neither, and a sour one that knows them well is not in the
     * mood for a fond look. */
    eyes_mood_t sour = at_rest();
    sour.pleasure = -0.7f;
    const cast_t missed = drawn_with(&sour, -1.0f, 51);
    CHECK(missed.played[EYES_SCENE_SHOW_OFF] == 0 && missed.played[EYES_SCENE_FOND] == 0);
    const cast_t cross = drawn_with(&sour, 1.0f, 51);
    CHECK(cross.played[EYES_SCENE_FOND] == 0 && cross.played[EYES_SCENE_SHOW_OFF] == 0);
    const cast_t *all[] = {&alone, &a_little, &well, &peaceful, &missed, &cross};
    for (unsigned i = 0; i < sizeof(all) / sizeof(all[0]); i++) {
        CHECK(all[i]->strangers == 0 && all[i]->too_recent == 0);
    }
}

/* The time each scene of rest takes as written, in milliseconds. */
static float written_ms(int scene_id)
{
    const eyes_scene_t *scene = eyes_scene_get(scene_id);
    float total = 0.0f;
    for (int i = 0; scene != NULL && i < scene->count; i++) {
        total += (float)scene->steps[i].duration_ms;
    }
    return total;
}

static void no_two_performances_of_a_scene_are_alike(void)
{
    /* At rest a scene is never played twice at the same pace: each performance is drawn a
     * little quicker or slower, within bounds that keep it the same scene. */
    eyes_config_t cfg;
    eyes_config_default(&cfg, SCREEN_W, SCREEN_H);
    cfg.sprites = &s_sprites;
    cfg.idle_scene_min_ms = 500.0f;
    cfg.idle_scene_max_ms = 900.0f;
    cfg.sleep_after_ms = -1.0f;
    eyes_init(&s_eyes, &cfg, 51);
    float shortest[EYES_SCENE_IDLE_COUNT];
    float longest[EYES_SCENE_IDLE_COUNT];
    int played[EYES_SCENE_IDLE_COUNT] = {0};
    for (int scene = 0; scene < EYES_SCENE_IDLE_COUNT; scene++) {
        shortest[scene] = 1.0e9f;
        longest[scene] = 0.0f;
    }
    int running = EYES_SCENE_NONE;
    float lasted_ms = 0.0f;
    for (int i = 0; i < 1500 * 180; i++) {
        eyes_update(&s_eyes, FRAME_US);
        eyes_presented(&s_eyes);
        const int scene = status().rest_scene;
        if (scene == running) {
            lasted_ms += (float)FRAME_US / 1000.0f;
            continue;
        }
        if (running != EYES_SCENE_NONE) {
            const float share = lasted_ms / written_ms(running);
            shortest[running] = fminf(shortest[running], share);
            longest[running] = fmaxf(longest[running], share);
            played[running]++;
        }
        running = scene;
        lasted_ms = 0.0f;
    }
    int varied = 0;
    int counted = 0;
    for (int scene = 0; scene < EYES_SCENE_MOOD_FIRST; scene++) {
        if (played[scene] < 20) {
            continue; /* a sneeze is rare */
        }
        counted++;
        /* Within its bounds (a frame of margin on each side)... */
        CHECK(shortest[scene] > EYES_SCENE_TEMPO_MIN - 0.02f);
        CHECK(longest[scene] < EYES_SCENE_TEMPO_MAX + 0.02f);
        /* ... and using them. */
        varied += longest[scene] - shortest[scene] >
                          0.6f * (EYES_SCENE_TEMPO_MAX - EYES_SCENE_TEMPO_MIN)
                      ? 1
                      : 0;
    }
    CHECK(counted >= 10);
    CHECK(varied == counted);
}

static void a_reaction_is_played_as_written(void)
{
    /* An answer to a gesture is the same answer each time: its pace is not drawn. */
    for (uint32_t seed = 0; seed < 8; seed++) {
        start(400u + seed);
        advance(1.0f);
        eyes_play_scene(&s_eyes, EYES_SCENE_SURPRISED);
        int frames = 0;
        do {
            frame();
            frames++;
        } while (status().reaction_scene == EYES_SCENE_SURPRISED && frames < 600);
        CHECK_NEAR((float)frames * (float)FRAME_US / 1000.0f, written_ms(EYES_SCENE_SURPRISED),
                   2.0f * (float)FRAME_US / 1000.0f);
    }
}

static void a_second_beat_follows_one_scene_in_three(void)
{
    /* Scenes come in phrases, not at the pace of a clock: about one in three is followed, a
     * moment later, by a second one; then the long pause again. Never three in a row. */
    eyes_config_t cfg;
    eyes_config_default(&cfg, SCREEN_W, SCREEN_H);
    cfg.sprites = &s_sprites;
    cfg.sleep_after_ms = -1.0f; /* the scenes at their own delays: 12 to 30 s apart */
    eyes_init(&s_eyes, &cfg, 52);
    int openers = 0;
    int followed = 0;
    int thirds = 0;
    int in_a_row = 1;
    int running = EYES_SCENE_NONE;
    float since_end_ms = 1.0e9f;
    for (int i = 0; i < 6 * 3600 * 20; i++) {
        eyes_update(&s_eyes, 3u * FRAME_US);
        eyes_presented(&s_eyes);
        const int scene = status().rest_scene;
        since_end_ms += 3.0f * (float)FRAME_US / 1000.0f;
        if (scene != EYES_SCENE_NONE && running == EYES_SCENE_NONE) {
            /* A scene starts: soon after the last one, it is its second beat. */
            const bool second = since_end_ms < 0.8f * (float)EYES_IDLE_SCENE_MIN_MS;
            in_a_row = second ? in_a_row + 1 : 1;
            followed += second && in_a_row == 2 ? 1 : 0;
            thirds += in_a_row >= 3 ? 1 : 0;
            openers += second ? 0 : 1;
        }
        if (scene == EYES_SCENE_NONE && running != EYES_SCENE_NONE) {
            since_end_ms = 0.0f;
        }
        running = scene;
    }
    printf("     %d phrases, %d of them of two scenes\n", openers, followed);
    CHECK(openers > 500);
    CHECK((float)followed > 0.25f * (float)openers);
    CHECK((float)followed < 0.42f * (float)openers);
    CHECK(thirds == 0);
}

int main(void)
{
    eyes_sprites_bake(&s_sprites, 1.0f);
    RUN(a_mood_draws_its_scenes);
    RUN(a_visit_seldom_shows_the_same_scene_twice);
    RUN(no_two_performances_of_a_scene_are_alike);
    RUN(a_reaction_is_played_as_written);
    RUN(a_second_beat_follows_one_scene_in_three);
    RUN(tenderness_warms_and_roughness_sours);
    RUN(a_fall_cows_the_face);
    RUN(what_repeats_wears_off_and_is_forgotten);
    RUN(a_face_pushed_to_anger_sulks_until_it_is_made_up_with);
    RUN(a_sour_mood_skips_the_wink);
    RUN(the_mood_a_gesture_finds_answers_it);
    RUN(a_shake_is_rougher_than_a_twirl);
    RUN(a_sulk_laughs_at_nothing_and_takes_no_hearts);
    RUN(the_same_gesture_twice_is_not_answered_the_same_way);
    RUN(the_ladders_of_old_still_stand);
    RUN(a_touch_in_a_conversation_yields_and_plays_no_gag);
    RUN(six_touches_in_a_conversation_never_anger);
    RUN(what_moves_the_device_still_shows_in_a_conversation);
    RUN(a_conversation_takes_the_face_up_and_leaves_it_glad);
    RUN(an_error_is_felt);
    RUN(changes_of_state_within_a_conversation_feel_nothing);
    RUN(no_answer_wears_the_face_of_an_error);
    RUN(a_flick_knocks_the_eyes_the_way_it_goes);
    RUN(flick_after_flick_annoys_then_angers);
    RUN(a_finger_that_stays_after_the_hearts_is_a_cuddle);
    RUN(a_fast_scrub_tickles_as_a_double_tap_does);
    RUN(what_the_device_goes_through_is_answered);
    RUN(who_comes_is_greeted_as_the_mood_has_it);
    RUN(a_greeting_is_of_rest_never_of_a_conversation);
    RUN(a_greeting_to_sleeping_eyes_waits_until_they_are_awake);
    RUN(sleeping_eyes_wake_as_their_mood_is);
    RUN(a_rough_waking_is_a_start);
    RUN(every_waking_takes_as_long_and_ends_awake);
    RUN(a_greeting_waits_for_any_waking);
    RUN(out_of_rest_they_wake_the_plain_way);
    RUN(the_look_far_away_is_long_and_held);
    RUN(an_eye_on_its_light_looks_up_to_the_corner_where_it_is);
    RUN(shaken_on_and_on_it_plays_dead);
    RUN(after_a_fall_it_sighs_or_counts_the_damage);
    RUN(a_conversation_is_no_time_to_play_dead);
    RUN(playing_dead_is_crosses_then_one_eye_that_looks);
    RUN(the_scenes_of_the_bond_show_what_they_say);
    RUN(good_night_is_played_over_the_sleep_that_begins);
    RUN(the_scenes_kept_for_someone_wait_for_the_days_it_takes);
    return test_summary("test_react");
}

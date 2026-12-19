/*
 * Browser simulator of the companion's face: the device's own engine, compiled to WebAssembly.
 *
 * The page calls the functions exported here; nothing in this file knows about a browser. The
 * frame is drawn the way the device draws it: only the rectangles the engine declares changed
 * are rendered again, so a change the engine failed to declare would show here as a ghost, just
 * as it would on the panel; and a change of the face too small to see waits as it does there
 * (present.h), so what the page shows is what the panel shows, frame for frame. The face and its
 * notices are drawn as coverage, turned into the panel's pixels by the device's palette (its ink),
 * then what has a colour of its own (the hearts' red, the highlights) and the listening dot are
 * drawn over them.
 */
#include <stddef.h>
#include <string.h>

#include "constants.h"
#include "display_out/brightness.h"
#include "display_out/frame_plan.h"
#include "display_out/layer_card.h"
#include "display_out/layer_clock.h"
#include "display_out/layer_dot.h"
#include "display_out/layer_colour.h"
#include "display_out/layer_notice.h"
#include "display_out/present.h"
#include "eyes/eyes.h"
#include "texts/texts.h"
#include "user_config.example.h" /* the template only: never the person's user_config.h */

#define SCREEN_W 368
#define SCREEN_H 448
#define EXPORT(name) __attribute__((export_name(#name)))

static eyes_sprites_t s_sprites;
static bool s_sprites_baked;
static eyes_t s_eyes;
static eyes_inputs_t s_inputs;
static uint8_t s_frame[SCREEN_W * SCREEN_H];   /* coverage, as the face renders it */
static uint16_t s_panel[SCREEN_W * SCREEN_H];  /* the panel's pixels, RGB565 high byte first */
static uint16_t s_palette[FRAME_PLAN_PALETTE_SIZE];
static layer_colour_t s_colour;
/* Room for the face's rectangles and two for each layer: card, notice, clock, dot. */
static eyes_rect_t s_rects[EYES_MAX_FRAME_RECTS + 2 + 2 + 2 + 2];
static int s_rect_count;

/* How the face's changes wait: as on the device, not at all (the device before present.h, to
 * compare), or as on a device short of time. */
typedef enum {
    SIM_WAIT_DEVICE = 0,
    SIM_WAIT_NONE,
    SIM_WAIT_TIGHT,
} sim_wait_t;

static present_t s_present;
static int s_wait = SIM_WAIT_DEVICE; /* kept through a restart, like the page's other choices */
static bool s_face_held;             /* the last frame left a change of the face waiting */
static layer_dot_t s_dot;
static layer_clock_t s_clock;
static layer_notice_t s_notice;
static layer_card_t s_card;
static brightness_config_t s_brightness_config;
static int s_brightness; /* percent, as the panel is set */
static int s_volume = COMPANION_VOLUME_PERCENT; /* the template's: the page never reads the
                                                    person's settings */
static bool s_listening;
static texts_language_t s_language = TEXTS_FR;

/* The names the page shows; it translates the ones it knows and prints the others as they are. */
static const char *const k_states[] = {
    [EYES_IDLE] = "idle",
    [EYES_CONNECTING] = "connecting",
    [EYES_ATTENTIVE] = "attentive",
    [EYES_HEARING] = "hearing",
    [EYES_THINKING] = "thinking",
    [EYES_LOOKUP_READING] = "lookup_reading",
    [EYES_LOOKUP_EXPLORING] = "lookup_exploring",
    [EYES_LOOKUP_CALCULATING] = "lookup_calculating",
    [EYES_LOOKUP_ORGANIZING] = "lookup_organizing",
    [EYES_LOOKUP_COMMUNICATING] = "lookup_communicating",
    [EYES_LOOKUP_CREATING] = "lookup_creating",
    [EYES_LOOKUP_GENERIC] = "lookup_generic",
    [EYES_SPEAKING] = "speaking",
    [EYES_ENDING] = "ending",
    [EYES_ERROR] = "error",
    [EYES_SLEEP] = "sleep",
    [EYES_STARTING] = "starting",
};

static const char *const k_events[] = {
    [EYES_EV_TAP] = "tap",
    [EYES_EV_DOUBLE_TAP] = "double_tap",
    [EYES_EV_LONG_PRESS] = "long_press",
    [EYES_EV_STROKE] = "stroke",
    [EYES_EV_CIRCLE] = "circle",
    [EYES_EV_SHAKE] = "shake",
    [EYES_EV_PICKUP] = "pickup",
    [EYES_EV_FREEFALL] = "freefall",
    [EYES_EV_FACE_DOWN] = "face_down",
    [EYES_EV_FACE_UP] = "face_up",
    [EYES_EV_SPIN] = "spin",
    [EYES_EV_BUTTON] = "button",
    [EYES_EV_FLICK] = "flick",
    [EYES_EV_TICKLE] = "tickle",
    [EYES_EV_LONG_HOLD] = "long_hold",
    [EYES_EV_UPSIDE_DOWN] = "upside_down",
    [EYES_EV_LANDED] = "landed",
    [EYES_EV_HELLO] = "hello",
    [EYES_EV_REUNION] = "reunion",
    [EYES_EV_SURPRISE] = "surprise",
};

static const char *const k_scenes[] = {
    [EYES_SCENE_LOOK_AROUND] = "look_around",
    [EYES_SCENE_CURIOUS_PEEK] = "curious_peek",
    [EYES_SCENE_SUSPICIOUS_SWEEP] = "suspicious_sweep",
    [EYES_SCENE_YAWN] = "yawn",
    [EYES_SCENE_STRETCH] = "stretch",
    [EYES_SCENE_EYE_ROLL] = "eye_roll",
    [EYES_SCENE_DOUBLE_TAKE] = "double_take",
    [EYES_SCENE_HAPPY_BOUNCE] = "happy_bounce",
    [EYES_SCENE_DAYDREAM] = "daydream",
    [EYES_SCENE_FOLLOW_FLY] = "follow_fly",
    [EYES_SCENE_CYCLOPS] = "cyclops",
    [EYES_SCENE_HIDE_AND_SEEK] = "hide_and_seek",
    [EYES_SCENE_WALK_AROUND] = "walk_around",
    [EYES_SCENE_FAR_AWAY] = "far_away",
    [EYES_SCENE_CHECK_LIGHT] = "check_light",
    [EYES_SCENE_SNEEZE] = "sneeze",
    [EYES_SCENE_SIGH] = "sigh",
    [EYES_SCENE_NOD_OFF] = "nod_off",
    [EYES_SCENE_HUM] = "hum",
    [EYES_SCENE_SULK] = "sulk",
    [EYES_SCENE_SHOW_OFF] = "show_off",
    [EYES_SCENE_FOND] = "fond",
    [EYES_SCENE_WINK_LEFT] = "wink_left",
    [EYES_SCENE_WINK_RIGHT] = "wink_right",
    [EYES_SCENE_GLANCE] = "glance",
    [EYES_SCENE_ANNOYED] = "annoyed",
    [EYES_SCENE_ANGRY] = "angry",
    [EYES_SCENE_SURPRISED] = "surprised",
    [EYES_SCENE_LAUGH] = "laugh",
    [EYES_SCENE_LOVE] = "love",
    [EYES_SCENE_PLEASED] = "pleased",
    [EYES_SCENE_DIZZY] = "dizzy",
    [EYES_SCENE_PANIC] = "panic",
    [EYES_SCENE_STARTLED] = "startled",
    [EYES_SCENE_WAKE_UP] = "wake_up",
    [EYES_SCENE_WAKE_GRUMPY] = "wake_grumpy",
    [EYES_SCENE_WAKE_START] = "wake_start",
    [EYES_SCENE_ACKNOWLEDGE] = "acknowledge",
    [EYES_SCENE_GOODBYE] = "goodbye",
    [EYES_SCENE_REFUSE] = "refuse",
    [EYES_SCENE_LISTEN_NOD] = "listen_nod",
    [EYES_SCENE_YIELD] = "yield",
    [EYES_SCENE_SIDE_EYE] = "side_eye",
    [EYES_SCENE_HAND_OVER] = "hand_over",
    [EYES_SCENE_LOOKUP_DONE] = "lookup_done",
    [EYES_SCENE_LOOKUP_READY] = "lookup_ready",
    [EYES_SCENE_LOOKUP_FAILED] = "lookup_failed",
    [EYES_SCENE_BLINK] = "blink",
    [EYES_SCENE_LISTEN_TILT] = "listen_tilt",
    [EYES_SCENE_FLICKED] = "flicked",
    [EYES_SCENE_CUDDLE] = "cuddle",
    [EYES_SCENE_PHEW] = "phew",
    [EYES_SCENE_PLAY_DEAD] = "play_dead",
    [EYES_SCENE_HELLO] = "hello",
    [EYES_SCENE_REUNION] = "reunion",
    [EYES_SCENE_HUFF] = "huff",
    [EYES_SCENE_GOOD_NIGHT] = "good_night",
};

static const char *const k_expressions[] = {
    [EYES_EXPR_NEUTRAL] = "neutral",
    [EYES_EXPR_HAPPY] = "happy",
    [EYES_EXPR_JOY] = "joy",
    [EYES_EXPR_CURIOUS] = "curious",
    [EYES_EXPR_SUSPICIOUS] = "suspicious",
    [EYES_EXPR_UNIMPRESSED] = "unimpressed",
    [EYES_EXPR_ANGRY] = "angry",
    [EYES_EXPR_SAD] = "sad",
    [EYES_EXPR_SURPRISED] = "surprised",
    [EYES_EXPR_SLEEPY] = "sleepy",
    [EYES_EXPR_ATTENTIVE] = "attentive",
    [EYES_EXPR_LISTENING] = "listening",
    [EYES_EXPR_THINKING] = "thinking",
    [EYES_EXPR_FOCUSED] = "focused",
    [EYES_EXPR_SPEAKING] = "speaking",
    [EYES_EXPR_WAITING] = "waiting",
    [EYES_EXPR_CLOSED] = "closed",
    [EYES_EXPR_TINY] = "tiny",
    [EYES_EXPR_HIDDEN] = "hidden",
    [EYES_EXPR_CONTENT] = "content",
    [EYES_EXPR_SULKY] = "sulky",
    [EYES_EXPR_WEARY] = "weary",
};

_Static_assert(sizeof(k_states) / sizeof(k_states[0]) == EYES_STATE_COUNT, "a name per state");
_Static_assert(sizeof(k_events) / sizeof(k_events[0]) == EYES_EV_KIND_COUNT, "a name per event");
_Static_assert(sizeof(k_scenes) / sizeof(k_scenes[0]) == EYES_SCENE_COUNT, "a name per scene");
_Static_assert(sizeof(k_expressions) / sizeof(k_expressions[0]) == EYES_EXPR_COUNT,
               "a name per expression");

typedef enum {
    SIM_STATES = 0,
    SIM_EVENTS,
    SIM_SCENES,
    SIM_EXPRESSIONS,
    SIM_REST_SCENES, /* how many of the scenes play at rest; they come first */
} sim_table_t;

EXPORT(sim_count) int sim_count(int table)
{
    switch (table) {
    case SIM_STATES:
        return EYES_STATE_COUNT;
    case SIM_EVENTS:
        return EYES_EV_KIND_COUNT;
    case SIM_SCENES:
        return EYES_SCENE_COUNT;
    case SIM_EXPRESSIONS:
        return EYES_EXPR_COUNT;
    case SIM_REST_SCENES:
        return EYES_SCENE_IDLE_COUNT;
    default:
        return 0;
    }
}

/* The address of a name (text ended by a zero), or 0 when there is none. */
EXPORT(sim_name) const char *sim_name(int table, int index)
{
    if (index < 0 || index >= sim_count(table)) {
        return NULL;
    }
    switch (table) {
    case SIM_STATES:
        return k_states[index];
    case SIM_EVENTS:
        return k_events[index];
    case SIM_SCENES:
        return k_scenes[index];
    case SIM_EXPRESSIONS:
        return k_expressions[index];
    default:
        return NULL;
    }
}

EXPORT(sim_width) int sim_width(void)
{
    return SCREEN_W;
}

EXPORT(sim_height) int sim_height(void)
{
    return SCREEN_H;
}

/* The frame as the panel holds it: RGB565, the high byte of each pixel first. */
EXPORT(sim_panel) const uint16_t *sim_panel(void)
{
    return s_panel;
}

/* The presenter as the page's choice sets it: the device's thresholds, or none at all. */
static void start_presenting(void)
{
    present_config_t cfg;
    present_config_default(&cfg);
    if (s_wait == SIM_WAIT_NONE) {
        cfg.threshold_px = 0.0f;
        cfg.tight_threshold_px = 0.0f;
    }
    present_init(&s_present, &cfg);
    s_face_held = false;
}

/* Choose how the face's changes wait (sim_wait_t); an unknown choice is the device's. */
EXPORT(sim_wait) void sim_wait(int mode)
{
    s_wait = mode == SIM_WAIT_NONE || mode == SIM_WAIT_TIGHT ? mode : SIM_WAIT_DEVICE;
    start_presenting();
}

/* Whether the last frame left a change of the face waiting: 1, or 0. */
EXPORT(sim_face_held) int sim_face_held(void)
{
    return s_face_held ? 1 : 0;
}

/* How many eyes the engine has worked out since the face started: what drawing costs most. */
EXPORT(sim_outlines) uint32_t sim_outlines(void)
{
    return eyes_outlines_built(&s_eyes);
}

/*
 * Start a face. `nap_soon` makes it doze off after twenty seconds instead of four minutes and
 * `scenes_often` plays a scene of rest every few seconds: what takes minutes on the device can
 * be watched at once.
 */
EXPORT(sim_init) void sim_init(uint32_t seed, int nap_soon, int scenes_often)
{
    if (!s_sprites_baked) {
        eyes_sprites_bake(&s_sprites, EYES_EDGE_SOFTNESS_PX);
        s_sprites_baked = true;
    }
    eyes_config_t cfg;
    eyes_config_default(&cfg, SCREEN_W, SCREEN_H);
    cfg.sprites = &s_sprites;
    if (nap_soon) {
        cfg.sleep_after_ms = 20000.0f;
        cfg.drowsy_ms = 8000.0f;
    }
    if (scenes_often) {
        cfg.idle_scene_min_ms = 2500.0f;
        cfg.idle_scene_max_ms = 5000.0f;
    }
    eyes_init(&s_eyes, &cfg, seed);
    memset(s_frame, 0, sizeof(s_frame));
    memset(s_panel, 0, sizeof(s_panel));
    const frame_plan_ink_t ink = {DISPLAY_INK_RED, DISPLAY_INK_GREEN, DISPLAY_INK_BLUE};
    frame_plan_build_palette(s_palette, DISPLAY_GAMMA, ink);
    layer_colour_config_t colour_config;
    layer_colour_config_default(&colour_config);
    layer_colour_init(&s_colour, &colour_config, DISPLAY_GAMMA);
    s_inputs = (eyes_inputs_t){.gravity_y = 1.0f}; /* standing upright */
    eyes_feed(&s_eyes, &s_inputs);
    layer_dot_config_t dot_config;
    layer_dot_config_default(&dot_config);
    layer_dot_init(&s_dot, &dot_config, SCREEN_W, SCREEN_H, DISPLAY_GAMMA);
    layer_clock_config_t clock_config;
    layer_clock_config_default(&clock_config);
    layer_clock_init(&s_clock, &clock_config, &text_font_small, SCREEN_W, SCREEN_H);
    s_listening = false;
    layer_dot_set(&s_dot, true, false);
    layer_notice_config_t notice_config;
    layer_notice_config_default(&notice_config);
    layer_notice_init(&s_notice, &notice_config, &text_font, SCREEN_W, SCREEN_H);
    layer_card_config_t card_config;
    layer_card_config_default(&card_config);
    layer_card_init(&s_card, &card_config, &text_font_small, SCREEN_W, SCREEN_H);
    brightness_config_default(&s_brightness_config);
    s_brightness = 0;
    s_rect_count = 0;
    start_presenting();
}

/* Advance by `dt_us` and redraw what changed, as the device does: the face, or the status card
 * in its place, the notice, the dot; the panel's brightness on its way to the moment's level.
 * Returns the bytes the device would send. */
EXPORT(sim_frame) uint32_t sim_frame(uint32_t dt_us)
{
    eyes_update(&s_eyes, dt_us);
    layer_dot_update(&s_dot, (float)dt_us / 1000.0f);
    layer_clock_update(&s_clock, (float)dt_us / 1000.0f, layer_dot_look(&s_dot));
    layer_notice_update(&s_notice, (float)dt_us / 1000.0f);
    layer_card_update(&s_card, (float)dt_us / 1000.0f, s_brightness == 0);
    /* What else is on the screen: the face keeps out of it, as on the device. */
    const present_occupied_t occupied = present_occupied(&s_dot, &s_clock, &s_notice, SCREEN_H);
    eyes_set_occupied(&s_eyes, occupied.top_px, occupied.bottom_px);
    const bool hide_face = layer_card_hides_face(&s_card);
    /* As the drawing task plans its frame (display_out.c): the layers' rectangles, then the one
     * door that adds the face's change or lets it wait, and tells the face what is on screen. */
    eyes_rect_t layers[2 + 2 + 2 + 2];
    int layer_rects = 0;
    if (layer_card_redraw_all(&s_card)) {
        layers[layer_rects++] = (eyes_rect_t){0, 0, SCREEN_W, SCREEN_H};
    } else {
        layer_rects += layer_card_dirty(&s_card, layers + layer_rects);
        layer_rects += layer_notice_dirty(&s_notice, layers + layer_rects);
        layer_rects += layer_clock_dirty(&s_clock, layers + layer_rects);
        layer_rects += layer_dot_dirty(&s_dot, layers + layer_rects);
    }
    const present_frame_t planned =
        present_frame(&s_present, &s_eyes, hide_face, layers, layer_rects,
                      (float)dt_us / 1000.0f, s_wait == SIM_WAIT_TIGHT, s_rects);
    s_rect_count = planned.count;
    s_face_held = planned.face_held;
    uint32_t bytes = 0;
    for (int i = 0; i < s_rect_count; i++) {
        const eyes_rect_t *rect = &s_rects[i];
        uint8_t *coverage = s_frame + rect->y * SCREEN_W + rect->x;
        uint16_t *pixels = s_panel + rect->y * SCREEN_W + rect->x;
        if (hide_face) {
            for (int row = 0; row < rect->h; row++) {
                memset(coverage + row * SCREEN_W, 0, (size_t)rect->w);
            }
            layer_card_draw(&s_card, rect, coverage, SCREEN_W);
        } else {
            eyes_render_band(&s_eyes, rect, coverage, SCREEN_W);
        }
        layer_notice_draw(&s_notice, rect, coverage, SCREEN_W);
        if (!hide_face) {
            layer_clock_draw(&s_clock, rect, coverage, SCREEN_W); /* the card has its rows */
        }
        for (int row = 0; row < rect->h; row++) {
            frame_plan_convert(coverage + row * SCREEN_W, pixels + row * SCREEN_W, rect->w,
                               s_palette);
        }
        if (!hide_face) {
            layer_colour_hearts(&s_colour, eyes_shapes(&s_eyes), EYES_MAX_SPRITES, &s_sprites, rect,
                                coverage, pixels, SCREEN_W);
            layer_colour_eyes(&s_colour, eyes_pose(&s_eyes), rect, coverage, pixels, SCREEN_W);
        }
        layer_dot_draw(&s_dot, rect, pixels, SCREEN_W);
        bytes += (uint32_t)(rect->w * rect->h * 2); /* two bytes a pixel on the panel */
    }
    layer_card_presented(&s_card);
    layer_notice_presented(&s_notice);
    layer_clock_presented(&s_clock);
    layer_dot_presented(&s_dot);
    eyes_status_t face;
    eyes_get_status(&s_eyes, &face);
    eyes_mood_t felt;
    eyes_get_mood(&s_eyes, &felt);
    brightness_moment_t moment = {.lit = true, .want_dark = layer_card_wants_dark(&s_card),
                                  .listening = s_listening, .asleep = face.asleep};
    brightness_face(&moment, &face, &felt, hide_face);
    s_brightness = brightness_step(&s_brightness_config, s_brightness,
                                   brightness_wanted(&s_brightness_config, &moment),
                                   layer_card_phase(&s_card) != LAYER_CARD_OFF);
    return bytes;
}

/* The languages of the notices: how many, and the code of each. */
EXPORT(sim_language_count) int sim_language_count(void)
{
    return TEXTS_LANGUAGE_COUNT;
}

EXPORT(sim_language_code) const char *sim_language_code(int language)
{
    return texts_code((texts_language_t)language);
}

EXPORT(sim_language) void sim_language(int language)
{
    s_language = (texts_language_t)language;
}

/* The texts the device shows: how many, and each in the language chosen. */
EXPORT(sim_text_count) int sim_text_count(void)
{
    return TEXT_COUNT;
}

EXPORT(sim_text) const char *sim_text(int id)
{
    return texts_get((text_id_t)id, s_language);
}

EXPORT(sim_notice) void sim_notice(int id)
{
    layer_notice_show(&s_notice, texts_get((text_id_t)id, s_language));
}

/* A bounded copy (the page gives the engine no C library input or output, which printf
 * functions would need). */
static void copy_text(char *out, size_t size, const char *text)
{
    size_t length = 0;
    while (length + 1 < size && text[length] != '\0') {
        out[length] = text[length];
        length++;
    }
    out[length] = '\0';
}

/* The status card, as this stage of the firmware fills it on mains power. */
EXPORT(sim_card) void sim_card(void)
{
    static const text_id_t labels[] = {TEXT_CARD_WIFI, TEXT_CARD_LIA, TEXT_CARD_SESSION,
                                       TEXT_CARD_POWER, TEXT_CARD_VERSION};
    layer_card_row_t rows[5];
    for (int r = 0; r < 5; r++) {
        copy_text(rows[r].label, sizeof(rows[r].label), texts_get(labels[r], s_language));
        copy_text(rows[r].value, sizeof(rows[r].value), texts_get(TEXT_NOT_YET, s_language));
    }
    copy_text(rows[3].value, sizeof(rows[3].value), texts_get(TEXT_POWER_MAINS, s_language));
    copy_text(rows[4].value, sizeof(rows[4].value), "0.1.0");
    layer_card_volume_t volume = {.value = s_volume};
    copy_text(volume.label, sizeof(volume.label), texts_get(TEXT_CARD_VOLUME, s_language));
    copy_text(volume.pattern, sizeof(volume.pattern), texts_get(TEXT_VOLUME_VALUE, s_language));
    layer_card_show(&s_card, rows, 5, &volume);
}

/* The volume set on the card, once its finger lifted; -1 when none. */
EXPORT(sim_take_volume) int sim_take_volume(void)
{
    int volume = -1;
    if (layer_card_take_volume(&s_card, &volume)) {
        s_volume = volume;
        return volume;
    }
    return -1;
}

/* How bright the panel is, in thousandths of its brightness while the companion listens: the
 * page dims the screen by as much (dimmer at rest and asleep, through dark for the card). */
EXPORT(sim_light) int sim_light(void)
{
    return s_brightness * 1000 / DISPLAY_BRIGHTNESS_ACTIVE_PERCENT;
}

/* As the device will: the dot turns green when listening starts, red when it stops, and a
 * notice says so. */
static void set_listening(bool listening)
{
    if (listening == s_listening) {
        return;
    }
    s_listening = listening;
    layer_dot_set(&s_dot, true, listening);
    layer_clock_set(&s_clock, listening);
    layer_notice_show(&s_notice,
                      texts_get(listening ? TEXT_LISTENING_ON : TEXT_LISTENING_OFF, s_language));
}

static bool listens(eyes_state_t state)
{
    switch (state) {
    case EYES_ATTENTIVE:
    case EYES_HEARING:
    case EYES_THINKING:
    case EYES_LOOKUP_READING:
    case EYES_LOOKUP_EXPLORING:
    case EYES_LOOKUP_CALCULATING:
    case EYES_LOOKUP_ORGANIZING:
    case EYES_LOOKUP_COMMUNICATING:
    case EYES_LOOKUP_CREATING:
    case EYES_LOOKUP_GENERIC:
    case EYES_SPEAKING:
        return true;
    case EYES_IDLE:
    case EYES_CONNECTING:
    case EYES_ENDING:
    case EYES_ERROR:
    case EYES_SLEEP:
    case EYES_STARTING:
    case EYES_STATE_COUNT:
        break;
    }
    return false;
}

/* The rectangles the last frame redrew: `sim_rect_count()` times x, y, w, h as 16-bit values. */
EXPORT(sim_rect_count) int sim_rect_count(void)
{
    return s_rect_count;
}

EXPORT(sim_rects) const eyes_rect_t *sim_rects(void)
{
    return s_rects;
}

EXPORT(sim_state) void sim_state(int state)
{
    eyes_set_state(&s_eyes, (eyes_state_t)state);
    set_listening(listens((eyes_state_t)state));
}

EXPORT(sim_event) void sim_event(int kind, float x, float y)
{
    /* A flick has a way it goes: the page's button flicks to the right. */
    const eyes_event_t event = {.kind = (eyes_event_kind_t)kind, .x = x, .y = y, .dx = 1.0f};
    eyes_post_event(&s_eyes, &event);
}

EXPORT(sim_scene) void sim_scene(int scene)
{
    eyes_play_scene(&s_eyes, (eyes_scene_id_t)scene);
}

EXPORT(sim_levels) void sim_levels(float mic, float voice)
{
    s_inputs.mic_level = mic;
    s_inputs.voice_level = voice;
    eyes_feed(&s_eyes, &s_inputs);
}

EXPORT(sim_gravity) void sim_gravity(float x, float y)
{
    s_inputs.gravity_x = x;
    s_inputs.gravity_y = y;
    eyes_feed(&s_eyes, &s_inputs);
}

/* How the device turns, degrees a second, as the gyroscope tells it (eyes_inputs_t). */
EXPORT(sim_turning) void sim_turning(float tip_dps, float turn_dps, float spin_dps)
{
    s_inputs.tip_dps = tip_dps;
    s_inputs.turn_dps = turn_dps;
    s_inputs.spin_dps = spin_dps;
    eyes_feed(&s_eyes, &s_inputs);
}

EXPORT(sim_finger) void sim_finger(int down, float x, float y)
{
    /* As on the device: while the status card is in place of the face, the finger is its. */
    const bool card = layer_card_finger(&s_card, down != 0, x, y);
    s_inputs.finger_down = down != 0 && !card;
    s_inputs.finger_x = x;
    s_inputs.finger_y = y;
    eyes_feed(&s_eyes, &s_inputs);
}

/* Whether a touch is the card's now (the page then sends the eyes no tap of it). */
EXPORT(sim_card_shown) int sim_card_shown(void)
{
    return layer_card_hides_face(&s_card) ? 1 : 0;
}

/* The mood's axes, in the order of eyes_mood_t. */
typedef enum {
    SIM_MOOD_PLEASURE = 0,
    SIM_MOOD_AROUSAL,
    SIM_MOOD_DOMINANCE,
    SIM_MOOD_CURIOSITY,
    SIM_MOOD_ENGAGEMENT,
    SIM_MOOD_AXES,
} sim_mood_axis_t;

static float *mood_axis(eyes_mood_t *mood, int axis)
{
    switch (axis) {
    case SIM_MOOD_PLEASURE:
        return &mood->pleasure;
    case SIM_MOOD_AROUSAL:
        return &mood->arousal;
    case SIM_MOOD_DOMINANCE:
        return &mood->dominance;
    case SIM_MOOD_CURIOSITY:
        return &mood->curiosity;
    case SIM_MOOD_ENGAGEMENT:
        return &mood->engagement;
    default:
        return NULL;
    }
}

/* One axis of the face's mood right now; 0 for an axis that does not exist. */
EXPORT(sim_mood) float sim_mood(int axis)
{
    eyes_mood_t mood;
    eyes_get_mood(&s_eyes, &mood);
    const float *value = mood_axis(&mood, axis);
    return value != NULL ? *value : 0.0f;
}

/* Put one axis of the mood somewhere (the engine keeps it within its range); it leans back to
 * its rest from there, as on the device. */
EXPORT(sim_set_mood) void sim_set_mood(int axis, float value)
{
    eyes_mood_t mood;
    eyes_get_mood(&s_eyes, &mood);
    float *place = mood_axis(&mood, axis);
    if (place != NULL) {
        *place = value;
        eyes_set_mood(&s_eyes, &mood);
    }
}

/* The local hour, 0 to 24; anything else: the hour is not known, as before a clock is set. */
EXPORT(sim_hour) void sim_hour(float hour)
{
    eyes_set_hour(&s_eyes, hour);
}

/* How warm the face is to the person, -1 to 1 (on the device: sys/bond.h, from the days they
 * came and the days they stayed away). */
EXPORT(sim_bond) void sim_bond(float warmth)
{
    eyes_set_bond(&s_eyes, warmth);
}

typedef enum {
    SIM_TUNE_SOFTNESS = 0, /* pixels over which the edges fade */
    SIM_TUNE_FILLET,       /* radius that rounds the corners the lids make */
} sim_tunable_t;

/* Change how the edges are drawn while the face runs, to compare settings side by side. */
EXPORT(sim_tune) void sim_tune(int what, float value)
{
    eyes_config_t *cfg = eyes_tunables(&s_eyes);
    if (what == SIM_TUNE_SOFTNESS) {
        cfg->edge_softness_px = value;
    } else if (what == SIM_TUNE_FILLET) {
        cfg->fillet_px = value;
    }
}

/* The value a tunable starts with: the device's own. */
EXPORT(sim_tune_default) float sim_tune_default(int what)
{
    return what == SIM_TUNE_SOFTNESS ? EYES_EDGE_SOFTNESS_PX
                                     : (what == SIM_TUNE_FILLET ? EYES_FILLET_PX : 0.0f);
}

typedef enum {
    SIM_STATUS_STATE = 0,
    SIM_STATUS_REST_SCENE,
    SIM_STATUS_REACTION_SCENE,
    SIM_STATUS_EXPRESSION,
    SIM_STATUS_DROWSY,
    SIM_STATUS_ASLEEP,
} sim_status_field_t;

/* What the face is doing; a scene that is not playing answers -1. */
EXPORT(sim_status) int sim_status(int field)
{
    eyes_status_t status;
    eyes_get_status(&s_eyes, &status);
    switch (field) {
    case SIM_STATUS_STATE:
        return status.state;
    case SIM_STATUS_REST_SCENE:
        return status.rest_scene;
    case SIM_STATUS_REACTION_SCENE:
        return status.reaction_scene;
    case SIM_STATUS_EXPRESSION:
        return status.expression;
    case SIM_STATUS_DROWSY:
        return status.drowsy ? 1 : 0;
    case SIM_STATUS_ASLEEP:
        return status.asleep ? 1 : 0;
    default:
        return -1;
    }
}

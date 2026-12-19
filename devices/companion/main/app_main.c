/*
 * LIA companion - entry point.
 *
 * The board is initialised, then the face starts and lives on its own, what the person does to
 * the device (touch, motion, buttons) reaches it, and the network starts, then the voice. BOOT
 * turns listening on or off: a Live direct session of the account (companion_app, voice_link);
 * PWR pressed shows the status card, PWR held restarts. At night hours the eyes sleep; a touch, a
 * move or a button wakes them for a moment.
 */
#include <inttypes.h>
#include <math.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

#include "board/board.h"
#include "companion_app/companion_app.h"
#include "constants.h"
#include "display_out/display_out.h"
#include "esp_app_desc.h"
#include "esp_attr.h"
#include "esp_core_dump.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_random.h"
#include "esp_system.h"
#include "esp_task_wdt.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "inputs/knock.h"
#include "inputs/sense.h"
#include "lia_client/lia_client.h"
#include "livekit_trial/livekit_trial.h"
#include "net/daytime.h"
#include "net/http.h"
#include "net/net.h"
#include "sys/bond.h"
#include "sys/busy_watch.h"
#include "sys/cpu_census_log.h"
#include "sys/crash_guard.h"
#include "sys/memory_census.h"
#include "sys/power.h"
#include "sys/store.h"
#include "sys/upkeep.h"
#include "texts/texts.h"
#include "user_settings.h"
#include "voice_link/voice_link.h"

/** Where the volume set on the device is kept across restarts. */
#define STORE_KEY_VOLUME "volume"
/** Where the bond's facts are kept across a power loss (sys/bond.h). */
#define STORE_KEY_BOND "bond"
/** After a start the device made on its own, the person's last touch is taken as this old:
 *  longer than anything that asks « were they here just now? ». */
#define NOBODY_SINCE_MS (60LL * 60 * 1000)

static const char *TAG = "main";

/** The first figures come early, so a bring-up does not wait a whole period for them. */
#define FIRST_STATS_AFTER_MS 5000
#define DARK_POLL_MS 50

/** Whether LIA answered the device's check. */
typedef enum {
    LIA_NOT_SET,          /* no address in the settings */
    LIA_NOT_CHECKED,      /* not asked yet */
    LIA_REACHABLE,
    LIA_UNREACHABLE,
    LIA_ADDRESS_REFUSED,  /* the address breaks the rules of url_policy.h */
} lia_reach_t;

static TaskHandle_t s_main_task;
static atomic_bool s_restart_asked;
static atomic_bool s_card_asked;
static atomic_bool s_listening_asked;
static atomic_bool s_knock_asked;
/** The knock's rule (inputs/knock.h): the sensing task's alone. */
static knock_t s_knock;
static atomic_llong s_last_input_ms;  /* when the person last touched, moved or pressed */
static atomic_bool s_contact;         /* they touched, pressed or picked the device up: a visit */
static atomic_bool s_contact_felt;    /* ... by a touch or a hand: one the eyes may greet */
static atomic_int s_lia_reach = LIA_NOT_SET;
static texts_language_t s_language;
/* The main task's alone. */
static int s_volume; /* 0..100, as set on the status card */
static bool s_listening;
static bool s_night;
static int s_night_start;
static int s_night_end;
static eyes_state_t s_state = EYES_IDLE; /* what the face was last asked to show */
/* What the restarts say: kept across restarts (not across a power loss), the guard's alone. */
static RTC_NOINIT_ATTR crash_memory_t s_crash_memory;
/* The bond (sys/bond.h): its facts and the face's mood, kept across restarts the same way; the
 * facts alone in the flash, for a power loss. */
static RTC_NOINIT_ATTR bond_memory_t s_bond_memory;
static bond_t s_bond;
static int8_t s_bond_mood[BOND_MOOD_AXES]; /* the face's mood as last known, in hundredths ... */
static bool s_bond_mood_known;             /* ... once one is (kept by a restart, or drawn) */
static bond_t s_bond_in_flash;       /* the facts as the flash has them */
static int64_t s_bond_flash_ms = -1; /* when it was last asked to take them; negative: not since
                                        this start */
static boot_mode_t s_boot_mode;
static bool s_survived;        /* the start lived its window */
static bool s_starting = true; /* « Initialisation… » until the network and LIA answer */
static bool s_quiet_start;     /* an upkeep restart's: nothing of its own shown (crash_guard.h) */

static int64_t now_ms(void)
{
    return esp_timer_get_time() / 1000;
}

/* What a touch, a motion of the device or a sound of the room means to the eyes. No default: a
 * new kind does not build until it is placed here. The buttons are the main task's (on_input):
 * they are never asked. */
static eyes_event_kind_t eyes_event_of(inputs_kind_t kind)
{
    switch (kind) {
    case INPUTS_TAP:
        return EYES_EV_TAP;
    case INPUTS_DOUBLE_TAP:
        return EYES_EV_DOUBLE_TAP;
    case INPUTS_LONG_PRESS:
        return EYES_EV_LONG_PRESS;
    case INPUTS_STROKE:
        return EYES_EV_STROKE;
    case INPUTS_CIRCLE:
        return EYES_EV_CIRCLE;
    case INPUTS_FLICK:
        return EYES_EV_FLICK;
    case INPUTS_TICKLE:
        return EYES_EV_TICKLE;
    case INPUTS_LONG_HOLD:
        return EYES_EV_LONG_HOLD;
    case INPUTS_SHAKE:
        return EYES_EV_SHAKE;
    case INPUTS_PICKUP:
        return EYES_EV_PICKUP;
    case INPUTS_FREEFALL:
        return EYES_EV_FREEFALL;
    case INPUTS_FACE_DOWN:
        return EYES_EV_FACE_DOWN;
    case INPUTS_FACE_UP:
        return EYES_EV_FACE_UP;
    case INPUTS_SPIN:
        return EYES_EV_SPIN;
    case INPUTS_UPSIDE_DOWN:
        return EYES_EV_UPSIDE_DOWN;
    case INPUTS_LANDED:
        return EYES_EV_LANDED;
    case INPUTS_BUTTON_SHORT:
    case INPUTS_BUTTON_LONG:
    case INPUTS_KIND_COUNT:
        break;
    }
    return EYES_EV_BUTTON;
}

static const char *button_name(uint8_t button)
{
    return button == INPUTS_BUTTON_BOOT ? "boot" : button == INPUTS_BUTTON_PWR ? "pwr" : "?";
}

/* Whether an input is a finger on the screen. No default, as above. */
static bool is_touch(inputs_kind_t kind)
{
    switch (kind) {
    case INPUTS_TAP:
    case INPUTS_DOUBLE_TAP:
    case INPUTS_LONG_PRESS:
    case INPUTS_STROKE:
    case INPUTS_CIRCLE:
    case INPUTS_FLICK:
    case INPUTS_TICKLE:
    case INPUTS_LONG_HOLD:
        return true;
    case INPUTS_SHAKE:
    case INPUTS_PICKUP:
    case INPUTS_FREEFALL:
    case INPUTS_FACE_DOWN:
    case INPUTS_FACE_UP:
    case INPUTS_SPIN:
    case INPUTS_UPSIDE_DOWN:
    case INPUTS_LANDED:
    case INPUTS_BUTTON_SHORT:
    case INPUTS_BUTTON_LONG:
    case INPUTS_KIND_COUNT:
        break;
    }
    return false;
}

/* Whether a knock would open a conversation now: none is under way, nor on its way. Without the
 * voice the main task answers it (a knock never turns the trial's listening off). */
static bool knock_would_open(void)
{
#if APP_VOICE_ENABLED
    return !companion_app_active();
#else
    return true;
#endif
}

/* The sensing task's calls: short, never blocking. */
static void on_input(const inputs_event_t *event, void *ctx)
{
    (void)ctx;
    if ((unsigned)event->kind >= INPUTS_KIND_COUNT) {
        return;
    }
    atomic_store(&s_last_input_ms, now_ms());
    const bool button = event->kind == INPUTS_BUTTON_SHORT || event->kind == INPUTS_BUTTON_LONG;
    if (button || is_touch(event->kind) || event->kind == INPUTS_PICKUP) {
        /* Someone is there, on purpose: the bond's (keep_the_bond, on the main task, woken now
         * for a greeting to come with the touch; a button wakes it below, and is no occasion
         * for one: it opens a conversation, the card or a restart). */
        if (!button) {
            atomic_store(&s_contact_felt, true); /* before the visit itself: read after it */
        }
        atomic_store(&s_contact, true);
        if (!button) {
            xTaskNotifyGive(s_main_task);
        }
    }
    if (button) {
        ESP_LOGI(TAG, "input %s %s", inputs_kind_name(event->kind), button_name(event->button));
    } else if (is_touch(event->kind)) {
        ESP_LOGI(TAG, "input %s x=%d y=%d", inputs_kind_name(event->kind), (int)event->x,
                 (int)event->y);
        if (display_out_card_shown()) {
            return; /* the status card's: the eyes are not there */
        }
        if (event->kind == INPUTS_DOUBLE_TAP && knock_is(&s_knock) && knock_would_open()) {
            /* A knock asks for a conversation, as BOOT does: the main task opens it, and the
             * eyes answer that, not the double tap. */
            ESP_LOGI(TAG, "input knock");
            atomic_store(&s_knock_asked, true);
            xTaskNotifyGive(s_main_task);
            return;
        }
    } else {
        ESP_LOGI(TAG, "input %s", inputs_kind_name(event->kind));
    }
    if (button) {
        /* BOOT, pressed or held: listening on or off. PWR held: a clean restart; pressed: the
         * status card. All done by the main task. */
        atomic_bool *asked = event->button == INPUTS_BUTTON_BOOT   ? &s_listening_asked
                             : event->kind == INPUTS_BUTTON_LONG ? &s_restart_asked
                                                                 : &s_card_asked;
        atomic_store(asked, true);
        xTaskNotifyGive(s_main_task);
        return;
    }
    const eyes_event_t eyes_event = {.kind = eyes_event_of(event->kind), .x = event->x,
                                     .y = event->y, .dx = event->dx, .dy = event->dy};
    display_out_post_event(&eyes_event);
}

static void on_finger(bool down, float x, float y, void *ctx)
{
    (void)ctx;
    static bool s_was_down; /* the sensing task's alone */
    knock_finger(&s_knock, (uint64_t)esp_timer_get_time(), down);
#if APP_VOICE_ENABLED
    /* Half duplex: a finger landing on the eyes takes the turn from the agent, whatever gesture
     * it goes on to make (the owner's rule, 2026-12-18; nothing when the agent is not heard).
     * Not on the status card: its volume is set while the agent speaks. */
    if (down && !s_was_down && !display_out_card_shown()) {
        companion_app_interrupt();
    }
#endif
    s_was_down = down;
    display_out_set_finger(down, x, y);
}

/* How the device lies, by the edge or face turned to the ground. */
typedef enum {
    POSTURE_UNKNOWN = 0,
    POSTURE_SCREEN_UP,
    POSTURE_SCREEN_DOWN,
    POSTURE_BOTTOM_EDGE_DOWN,
    POSTURE_TOP_EDGE_DOWN,
    POSTURE_RIGHT_EDGE_DOWN,
    POSTURE_LEFT_EDGE_DOWN,
} posture_t;

static const char *const k_posture_names[] = {
    [POSTURE_UNKNOWN] = "unknown",
    [POSTURE_SCREEN_UP] = "lying_screen_up",
    [POSTURE_SCREEN_DOWN] = "lying_screen_down",
    [POSTURE_BOTTOM_EDGE_DOWN] = "standing_bottom_edge_down",
    [POSTURE_TOP_EDGE_DOWN] = "standing_top_edge_down",
    [POSTURE_RIGHT_EDGE_DOWN] = "standing_right_edge_down",
    [POSTURE_LEFT_EDGE_DOWN] = "standing_left_edge_down",
};

/* Which way is up, in the screen's axes (x right, y down, z out of the screen). */
static posture_t posture_of(float x, float y, float z)
{
    if (z >= APP_POSTURE_LOG_G) {
        return POSTURE_SCREEN_UP;
    }
    if (z <= -APP_POSTURE_LOG_G) {
        return POSTURE_SCREEN_DOWN;
    }
    if (y <= -APP_POSTURE_LOG_G) {
        return POSTURE_BOTTOM_EDGE_DOWN; /* up is towards the top of the screen */
    }
    if (y >= APP_POSTURE_LOG_G) {
        return POSTURE_TOP_EDGE_DOWN;
    }
    if (x <= -APP_POSTURE_LOG_G) {
        return POSTURE_RIGHT_EDGE_DOWN; /* up is towards the left of the screen */
    }
    if (x >= APP_POSTURE_LOG_G) {
        return POSTURE_LEFT_EDGE_DOWN;
    }
    return POSTURE_UNKNOWN; /* in between: the last one named still holds */
}

static void on_posture(float x, float y, float z, void *ctx)
{
    (void)z;
    (void)ctx;
    /* The sensor says which way is up; the eyes want which way things fall. */
    display_out_set_gravity(-x, -y);
}

/* How the device turns: twirled, the eyes are flung outwards (a spin is also an event of its
 * own, which makes them dizzy). */
static void on_turning(float tip_dps, float turn_dps, float spin_dps, void *ctx)
{
    (void)ctx;
    display_out_set_turning(tip_dps, turn_dps, spin_dps);
}

/* How the device lies, named in the log when it changes. */
static void on_gravity(float x, float y, float z, void *ctx)
{
    (void)ctx;
    static posture_t s_posture = POSTURE_UNKNOWN;
    const posture_t posture = posture_of(x, y, z);
    if (posture != POSTURE_UNKNOWN && posture != s_posture) {
        s_posture = posture;
        ESP_LOGI(TAG, "posture %s up_mg=(%d,%d,%d)", k_posture_names[posture], (int)(x * 1000.0f),
                 (int)(y * 1000.0f), (int)(z * 1000.0f));
    }
}

static void log_memory(const char *moment)
{
    memory_census_log(TAG, moment);
}

/* The figures of the display since the last line: how long frames take, how much is sent. */
static void log_display(uint32_t window_ms)
{
    display_out_stats_t stats;
    display_out_take_stats(&stats);
    const uint32_t frames = stats.frames > 0 ? stats.frames : 1;
    ESP_LOGI(TAG,
             "display: frames=%u sent=%u held=%u outlines=%u transfers=%u avg_us=%u (moved=%u "
             "prepared=%u drawn=%u converted=%u handed=%u waited=%u) "
             "longest_us=%u late=%u (unseen %u) tight=%u slow=%u changes=%u "
             "bins(<1,<2,<4,<8,ok,late)=%u/%u/%u/%u/%u/%u kB_per_s=%u dropped=%u errors=%u "
             "stack_left=%u",
             (unsigned)stats.frames, (unsigned)stats.frames_sent, (unsigned)stats.frames_held,
             (unsigned)stats.outlines, (unsigned)stats.transfers,
             (unsigned)(stats.total_us / frames), (unsigned)(stats.moved_us / frames),
             (unsigned)(stats.prepared_us / frames), (unsigned)(stats.drawn_us / frames),
             (unsigned)(stats.converted_us / frames), (unsigned)(stats.handed_us / frames),
             (unsigned)(stats.waited_us / frames), (unsigned)stats.longest_us,
             (unsigned)stats.time_bins[DISPLAY_OUT_LATE], (unsigned)stats.late_unseen,
             (unsigned)stats.tight_frames, (unsigned)stats.slow_frames,
             (unsigned)stats.rate_changes,
             (unsigned)stats.time_bins[DISPLAY_OUT_UNDER_1_MS],
             (unsigned)stats.time_bins[DISPLAY_OUT_UNDER_2_MS],
             (unsigned)stats.time_bins[DISPLAY_OUT_UNDER_4_MS],
             (unsigned)stats.time_bins[DISPLAY_OUT_UNDER_8_MS],
             (unsigned)stats.time_bins[DISPLAY_OUT_ON_TIME],
             (unsigned)stats.time_bins[DISPLAY_OUT_LATE],
             (unsigned)(window_ms > 0 ? (uint64_t)stats.bytes * 1000u / window_ms / 1000u : 0),
             (unsigned)stats.dropped_commands, (unsigned)stats.transfer_errors,
             (unsigned)stats.stack_left);
}

/* The figures of the sensing since the last line, and which way is up now. */
static void log_inputs(void)
{
    sense_stats_t stats;
    sense_take_stats(&stats);
    uint32_t events = 0;
    for (int k = 0; k < INPUTS_KIND_COUNT; k++) {
        events += stats.events[k];
    }
    /* The turns, with their sign, to check on the device which way each one goes (tip: the
     * face turning up; turn: towards its right edge; spin: clockwise as seen). */
    ESP_LOGI(TAG,
             "inputs: rounds=%u late=%u touch_reads=%u touch_failed=%u motion=%u motion_failed=%u "
             "events=%u up_mg=(%d,%d,%d) gyro=%s peak_dps=(tip %d,turn %d,spin %d) stack_left=%u",
             (unsigned)stats.loops, (unsigned)stats.late_loops, (unsigned)stats.touch_reads,
             (unsigned)stats.touch_failures, (unsigned)stats.motion_samples,
             (unsigned)stats.motion_failures, (unsigned)events, (int)(stats.up[0] * 1000.0f),
             (int)(stats.up[1] * 1000.0f), (int)(stats.up[2] * 1000.0f),
             stats.turning_known ? "ready" : "learning", (int)stats.turn_peak_dps[0],
             (int)stats.turn_peak_dps[1], (int)stats.turn_peak_dps[2], (unsigned)stats.stack_left);
}

/* Listening on or off. The eyes acknowledge the press; with the voice, the listening opens or
 * closes a Live direct session (companion_app: the dot, the notices and the eyes follow it);
 * without, the dot turns green or red, a notice says so, the eyes turn attentive or rest. In
 * the safe mode there is nothing to listen with: the notice says why. */
/* Listening asked for: by BOOT (on, or off), or by a knock on the screen (on only). */
static void ask_listening(bool knock)
{
    const eyes_event_t pressed = {.kind = EYES_EV_BUTTON};
    display_out_post_event(&pressed);
    if (s_boot_mode == BOOT_SAFE) {
        display_out_show_notice(texts_get(TEXT_NOTICE_SAFE_MODE, s_language));
        return;
    }
    if (s_starting) {
        /* Nothing to listen with until the network and LIA answer: the screen says so. */
        display_out_show_notice(texts_get(TEXT_NOTICE_INITIALISING, s_language));
        return;
    }
#if APP_VOICE_ENABLED
    if (knock) {
        companion_app_knock();
    } else {
        companion_app_button();
    }
#else
    if (knock && s_listening) {
        return;
    }
    s_listening = !s_listening;
    ESP_LOGI(TAG, "listening %s", s_listening ? "on" : "off");
    display_out_set_listening(s_listening);
    display_out_show_notice(
        texts_get(s_listening ? TEXT_LISTENING_ON : TEXT_LISTENING_OFF, s_language));
    net_set_idle(!s_listening);
#endif
}

/* The minute of the day in the person's time zone, or -1 while the time is unknown. */
static int minute_of_day(void)
{
    net_status_t net;
    net_get_status(&net);
    if (!net.clock_set) {
        return -1;
    }
    const time_t now = time(NULL);
    struct tm local;
    localtime_r(&now, &local);
    return local.tm_hour * 60 + local.tm_min;
}

/* Whether a minute of the day is in the night hours (never while the time is unknown). */
static bool night_at(int minute)
{
    return minute >= 0 && daytime_within(s_night_start, s_night_end, minute);
}

/* The face's state for the moment of the day: waking up while the device starts (« Initialisation…
 * »); attentive while listening; at night asleep, unless the person just touched, moved or
 * pressed something; at rest otherwise. */
static void follow_the_day(void)
{
    /* The face is told the hour when the minute changes (and that the clock is not set, once):
     * its mood follows the day. */
    static int s_minute_told = -2;
    const int minute = minute_of_day();
    if (minute != s_minute_told) {
        s_minute_told = minute;
        display_out_set_hour(minute >= 0 ? (float)minute / 60.0f : -1.0f);
    }
    const bool night = night_at(minute);
    if (night != s_night) {
        s_night = night;
        ESP_LOGI(TAG, "night %s", night ? "begins" : "ends");
    }
    const bool just_woken = now_ms() - atomic_load(&s_last_input_ms) < APP_NIGHT_AWAKE_MS;
    const eyes_state_t wanted = s_starting && !s_quiet_start ? EYES_STARTING
                                : s_listening            ? EYES_ATTENTIVE
                                : night && !just_woken ? EYES_SLEEP
                                                       : EYES_IDLE;
#if APP_VOICE_ENABLED
    if (companion_app_active()) {
        s_state = EYES_STATE_COUNT; /* the listening's; taken back once it is over */
        return;
    }
#endif
    static bool s_was_awake; /* at rest and awake when this last looked: never so at a start */
    if (wanted != s_state) {
        /* Awake, and the night comes (or the minute a touch gave at night is over): a yawn, and
         * the eyes close on it. */
        const bool to_bed = wanted == EYES_SLEEP && s_was_awake;
        s_state = wanted;
        display_out_set_state(wanted);
        if (to_bed) {
            display_out_play_scene(EYES_SCENE_GOOD_NIGHT);
        }
    }
    s_was_awake = s_state == EYES_IDLE;
}

/* --- The bond: the days with the person (sys/bond.h) ---------------------------------------- */

/* Now, as the bond counts time: the local clock, or unknown until it is set. */
static int64_t bond_now(void)
{
    net_status_t net;
    net_get_status(&net);
    if (!net.clock_set) {
        return BOND_TIME_UNKNOWN;
    }
    const time_t now = time(NULL);
    struct tm local;
    localtime_r(&now, &local);
    return bond_local_seconds(local.tm_year + 1900, local.tm_mon + 1, local.tm_mday, local.tm_hour,
                              local.tm_min, local.tm_sec);
}

/* At start: what the last start left in the memory a restart keeps (the facts, and the face's
 * mood: it is found as it was left), or what the flash has (the facts alone, after a power
 * loss), or nothing yet. */
static void recall_the_bond(void)
{
    const bool restarted =
        bond_recall(&s_bond_memory, &s_bond, s_bond_mood, &s_bond_mood_known);
    char text[BOND_TEXT_BYTES];
    const bool in_flash =
        store_get_str(STORE_KEY_BOND, text, sizeof(text)) && bond_read(text, &s_bond_in_flash);
    if (!in_flash) {
        bond_init(&s_bond_in_flash);
    }
    if (!restarted) {
        s_bond = s_bond_in_flash;
        s_bond_mood_known = false;
    } else if (s_bond_mood_known) {
        float axes[BOND_MOOD_AXES];
        bond_mood_unpack(s_bond_mood, axes);
        const eyes_mood_t felt = {
            .pleasure = axes[0],
            .arousal = axes[1],
            .dominance = axes[2],
            .curiosity = axes[3],
            .engagement = axes[4],
        };
        display_out_set_mood(&felt);
    }
    ESP_LOGI(TAG, "bond: %u days together (%s%s)", (unsigned)s_bond.days,
             restarted ? "kept through the restart" : in_flash ? "from the flash" : "none kept",
             s_bond_mood_known ? ", the mood with them" : "");
}

/* The days with the person, kept: a visit is counted and greeted, the face is told how warm it
 * is to them, the day may have its surprise; what a restart must find is noted at every turn,
 * and the facts go to the flash when they change. After follow_the_day: a touch at night has
 * woken the face by then. */
static void keep_the_bond(void)
{
    static float s_warmth_told = 2.0f; /* no warmth is that: nothing told yet */
    static int64_t s_surprise_asked_ms;
    const int64_t now = now_ms();
    const int64_t today = bond_now();
    const bool at_rest = s_state == EYES_IDLE && !display_out_card_shown();
    if (atomic_exchange(&s_contact, false)) {
        const bool felt = atomic_exchange(&s_contact_felt, false);
        const bond_greeting_t greeting = bond_contact(&s_bond, today);
        if (greeting != BOND_GREETING_NONE) {
            /* The eyes greet a touch or a hand, at rest. A button's visit is counted and no
             * more: what it opens (a conversation, the card) has the screen. */
            const bool greeted = at_rest && felt;
            ESP_LOGI(TAG, "bond: %s, day %u together%s",
                     greeting == BOND_GREETING_REUNION ? "back after days away" : "first visit today",
                     (unsigned)s_bond.days, greeted ? "" : " (counted, not greeted)");
            if (greeted) {
                const eyes_event_t comes = {
                    .kind = greeting == BOND_GREETING_REUNION ? EYES_EV_REUNION : EYES_EV_HELLO,
                    .x = NAN,
                    .y = NAN,
                };
                display_out_post_event(&comes);
            }
        }
    }
    /* The day's surprise, for someone who is about and is not doing anything with the face, and
     * for eyes that are awake with nothing else to show: asked of sleeping eyes it would be
     * spent unseen. */
    const int64_t since_input = now - atomic_load(&s_last_input_ms);
    if (at_rest && now - s_surprise_asked_ms >= APP_BOND_SURPRISE_EVERY_MS) {
        s_surprise_asked_ms = now;
        eyes_status_t face;
        display_out_get_face(&face);
        if (since_input >= APP_BOND_SURPRISE_AFTER_MS && since_input <= APP_BOND_SURPRISE_WITHIN_MS &&
            !face.asleep && face.reaction_scene == EYES_SCENE_NONE &&
            bond_surprise(&s_bond, today, esp_random())) {
            ESP_LOGI(TAG, "bond: the day's surprise");
            const eyes_event_t surprise = {.kind = EYES_EV_SURPRISE, .x = NAN, .y = NAN};
            display_out_post_event(&surprise);
        }
    }
    const float warmth = bond_warmth(&s_bond, today);
    if (warmth != s_warmth_told) {
        s_warmth_told = warmth;
        display_out_set_bond(warmth);
    }
    /* What a restart must find: the facts, and the face's mood as last known (the one of this
     * moment once the face has drawn one; until then the one the last start left: it is not
     * replaced by a mood nobody had). */
    eyes_mood_t felt;
    if (display_out_get_mood(&felt)) {
        const float axes[BOND_MOOD_AXES] = {felt.pleasure, felt.arousal, felt.dominance,
                                            felt.curiosity, felt.engagement};
        bond_mood_pack(axes, s_bond_mood);
        s_bond_mood_known = true;
    }
    bond_keep(&s_bond_memory, &s_bond, s_bond_mood_known ? s_bond_mood : NULL);
    /* The facts to the flash when they changed, an hour apart at most (a write that failed is
     * asked again then, not at every turn). */
    const bool changed = s_bond.days != s_bond_in_flash.days ||
                         s_bond.last_day != s_bond_in_flash.last_day ||
                         s_bond.surprise_day != s_bond_in_flash.surprise_day;
    if (changed && (s_bond_flash_ms < 0 || now - s_bond_flash_ms >= APP_BOND_FLASH_EVERY_MS)) {
        char text[BOND_TEXT_BYTES];
        bond_write(&s_bond, text);
        const esp_err_t err = store_set_str(STORE_KEY_BOND, text);
        s_bond_flash_ms = now;
        if (err == ESP_OK) {
            s_bond_in_flash = s_bond;
        }
        ESP_LOGI(TAG, "bond: facts %s", err == ESP_OK ? "kept in the flash" : esp_err_to_name(err));
    }
}

#if APP_LIA_DOOR_PROBE
/* The door's proof: a session opened, then ended at once (lia_client logs each call's facts). */
static void probe_opened(void *ctx, const lia_result_t *result, const lia_session_t *session)
{
    (void)ctx;
    ESP_LOGI(TAG, "probe: opening answered %d%s%s", result->http_status,
             result->code[0] != '\0' ? ", " : "", result->code);
    if (session != NULL && !lia_client_end(LIA_OUTCOME_ENDED, "device probe", NULL)) {
        ESP_LOGW(TAG, "probe: the end was not taken");
    }
}

static void probe_ended(void *ctx, const lia_result_t *result, const lia_end_answer_t *answer)
{
    (void)ctx;
    ESP_LOGI(TAG, "probe: end answered %d%s%s, relay %s, %u s awake", result->http_status,
             result->code[0] != '\0' ? ", " : "", result->code,
             answer != NULL && answer->relay[0] != '\0' ? answer->relay : "-",
             answer != NULL ? (unsigned)answer->duration_s : 0u);
}

static void probe_door(void)
{
    static const lia_client_callbacks_t callbacks = {
        .on_open = probe_opened,
        .on_end = probe_ended,
    };
    size_t wire_count = 0;
    const char *const *wires = voice_link_wires(&wire_count);
    const esp_err_t err = lia_client_init(&callbacks, wires, wire_count);
    if (err != ESP_OK || !lia_client_open()) {
        ESP_LOGW(TAG, "probe: not started (%s)", esp_err_to_name(err));
    }
}
#endif

#if APP_T9_JOIN_PROBE || APP_T9_AEC_PROBE || APP_T9_MIC_PROBE || APP_T10_CAPTURE_PROBE
/* A trial's moment to speak shows as the listening state: the green dot says when. */
static void trial_joined(bool joined)
{
    (void)joined; /* each change toggles: on, then off */
    atomic_store(&s_listening_asked, true);
    xTaskNotifyGive(s_main_task);
}
#endif

/* Once the network is up: ask LIA's public configuration twice on one connection, to know LIA
 * answers and how fast once the connection is open. Its own task: TLS needs a deep stack, and
 * the main task stays free for the buttons. */
static void check_lia(void *arg)
{
    (void)arg;
    net_http_t *http = NULL;
    url_verdict_t verdict = URL_ACCEPTED;
    if (net_http_open(LIA_API_BASE_URL, &http, &verdict) != ESP_OK) {
        ESP_LOGW(TAG, "lia: address refused (%s)", url_verdict_name(verdict));
        atomic_store(&s_lia_reach,
                     verdict == URL_ACCEPTED ? LIA_UNREACHABLE : LIA_ADDRESS_REFUSED);
    } else {
        char *body = malloc(NET_HTTP_MAX_BODY_BYTES);
        bool answered = false;
        for (int attempt = 1; attempt <= 2 && body != NULL; attempt++) {
            const int64_t from_us = esp_timer_get_time();
            size_t length = 0;
            int status = 0;
            const esp_err_t err =
                net_http_get(http, "/config", body, NET_HTTP_MAX_BODY_BYTES, &length, &status);
            ESP_LOGI(TAG, "lia: GET /config, %s: %s, status %d, %u bytes, %d ms",
                     attempt == 1 ? "new connection" : "same connection", esp_err_to_name(err),
                     status, (unsigned)length, (int)((esp_timer_get_time() - from_us) / 1000));
            answered = answered || (err == ESP_OK && status == 200);
        }
        atomic_store(&s_lia_reach, answered ? LIA_REACHABLE : LIA_UNREACHABLE);
        free(body);
        net_http_close(http);
#if APP_LIA_DOOR_PROBE
        if (answered) {
            probe_door();
        }
#endif
#if APP_T9_JOIN_PROBE
        /* Billed: after a power-on, a flash or a serial reset only, never after a failure or a
         * restart (a crash loop must not open session after session). */
        const esp_reset_reason_t why = esp_reset_reason();
        const bool deliberate = why == ESP_RST_POWERON || why == ESP_RST_EXT ||
                                why == ESP_RST_USB || why == ESP_RST_JTAG;
        if (answered && deliberate) {
            livekit_trial_join(trial_joined);
        } else if (answered) {
            ESP_LOGW(TAG, "trial: not started after this reset (%d)", (int)why);
        }
#endif
    }
    vTaskDelete(NULL);
}

/* Starts the check once the network is up and the time known (or long enough without it). */
static void check_lia_when_connected(void)
{
    static bool s_started;
    static int64_t s_connected_since = -1;
    if (s_started || atomic_load(&s_lia_reach) == LIA_NOT_SET) {
        return;
    }
    net_status_t net;
    net_get_status(&net);
    if (net.phase != NET_CONNECTED) {
        s_connected_since = -1;
        return;
    }
    s_connected_since = s_connected_since < 0 ? now_ms() : s_connected_since;
    if (!net.clock_set && now_ms() - s_connected_since < APP_LIA_CHECK_CLOCK_WAIT_MS) {
        return;
    }
    s_started = xTaskCreate(check_lia, "lia_check", APP_LIA_CHECK_STACK_BYTES, NULL,
                            APP_LIA_CHECK_PRIORITY, NULL) == pdPASS;
}

static void card_row(layer_card_row_t *row, text_id_t label, const char *value)
{
    snprintf(row->label, sizeof(row->label), "%s", texts_get(label, s_language));
    snprintf(row->value, sizeof(row->value), "%s", value);
}

/* The status card: what the device is connected to, how its last session ended, what it runs
 * on. What is not known reads as a dash. */
static void show_status_card(void)
{
    static const text_id_t k_lia_texts[] = {
        [LIA_NOT_SET] = TEXT_NOT_SET,
        [LIA_NOT_CHECKED] = TEXT_NOT_YET,
        [LIA_REACHABLE] = TEXT_REACHABLE,
        [LIA_UNREACHABLE] = TEXT_UNREACHABLE,
        [LIA_ADDRESS_REFUSED] = TEXT_ADDRESS_REFUSED,
    };
    const char *none = texts_get(TEXT_NOT_YET, s_language);
    layer_card_row_t rows[5];
    net_status_t net;
    net_get_status(&net);
    const char *wifi = net.phase == NET_CONNECTED      ? net.ssid
                       : net.phase == NET_UNCONFIGURED ? texts_get(TEXT_NOT_SET, s_language)
                       : net.phase == NET_BROKEN       ? none
                                                       : texts_get(TEXT_SEARCHING, s_language);
    card_row(&rows[0], TEXT_CARD_WIFI, wifi);
    card_row(&rows[1], TEXT_CARD_LIA,
             texts_get(k_lia_texts[atomic_load(&s_lia_reach)], s_language));
    char session[LAYER_CARD_MAX_BYTES] = "";
#if APP_VOICE_ENABLED
    companion_app_last_session(s_language, session, sizeof(session));
#endif
    card_row(&rows[2], TEXT_CARD_SESSION, session[0] != '\0' ? session : none);
    char power[LAYER_CARD_MAX_BYTES];
    board_power_t supply;
    const esp_err_t power_status = board_power_read(&supply);
    if (power_status != ESP_OK) {
        snprintf(power, sizeof(power), "%s", none);
    } else if (supply.external) {
        snprintf(power, sizeof(power), "%s", texts_get(TEXT_POWER_MAINS, s_language));
    } else if (supply.battery_percent >= 0) {
        snprintf(power, sizeof(power), "%s %d %%", texts_get(TEXT_POWER_BATTERY, s_language),
                 supply.battery_percent);
    } else {
        snprintf(power, sizeof(power), "%s", texts_get(TEXT_POWER_BATTERY, s_language));
    }
    card_row(&rows[3], TEXT_CARD_POWER, power);
    card_row(&rows[4], TEXT_CARD_VERSION, esp_app_get_description()->version);
    layer_card_volume_t volume = {.value = s_volume};
    snprintf(volume.label, sizeof(volume.label), "%s", texts_get(TEXT_CARD_VOLUME, s_language));
    snprintf(volume.pattern, sizeof(volume.pattern), "%s",
             texts_get(TEXT_VOLUME_VALUE, s_language));
    if (power_status == ESP_OK) {
        ESP_LOGI(TAG, "status card: external=%d battery=%d charging=%d percent=%d",
                 supply.external, supply.battery, supply.charging, supply.battery_percent);
    } else {
        ESP_LOGI(TAG, "status card: power unknown (%s)", esp_err_to_name(power_status));
    }
    display_out_show_card(rows, 5, &volume);
}

/* A volume set on the card: kept for the next start (and given to the sound, with the voice). */
static void keep_volume(void)
{
    int volume = 0;
    if (!display_out_take_volume(&volume) || volume == s_volume) {
        return;
    }
    s_volume = volume;
#if APP_VOICE_ENABLED
    companion_app_set_volume(volume);
#endif
    const esp_err_t err = store_set_u8(STORE_KEY_VOLUME, (uint8_t)volume);
    ESP_LOGI(TAG, "volume %d %% (%s)", volume, err == ESP_OK ? "kept" : esp_err_to_name(err));
}

/* Each core's largest tasks (sys/cpu_census_log.h): a first reading soon after the start, then
 * once a minute, every APP_CENSUS_SESSION_EVERY_MS while a session is under way (what can starve
 * the device). Never while the load probe takes them itself, at its phases' bounds. */
static void take_census(void)
{
#if !APP_T12_LOAD_PROBE
    static TickType_t s_from;
    static bool s_taken;
#if APP_VOICE_ENABLED
    const bool session = companion_app_active();
#else
    const bool session = false;
#endif
    const uint32_t every_ms = !s_taken ? FIRST_STATS_AFTER_MS
                              : session ? APP_CENSUS_SESSION_EVERY_MS
                                        : APP_CENSUS_EVERY_MS;
    if (xTaskGetTickCount() - s_from >= pdMS_TO_TICKS(every_ms)) {
        cpu_census_log();
        s_from = xTaskGetTickCount();
        s_taken = true;
    }
#endif
}

/* The last crash, kept in the core dump partition until the next one, said at every start: a
 * restart nobody watched still tells its cause (the crashing task, where, the backtrace, and which
 * build crashed: idf.py coredump-info reads the whole image, every task). */
static void tell_the_last_crash(void)
{
    if (esp_core_dump_image_check() != ESP_OK) {
        return; /* none kept */
    }
    esp_core_dump_summary_t *crash = heap_caps_calloc(1, sizeof(*crash), MALLOC_CAP_SPIRAM);
    if (crash == NULL || esp_core_dump_get_summary(crash) != ESP_OK) {
        ESP_LOGW(TAG, "last crash: kept, but its summary is not readable");
        heap_caps_free(crash);
        return;
    }
    char trace[16 * 11 + 1] = "";
    size_t used = 0;
    const uint32_t depth = crash->exc_bt_info.depth < 16 ? crash->exc_bt_info.depth : 16;
    for (uint32_t i = 0; i < depth && used < sizeof(trace); i++) {
        used += (size_t)snprintf(trace + used, sizeof(trace) - used, " 0x%08" PRIx32,
                                 crash->exc_bt_info.bt[i]);
    }
    ESP_LOGW(TAG, "last crash: task %s, pc 0x%08" PRIx32 ", cause %" PRIu32 " at 0x%08" PRIx32
             ", build %.8s; backtrace%s:%s",
             crash->exc_task, crash->exc_pc, crash->ex_info.exc_cause, crash->ex_info.exc_vaddr,
             (const char *)crash->app_elf_sha256,
             crash->exc_bt_info.corrupted ? " (corrupted)" : "", trace);
    heap_caps_free(crash);
}

/* The hardware's reason for this start, as the crash guard reads it. */
static restart_kind_t restart_kind_of(esp_reset_reason_t reason)
{
    switch (reason) {
    case ESP_RST_POWERON:
    case ESP_RST_UNKNOWN:
    case ESP_RST_DEEPSLEEP:
        return RESTART_POWER;
    case ESP_RST_EXT:
    case ESP_RST_USB:
    case ESP_RST_JTAG:
    case ESP_RST_SDIO:
        return RESTART_HOST;
    case ESP_RST_SW:
        return RESTART_SOFTWARE;
    default:
        return RESTART_FAULT; /* a panic, a watchdog, a power drop, a locked core */
    }
}

/* Whether the start is over: the Wi-Fi joined and LIA answering (or none to ask). */
static bool start_is_over(void)
{
    net_status_t net;
    net_get_status(&net);
    const int reach = atomic_load(&s_lia_reach);
    return net.phase == NET_CONNECTED && (reach == LIA_REACHABLE || reach == LIA_NOT_SET);
}

/* At start, « Initialisation… » until the Wi-Fi and LIA answer (said again at each tick, so that
 * it stays), APP_START_NOTICE_MAX_MS at most; never in the safe mode, which says its own. */
static void say_starting(void)
{
    if (!s_starting) {
        return;
    }
    if (s_boot_mode == BOOT_SAFE || start_is_over() || now_ms() >= APP_START_NOTICE_MAX_MS) {
        s_starting = false;
        ESP_LOGI(TAG, "start over: %s",
                 start_is_over() ? "the network and LIA answer" : "given up");
        return;
    }
    if (!s_quiet_start) {
        display_out_show_notice(texts_get(TEXT_NOTICE_INITIALISING, s_language));
    }
}

/* A session the last start left open is ended as soon as LIA answers (lia_client.h). */
static void end_what_the_last_start_left(void)
{
    static bool s_asked;
    if (!s_asked && atomic_load(&s_lia_reach) == LIA_REACHABLE) {
        s_asked = true;
        lia_client_close_orphan();
    }
}

/* A task whose work outlived its deadline is stuck: the device restarts, naming it, and the
 * restart counts as a crash (a stuck task at each start ends in the safe mode). */
static void watch_the_busy(void)
{
    const char *stuck = busy_watch_overdue((uint32_t)now_ms());
    if (stuck != NULL) {
        /* On this task's stack, which the crash image keeps (a static string's memory is not):
         * the image names the stuck work, not only the main task that restarts. */
        char details[64];
        snprintf(details, sizeof(details), "busy watch: %s stuck beyond its deadline", stuck);
        ESP_LOGE(TAG, "%s: restarting", details);
        esp_system_abort(details);
    }
}

/* Once the start lived its window, a crash is no longer early: counted alone. */
static void note_survival(void)
{
    if (!s_survived && now_ms() >= SYS_EARLY_CRASH_WINDOW_MS) {
        s_survived = true;
        crash_guard_survived(&s_crash_memory);
        ESP_LOGI(TAG, "start survived its first %d s", SYS_EARLY_CRASH_WINDOW_MS / 1000);
    }
}

/* The panel fades to dark, then the device restarts; the restart counts as no crash. `quiet`: an
 * upkeep restart, whose start shows nothing of its own. */
static void fade_and_restart(bool quiet)
{
    display_out_fade_out();
    for (int waited = 0; waited < APP_RESTART_FADE_MAX_MS && !display_out_is_dark();
         waited += DARK_POLL_MS) {
        vTaskDelay(pdMS_TO_TICKS(DARK_POLL_MS));
    }
    crash_guard_clean_restart(&s_crash_memory, quiet);
    esp_restart();
}

/* The person asked it: the eyes say goodbye, the panel fades to dark, then the device restarts. */
static void restart_cleanly(void)
{
    ESP_LOGI(TAG, "restart asked: fading out");
    display_out_play_scene(EYES_SCENE_GOODBYE);
    display_out_show_notice(texts_get(TEXT_RESTARTING, s_language));
    fade_and_restart(false);
}

/* The memory's floor counts the internal reserve this build sets aside. */
_Static_assert(CONFIG_SPIRAM_MALLOC_RESERVE_INTERNAL == UPKEEP_INTERNAL_RESERVE_BYTES,
               "UPKEEP_INTERNAL_RESERVE_BYTES must be the sdkconfig's internal reserve");

/* Upkeep (spec § 6.10, sys/upkeep.h): read every UPKEEP_READ_PERIOD_MS; at rest, under the
 * memory's floor or at the maintenance hour of the night, the device fades out and restarts,
 * quietly. */
static void look_after_the_device(void)
{
    static upkeep_t s_upkeep;
    static bool s_made;
    static int64_t s_read_at_ms;
    if (s_boot_mode == BOOT_SAFE) {
        /* The safe mode waits for the person's restart: a restart of its own, if the fault
         * stays, would light the panel each night with crashes before falling back here. */
        return;
    }
    if (!s_made) {
        upkeep_config_t cfg;
        upkeep_config_default(&cfg);
        upkeep_init(&s_upkeep, &cfg);
        s_made = true;
    }
    const int64_t now = now_ms();
    if (now - s_read_at_ms < UPKEEP_READ_PERIOD_MS) {
        return;
    }
    s_read_at_ms = now;
    bool busy = s_starting || s_listening;
#if APP_VOICE_ENABLED
    busy = busy || companion_app_active();
#endif
    const upkeep_reading_t reading = {
        .uptime_ms = now,
        .at_rest = !busy,
        .since_input_ms = now - atomic_load(&s_last_input_ms),
        .minute_of_day = minute_of_day(),
        .internal_free = (uint32_t)heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
        .internal_largest = (uint32_t)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL),
    };
    const upkeep_verdict_t verdict = upkeep_read(&s_upkeep, &reading);
    if (verdict == UPKEEP_STAY) {
        return;
    }
    ESP_LOGW(TAG, "upkeep: restart for %s (internal_free=%u internal_largest=%u, up %lld s)",
             verdict == UPKEEP_MEMORY ? "memory" : "the night", (unsigned)reading.internal_free,
             (unsigned)reading.internal_largest, (long long)(now / 1000));
    fade_and_restart(true);
}

void app_main(void)
{
    s_main_task = xTaskGetCurrentTaskHandle();
    const esp_reset_reason_t reason = esp_reset_reason();
    s_boot_mode = crash_guard_start(&s_crash_memory, restart_kind_of(reason));
    s_quiet_start = crash_guard_quiet(&s_crash_memory);
    if (s_quiet_start) {
        /* A start the device made on its own: nobody touched anything. At night it does not
         * open the eyes for the minute a touch gives them (follow_the_day), and no surprise is
         * played for someone who is not there (keep_the_bond). */
        atomic_store(&s_last_input_ms, -NOBODY_SINCE_MS);
    }
    ESP_LOGI(TAG, "start: reason %d, %s mode (early crashes in a row: %u)%s", (int)reason,
             s_boot_mode == BOOT_SAFE ? "SAFE" : "normal",
             (unsigned)s_crash_memory.early_crashes, s_quiet_start ? ", quiet (upkeep)" : "");
    tell_the_last_crash();
    power_start(APP_POWER_LOW_FREQ_MHZ);
    const esp_err_t store_status = store_init();
    const uint8_t kept_volume = store_get_u8(STORE_KEY_VOLUME, COMPANION_VOLUME_PERCENT);
    s_volume = kept_volume <= 100 ? kept_volume : COMPANION_VOLUME_PERCENT;
    s_language = texts_language_of(COMPANION_LANGUAGE);
    s_night_start = daytime_parse(COMPANION_NIGHT_START);
    s_night_end = daytime_parse(COMPANION_NIGHT_END);
    atomic_store(&s_lia_reach, LIA_API_BASE_URL[0] != '\0' ? LIA_NOT_CHECKED : LIA_NOT_SET);
    const bool night_hours = s_night_start >= 0 && s_night_end >= 0 && s_night_start != s_night_end;
    ESP_LOGI(TAG, "settings: %s, language %s, night hours %s, volume %d %% (memory: %s)",
             USER_SETTINGS_WRITTEN ? "the person's" : "the template's", texts_code(s_language),
             night_hours ? "set" : "none", s_volume, esp_err_to_name(store_status));
    board_caps_t caps;
    const esp_err_t board_status = board_init(&caps);
    log_memory("after board");
    if (board_status == ESP_OK) {
        /* Started first, logged after: the line's time is when it ends. */
        const esp_err_t display_status = display_out_start();
        ESP_LOGI(TAG, "face started: %s", esp_err_to_name(display_status));
    }
    recall_the_bond();
    knock_init(&s_knock, INPUTS_KNOCK_CALM_MS);
    const sense_sink_t sink = {
        .event = on_input,
        .finger = on_finger,
        .gravity = on_gravity,
        .posture = on_posture,
        .turning = on_turning,
    };
    ESP_LOGI(TAG, "sensing started: %s", esp_err_to_name(sense_start(&sink)));
    if (s_boot_mode == BOOT_SAFE) {
        /* Crashes in a row: no network, no audio; the eyes live, and say so (spec § 6.10). */
        display_out_show_notice(texts_get(TEXT_NOTICE_SAFE_MODE, s_language));
        ESP_LOGW(TAG, "safe mode: neither network nor voice started");
    } else {
        say_starting(); /* from the first second, until the network and LIA answer */
        const esp_err_t net_status = net_start();
        ESP_LOGI(TAG, "network started: %s", esp_err_to_name(net_status));
#if APP_VOICE_ENABLED
        const esp_err_t voice_status = companion_app_start(s_language);
        ESP_LOGI(TAG, "voice started: %s", esp_err_to_name(voice_status));
        companion_app_set_volume(s_volume);
#endif
    }
    log_memory("after start");
#if APP_T9_AUDIO_PROBE
    livekit_trial_audio_probe();
#endif
#if APP_T9_AEC_PROBE
    /* Not after a failure: a crash loop would play its signal at every start. */
    const esp_reset_reason_t why = esp_reset_reason();
    if (why == ESP_RST_POWERON || why == ESP_RST_EXT || why == ESP_RST_USB ||
        why == ESP_RST_JTAG) {
        livekit_trial_aec_probe(trial_joined);
    } else {
        ESP_LOGW(TAG, "aec probe: not started after this reset (%d)", (int)why);
    }
#endif
#if APP_T9_MIC_PROBE
    /* Not after a failure: a crash loop would play its signal at every start. */
    const esp_reset_reason_t reset = esp_reset_reason();
    if (reset == ESP_RST_POWERON || reset == ESP_RST_EXT || reset == ESP_RST_USB ||
        reset == ESP_RST_JTAG) {
        livekit_trial_mic_probe(trial_joined);
    } else {
        ESP_LOGW(TAG, "mic probe: not started after this reset (%d)", (int)reset);
    }
#endif
#if APP_T10_LINK_INIT_PROBE
    /* The voice link made, no session: the media's memory and the eyes' frames with it. */
    log_memory("before the voice link");
    static const voice_link_callbacks_t silent = {0};
    ESP_LOGI(TAG, "voice link made: %s", esp_err_to_name(voice_link_init(&silent)));
    log_memory("voice link made");
#endif
#if APP_T10_CAPTURE_PROBE
    /* Not after a failure: a crash loop would play its signal at every start. */
    const esp_reset_reason_t cause = esp_reset_reason();
    if (cause == ESP_RST_POWERON || cause == ESP_RST_EXT || cause == ESP_RST_USB ||
        cause == ESP_RST_JTAG) {
        livekit_trial_capture_probe(trial_joined);
    } else {
        ESP_LOGW(TAG, "capture probe: not started after this reset (%d)", (int)cause);
    }
#endif
#if APP_T12_LOAD_PROBE
    /* Not after a failure: the voice's whole load would run again at every start of a crash
     * loop. */
    const esp_reset_reason_t started_by = esp_reset_reason();
    if (s_boot_mode == BOOT_NORMAL &&
        (started_by == ESP_RST_POWERON || started_by == ESP_RST_EXT ||
         started_by == ESP_RST_USB || started_by == ESP_RST_JTAG)) {
        livekit_trial_load_probe();
    } else {
        ESP_LOGW(TAG, "load probe: not started after this reset (%d)", (int)started_by);
    }
#endif

    uint32_t window_ms = FIRST_STATS_AFTER_MS;
    TickType_t window_from = xTaskGetTickCount();
#if APP_T12_STUCK_PROBE
    if (s_boot_mode == BOOT_NORMAL) {
        busy_watch_begin(busy_watch_add("stuck_probe"), (uint32_t)now_ms(), 3000);
    }
#endif
    /* Watched from here on (the development probes above may hold the task for minutes). */
    esp_task_wdt_add(NULL);
    for (;;) {
        ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(APP_TICK_MS));
        esp_task_wdt_reset();
        note_survival();
        watch_the_busy();
        say_starting();
        end_what_the_last_start_left();
#if APP_T12_CRASH_PROBE
        if (s_boot_mode == BOOT_NORMAL && now_ms() > APP_T12_CRASH_AFTER_MS) {
            ESP_LOGW(TAG, "crash probe: aborting on purpose");
            abort();
        }
#endif
        const TickType_t window = pdMS_TO_TICKS(window_ms);
        if (atomic_load(&s_restart_asked)) {
            restart_cleanly();
        }
        if (atomic_exchange(&s_listening_asked, false)) {
            ask_listening(false);
        }
        if (atomic_exchange(&s_knock_asked, false)) {
            ask_listening(true);
        }
        if (atomic_exchange(&s_card_asked, false)) {
            show_status_card();
        }
        keep_volume();
        follow_the_day();
        keep_the_bond();
        check_lia_when_connected();
        look_after_the_device();
        if (xTaskGetTickCount() - window_from >= window) {
            log_display(window_ms);
            log_inputs();
            log_memory("alive");
            power_log();
            window_from = xTaskGetTickCount();
            window_ms = DISPLAY_STATS_PERIOD_MS;
        }
        take_census();
    }
}

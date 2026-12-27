/* companion_app - the listening on the device (see companion_app.h). */
#include "companion_app/companion_app.h"

#include <math.h>
#include <stdatomic.h>
#include <stdio.h>
#include <string.h>

#include "companion_app/eye_mapping.h"
#include "companion_app/last_session.h"
#include "companion_app/listening.h"
#include "companion_app/lookup_families.h"
#include "companion_app/meter.h"
#include "companion_app/refusals.h"
#include "constants.h"
#include "display_out/display_out.h"
#include "display_out/layer_clock.h"
#include "display_out/layer_notice.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_task_wdt.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include "lia_client/lia_client.h"
#include "net/net.h"
#include "sys/memory_census.h"
#include "voice_link/pcm_level.h"
#include "voice_link/voice_link.h"
#include "voice_link/voice_need.h"

static const char *TAG = "companion_app";

/* Calls that could not be made, answered as their failure after the step that asked them (a
 * chain is three long at most: a join refused, its room lost, its end refused). */
#define FOLLOW_UPS_MAX 4

/* What an opening hands the voice link and the meter, copied from the door's answer (valid
 * during on_open only): the wire, the credential, the provider's setup, the tariff and the
 * ceiling, in one PSRAM block. */
typedef struct {
    char wire[LIA_WORD_MAX];
    bool priced;
    lia_rates_t rates;
    bool has_budget;
    double budget_eur;
    size_t credential_len;
    size_t setup_len;
    char data[]; /* the credential, '\0', the setup, '\0' */
} app_join_t;

/*
 * What the other tasks tell the listening. An opening carries what joins it: a copy the message
 * owns, its credential wiped and the copy freed once read, or by the sender when the queue has no
 * place for it. A lookup carries its call's and tool's keys, its answer the tool's family and how
 * it ended; a lookup the door could not take is withdrawn (an answer that teaches nothing).
 */
typedef struct {
    listen_event_t event;
    app_join_t *join;
    char *bill; /* an end's: the vendor's bill as said once (PSRAM, freed once shown) */
    uint32_t call;
    uint32_t tool;
    lookup_family_t family;
    lookup_outcome_t outcome;
    bool withdrawn;
} app_msg_t;

/* Everything below is the app task's own, but `active` (read by the main and sensing tasks),
 * `last_session` (read by the main task's status card) and `queue`. */
static struct {
    QueueHandle_t queue;
    listen_t listening;
    eye_mapping_t eyes;
    lookup_families_t families;
    texts_language_t language;
    const app_join_t *join; /* the opening being served: its message's, during its steps */
    bool linked;            /* this session's join was taken by the voice link */
    float loudest_mic;      /* what it heard and played at the loudest, in dBFS */
    float loudest_voice;
    char conversation[LIA_CONVERSATION_ID_MAX + 1]; /* the provider's, read at the end */
    listen_event_t follow_ups[FOLLOW_UPS_MAX];
    int follow_up_count;
    eyes_state_t shown;
    bool net_up;
    bool net_awake;
    uint32_t need;     /* what the last voice opened asks of the network (voice_need.h) */
    bool network_weak; /* as the red dot was last told */
    uint32_t net_answers; /* the network's answers counted at the press: one more is a new one */
    atomic_bool active;
    atomic_uint last_session; /* last_session_pack(): how the last press that opened ended */
    bool started;
    /* The person's meter: started by the opening (app task), fed by the provider's reports (the
     * link's task), read at each tick, under its lock. */
    portMUX_TYPE meter_lock;
    meter_t meter;
    /* When the memory is counted again once a session's ends have settled; 0: not due. */
    int64_t settled_census_at_ms;
} s_app = {.meter_lock = portMUX_INITIALIZER_UNLOCKED};

static int64_t now_ms(void)
{
    return esp_timer_get_time() / 1000;
}

/* A credential leaves no trace: wiped, then freed with what came with it. */
static void forget(app_join_t *join)
{
    if (join != NULL) {
        /* The credential and the setup (the person's mandate) leave no copy behind. */
        memset(join->data, 0, join->credential_len + 1 + join->setup_len);
        heap_caps_free(join);
    }
}

/* An answer from the door or the room waits a moment for a place: the queue drains at each tick,
 * a full one means a task stuck (and a wait given up on ends at rest all the same). */
static void post(const app_msg_t *msg)
{
    if (xQueueSend(s_app.queue, msg, pdMS_TO_TICKS(COMPANION_APP_POST_WAIT_MS)) != pdTRUE) {
        ESP_LOGW(TAG, "queue full: event %d dropped", (int)msg->event.kind);
        forget(msg->join);
        heap_caps_free(msg->bill);
    }
}

static void tell(listen_event_kind_t kind, const listen_event_t *details)
{
    app_msg_t msg = {.family = LOOKUP_FAMILY_UNKNOWN};
    if (details != NULL) {
        msg.event = *details;
    }
    msg.event.kind = kind;
    post(&msg);
}

/* --- LIA's door, on its task ----------------------------------------------------------------- */

static void on_open(void *ctx, const lia_result_t *result, const lia_session_t *session)
{
    (void)ctx;
    if (session == NULL) {
        const listen_event_t refused = {
            .notice = refusal_notice(result->status != LIA_CALL_UNREACHABLE, result->http_status,
                                     result->code),
        };
        tell(LISTEN_EV_REFUSED, &refused);
        return;
    }
    app_msg_t msg = {
        .event = {.kind = LISTEN_EV_OPENED,
                  .expires_in_s = session->expires_in_s,
                  .session_max_minutes = session->session_max_minutes,
                  .extension_prompt_s = session->extension_prompt_s},
        .family = LOOKUP_FAMILY_UNKNOWN,
    };
    /* The answer lives during this call only. Without a copy the session cannot be joined: the
     * listening hears it as a connection lost, and ends the session. */
    const size_t credential_len = strnlen(session->credential, sizeof(session->credential));
    const size_t setup_len = session->setup != NULL ? session->setup_len : 0;
    app_join_t *join =
        heap_caps_malloc(sizeof(app_join_t) + credential_len + 1 + setup_len + 1,
                         MALLOC_CAP_SPIRAM);
    if (join != NULL) {
        strlcpy(join->wire, session->wire, sizeof(join->wire));
        join->priced = session->has_rates;
        join->rates = session->rates;
        join->has_budget = session->has_budget;
        join->budget_eur = session->budget_eur;
        join->credential_len = credential_len;
        join->setup_len = setup_len;
        memcpy(join->data, session->credential, credential_len);
        join->data[credential_len] = '\0';
        if (setup_len > 0) {
            memcpy(join->data + credential_len + 1, session->setup, setup_len);
        }
        join->data[credential_len + 1 + setup_len] = '\0';
    }
    msg.join = join;
    post(&msg);
}

static void on_tool(void *ctx, const char *call_id, const lia_tool_answer_t *answer)
{
    (void)ctx;
    if (!voice_link_tool_result(call_id, answer->text)) {
        ESP_LOGW(TAG, "a lookup's answer found no room to go to");
    }
    /* What LIA says of the work done, when it says it: an answer with no word of it (a lookup
     * refused at the door) teaches no family and is evidence of no end. */
    const app_msg_t done = {
        .event = {.kind = LISTEN_EV_LOOKUP_DONE},
        .call = lookup_key(call_id),
        .family = lookup_family_of(answer->has_activity ? answer->family : NULL),
        .outcome = lookup_outcome_of(answer->has_activity ? answer->outcome : NULL),
    };
    post(&done);
}

static void on_extend(void *ctx, const lia_result_t *result, const lia_extend_answer_t *answer)
{
    (void)ctx;
    if (result->status == LIA_CALL_DONE && answer != NULL) {
        /* A wire whose credential expires at the cap it was minted for (Gemini closes the
         * connection then) gets a fresh one with the extension: the link renews its connection
         * at once, as the page does. */
        if (answer->has_credential && !voice_link_rejoin(answer->credential)) {
            ESP_LOGW(TAG, "an extension's credential found no session to carry on");
        }
        const listen_event_t extended = {.expires_in_s = answer->expires_in_s};
        tell(LISTEN_EV_EXTENDED, &extended);
    } else {
        tell(LISTEN_EV_EXTEND_FAILED, NULL); /* a session gone was said before (on_session_gone) */
    }
}

/* LIA no longer holds the session (a lookup, a turn, an extension or a credential said so): it
 * closes as taken elsewhere, its end still going to the door. */
static void on_session_gone(void *ctx)
{
    (void)ctx;
    tell(LISTEN_EV_SESSION_GONE, NULL);
}

/* A reconnection's fresh credential: straight to the link, which resumes the session with it
 * (none: the link's own wait ends the session when the provider closes it). */
static void on_credential(void *ctx, const lia_result_t *result,
                          const lia_credential_t *credential)
{
    (void)ctx;
    if (result->status != LIA_CALL_DONE || credential == NULL) {
        ESP_LOGW(TAG, "no fresh credential to reconnect: %d %s", result->http_status,
                 result->code);
        return; /* a session gone was said before; otherwise the link gives up at its deadline */
    }
    if (!voice_link_rejoin(credential->credential)) {
        ESP_LOGW(TAG, "a fresh credential found no session to resume");
    }
}

static void on_end(void *ctx, const lia_result_t *result, const lia_end_answer_t *answer)
{
    (void)ctx;
    ESP_LOGI(TAG, "session ended at the door: %d %s%s", result->http_status, result->code,
             answer != NULL && answer->has_bill ? ", the vendor's bill comes with it" : "");
    app_msg_t ended = {.event = {.kind = LISTEN_EV_ENDED}, .family = LOOKUP_FAMILY_UNKNOWN};
    /* The vendor's own bill (a model it bills itself), said once and kept nowhere. */
    if (answer != NULL && answer->has_bill) {
        char line[LAYER_NOTICE_MAX_BYTES];
        if (meter_bill_line(&answer->bill, s_app.language, line, sizeof(line)) > 0) {
            ended.bill = heap_caps_malloc(strlen(line) + 1, MALLOC_CAP_SPIRAM);
            if (ended.bill != NULL) {
                memcpy(ended.bill, line, strlen(line) + 1);
            }
        }
    }
    post(&ended);
}

/* What the provider reports it counted: added to the meter (from the link's task). */
static void on_usage(void *ctx, const voice_usage_t *usage)
{
    (void)ctx;
    taskENTER_CRITICAL(&s_app.meter_lock);
    meter_add(&s_app.meter, usage);
    taskEXIT_CRITICAL(&s_app.meter_lock);
}

/* --- The voice link, on its task ------------------------------------------------------------ */

static void on_link_state(void *ctx, voice_link_state_t state)
{
    (void)ctx;
    if (state == VOICE_LINK_READY) {
        tell(LISTEN_EV_LINK_READY, NULL);
    }
}

static void on_link_ended(void *ctx, voice_link_end_t why)
{
    (void)ctx;
    listen_event_t ended = {.link = LISTEN_LINK_LOST};
    if (why == VOICE_LINK_END_LEFT) {
        ended.link = LISTEN_LINK_LEFT;
    } else if (why == VOICE_LINK_END_AGENT || why == VOICE_LINK_END_AGENT_GONE) {
        ended.link = LISTEN_LINK_AGENT;
    } else if (why == VOICE_LINK_END_REFUSED) {
        ended.link = LISTEN_LINK_REFUSED;
    } else if (why == VOICE_LINK_END_RESUMPTION_FAILED) {
        ended.link = LISTEN_LINK_RESUMPTION_FAILED;
    } else if (why == VOICE_LINK_END_NO_MICROPHONE) {
        ended.link = LISTEN_LINK_NO_MICROPHONE;
    }
    ESP_LOGI(TAG, "voice link gone: %d", (int)why);
    tell(LISTEN_EV_LINK_ENDED, &ended);
}

static void on_tool_call(void *ctx, const voice_tool_call_t *call)
{
    (void)ctx;
    /* Said before the door has it: its answer, on the door's task, can only come after. */
    const app_msg_t asked = {
        .event = {.kind = LISTEN_EV_LOOKUP_ASKED},
        .call = lookup_key(call->call_id),
        .tool = lookup_key(call->name),
        .family = LOOKUP_FAMILY_UNKNOWN,
    };
    post(&asked);
    if (lia_client_tool(call->call_id, call->name, call->args_json)) {
        return;
    }
    const app_msg_t withdrawn = {
        .event = {.kind = LISTEN_EV_LOOKUP_DONE},
        .call = asked.call,
        .family = LOOKUP_FAMILY_UNKNOWN,
        .withdrawn = true,
    };
    post(&withdrawn);
    /* The door cannot take it: the agent hears the session's own sentence at once. */
    char line[LIA_LINE_MAX];
    lia_client_lookup_failed_line(line, sizeof(line));
    if (!voice_link_tool_result(call->call_id, line)) {
        ESP_LOGW(TAG, "a lookup the door could not take found no room to go to");
    }
}

static void on_agent_error(void *ctx, bool provider, bool recovered)
{
    (void)ctx;
    ESP_LOGW(TAG, "the agent's %s failed (%s)", provider ? "provider" : "runtime",
             recovered ? "it carries on" : "the turn is lost");
}

static void on_turn(void *ctx, const transcript_turn_t *turn)
{
    (void)ctx;
    if (!lia_client_turn(turn->person, turn->agent)) {
        ESP_LOGW(TAG, "an exchange could not be kept");
    }
}

/* Words, either side: what keeps a session from its silence's end (a level is not speech: a
 * room's noise has no words). */
static void on_words(void *ctx)
{
    (void)ctx;
    tell(LISTEN_EV_SPEECH, NULL);
}

/* The provider closes the connection soon and the session can be resumed: LIA mints a fresh
 * credential for it (on_credential hands it to the link). */
static void on_reconnect(void *ctx)
{
    (void)ctx;
    if (!lia_client_reconnect()) {
        ESP_LOGW(TAG, "a reconnection asked with no session open at the door");
    }
}

/* --- The listening, on the app's task ------------------------------------------------------- */

/* A call that cannot be made is answered as its failure, once the step that asked it is over. */
static void follow_up(listen_event_kind_t kind, const listen_event_t *details)
{
    if (s_app.follow_up_count >= FOLLOW_UPS_MAX) {
        ESP_LOGW(TAG, "follow-up %d dropped", (int)kind);
        return;
    }
    listen_event_t event = {.kind = kind};
    if (details != NULL) {
        event = *details;
        event.kind = kind;
    }
    s_app.follow_ups[s_app.follow_up_count++] = event;
}

static void wake_network(bool awake)
{
    if (awake != s_app.net_awake) {
        net_set_idle(!awake);
        s_app.net_awake = awake;
    }
}

static void join_room(void)
{
    s_app.conversation[0] = '\0';
    s_app.linked = false;
    s_app.loudest_mic = PCM_LEVEL_SILENCE_DBFS;
    s_app.loudest_voice = PCM_LEVEL_SILENCE_DBFS;
    const app_join_t *served = s_app.join;
    if (served != NULL) {
        const voice_join_t join = {
            .wire = served->wire,
            .credential = served->data,
            .setup = served->setup_len > 0 ? served->data + served->credential_len + 1 : NULL,
            .setup_len = served->setup_len,
        };
        s_app.linked = voice_link_join(&join);
    }
    if (!s_app.linked) {
        const listen_event_t lost = {.link = LISTEN_LINK_LOST};
        follow_up(LISTEN_EV_LINK_ENDED, &lost);
    }
}

/* What LIA's books keep of the end beside its outcome, in the device's own words: the Wi-Fi it
 * ended on and what that carried when last asked, the internal memory the session left at its
 * lowest, the loudest its microphone and its voice were (a session without a word: deaf, mute, or
 * nobody spoke), and how the link ended (nothing more for a person who left, on a network that
 * kept up). A device used away from any cable leaves no other trace of what went wrong. */
static void write_end(char *out, size_t size)
{
    enum { HOW_MAX = 108 }; /* the link's words, cut to what the figures before them leave */
    net_status_t net;
    net_get_status(&net);
    const int rssi = net.phase == NET_CONNECTED ? net.rssi : 0;
    char carries[24] = "";
    if (net.carries != LINK_UNKNOWN) {
        snprintf(carries, sizeof(carries), " (%d KB/s)", (int)(net.carries / 1000));
    }
    if (!s_app.linked) {
        snprintf(out, size, "device, wifi %d dBm%s, never joined", rssi, carries);
        return;
    }
    char how[HOW_MAX + 1];
    voice_link_how_it_ended(how, sizeof(how));
    memory_census_t memory; /* counted from the session's start: its window is still open */
    memory_census_take(&memory);
    snprintf(out, size,
             "device, wifi %d dBm%s, memory %u KB, microphone %d dBFS, voice %d dBFS%s%s", rssi,
             carries, (unsigned)(memory.internal_lowest / 1024), (int)s_app.loudest_mic,
             (int)s_app.loudest_voice, how[0] != '\0' ? ": " : "", how);
}

/* Runs what the listening asks: what the screen says first, then the calls (a failure among
 * them is a follow-up, and what it says comes after). */
static void run(const listen_actions_t *a)
{
    if (a->over) {
        const last_session_t last = {.known = true,
                                     .notice = a->over_notice,
                                     .was_live = a->over_was_live,
                                     .listened_s = a->over_listened_s};
        atomic_store(&s_app.last_session, last_session_pack(&last));
        ESP_LOGI(TAG, "attempt over: notice %d, %s, %u s listened", (int)a->over_notice,
                 a->over_was_live ? "the voice came" : "no voice", (unsigned)a->over_listened_s);
    }
    if (a->dot_changed) {
        display_out_set_listening(a->dot_green);
    }
    if (a->ask_network) {
        net_ask_link();
    }
    const text_id_t text = notice_text(a->notice);
    if (text != TEXT_COUNT) {
        display_out_show_notice(texts_get(text, s_app.language));
    }
    if (a->open) {
        wake_network(true);
        if (!lia_client_open()) {
            const listen_event_t busy = {.notice = NOTICE_BUSY};
            follow_up(LISTEN_EV_REFUSED, &busy);
        }
    }
    if (a->join) {
        join_room();
    }
    if (a->leave && !voice_link_leave()) {
        const listen_event_t left = {.link = LISTEN_LINK_LEFT};
        follow_up(LISTEN_EV_LINK_ENDED, &left);
    }
    if (a->extend && !lia_client_extend()) {
        follow_up(LISTEN_EV_EXTEND_FAILED, NULL);
    }
    if (a->end) {
        /* The provider's own id of the conversation, as the link read it on joining: only from
         * a join this session made (never a session before's). */
        if (s_app.linked) {
            voice_link_conversation_id(s_app.conversation, sizeof(s_app.conversation));
        }
        char detail[LIA_END_DETAIL_MAX + 1];
        write_end(detail, sizeof(detail));
        if (!lia_client_end(a->outcome, detail, s_app.conversation)) {
            follow_up(LISTEN_EV_ENDED, NULL);
        }
    }
}

/* The memory once a session's ends have settled (its tasks gone, its connections closed): what it
 * left behind (COMPANION_QUALITY R4). In a measurement build, each allocation it left. */
static void census_settled(void)
{
    s_app.settled_census_at_ms = 0;
    memory_census_log(TAG, "settled after the session");
    memory_census_trace_dump();
}

/* While the echo canceller works (a microphone left open, under the agent's voice), it takes
 * close to half of the eyes' core, and the voice redraws both eyes at every frame: the face is
 * held at its slow rate for that while, and for no other (measured 2026-12-22,
 * COMPANION_QUALITY.md § L). The same fact as the canceller's own, asked at every tick: the
 * eyes' state follows the voice's level, and came a second late. */
static void make_room_for_the_canceller(bool in_session)
{
    display_out_hold_slow_rate(in_session && voice_link_cancelling());
}

/* Once a session is over: the network rests, what it held is let go; the main task shows the
 * eyes of the day again. Its memory is counted before it, at its end with the lowest it took the
 * memory to, and again once its ends have settled. */
static void settle(void)
{
    const bool active = s_app.listening.phase != LISTEN_IDLE;
    const bool was_active = atomic_exchange(&s_app.active, active);
    make_room_for_the_canceller(active); /* at rest no tick asks any more: nothing is left held */
    if (active && !was_active) {
        if (s_app.settled_census_at_ms != 0) {
            census_settled(); /* the last one's, before this one counts */
        }
        memory_census_log(TAG, "before the session");
        memory_census_window_open();
        memory_census_trace_start();
    }
    if (!active) {
        wake_network(false);
    }
    if (active || !was_active) {
        return;
    }
    s_app.conversation[0] = '\0';
    s_app.linked = false;
    display_out_set_clock_note("");
    eye_mapping_init(&s_app.eyes);
    lookup_families_init(&s_app.families);
    s_app.shown = EYES_STATE_COUNT;
    ESP_LOGI(TAG, "session over (stack left %u bytes)",
             (unsigned)uxTaskGetStackHighWaterMark(NULL));
    memory_census_log(TAG, "after the session"); /* its lowest: the session's own */
    memory_census_window_close();
    s_app.settled_census_at_ms = now_ms() + COMPANION_APP_SETTLED_CENSUS_MS;
}

/* One event and every follow-up it brings, then the session settled once. */
static void dispatch(const listen_event_t *first)
{
    s_app.follow_up_count = 0;
    listen_event_t event = *first;
    for (int next = 0;; next++) {
        const listen_actions_t actions = listen_step(&s_app.listening, &event, now_ms());
        run(&actions);
        if (next >= s_app.follow_up_count) {
            break;
        }
        event = s_app.follow_ups[next];
    }
    s_app.follow_up_count = 0;
    settle();
}

static void dispatch_kind(listen_event_kind_t kind)
{
    const listen_event_t event = {.kind = kind};
    dispatch(&event);
}

static void handle(const app_msg_t *msg)
{
    listen_event_t event = msg->event;
    switch (event.kind) {
    case LISTEN_EV_BUTTON:
    case LISTEN_EV_KNOCK:
        if (s_app.listening.phase == LISTEN_IDLE) {
            net_status_t net;
            net_get_status(&net);
            s_app.net_up = net.phase == NET_CONNECTED;
            s_app.net_answers = net.answers;
            event.net_answers = net.carries != LINK_UNKNOWN;
        }
        event.too_weak = net_too_weak(s_app.need);
        break;
    case LISTEN_EV_LOOKUP_ASKED:
        lookup_families_asked(&s_app.families, msg->call, msg->tool);
        break;
    case LISTEN_EV_LOOKUP_DONE:
        if (msg->withdrawn) {
            lookup_families_withdraw(&s_app.families, msg->call);
        } else {
            lookup_families_answered(&s_app.families, msg->call, msg->family);
        }
        break;
    case LISTEN_EV_OPENED:
        /* The account's voice is known now, and what it asks of the network. */
        if (msg->join != NULL) {
            s_app.need = voice_need(msg->join->wire);
        }
        event.too_weak = net_too_weak(s_app.need);
        /* The session's tariff and the person's ceiling: the meter starts from nothing. */
        taskENTER_CRITICAL(&s_app.meter_lock);
        if (msg->join != NULL) {
            meter_start(&s_app.meter, msg->join->priced ? &msg->join->rates : NULL,
                        msg->join->has_budget, msg->join->budget_eur);
        } else {
            meter_start(&s_app.meter, NULL, false, 0.0);
        }
        taskEXIT_CRITICAL(&s_app.meter_lock);
        break;
    default:
        break;
    }
    s_app.join = msg->join;
    dispatch(&event);
    s_app.join = NULL;
    forget(msg->join);
    /* A lookup that came back is marked on the eyes by how it ended, once the listening has
     * counted it out: the last one back by its own mark, one that leaves others at work by a
     * blink. A lookup withdrawn ended in nothing LIA said. */
    if (event.kind == LISTEN_EV_LOOKUP_DONE && s_app.listening.phase == LISTEN_LIVE) {
        const eyes_scene_id_t mark = eye_lookup_mark(msg->outcome, s_app.listening.lookups);
        if (mark != EYES_SCENE_NONE) {
            display_out_play_scene(mark);
        }
    }
    if (msg->bill != NULL) {
        display_out_show_notice(msg->bill); /* once the session's own words are said */
        heap_caps_free(msg->bill);
    }
}

/* The meter beside the clock while the session is live, and its ceiling: reached, the session
 * closes as budget_reached (once: the listening closes only a live session). */
static void meter_tick(void)
{
    if (s_app.listening.phase != LISTEN_LIVE) {
        return;
    }
    /* The time awake counts from the voice's first arrival (the listening's, the page's clock):
     * a connection resumed since is the same session. */
    const int64_t awake_ms = now_ms() - s_app.listening.live_since_ms;
    const uint32_t awake_s = awake_ms > 0 ? (uint32_t)(awake_ms / 1000) : 0;
    char line[LAYER_CLOCK_NOTE_BYTES];
    taskENTER_CRITICAL(&s_app.meter_lock);
    const meter_t meter = s_app.meter;
    taskEXIT_CRITICAL(&s_app.meter_lock);
    meter_line(&meter, awake_s, s_app.language, line, sizeof(line));
    display_out_set_clock_note(line);
    if (meter_reached(&meter, awake_s)) {
        ESP_LOGI(TAG, "the spend ceiling is reached after %u s awake", (unsigned)awake_s);
        dispatch_kind(LISTEN_EV_BUDGET_REACHED);
    }
}

/* What the face hears, asked by the drawing task at every frame (display_out.h): two levels the
 * link has already measured, nothing that waits. Outside a session it hears nothing, whatever
 * the link measured last. */
static void hear(float *mic, float *voice)
{
    const bool active = atomic_load(&s_app.active);
    *mic = active ? eye_level_of(voice_link_mic_level_dbfs()) : 0.0f;
    *voice = active ? eye_level_of(voice_link_voice_level_dbfs()) : 0.0f;
}

/* The red dot blinks while the network is too weak for the account's voice: the last one opened. */
static void show_network(void)
{
    const bool weak = net_too_weak(s_app.need);
    if (weak != s_app.network_weak) {
        ESP_LOGI(TAG, "the network is %s for this voice", weak ? "too weak" : "strong enough");
        display_out_set_network_weak(weak);
        s_app.network_weak = weak;
    }
}

/* A press waits for the network to say again what it carries (listening.h): it just did. */
static void hear_the_network(void)
{
    if (!s_app.listening.asks_network) {
        return;
    }
    net_status_t net;
    net_get_status(&net);
    if (net.answers != s_app.net_answers) {
        const listen_event_t told = {.kind = LISTEN_EV_NET_TOLD,
                                     .too_weak = net_too_weak(s_app.need)};
        dispatch(&told);
    }
}

/* Each tick, while a session is under way: the network, the agent's voice (it speaks only to
 * say something: speech; the person's words come transcribed), the clock's deadlines, then the
 * eyes' state (their levels, the drawing task reads itself: hear()). */
static void tick(void)
{
    show_network();
    hear_the_network();
    if (s_app.listening.phase == LISTEN_IDLE) {
        if (s_app.settled_census_at_ms != 0 && now_ms() >= s_app.settled_census_at_ms) {
            census_settled();
        }
        return;
    }
    const float mic = voice_link_mic_level_dbfs();
    const float voice = voice_link_voice_level_dbfs();
    s_app.loudest_mic = fmaxf(s_app.loudest_mic, mic);
    s_app.loudest_voice = fmaxf(s_app.loudest_voice, voice);
    net_status_t net;
    net_get_status(&net);
    const bool up = net.phase == NET_CONNECTED;
    const bool lost = s_app.net_up && !up;
    s_app.net_up = up;
    if (lost) {
        dispatch_kind(LISTEN_EV_NET_LOST);
    }
    if (voice >= EYES_VOICE_SPEECH_DBFS) {
        dispatch_kind(LISTEN_EV_SPEECH);
    }
    if (voice_link_stalled()) {
        dispatch_kind(LISTEN_EV_LINK_STALLED);
    }
    dispatch_kind(LISTEN_EV_TICK);
    meter_tick();
    if (s_app.listening.phase == LISTEN_IDLE) {
        return;
    }
    const int64_t now = now_ms();
    const eyes_state_t state =
        eye_state(&s_app.eyes, s_app.listening.phase, mic, voice, s_app.listening.lookups,
                  lookup_families_now(&s_app.families), now);
    if (state != s_app.shown) {
        display_out_set_state(state);
        s_app.shown = state;
    }
    make_room_for_the_canceller(true);
    /* The agent has finished, and nobody took the turn: « over to you ». */
    if (eye_hand_over(&s_app.eyes, state, now)) {
        display_out_play_scene(EYES_SCENE_HAND_OVER);
    }
}

static void app_task(void *arg)
{
    (void)arg;
    /* It only relays, never waits long: the hardware watchdog watches it. */
    esp_task_wdt_add(NULL);
    s_app.need = voice_need(lia_client_last_wire()); /* none yet: the voice that asks the least */
    for (;;) {
        app_msg_t msg;
        if (xQueueReceive(s_app.queue, &msg, pdMS_TO_TICKS(COMPANION_APP_TICK_MS)) == pdTRUE) {
            handle(&msg);
        }
        tick();
        esp_task_wdt_reset();
    }
}

esp_err_t companion_app_start(texts_language_t language)
{
    if (s_app.started) {
        return ESP_ERR_INVALID_STATE;
    }
    s_app.language = language;
    s_app.shown = EYES_STATE_COUNT;
    listen_init(&s_app.listening);
    eye_mapping_init(&s_app.eyes);
    lookup_families_init(&s_app.families);
    s_app.queue = xQueueCreate(COMPANION_APP_QUEUE_DEPTH, sizeof(app_msg_t));
    if (s_app.queue == NULL) {
        return ESP_ERR_NO_MEM;
    }
    static const lia_client_callbacks_t door = {
        .on_open = on_open,
        .on_tool = on_tool,
        .on_extend = on_extend,
        .on_credential = on_credential,
        .on_end = on_end,
        .on_session_gone = on_session_gone,
    };
    size_t wire_count = 0;
    const char *const *wires = voice_link_wires(&wire_count);
    esp_err_t err = lia_client_init(&door, wires, wire_count);
    if (err != ESP_OK) {
        return err;
    }
    static const voice_link_callbacks_t link = {
        .on_state = on_link_state,
        .on_ended = on_link_ended,
        .on_tool_call = on_tool_call,
        .on_agent_error = on_agent_error,
        .on_turn = on_turn,
        .on_words = on_words,
        .on_reconnect = on_reconnect,
        .on_usage = on_usage,
    };
    err = voice_link_init(&link);
    if (err != ESP_OK) {
        return err;
    }
    if (xTaskCreatePinnedToCoreWithCaps(app_task, "companion_app", COMPANION_APP_STACK_BYTES, NULL,
                                        COMPANION_APP_PRIORITY, NULL, COMPANION_APP_CORE,
                                        MALLOC_CAP_SPIRAM) != pdPASS) {
        return ESP_ERR_NO_MEM;
    }
    (void)display_out_set_level_source(hear);
    s_app.started = true;
    return ESP_OK;
}

/* Listening asked for, by the button or by a knock: said to the listening's task. */
static void ask(listen_event_kind_t how)
{
    if (!s_app.started) {
        /* The voice never started (its reason was logged at start): the person is answered. */
        display_out_show_notice(texts_get(TEXT_NOTICE_VOICE_UNAVAILABLE, s_app.language));
        return;
    }
    const app_msg_t asked = {.event = {.kind = how}};
    if (xQueueSend(s_app.queue, &asked, 0) != pdTRUE) {
        ESP_LOGW(TAG, "queue full: a %s dropped", how == LISTEN_EV_KNOCK ? "knock" : "press");
    }
}

void companion_app_button(void)
{
    ask(LISTEN_EV_BUTTON);
}

void companion_app_knock(void)
{
    ask(LISTEN_EV_KNOCK);
}

/* From the sensing task: only the atomic is read (a session under way implies a started app). */
void companion_app_interrupt(void)
{
    if (atomic_load(&s_app.active)) {
        (void)voice_link_interrupt(); /* the link decides: only an agent heard is cut */
    }
}

void companion_app_set_volume(int percent)
{
    voice_link_set_volume(percent);
}

bool companion_app_active(void)
{
    return atomic_load(&s_app.active);
}

size_t companion_app_last_session(texts_language_t language, char *out, size_t size)
{
    const last_session_t last = last_session_unpack(atomic_load(&s_app.last_session));
    char clock[LAYER_CLOCK_TEXT_BYTES];
    layer_clock_format(last.listened_s, clock, sizeof(clock));
    return last_session_line(&last, clock, language, out, size);
}

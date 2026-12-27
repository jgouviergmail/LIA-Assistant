/* sources: components/companion_app/src components/lia_client/src components/json_lite/src */
/* sources: components/eyes_core/src components/texts/src */
/* sources: components/voice_link/src */
/*
 * The listening's lifecycle (spec § 6.4), on an injected clock: the button opens and closes, the
 * green dot waits for the agent, the session ends on silence, on its cap, on the agent, on the
 * network, when taken elsewhere; the last words reach LIA before the end.
 */
#include <stdbool.h>
#include <stdint.h>

#include "companion_app/listening.h"
#include "constants.h"
#include "test.h"

#define MINUTE_MS (60 * 1000LL)

static listen_t l;
static listen_actions_t a;

static listen_actions_t step(listen_event_kind_t kind, int64_t now_ms)
{
    const listen_event_t event = {.kind = kind};
    return listen_step(&l, &event, now_ms);
}

static listen_actions_t opened(int64_t now_ms, uint32_t expires_in_s, uint32_t max_minutes,
                               uint32_t prompt_s)
{
    const listen_event_t event = {.kind = LISTEN_EV_OPENED,
                                  .expires_in_s = expires_in_s,
                                  .session_max_minutes = max_minutes,
                                  .extension_prompt_s = prompt_s};
    return listen_step(&l, &event, now_ms);
}

static listen_actions_t link_ended(listen_link_end_t link, int64_t now_ms)
{
    const listen_event_t event = {.kind = LISTEN_EV_LINK_ENDED, .link = link};
    return listen_step(&l, &event, now_ms);
}

static bool nothing(listen_actions_t actions)
{
    return !actions.open && !actions.join && !actions.leave && !actions.extend && !actions.end &&
           !actions.dot_changed && actions.notice == NOTICE_NONE && !actions.over &&
           !actions.ask_network;
}

/* Live at 2 s: opened at 1 s with a cap of `expires_in_s`. */
static void live(uint32_t expires_in_s, uint32_t max_minutes, uint32_t prompt_s)
{
    listen_init(&l);
    step(LISTEN_EV_BUTTON, 0);
    opened(1000, expires_in_s, max_minutes, prompt_s);
    step(LISTEN_EV_LINK_READY, 2000);
}

static void a_press_opens_and_the_dot_waits_for_the_agent(void)
{
    listen_init(&l);
    CHECK(l.phase == LISTEN_IDLE);
    a = step(LISTEN_EV_BUTTON, 0);
    CHECK(a.open && !a.join && !a.dot_changed && l.phase == LISTEN_OPENING);
    a = opened(1000, 1800, 30, 60);
    CHECK(a.join && !a.open && !a.dot_changed && l.phase == LISTEN_JOINING);
    a = step(LISTEN_EV_LINK_READY, 2000);
    CHECK(l.phase == LISTEN_LIVE);
    CHECK(a.dot_changed && a.dot_green && a.notice == NOTICE_LISTENING_ON);
}

static void a_press_while_live_ends_once_the_room_is_gone(void)
{
    live(1800, 30, 60);
    a = step(LISTEN_EV_BUTTON, 10000);
    CHECK(a.leave && !a.end && l.phase == LISTEN_CLOSING);
    CHECK(a.dot_changed && !a.dot_green);
    /* The room's last words went to LIA as it left: now the end. */
    a = link_ended(LISTEN_LINK_LEFT, 11000);
    CHECK(a.end && a.outcome == LIA_OUTCOME_ENDED && !a.leave);
    a = step(LISTEN_EV_ENDED, 12000);
    CHECK(l.phase == LISTEN_IDLE && a.notice == NOTICE_LISTENING_OFF && !a.dot_changed);
}

static void five_minutes_of_silence_end_the_session(void)
{
    live(0, 0, 60);
    a = step(LISTEN_EV_TICK, 2000 + LISTEN_IDLE_TIMEOUT_MS - 1);
    CHECK(nothing(a) && l.phase == LISTEN_LIVE);
    a = step(LISTEN_EV_TICK, 2000 + LISTEN_IDLE_TIMEOUT_MS);
    CHECK(a.leave && l.phase == LISTEN_CLOSING);
    a = link_ended(LISTEN_LINK_LEFT, 2000 + LISTEN_IDLE_TIMEOUT_MS + 500);
    CHECK(a.end && a.outcome == LIA_OUTCOME_IDLE_TIMEOUT);
}

/* What the person says does not leave: the screen asks to wait, again and again while it lasts,
 * and the session goes on as it was. */
static void a_network_that_stalls_asks_to_wait(void)
{
    live(0, 0, 60);
    a = step(LISTEN_EV_LINK_STALLED, 50000);
    CHECK(a.notice == NOTICE_WAITING && l.phase == LISTEN_LIVE && !a.leave && !a.dot_changed);
    CHECK(nothing(step(LISTEN_EV_LINK_STALLED, 50000 + LISTEN_WAITING_NOTICE_EVERY_MS - 1)));
    a = step(LISTEN_EV_LINK_STALLED, 50000 + LISTEN_WAITING_NOTICE_EVERY_MS);
    CHECK(a.notice == NOTICE_WAITING);
    /* It is nobody's speech: the silence counts on. */
    CHECK(step(LISTEN_EV_TICK, 2000 + LISTEN_IDLE_TIMEOUT_MS).leave);
    CHECK(nothing(step(LISTEN_EV_LINK_STALLED, 2000 + LISTEN_IDLE_TIMEOUT_MS + 100)));
}

static void speech_and_lookups_keep_the_session_open(void)
{
    live(0, 0, 60);
    step(LISTEN_EV_SPEECH, 100000);
    CHECK(nothing(step(LISTEN_EV_TICK, 100000 + LISTEN_IDLE_TIMEOUT_MS - 1)));
    /* A lookup in flight: no silence counts, however long. */
    step(LISTEN_EV_LOOKUP_ASKED, 200000);
    CHECK(nothing(step(LISTEN_EV_TICK, 200000 + 2 * LISTEN_IDLE_TIMEOUT_MS)));
    /* Its answer starts the count again. */
    const int64_t answered = 200000 + 2 * LISTEN_IDLE_TIMEOUT_MS + 10;
    step(LISTEN_EV_LOOKUP_DONE, answered);
    CHECK(nothing(step(LISTEN_EV_TICK, answered + LISTEN_IDLE_TIMEOUT_MS - 1)));
    CHECK(step(LISTEN_EV_TICK, answered + LISTEN_IDLE_TIMEOUT_MS).leave);
    /* An answer never asked counts no lookup below zero. */
    live(0, 0, 60);
    step(LISTEN_EV_LOOKUP_DONE, 3000);
    CHECK(l.lookups == 0);
}

static void a_bounded_cap_ends_as_expired(void)
{
    live(1800, 30, 60);
    const int64_t cap = 1000 + 1800 * 1000LL;
    CHECK(nothing(step(LISTEN_EV_SPEECH, cap - 10)));
    CHECK(nothing(step(LISTEN_EV_TICK, cap - 1)));
    a = step(LISTEN_EV_TICK, cap);
    CHECK(a.leave && !a.extend && l.phase == LISTEN_CLOSING);
    a = link_ended(LISTEN_LINK_LEFT, cap + 300);
    CHECK(a.end && a.outcome == LIA_OUTCOME_EXPIRED);
    a = step(LISTEN_EV_ENDED, cap + 900);
    CHECK(a.notice == NOTICE_CAP_REACHED);
}

static void the_spend_ceiling_ends_as_budget_reached(void)
{
    /* The device's meter reached the ceiling the person set (design 2026-12-17): the session
     * closes as the page closes it, said once it is over. */
    live(1800, 30, 60);
    a = step(LISTEN_EV_BUDGET_REACHED, 5000);
    CHECK(a.leave && l.phase == LISTEN_CLOSING);
    CHECK(nothing(step(LISTEN_EV_BUDGET_REACHED, 5100))); /* told again: nothing more */
    a = link_ended(LISTEN_LINK_LEFT, 5300);
    CHECK(a.end && a.outcome == LIA_OUTCOME_BUDGET_REACHED);
    a = step(LISTEN_EV_ENDED, 5900);
    CHECK(a.notice == NOTICE_BUDGET_REACHED);
    /* Out of a live session, it changes nothing. */
    listen_init(&l);
    CHECK(nothing(step(LISTEN_EV_BUDGET_REACHED, 6000)));
}

static void a_rolling_cap_is_extended_before_its_deadline(void)
{
    live(900, 0, 60);
    const int64_t deadline = 1000 + 900 * 1000LL;
    step(LISTEN_EV_SPEECH, deadline - 61000);
    CHECK(nothing(step(LISTEN_EV_TICK, deadline - 60001)));
    a = step(LISTEN_EV_TICK, deadline - 60000);
    CHECK(a.extend && !a.leave);
    /* Asked once while the answer is on its way. */
    CHECK(nothing(step(LISTEN_EV_TICK, deadline - 59000)));
    const listen_event_t extended = {.kind = LISTEN_EV_EXTENDED, .expires_in_s = 900};
    CHECK(nothing(listen_step(&l, &extended, deadline - 58000)));
    const int64_t moved = deadline - 58000 + 900 * 1000LL;
    step(LISTEN_EV_SPEECH, moved - 61000);
    CHECK(nothing(step(LISTEN_EV_TICK, moved - 60001)));
    CHECK(step(LISTEN_EV_TICK, moved - 60000).extend);
    /* Refused: asked again after a while, never at each tick. */
    CHECK(nothing(step(LISTEN_EV_EXTEND_FAILED, moved - 59000)));
    CHECK(nothing(step(LISTEN_EV_TICK, moved - 59000 + LISTEN_EXTEND_RETRY_MS - 1)));
    CHECK(step(LISTEN_EV_TICK, moved - 59000 + LISTEN_EXTEND_RETRY_MS).extend);
    /* Not extended in time, it ends at its deadline as the page ends it: LIA refuses an extension
     * past the cap (session_expired), and the voice would go on, billed on the person's key, with
     * no session at LIA. */
    step(LISTEN_EV_SPEECH, moved - 1000);
    CHECK(!step(LISTEN_EV_TICK, moved - 1).leave);
    a = step(LISTEN_EV_TICK, moved);
    CHECK(a.leave && l.phase == LISTEN_CLOSING);
    a = link_ended(LISTEN_LINK_LEFT, moved + 500);
    CHECK(a.end && a.outcome == LIA_OUTCOME_EXPIRED);
    a = step(LISTEN_EV_ENDED, moved + 1000);
    CHECK(a.over && a.notice == NOTICE_CAP_REACHED);
}

static void the_network_lost_closes_locally(void)
{
    live(1800, 30, 60);
    step(LISTEN_EV_LOOKUP_ASKED, 5000);
    a = step(LISTEN_EV_NET_LOST, 6000);
    CHECK(a.leave && a.end && a.outcome == LIA_OUTCOME_ERROR);
    CHECK(l.phase == LISTEN_IDLE && a.dot_changed && !a.dot_green);
    CHECK(a.notice == NOTICE_CONNECTION_LOST);
    /* What follows from the room and the door changes nothing. */
    CHECK(nothing(link_ended(LISTEN_LINK_LOST, 7000)));
    CHECK(nothing(step(LISTEN_EV_ENDED, 9000)));
    /* While opening, the door's own answer will say it. */
    listen_init(&l);
    step(LISTEN_EV_BUTTON, 0);
    CHECK(nothing(step(LISTEN_EV_NET_LOST, 10)) && l.phase == LISTEN_OPENING);
    /* While closing: the end goes now if it had not, and the device is at rest. */
    live(1800, 30, 60);
    step(LISTEN_EV_BUTTON, 3000);
    a = step(LISTEN_EV_NET_LOST, 3100);
    CHECK(a.end && a.outcome == LIA_OUTCOME_ENDED && l.phase == LISTEN_IDLE);
    CHECK(a.notice == NOTICE_CONNECTION_LOST);
}

/* Taken elsewhere: the room is left, then the end still goes to the door, as the page sends it
 * (`superseded`): LIA answers that it no longer holds the session, and only an end's answer
 * releases the door's client for the next opening. */
static void a_session_taken_elsewhere_still_ends_at_the_door(void)
{
    live(1800, 30, 60);
    a = step(LISTEN_EV_SESSION_GONE, 5000);
    CHECK(a.leave && !a.end && a.dot_changed && !a.dot_green && l.phase == LISTEN_CLOSING);
    a = link_ended(LISTEN_LINK_LEFT, 5500);
    CHECK(a.end && a.outcome == LIA_OUTCOME_SUPERSEDED && l.phase == LISTEN_CLOSING);
    a = step(LISTEN_EV_ENDED, 6000);
    CHECK(l.phase == LISTEN_IDLE && a.notice == NOTICE_TAKEN_ELSEWHERE);
    /* Gone elsewhere, then the network lost before the room is: the end is asked all the same
     * (the door's client tries it, then lets the session go), the device at rest. */
    live(1800, 30, 60);
    step(LISTEN_EV_SESSION_GONE, 5000);
    a = step(LISTEN_EV_NET_LOST, 5100);
    CHECK(a.end && a.outcome == LIA_OUTCOME_SUPERSEDED && l.phase == LISTEN_IDLE);
    CHECK(a.notice == NOTICE_CONNECTION_LOST);
    /* Gone while joining: the same. */
    listen_init(&l);
    step(LISTEN_EV_BUTTON, 0);
    opened(1000, 1800, 30, 60);
    a = step(LISTEN_EV_SESSION_GONE, 1500);
    CHECK(a.leave && l.phase == LISTEN_CLOSING);
    a = link_ended(LISTEN_LINK_LEFT, 1600);
    CHECK(a.end && a.outcome == LIA_OUTCOME_SUPERSEDED);
}

static void a_press_while_opening_ends_the_session_once_opened(void)
{
    listen_init(&l);
    step(LISTEN_EV_BUTTON, 0);
    CHECK(nothing(step(LISTEN_EV_BUTTON, 200)));
    a = opened(1000, 1800, 30, 60);
    CHECK(a.end && a.outcome == LIA_OUTCOME_ENDED && !a.join && l.phase == LISTEN_CLOSING);
    a = step(LISTEN_EV_ENDED, 1500);
    CHECK(l.phase == LISTEN_IDLE && a.notice == NOTICE_LISTENING_OFF);
    /* A refusal after such a press: at rest, saying why. */
    listen_init(&l);
    step(LISTEN_EV_BUTTON, 0);
    step(LISTEN_EV_BUTTON, 200);
    const listen_event_t refused = {.kind = LISTEN_EV_REFUSED, .notice = NOTICE_UNREACHABLE};
    a = listen_step(&l, &refused, 900);
    CHECK(l.phase == LISTEN_IDLE && a.notice == NOTICE_UNREACHABLE && !a.end);
}

static void a_press_while_joining_leaves(void)
{
    listen_init(&l);
    step(LISTEN_EV_BUTTON, 0);
    opened(1000, 1800, 30, 60);
    a = step(LISTEN_EV_BUTTON, 1500);
    CHECK(a.leave && !a.dot_changed && l.phase == LISTEN_CLOSING);
    a = link_ended(LISTEN_LINK_LEFT, 1800);
    CHECK(a.end && a.outcome == LIA_OUTCOME_ENDED);
}

static void each_refusal_says_why(void)
{
    /* All but the two a wait may lift (busy, the last session closing): those are asked again
     * first (a_busy_door_is_asked_again_before_the_device_says_so). */
    const notice_t notices[] = {NOTICE_UNREACHABLE, NOTICE_KEY_REFUSED, NOTICE_NOT_CONNECTED,
                                NOTICE_TOO_SOON, NOTICE_AGENT_UNSET,
                                NOTICE_MODEL_UNSUPPORTED,
                                NOTICE_REFUSED};
    for (size_t i = 0; i < sizeof(notices) / sizeof(notices[0]); i++) {
        listen_init(&l);
        step(LISTEN_EV_BUTTON, 0);
        const listen_event_t refused = {.kind = LISTEN_EV_REFUSED, .notice = notices[i]};
        a = listen_step(&l, &refused, 500);
        CHECK(l.phase == LISTEN_IDLE && a.notice == notices[i] && !a.end && !a.join);
    }
}

static void the_agent_ending_closes_as_provider_closed(void)
{
    live(1800, 30, 60);
    a = link_ended(LISTEN_LINK_AGENT, 9000);
    CHECK(a.end && a.outcome == LIA_OUTCOME_PROVIDER_CLOSED && !a.leave);
    CHECK(a.dot_changed && !a.dot_green && l.phase == LISTEN_CLOSING);
    a = step(LISTEN_EV_ENDED, 9500);
    CHECK(l.phase == LISTEN_IDLE && a.notice == NOTICE_LISTENING_OFF);
}

static void a_connection_that_could_not_be_resumed_says_so(void)
{
    /* The card tells the person the session could not be resumed after a disconnection, as the
     * page's resumption_failed does; on the device, the connection was lost. */
    live(1800, 30, 60);
    a = link_ended(LISTEN_LINK_RESUMPTION_FAILED, 9000);
    CHECK(a.end && a.outcome == LIA_OUTCOME_RESUMPTION_FAILED && !a.leave);
    a = step(LISTEN_EV_ENDED, 9500);
    CHECK(a.notice == NOTICE_CONNECTION_LOST && l.phase == LISTEN_IDLE);
}

static void a_resumed_connection_keeps_the_time_the_session_went_live(void)
{
    /* The time awake counts from the voice's first arrival (the page's liveSince): a connection
     * resumed later is the same session, and its readiness says nothing more. */
    live(1800, 30, 60);
    CHECK(l.phase == LISTEN_LIVE && l.live_since_ms == 2000);
    a = step(LISTEN_EV_LINK_READY, 600000);
    CHECK(nothing(a) && l.phase == LISTEN_LIVE && l.live_since_ms == 2000);
    /* A new session counts from its own. */
    step(LISTEN_EV_BUTTON, 700000);
    step(LISTEN_EV_ENDED, 700500);
    CHECK(l.phase == LISTEN_IDLE && l.live_since_ms == 0);
    step(LISTEN_EV_BUTTON, 800000);
    opened(801000, 1800, 30, 60);
    step(LISTEN_EV_LINK_READY, 802000);
    CHECK(l.live_since_ms == 802000);
}

static void a_lost_or_refused_room_closes_as_an_error(void)
{
    live(1800, 30, 60);
    a = link_ended(LISTEN_LINK_LOST, 9000);
    CHECK(a.end && a.outcome == LIA_OUTCOME_ERROR);
    a = step(LISTEN_EV_ENDED, 9500);
    CHECK(a.notice == NOTICE_CONNECTION_LOST);
    listen_init(&l);
    step(LISTEN_EV_BUTTON, 0);
    opened(1000, 1800, 30, 60);
    a = link_ended(LISTEN_LINK_REFUSED, 1200);
    CHECK(a.end && a.outcome == LIA_OUTCOME_ERROR && !a.dot_changed);
    a = step(LISTEN_EV_ENDED, 1500);
    CHECK(a.notice == NOTICE_REFUSED && l.phase == LISTEN_IDLE);
}

/* A session whose microphone could not start hears nobody: it is ended at once and says so, where
 * it once showed a green dot to someone it could not hear (2026-12-22). */
static void a_microphone_that_did_not_start_ends_the_session_and_says_so(void)
{
    live(1800, 30, 60);
    a = link_ended(LISTEN_LINK_NO_MICROPHONE, 2400);
    CHECK(a.end && a.outcome == LIA_OUTCOME_ERROR && a.dot_changed && !a.dot_green);
    a = step(LISTEN_EV_ENDED, 2900);
    CHECK(a.notice == NOTICE_VOICE_UNAVAILABLE && l.phase == LISTEN_IDLE && a.over);
    CHECK(a.over_notice == NOTICE_VOICE_UNAVAILABLE && a.over_was_live);
    /* Before the agent was there too: the room being joined. */
    listen_init(&l);
    step(LISTEN_EV_BUTTON, 0);
    opened(1000, 1800, 30, 60);
    a = link_ended(LISTEN_LINK_NO_MICROPHONE, 1300);
    CHECK(a.end && a.outcome == LIA_OUTCOME_ERROR && !a.dot_changed);
    a = step(LISTEN_EV_ENDED, 1700);
    CHECK(a.notice == NOTICE_VOICE_UNAVAILABLE && l.phase == LISTEN_IDLE);
}

static void events_out_of_place_change_nothing(void)
{
    listen_init(&l);
    /* (A room ready at rest is left: a_room_ready_while_at_rest_is_left.) */
    const listen_event_kind_t at_rest[] = {
        LISTEN_EV_REFUSED, LISTEN_EV_LOOKUP_ASKED,  LISTEN_EV_LOOKUP_DONE, LISTEN_EV_SPEECH,
        LISTEN_EV_EXTENDED, LISTEN_EV_ENDED,        LISTEN_EV_TICK,        LISTEN_EV_SESSION_GONE,
        LISTEN_EV_NET_LOST, LISTEN_EV_EXTEND_FAILED, LISTEN_EV_NET_TOLD};
    for (size_t i = 0; i < sizeof(at_rest) / sizeof(at_rest[0]); i++) {
        CHECK(nothing(step(at_rest[i], 100)) && l.phase == LISTEN_IDLE);
    }
    CHECK(nothing(link_ended(LISTEN_LINK_LOST, 100)) && l.phase == LISTEN_IDLE);
    /* Closing: a press waits for the end; a second end-of-room does not end twice. */
    live(1800, 30, 60);
    step(LISTEN_EV_BUTTON, 3000);
    CHECK(nothing(step(LISTEN_EV_BUTTON, 3100)));
    CHECK(link_ended(LISTEN_LINK_LEFT, 3200).end);
    CHECK(nothing(link_ended(LISTEN_LINK_LEFT, 3300)));
    /* Silence counts no more while closing: only its own bound ends it, never a second time. */
    a = step(LISTEN_EV_TICK, 3400 + LISTEN_IDLE_TIMEOUT_MS);
    CHECK(!a.leave && !a.end && l.phase == LISTEN_IDLE && a.notice == NOTICE_LISTENING_OFF);
}

static void no_waiting_phase_lasts_for_ever(void)
{
    /* An opening that never answers: at rest, saying LIA could not be reached. */
    listen_init(&l);
    step(LISTEN_EV_BUTTON, 1000);
    a = step(LISTEN_EV_TICK, 1000 + LISTEN_OPENING_MAX_MS - 1);
    CHECK(l.phase == LISTEN_OPENING && !a.end && !a.leave && a.notice == NOTICE_WAITING);
    a = step(LISTEN_EV_TICK, 1000 + LISTEN_OPENING_MAX_MS);
    CHECK(l.phase == LISTEN_IDLE && a.notice == NOTICE_UNREACHABLE && !a.end);
    /* Its answer comes after all: the session it opened is ended at once, nothing joined. */
    a = opened(1000 + LISTEN_OPENING_MAX_MS + 500, 1800, 30, 60);
    CHECK(a.end && a.outcome == LIA_OUTCOME_ENDED && !a.join && l.phase == LISTEN_IDLE);
    CHECK(a.notice == NOTICE_NONE);
    /* A room that never says it joined: left, then ended at the door. */
    listen_init(&l);
    step(LISTEN_EV_BUTTON, 0);
    opened(1000, 1800, 30, 60);
    a = step(LISTEN_EV_TICK, 1000 + LISTEN_JOINING_MAX_MS - 1);
    CHECK(l.phase == LISTEN_JOINING && !a.end && !a.leave && a.notice == NOTICE_WAITING);
    a = step(LISTEN_EV_TICK, 1000 + LISTEN_JOINING_MAX_MS);
    CHECK(a.leave && l.phase == LISTEN_CLOSING);
    a = link_ended(LISTEN_LINK_LEFT, 1000 + LISTEN_JOINING_MAX_MS + 200);
    CHECK(a.end && a.outcome == LIA_OUTCOME_ERROR);
    /* An end that never answers: at rest all the same, with what it had to say. */
    const int64_t ended = 1000 + LISTEN_JOINING_MAX_MS + 200;
    CHECK(nothing(step(LISTEN_EV_TICK, ended + LISTEN_CLOSING_MAX_MS - 1)));
    a = step(LISTEN_EV_TICK, ended + LISTEN_CLOSING_MAX_MS);
    CHECK(l.phase == LISTEN_IDLE && a.notice == NOTICE_CONNECTION_LOST);
    /* A room that never goes once left: the end is not waited for for ever either. */
    live(1800, 30, 60);
    step(LISTEN_EV_BUTTON, 3000);
    CHECK(nothing(step(LISTEN_EV_TICK, 3000 + LISTEN_CLOSING_MAX_MS - 1)));
    a = step(LISTEN_EV_TICK, 3000 + LISTEN_CLOSING_MAX_MS);
    CHECK(l.phase == LISTEN_IDLE && a.end && a.notice == NOTICE_LISTENING_OFF);
    /* The bounds wait for the door's and the room's own, never cut them short. */
    CHECK(LISTEN_OPENING_MAX_MS > NET_HTTP_TIMEOUT_MS);
    CHECK(LISTEN_JOINING_MAX_MS > VOICE_CONNECT_WAIT_MS + VOICE_AGENT_WAIT_MS);
    CHECK(LISTEN_CLOSING_MAX_MS > LIA_RETRY_ATTEMPTS * NET_HTTP_TIMEOUT_MS);
}

/* A lookup whose answer never arrives holds the session no longer than the door may take one;
 * a newer lookup holds it anew. */
static void a_lookup_never_answered_holds_the_session_only_so_long(void)
{
    CHECK(LISTEN_LOOKUP_MAX_MS > LIA_TOOL_WAIT_MAX_S * 1000LL);
    live(0, 0, 60);
    step(LISTEN_EV_LOOKUP_ASKED, 3000);
    CHECK(nothing(step(LISTEN_EV_TICK, 3000 + LISTEN_LOOKUP_MAX_MS - 1)));
    a = step(LISTEN_EV_TICK, 3000 + LISTEN_LOOKUP_MAX_MS);
    CHECK(a.leave && l.phase == LISTEN_CLOSING);
    a = link_ended(LISTEN_LINK_LEFT, 3000 + LISTEN_LOOKUP_MAX_MS + 300);
    CHECK(a.end && a.outcome == LIA_OUTCOME_IDLE_TIMEOUT);
    live(0, 0, 60);
    step(LISTEN_EV_LOOKUP_ASKED, 3000);
    step(LISTEN_EV_LOOKUP_ASKED, 400000);
    CHECK(nothing(step(LISTEN_EV_TICK, 3000 + LISTEN_LOOKUP_MAX_MS)));
    CHECK(step(LISTEN_EV_TICK, 400000 + LISTEN_LOOKUP_MAX_MS).leave);
}

/* While the device waits (the opening, the room), it says so, and keeps saying it until the green
 * dot or the refusal speaks instead (the owner's word, 2026-12-17: « Patiente un peu… »). */
static void a_wait_says_it_is_one(void)
{
    listen_init(&l);
    a = step(LISTEN_EV_BUTTON, 0);
    CHECK(a.open && a.notice == NOTICE_WAITING);
    CHECK(nothing(step(LISTEN_EV_TICK, LISTEN_WAITING_NOTICE_EVERY_MS - 1)));
    a = step(LISTEN_EV_TICK, LISTEN_WAITING_NOTICE_EVERY_MS);
    CHECK(a.notice == NOTICE_WAITING && !a.open);
    /* The room's wait too, then the green dot says the rest. */
    opened(LISTEN_WAITING_NOTICE_EVERY_MS + 500, 1800, 30, 60);
    a = step(LISTEN_EV_TICK, 2 * LISTEN_WAITING_NOTICE_EVERY_MS + 500);
    CHECK(a.notice == NOTICE_WAITING);
    a = step(LISTEN_EV_LINK_READY, 2 * LISTEN_WAITING_NOTICE_EVERY_MS + 600);
    CHECK(a.notice == NOTICE_LISTENING_ON);
    CHECK(nothing(step(LISTEN_EV_TICK, 4 * LISTEN_WAITING_NOTICE_EVERY_MS)));
    /* A refusal speaks instead, once. */
    listen_init(&l);
    step(LISTEN_EV_BUTTON, 0);
    const listen_event_t refused = {.kind = LISTEN_EV_REFUSED, .notice = NOTICE_KEY_REFUSED};
    a = listen_step(&l, &refused, 300);
    CHECK(a.notice == NOTICE_KEY_REFUSED && l.phase == LISTEN_IDLE);
    CHECK(nothing(step(LISTEN_EV_TICK, 2 * LISTEN_WAITING_NOTICE_EVERY_MS)));
}

static listen_actions_t door_refuses(notice_t notice, int64_t now_ms)
{
    const listen_event_t event = {.kind = LISTEN_EV_REFUSED, .notice = notice};
    return listen_step(&l, &event, now_ms);
}

/* LIA keeps the account's slot while it closes the last session's books (its words relayed as a
 * turn of the chat): the door says so, and the device asks again by itself instead of answering
 * « already in a conversation » to someone who is in none (the owner, 2026-12-22). */
static void a_door_still_closing_the_last_session_is_asked_again(void)
{
    listen_init(&l);
    step(LISTEN_EV_BUTTON, 0);
    a = door_refuses(NOTICE_FINISHING, 1000);
    CHECK(l.phase == LISTEN_OPENING && !a.over && !a.open && !a.end);
    CHECK(a.notice == NOTICE_FINISHING);
    /* It waits, saying why as often as any wait says it is one. */
    CHECK(nothing(step(LISTEN_EV_TICK, 1000 + LISTEN_WAITING_NOTICE_EVERY_MS - 1)));
    a = step(LISTEN_EV_TICK, 1000 + LISTEN_WAITING_NOTICE_EVERY_MS);
    CHECK(a.notice == NOTICE_FINISHING && !a.open);
    a = step(LISTEN_EV_TICK, 1000 + LISTEN_REOPEN_FIRST_MS - 1);
    CHECK(!a.open && l.phase == LISTEN_OPENING);
    /* Then asks the door again, once. */
    a = step(LISTEN_EV_TICK, 1000 + LISTEN_REOPEN_FIRST_MS);
    CHECK(a.open && !a.over && l.phase == LISTEN_OPENING);
    a = step(LISTEN_EV_TICK, 1000 + LISTEN_REOPEN_FIRST_MS + 100);
    CHECK(!a.open);
    /* While the door's new answer is awaited, the line still says what is waited for. */
    a = step(LISTEN_EV_TICK, 1000 + LISTEN_REOPEN_FIRST_MS + LISTEN_WAITING_NOTICE_EVERY_MS);
    CHECK(a.notice == NOTICE_FINISHING && !a.open);
    /* The slot is free: the session opens as any other does. */
    a = opened(1000 + LISTEN_REOPEN_FIRST_MS + 2000, 1800, 30, 60);
    CHECK(a.join && l.phase == LISTEN_JOINING);
    /* What is waited for now is the room: the line of any wait, no longer the last session's. */
    a = step(LISTEN_EV_TICK, 1000 + LISTEN_REOPEN_FIRST_MS + 2000 + LISTEN_WAITING_NOTICE_EVERY_MS);
    CHECK(a.notice == NOTICE_WAITING);
    a = step(LISTEN_EV_LINK_READY, 1000 + LISTEN_REOPEN_FIRST_MS + 5000);
    CHECK(a.dot_changed && a.dot_green && a.notice == NOTICE_LISTENING_ON);
}

static void a_door_is_not_asked_again_for_ever(void)
{
    listen_init(&l);
    step(LISTEN_EV_BUTTON, 0);
    int64_t now = 1000;
    int asked_again = 0;
    for (;;) {
        a = door_refuses(NOTICE_FINISHING, now);
        if (a.over) {
            break;
        }
        CHECK(l.phase == LISTEN_OPENING && a.notice == NOTICE_FINISHING);
        /* Soon the first time (a session with nothing to relay closes in a second or two),
         * then at the pace a relayed turn asks for. */
        const int64_t wait = asked_again == 0 ? LISTEN_REOPEN_FIRST_MS : LISTEN_REOPEN_EVERY_MS;
        a = step(LISTEN_EV_TICK, now + wait - 1);
        CHECK(!a.open);
        now += wait;
        a = step(LISTEN_EV_TICK, now);
        CHECK(a.open);
        asked_again++;
        now += 500; /* the door's answer */
        CHECK(asked_again <= LISTEN_REOPEN_TRIES);
        if (asked_again > LISTEN_REOPEN_TRIES) {
            break;
        }
    }
    CHECK(asked_again == LISTEN_REOPEN_TRIES);
    /* At rest, with what LIA said: nothing else is under way, a later press may pass. */
    CHECK(l.phase == LISTEN_IDLE && a.over && a.over_notice == NOTICE_FINISHING && !a.over_was_live);
    CHECK(a.notice == NOTICE_FINISHING && !a.open && !a.end);
    CHECK(nothing(step(LISTEN_EV_TICK, now + LISTEN_REOPEN_EVERY_MS)));
    /* A new press starts from nothing: the door may be asked again as many times. */
    a = step(LISTEN_EV_BUTTON, now + 60000);
    CHECK(a.open && l.phase == LISTEN_OPENING);
    a = door_refuses(NOTICE_FINISHING, now + 61000);
    CHECK(l.phase == LISTEN_OPENING && !a.over);
    /* The device's openings, the press included, stay within what one key may ask the door in a
     * minute, and all fall within that minute: the whole of them is what the window counts. */
    CHECK(1 + LISTEN_REOPEN_TRIES < LIA_DOOR_OPENINGS_PER_MINUTE);
    CHECK(LISTEN_REOPEN_FIRST_MS + (int64_t)(LISTEN_REOPEN_TRIES - 1) * LISTEN_REOPEN_EVERY_MS <
          MINUTE_MS);
    CHECK(LISTEN_REOPEN_FIRST_MS < LISTEN_REOPEN_EVERY_MS);
}

/* A phone call lasts minutes: LIA says so under a code of its own, and the device repeats it at
 * once instead of asking again until its key has asked too much (2026-12-25: six refusals in
 * forty seconds, then « too many tries », to someone who was never told why). */
static void a_phone_call_is_said_at_once(void)
{
    listen_init(&l);
    step(LISTEN_EV_BUTTON, 0);
    a = door_refuses(NOTICE_ON_THE_PHONE, 1000);
    CHECK(l.phase == LISTEN_IDLE && a.over && a.notice == NOTICE_ON_THE_PHONE && !a.open);
    CHECK(nothing(step(LISTEN_EV_TICK, 1000 + LISTEN_REOPEN_FIRST_MS)));
    CHECK(nothing(step(LISTEN_EV_TICK, 1000 + LISTEN_REOPEN_EVERY_MS)));
}

/* « Busy » does not say why: a session of the account awake elsewhere, or, on a LIA that does
 * not tell the two apart yet, the last session still closing its books. The door is
 * asked again the same way before the device says it (the owner pressed six times in a row on
 * 2026-12-22, each press answered « already in a conversation »); the line is the one of any
 * wait, since nothing says the wait has a reason of its own. */
static void a_busy_door_is_asked_again_before_the_device_says_so(void)
{
    listen_init(&l);
    step(LISTEN_EV_BUTTON, 0);
    a = door_refuses(NOTICE_BUSY, 1000);
    CHECK(l.phase == LISTEN_OPENING && !a.over && !a.open && a.notice == NOTICE_WAITING);
    a = step(LISTEN_EV_TICK, 1000 + LISTEN_WAITING_NOTICE_EVERY_MS);
    CHECK(a.notice == NOTICE_WAITING && !a.open);
    a = step(LISTEN_EV_TICK, 1000 + LISTEN_REOPEN_FIRST_MS);
    CHECK(a.open && l.phase == LISTEN_OPENING);
    /* The slot freed meanwhile: the session opens. */
    a = opened(1000 + LISTEN_REOPEN_FIRST_MS + 900, 1800, 30, 60);
    CHECK(a.join && l.phase == LISTEN_JOINING);
    /* Still busy after every try: said then, once, as what the door answered last. */
    listen_init(&l);
    step(LISTEN_EV_BUTTON, 0);
    int64_t now = 1000;
    for (int again = 0; again < LISTEN_REOPEN_TRIES; again++) {
        a = door_refuses(NOTICE_BUSY, now);
        CHECK(l.phase == LISTEN_OPENING && !a.over && a.notice != NOTICE_BUSY);
        now += again == 0 ? LISTEN_REOPEN_FIRST_MS : LISTEN_REOPEN_EVERY_MS;
        a = step(LISTEN_EV_TICK, now);
        CHECK(a.open);
        now += 300;
    }
    a = door_refuses(NOTICE_BUSY, now);
    CHECK(l.phase == LISTEN_IDLE && a.over && a.notice == NOTICE_BUSY && a.over_notice == NOTICE_BUSY);
    /* The line follows what the door said last: busy, then closing its books, then busy. */
    listen_init(&l);
    step(LISTEN_EV_BUTTON, 0);
    a = door_refuses(NOTICE_BUSY, 1000);
    CHECK(a.notice == NOTICE_WAITING);
    step(LISTEN_EV_TICK, 1000 + LISTEN_REOPEN_FIRST_MS);
    a = door_refuses(NOTICE_FINISHING, 1000 + LISTEN_REOPEN_FIRST_MS + 300);
    CHECK(a.notice == NOTICE_FINISHING && l.phase == LISTEN_OPENING);
    a = step(LISTEN_EV_TICK, 1000 + LISTEN_REOPEN_FIRST_MS + 300 + LISTEN_WAITING_NOTICE_EVERY_MS);
    CHECK(a.notice == NOTICE_FINISHING);
    step(LISTEN_EV_TICK, 1000 + LISTEN_REOPEN_FIRST_MS + 300 + LISTEN_REOPEN_EVERY_MS);
    a = door_refuses(NOTICE_BUSY, 1000 + LISTEN_REOPEN_FIRST_MS + 600 + LISTEN_REOPEN_EVERY_MS);
    CHECK(a.notice == NOTICE_WAITING && l.phase == LISTEN_OPENING);
}

static void a_press_while_waiting_to_ask_again_gives_up(void)
{
    /* Between two calls nothing is in flight: the press ends the attempt at once. */
    listen_init(&l);
    step(LISTEN_EV_BUTTON, 0);
    door_refuses(NOTICE_FINISHING, 1000);
    a = step(LISTEN_EV_BUTTON, 3000);
    CHECK(l.phase == LISTEN_IDLE && a.over && a.notice == NOTICE_LISTENING_OFF);
    CHECK(!a.open && !a.end && !a.leave);
    CHECK(nothing(step(LISTEN_EV_TICK, 1000 + LISTEN_REOPEN_FIRST_MS)));
    /* A knock is a press there too. */
    listen_init(&l);
    step(LISTEN_EV_BUTTON, 0);
    door_refuses(NOTICE_FINISHING, 1000);
    a = step(LISTEN_EV_KNOCK, 3000);
    CHECK(l.phase == LISTEN_IDLE && a.notice == NOTICE_LISTENING_OFF);
    /* While the door is being asked again, a press waits for its answer as any opening's does:
     * a session it opens is ended at once, a refusal ends the attempt without another try. */
    listen_init(&l);
    step(LISTEN_EV_BUTTON, 0);
    door_refuses(NOTICE_FINISHING, 1000);
    step(LISTEN_EV_TICK, 1000 + LISTEN_REOPEN_FIRST_MS);
    CHECK(nothing(step(LISTEN_EV_BUTTON, 1000 + LISTEN_REOPEN_FIRST_MS + 200)));
    a = opened(1000 + LISTEN_REOPEN_FIRST_MS + 900, 1800, 30, 60);
    CHECK(a.end && a.outcome == LIA_OUTCOME_ENDED && !a.join && l.phase == LISTEN_CLOSING);
    listen_init(&l);
    step(LISTEN_EV_BUTTON, 0);
    door_refuses(NOTICE_FINISHING, 1000);
    step(LISTEN_EV_TICK, 1000 + LISTEN_REOPEN_FIRST_MS);
    step(LISTEN_EV_BUTTON, 1000 + LISTEN_REOPEN_FIRST_MS + 200);
    a = door_refuses(NOTICE_FINISHING, 1000 + LISTEN_REOPEN_FIRST_MS + 900);
    CHECK(l.phase == LISTEN_IDLE && a.over && a.notice == NOTICE_LISTENING_OFF && !a.open);
}

static void asking_again_keeps_every_other_rule_of_an_opening(void)
{
    /* The door asked again never answers: the wait of ONE call, counted from that call. */
    listen_init(&l);
    step(LISTEN_EV_BUTTON, 0);
    door_refuses(NOTICE_FINISHING, 1000);
    const int64_t asked = 1000 + LISTEN_REOPEN_FIRST_MS;
    step(LISTEN_EV_TICK, asked);
    a = step(LISTEN_EV_TICK, asked + LISTEN_OPENING_MAX_MS - 1);
    CHECK(l.phase == LISTEN_OPENING && !a.over);
    a = step(LISTEN_EV_TICK, asked + LISTEN_OPENING_MAX_MS);
    CHECK(l.phase == LISTEN_IDLE && a.over && a.notice == NOTICE_UNREACHABLE);
    /* Asked again, the door refuses for another reason: said as it is, at rest. */
    listen_init(&l);
    step(LISTEN_EV_BUTTON, 0);
    door_refuses(NOTICE_FINISHING, 1000);
    step(LISTEN_EV_TICK, asked);
    a = door_refuses(NOTICE_TOO_SOON, asked + 400);
    CHECK(l.phase == LISTEN_IDLE && a.over && a.notice == NOTICE_TOO_SOON);
    /* Asked again, LIA cannot be reached (the network went meanwhile): said as it is too. */
    listen_init(&l);
    step(LISTEN_EV_BUTTON, 0);
    door_refuses(NOTICE_FINISHING, 1000);
    step(LISTEN_EV_TICK, asked);
    a = door_refuses(NOTICE_UNREACHABLE, asked + 400);
    CHECK(l.phase == LISTEN_IDLE && a.over && a.notice == NOTICE_UNREACHABLE && !a.open);
    CHECK(nothing(step(LISTEN_EV_TICK, asked + LISTEN_REOPEN_EVERY_MS)));
}

/* A room that comes once nobody listens any more is left at once: no microphone open, no
 * minute billed, behind a red dot. */
static void a_room_ready_while_at_rest_is_left(void)
{
    listen_init(&l);
    a = step(LISTEN_EV_LINK_READY, 5000);
    CHECK(a.leave && !a.end && !a.dot_changed && a.notice == NOTICE_NONE);
    CHECK(l.phase == LISTEN_IDLE);
    /* Its going changes nothing. */
    CHECK(nothing(link_ended(LISTEN_LINK_LEFT, 5300)));
}

/* Each press that opened ends once, at rest, saying how it ended and how long the voice was
 * there, its closing apart: the status card's « Last session ». */
static void a_knock_opens_as_a_press_does(void)
{
    listen_t pressed;
    listen_init(&pressed);
    const listen_event_t press = {.kind = LISTEN_EV_BUTTON};
    const listen_actions_t by_button = listen_step(&pressed, &press, 500);
    listen_init(&l);
    a = step(LISTEN_EV_KNOCK, 500);
    CHECK(a.open && l.phase == LISTEN_OPENING);
    /* The same opening in every respect: what the screen says, the wait that begins. */
    CHECK(a.notice == by_button.notice && a.notice != NOTICE_NONE);
    CHECK(!a.join && !a.leave && !a.end && !a.dot_changed && !a.over);
    CHECK(l.waiting_since_ms == pressed.waiting_since_ms &&
          l.waiting_said_ms == pressed.waiting_said_ms && !l.end_on_open);
    /* ... and the session it opens goes live like any other, and ends on a press. */
    a = opened(1500, 1800, 30, 60);
    CHECK(a.join && l.phase == LISTEN_JOINING);
    step(LISTEN_EV_LINK_READY, 2500);
    CHECK(l.phase == LISTEN_LIVE);
    CHECK(step(LISTEN_EV_BUTTON, 9000).leave && l.phase == LISTEN_CLOSING);
}

/* What a step did, the listening after it included. */
static bool alike(const listen_actions_t *x, const listen_t *lx, const listen_actions_t *y,
                  const listen_t *ly)
{
    return x->open == y->open && x->join == y->join && x->leave == y->leave &&
           x->end == y->end && x->outcome == y->outcome && x->notice == y->notice &&
           x->dot_changed == y->dot_changed && x->dot_green == y->dot_green &&
           x->over == y->over && lx->phase == ly->phase && lx->end_on_open == ly->end_on_open &&
           lx->outcome == ly->outcome && lx->closing_notice == ly->closing_notice;
}

/* A knock on the screen is a press of BOOT in every phase (the owner, 2026-12-21: « une double
 * tap en écoute active lance la désactivation de l'écoute »): it opens at rest, it ends what is
 * under way, and it does nothing more than the press would. */
static void a_knock_does_what_a_press_does_in_every_phase(void)
{
    const int64_t at[] = {300, 1200, 5000, 10100, 13000};
    for (int phase = 0; phase < 5; phase++) {
        /* The same story up to the phase: opening, joining, live, closing, back at rest. */
        listen_init(&l);
        if (phase >= 0 && phase < 4) {
            step(LISTEN_EV_BUTTON, 0);
        }
        if (phase >= 1 && phase < 4) {
            opened(1000, 1800, 30, 60);
        }
        if (phase >= 2 && phase < 4) {
            step(LISTEN_EV_LINK_READY, 2000);
        }
        if (phase == 3) {
            step(LISTEN_EV_BUTTON, 10000);
        }
        listen_t pressed = l;
        const listen_event_t press = {.kind = LISTEN_EV_BUTTON};
        const listen_actions_t by_press = listen_step(&pressed, &press, at[phase]);
        const listen_actions_t by_knock = step(LISTEN_EV_KNOCK, at[phase]);
        CHECK(alike(&by_knock, &l, &by_press, &pressed));
    }
    /* Under way, a knock ends it: live, then closing. */
    live(1800, 30, 60);
    a = step(LISTEN_EV_KNOCK, 9000);
    CHECK(a.leave && l.phase == LISTEN_CLOSING && l.closing_notice == NOTICE_LISTENING_OFF);
    /* While the door is asked, the session it opens ends at once. */
    listen_init(&l);
    step(LISTEN_EV_KNOCK, 0);
    step(LISTEN_EV_KNOCK, 300);
    CHECK(l.end_on_open);
}

/* An event told with what the network carries: less than the voice asks, or enough. */
static listen_actions_t on_a_network(listen_event_kind_t kind, bool too_weak, int64_t now_ms)
{
    const listen_event_t event = {.kind = kind, .too_weak = too_weak, .expires_in_s = 1800};
    return listen_step(&l, &event, now_ms);
}

/* The owner, 2026-12-26: on a network too weak to listen well, a listening asked for is not
 * launched, and the screen says « Wifi faible ». */
static void on_a_weak_network_nothing_is_launched_and_the_screen_says_so(void)
{
    const listen_event_kind_t how[] = {LISTEN_EV_BUTTON, LISTEN_EV_KNOCK};
    for (size_t i = 0; i < sizeof(how) / sizeof(how[0]); i++) {
        listen_init(&l);
        a = on_a_network(how[i], true, 50000);
        CHECK(a.notice == NOTICE_WIFI_WEAK && l.phase == LISTEN_IDLE);
        CHECK(!a.open && !a.join && !a.leave && !a.end && !a.dot_changed);
        CHECK(!a.over); /* no attempt was made: the card's last session stays the one before */
        CHECK(a.ask_network); /* the person may have come closer: it is asked again now */
        CHECK(nothing(step(LISTEN_EV_TICK, 50100)));
        /* Strong enough again, a press opens as ever. */
        a = on_a_network(how[i], false, 51000);
        CHECK(a.open && a.notice == NOTICE_WAITING && !a.ask_network);
        CHECK(l.phase == LISTEN_OPENING);
    }
}

/* What a network must carry depends on the voice, and which one the account has now, LIA alone
 * knows: pressed again soon, it is asked. */
static void pressed_again_soon_lia_is_asked_which_voice_it_is(void)
{
    const int64_t first = 50000;
    listen_init(&l);
    on_a_network(LISTEN_EV_BUTTON, true, first);
    a = on_a_network(LISTEN_EV_BUTTON, true, first + LISTEN_WEAK_AGAIN_MS - 1);
    CHECK(a.open && a.notice == NOTICE_WAITING && l.phase == LISTEN_OPENING);
    /* A voice this network does carry: a conversation like any other. */
    a = on_a_network(LISTEN_EV_OPENED, false, first + LISTEN_WEAK_AGAIN_MS + 1000);
    CHECK(a.join && l.phase == LISTEN_JOINING);

    /* Later, it is a first press again; and that one counts in its turn. */
    listen_init(&l);
    on_a_network(LISTEN_EV_BUTTON, true, first);
    a = on_a_network(LISTEN_EV_BUTTON, true, first + LISTEN_WEAK_AGAIN_MS);
    CHECK(!a.open && a.notice == NOTICE_WIFI_WEAK && l.phase == LISTEN_IDLE);
    CHECK(on_a_network(LISTEN_EV_BUTTON, true, first + LISTEN_WEAK_AGAIN_MS + 1).open);
}

/* The voice is known once LIA has answered: one the network cannot carry is never joined. */
static void a_voice_the_network_cannot_carry_is_never_joined(void)
{
    listen_init(&l);
    on_a_network(LISTEN_EV_BUTTON, false, 0);
    a = on_a_network(LISTEN_EV_OPENED, true, 1000);
    CHECK(!a.join && !a.leave && !a.dot_changed);
    CHECK(a.end && a.outcome == LIA_OUTCOME_ERROR && l.phase == LISTEN_CLOSING);
    CHECK(a.notice == NOTICE_WIFI_WEAK && a.ask_network); /* at once, whatever LIA takes to end */
    CHECK(!a.over);
    a = step(LISTEN_EV_ENDED, 2000);
    CHECK(l.phase == LISTEN_IDLE && a.over && !a.over_was_live && !a.dot_changed);
    CHECK(a.notice == NOTICE_WIFI_WEAK && a.over_notice == NOTICE_WIFI_WEAK);
    /* LIA never answers the end: at rest all the same, saying the same. */
    listen_init(&l);
    on_a_network(LISTEN_EV_BUTTON, false, 0);
    on_a_network(LISTEN_EV_OPENED, true, 1000);
    a = step(LISTEN_EV_TICK, 1000 + LISTEN_CLOSING_MAX_MS);
    CHECK(l.phase == LISTEN_IDLE && a.over_notice == NOTICE_WIFI_WEAK && !a.end);
}

static void a_press_while_opening_wins_over_the_network(void)
{
    listen_init(&l);
    on_a_network(LISTEN_EV_BUTTON, false, 0);
    on_a_network(LISTEN_EV_BUTTON, true, 500); /* given up: not a first press */
    a = on_a_network(LISTEN_EV_OPENED, true, 1000);
    CHECK(!a.join && a.end && a.outcome == LIA_OUTCOME_ENDED && !a.ask_network);
    a = step(LISTEN_EV_ENDED, 2000);
    CHECK(a.over_notice == NOTICE_LISTENING_OFF);
}

/* A press on a network that says what it carries: `too_weak` by what it said last. */
static listen_actions_t pressed(listen_event_kind_t how, bool too_weak, int64_t now_ms)
{
    const listen_event_t event = {.kind = how, .net_answers = true, .too_weak = too_weak};
    return listen_step(&l, &event, now_ms);
}

/* What it said last may be a minute old: at the press it is asked again, and LIA only after. */
static void at_a_press_the_network_is_asked_before_lia(void)
{
    const listen_event_kind_t how[] = {LISTEN_EV_BUTTON, LISTEN_EV_KNOCK};
    for (size_t i = 0; i < sizeof(how) / sizeof(how[0]); i++) {
        listen_init(&l);
        a = pressed(how[i], false, 50000);
        CHECK(a.ask_network && !a.open && a.notice == NOTICE_WAITING);
        CHECK(l.phase == LISTEN_OPENING);
        CHECK(nothing(step(LISTEN_EV_TICK, 50100)));
        a = on_a_network(LISTEN_EV_NET_TOLD, false, 50200);
        CHECK(a.open && !a.ask_network && !a.over && l.phase == LISTEN_OPENING);
        CHECK(!step(LISTEN_EV_TICK, 50300).open); /* once */
        CHECK(on_a_network(LISTEN_EV_OPENED, false, 52000).join);
    }
}

static void a_network_found_too_weak_at_the_press_launches_nothing(void)
{
    const int64_t told = 53000;
    listen_init(&l);
    pressed(LISTEN_EV_BUTTON, false, 50000);
    a = on_a_network(LISTEN_EV_NET_TOLD, true, told);
    CHECK(a.notice == NOTICE_WIFI_WEAK && l.phase == LISTEN_IDLE);
    CHECK(!a.open && !a.join && !a.leave && !a.end && !a.dot_changed);
    CHECK(!a.over && a.ask_network); /* as when it was known to be before the press */
    /* Pressed again soon: LIA is asked, at once, which voice it is now. */
    a = pressed(LISTEN_EV_BUTTON, true, told + LISTEN_WEAK_AGAIN_MS - 1);
    CHECK(a.open && !a.ask_network && l.phase == LISTEN_OPENING);
    /* Later it is a first press again. */
    listen_init(&l);
    pressed(LISTEN_EV_BUTTON, false, 50000);
    on_a_network(LISTEN_EV_NET_TOLD, true, told);
    a = pressed(LISTEN_EV_BUTTON, true, told + LISTEN_WEAK_AGAIN_MS);
    CHECK(!a.open && a.notice == NOTICE_WIFI_WEAK && l.phase == LISTEN_IDLE);
}

/* An answer that does not come is a doubt, and nobody is refused on a doubt. */
static void a_network_that_does_not_answer_in_time_holds_nothing_back(void)
{
    listen_init(&l);
    pressed(LISTEN_EV_BUTTON, false, 1000);
    CHECK(!step(LISTEN_EV_TICK, 1000 + LISTEN_NETWORK_MAX_MS - 1).open);
    const int64_t asked = 1000 + LISTEN_NETWORK_MAX_MS;
    a = step(LISTEN_EV_TICK, asked);
    CHECK(a.open && !a.over && l.phase == LISTEN_OPENING);
    /* It answers after all: LIA is asked already, and its answer will be judged. */
    CHECK(nothing(on_a_network(LISTEN_EV_NET_TOLD, true, asked + 100)));
    CHECK(l.phase == LISTEN_OPENING);
    /* LIA has all its time, from when it was asked. */
    step(LISTEN_EV_TICK, asked + LISTEN_OPENING_MAX_MS - 1);
    CHECK(l.phase == LISTEN_OPENING);
    a = step(LISTEN_EV_TICK, asked + LISTEN_OPENING_MAX_MS);
    CHECK(l.phase == LISTEN_IDLE && a.notice == NOTICE_UNREACHABLE);
    /* So it has when the network answered. */
    listen_init(&l);
    pressed(LISTEN_EV_BUTTON, false, 1000);
    on_a_network(LISTEN_EV_NET_TOLD, false, 4000);
    step(LISTEN_EV_TICK, 4000 + LISTEN_OPENING_MAX_MS - 1);
    CHECK(l.phase == LISTEN_OPENING);
}

static void a_press_while_the_network_is_asked_gives_up(void)
{
    listen_init(&l);
    pressed(LISTEN_EV_BUTTON, false, 1000);
    a = pressed(LISTEN_EV_BUTTON, false, 1200);
    CHECK(l.phase == LISTEN_IDLE && a.notice == NOTICE_LISTENING_OFF);
    CHECK(!a.open && !a.end && !a.leave && a.over && a.over_notice == NOTICE_LISTENING_OFF);
    CHECK(nothing(on_a_network(LISTEN_EV_NET_TOLD, true, 1300)));
}

/* Once it listens, a press ends it whatever the network carries; and a session given up on that
 * opens after all is ended, whatever it carries. */
static void a_weak_network_never_holds_a_session(void)
{
    live(1800, 30, 60);
    a = on_a_network(LISTEN_EV_BUTTON, true, 10000);
    CHECK(a.leave && l.phase == LISTEN_CLOSING && a.notice == NOTICE_NONE);
    listen_init(&l);
    a = on_a_network(LISTEN_EV_OPENED, true, 0);
    CHECK(a.end && a.outcome == LIA_OUTCOME_ENDED && !a.join && a.notice == NOTICE_NONE);
    CHECK(l.phase == LISTEN_IDLE);
}

static void an_attempt_over_says_how_it_ended_and_how_long_it_listened(void)
{
    /* Live at 2 s, the button at 129 s: 127 s listened, the closing apart. */
    live(1800, 30, 60);
    a = step(LISTEN_EV_BUTTON, 129000);
    CHECK(!a.over);
    a = link_ended(LISTEN_LINK_LEFT, 130000);
    CHECK(!a.over);
    a = step(LISTEN_EV_ENDED, 140000);
    CHECK(a.over && a.over_notice == NOTICE_LISTENING_OFF && a.notice == NOTICE_LISTENING_OFF);
    CHECK(a.over_was_live && a.over_listened_s == 127);
    /* Refused at the door: it never listened. */
    listen_init(&l);
    step(LISTEN_EV_BUTTON, 0);
    const listen_event_t refused = {.kind = LISTEN_EV_REFUSED, .notice = NOTICE_KEY_REFUSED};
    a = listen_step(&l, &refused, 500);
    CHECK(a.over && a.over_notice == NOTICE_KEY_REFUSED && !a.over_was_live);
    CHECK(a.over_listened_s == 0);
    /* The opening never answered: unreachable, never listened. */
    listen_init(&l);
    step(LISTEN_EV_BUTTON, 0);
    a = step(LISTEN_EV_TICK, LISTEN_OPENING_MAX_MS);
    CHECK(a.over && a.over_notice == NOTICE_UNREACHABLE && !a.over_was_live);
    /* The network gone while live: until then. */
    live(0, 0, 60);
    a = step(LISTEN_EV_NET_LOST, 62000);
    CHECK(a.over && a.over_notice == NOTICE_CONNECTION_LOST && a.over_was_live);
    CHECK(a.over_listened_s == 60);
    /* The provider ended it: until the room ended, not until the door's answer. */
    live(0, 0, 60);
    a = link_ended(LISTEN_LINK_AGENT, 32000);
    CHECK(!a.over);
    a = step(LISTEN_EV_ENDED, 45000);
    CHECK(a.over && a.over_notice == NOTICE_LISTENING_OFF && a.over_listened_s == 30);
    /* The door never answered the end: the closing gives up, the time stays the listening's. */
    live(0, 0, 60);
    step(LISTEN_EV_BUTTON, 12000);
    a = step(LISTEN_EV_TICK, 12000 + LISTEN_CLOSING_MAX_MS);
    CHECK(a.over && a.over_notice == NOTICE_LISTENING_OFF && a.over_listened_s == 10);
    /* A press while opening: over once the door answers, never listened. */
    listen_init(&l);
    step(LISTEN_EV_BUTTON, 0);
    step(LISTEN_EV_BUTTON, 100);
    a = opened(1000, 1800, 30, 60);
    CHECK(!a.over);
    a = step(LISTEN_EV_ENDED, 1500);
    CHECK(a.over && a.over_notice == NOTICE_LISTENING_OFF && !a.over_was_live);
    /* At rest, nothing is over again. */
    CHECK(!step(LISTEN_EV_TICK, 2000).over);
    CHECK(!step(LISTEN_EV_ENDED, 2100).over);
}

int main(void)
{
    RUN(no_waiting_phase_lasts_for_ever);
    RUN(a_room_ready_while_at_rest_is_left);
    RUN(a_lookup_never_answered_holds_the_session_only_so_long);
    RUN(a_wait_says_it_is_one);
    RUN(a_door_still_closing_the_last_session_is_asked_again);
    RUN(a_door_is_not_asked_again_for_ever);
    RUN(a_phone_call_is_said_at_once);
    RUN(a_busy_door_is_asked_again_before_the_device_says_so);
    RUN(a_press_while_waiting_to_ask_again_gives_up);
    RUN(asking_again_keeps_every_other_rule_of_an_opening);
    RUN(a_press_opens_and_the_dot_waits_for_the_agent);
    RUN(a_press_while_live_ends_once_the_room_is_gone);
    RUN(five_minutes_of_silence_end_the_session);
    RUN(a_network_that_stalls_asks_to_wait);
    RUN(speech_and_lookups_keep_the_session_open);
    RUN(a_bounded_cap_ends_as_expired);
    RUN(the_spend_ceiling_ends_as_budget_reached);
    RUN(a_rolling_cap_is_extended_before_its_deadline);
    RUN(the_network_lost_closes_locally);
    RUN(a_session_taken_elsewhere_still_ends_at_the_door);
    RUN(a_press_while_opening_ends_the_session_once_opened);
    RUN(a_press_while_joining_leaves);
    RUN(each_refusal_says_why);
    RUN(the_agent_ending_closes_as_provider_closed);
    RUN(a_lost_or_refused_room_closes_as_an_error);
    RUN(a_microphone_that_did_not_start_ends_the_session_and_says_so);
    RUN(a_connection_that_could_not_be_resumed_says_so);
    RUN(a_resumed_connection_keeps_the_time_the_session_went_live);
    RUN(events_out_of_place_change_nothing);
    RUN(on_a_weak_network_nothing_is_launched_and_the_screen_says_so);
    RUN(pressed_again_soon_lia_is_asked_which_voice_it_is);
    RUN(a_voice_the_network_cannot_carry_is_never_joined);
    RUN(a_press_while_opening_wins_over_the_network);
    RUN(at_a_press_the_network_is_asked_before_lia);
    RUN(a_network_found_too_weak_at_the_press_launches_nothing);
    RUN(a_network_that_does_not_answer_in_time_holds_nothing_back);
    RUN(a_press_while_the_network_is_asked_gives_up);
    RUN(a_weak_network_never_holds_a_session);
    RUN(an_attempt_over_says_how_it_ended_and_how_long_it_listened);
    RUN(a_knock_opens_as_a_press_does);
    RUN(a_knock_does_what_a_press_does_in_every_phase);
    return test_summary("test_listening");
}

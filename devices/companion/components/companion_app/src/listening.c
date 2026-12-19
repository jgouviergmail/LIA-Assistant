/* companion_app - the listening's lifecycle (see listening.h). */
#include "companion_app/listening.h"

#include <string.h>

#include "constants.h"

/* A bound waits for the door's and the room's own, never cuts them short. */
_Static_assert(LISTEN_OPENING_MAX_MS > NET_HTTP_TIMEOUT_MS, "an opening is one call");
_Static_assert(LISTEN_JOINING_MAX_MS > VOICE_CONNECT_WAIT_MS + VOICE_AGENT_WAIT_MS,
               "the room gives up by itself first");
_Static_assert(LISTEN_CLOSING_MAX_MS >
                   LIA_RETRY_ATTEMPTS * NET_HTTP_TIMEOUT_MS +
                       LIA_RETRY_WAIT_MS * ((1 << (LIA_RETRY_ATTEMPTS - 1)) - 1),
               "the end's tries come first");
_Static_assert(LISTEN_LOOKUP_MAX_MS > LIA_TOOL_WAIT_MAX_S * 1000LL,
               "a lookup is answered, or given up, by the door first");

void listen_init(listen_t *listening)
{
    memset(listening, 0, sizeof(*listening));
    listening->phase = LISTEN_IDLE;
}

/* The session stops listening now (closing, or the network gone): how long it listened is fixed
 * here, once; the closing that follows is no listening. */
static void stop_listening(listen_t *l, int64_t now)
{
    if (l->was_live && !l->stopped) {
        l->stopped = true;
        l->listened_ms = now > l->live_since_ms ? now - l->live_since_ms : 0;
    }
}

/* The device is at rest again, saying `notice`: the attempt is over, said once with its facts. */
static void at_rest(listen_t *l, listen_actions_t *a, notice_t notice, int64_t now)
{
    stop_listening(l, now);
    a->notice = notice;
    a->over = true;
    a->over_notice = notice;
    a->over_was_live = l->was_live;
    a->over_listened_s = (uint32_t)(l->listened_ms / 1000);
    listen_init(l);
}

/* The room is being left; the end at the door waits for it to be gone. */
static void begin_closing(listen_t *l, listen_actions_t *a, lia_outcome_t outcome,
                          notice_t notice, int64_t now)
{
    if (l->phase == LISTEN_LIVE) {
        a->dot_changed = true;
        a->dot_green = false;
    }
    stop_listening(l, now);
    a->leave = true;
    l->phase = LISTEN_CLOSING;
    l->outcome = outcome;
    l->closing_notice = notice;
    l->waiting_since_ms = now;
}

/* Ends the session at the door, once, even one LIA no longer holds (its answer then says so, and
 * releases the door's client all the same); its answer is waited for from now. */
static void end_at_door(listen_t *l, listen_actions_t *a, int64_t now)
{
    if (!l->end_sent) {
        a->end = true;
        a->outcome = l->outcome;
        l->waiting_since_ms = now;
    }
    l->end_sent = true;
}

/* Whether the current wait outlived its bound. */
static bool waited_too_long(const listen_t *l, int64_t now, int64_t bound_ms)
{
    return now - l->waiting_since_ms >= bound_ms;
}

/* The opening and the room's joining take seconds: the screen says so, again and again until the
 * green dot or a refusal speaks instead. */
static void say_waiting(listen_t *l, listen_actions_t *a, int64_t now, bool now_or_never)
{
    if (now_or_never || now - l->waiting_said_ms >= LISTEN_WAITING_NOTICE_EVERY_MS) {
        a->notice = NOTICE_WAITING;
        l->waiting_said_ms = now;
    }
}

/* The network is gone: everything is let go here, the end at the door tried as it can. */
static void network_lost(listen_t *l, listen_actions_t *a, int64_t now)
{
    if (l->phase == LISTEN_LIVE) {
        a->dot_changed = true;
        a->dot_green = false;
    }
    if (l->phase != LISTEN_CLOSING) {
        a->leave = true;
        l->outcome = LIA_OUTCOME_ERROR;
    }
    end_at_door(l, a, now);
    at_rest(l, a, NOTICE_CONNECTION_LOST, now);
}

static void opened(listen_t *l, listen_actions_t *a, const listen_event_t *event, int64_t now)
{
    if (l->end_on_open) {
        /* Pressed while opening: no room is joined, the session ends at once. */
        l->phase = LISTEN_CLOSING;
        l->outcome = LIA_OUTCOME_ENDED;
        l->closing_notice = NOTICE_LISTENING_OFF;
        end_at_door(l, a, now);
        return;
    }
    a->join = true;
    l->phase = LISTEN_JOINING;
    l->waiting_since_ms = now;
    l->expires_at_ms = event->expires_in_s > 0 ? now + (int64_t)event->expires_in_s * 1000 : 0;
    l->cap_bounded = event->session_max_minutes > 0;
    l->extension_prompt_ms = (int64_t)event->extension_prompt_s * 1000;
    l->last_speech_ms = now;
}

/* At rest, what still comes from a session given up on is let go: a late opening is ended at
 * once, a late room left at once (no microphone open, no minute billed, behind a red dot). */
static void step_idle(listen_t *l, listen_actions_t *a, const listen_event_t *event, int64_t now)
{
    switch (event->kind) {
    case LISTEN_EV_BUTTON:
    case LISTEN_EV_KNOCK: /* at rest only: in every other phase a knock asks nothing */
        l->phase = LISTEN_OPENING;
        l->waiting_since_ms = now;
        a->open = true;
        say_waiting(l, a, now, true);
        break;
    case LISTEN_EV_OPENED:
        a->end = true;
        a->outcome = LIA_OUTCOME_ENDED;
        break;
    case LISTEN_EV_LINK_READY:
        a->leave = true;
        break;
    default:
        break;
    }
}

static void step_opening(listen_t *l, listen_actions_t *a, const listen_event_t *event,
                         int64_t now)
{
    switch (event->kind) {
    case LISTEN_EV_BUTTON:
        l->end_on_open = true;
        break;
    case LISTEN_EV_OPENED:
        opened(l, a, event, now);
        break;
    case LISTEN_EV_REFUSED:
        at_rest(l, a, event->notice, now);
        break;
    case LISTEN_EV_TICK:
        if (waited_too_long(l, now, LISTEN_OPENING_MAX_MS)) {
            /* No session is known here: if it opens after all, it is ended at rest. */
            at_rest(l, a, NOTICE_UNREACHABLE, now);
        } else {
            say_waiting(l, a, now, false);
        }
        break;
    default:
        break;
    }
}

/* The room ended without being asked to: what it means for the session. */
static void room_ended(listen_t *l, listen_actions_t *a, listen_link_end_t link, int64_t now)
{
    lia_outcome_t outcome = LIA_OUTCOME_ERROR;
    notice_t notice = NOTICE_CONNECTION_LOST;
    if (link == LISTEN_LINK_AGENT) {
        outcome = LIA_OUTCOME_PROVIDER_CLOSED;
        notice = NOTICE_LISTENING_OFF;
    } else if (link == LISTEN_LINK_LEFT) {
        outcome = LIA_OUTCOME_ENDED;
        notice = NOTICE_LISTENING_OFF;
    } else if (link == LISTEN_LINK_REFUSED) {
        notice = NOTICE_REFUSED;
    } else if (link == LISTEN_LINK_RESUMPTION_FAILED) {
        outcome = LIA_OUTCOME_RESUMPTION_FAILED; /* the card says it could not be resumed */
    }
    if (l->phase == LISTEN_LIVE) {
        a->dot_changed = true;
        a->dot_green = false;
    }
    stop_listening(l, now);
    l->phase = LISTEN_CLOSING;
    l->outcome = outcome;
    l->closing_notice = notice;
    end_at_door(l, a, now);
}

static void tick_live(listen_t *l, listen_actions_t *a, int64_t now)
{
    /* At the cap the session ends, bounded or rolling: a rolling one not extended in time ends
     * there too, as the page ends it (LIA refuses an extension past the cap, and the voice would
     * go on, billed, with no session at LIA). */
    if (l->expires_at_ms != 0 && now >= l->expires_at_ms) {
        begin_closing(l, a, LIA_OUTCOME_EXPIRED, NOTICE_CAP_REACHED, now);
        return;
    }
    /* A lookup in flight holds the session, as long as the door may take one. */
    const bool held = l->lookups > 0 && now - l->last_lookup_ms < LISTEN_LOOKUP_MAX_MS;
    if (!held && now - l->last_speech_ms >= LISTEN_IDLE_TIMEOUT_MS) {
        begin_closing(l, a, LIA_OUTCOME_IDLE_TIMEOUT, NOTICE_LISTENING_OFF, now);
        return;
    }
    const bool due = l->expires_at_ms != 0 && now >= l->expires_at_ms - l->extension_prompt_ms;
    if (!l->cap_bounded && due && !l->extending && now >= l->extend_retry_at_ms) {
        a->extend = true;
        l->extending = true;
    }
}

static void step_live(listen_t *l, listen_actions_t *a, const listen_event_t *event, int64_t now)
{
    switch (event->kind) {
    case LISTEN_EV_BUTTON:
        begin_closing(l, a, LIA_OUTCOME_ENDED, NOTICE_LISTENING_OFF, now);
        break;
    case LISTEN_EV_LINK_ENDED:
        room_ended(l, a, event->link, now);
        break;
    case LISTEN_EV_LOOKUP_ASKED:
        l->lookups++;
        l->last_lookup_ms = now;
        break;
    case LISTEN_EV_LOOKUP_DONE:
        l->lookups = l->lookups > 0 ? l->lookups - 1 : 0;
        l->last_speech_ms = now;
        break;
    case LISTEN_EV_SPEECH:
        l->last_speech_ms = now;
        break;
    case LISTEN_EV_EXTENDED:
        l->expires_at_ms = event->expires_in_s > 0 ? now + (int64_t)event->expires_in_s * 1000
                                                   : l->expires_at_ms;
        l->extending = false;
        break;
    case LISTEN_EV_EXTEND_FAILED:
        l->extending = false;
        l->extend_retry_at_ms = now + LISTEN_EXTEND_RETRY_MS;
        break;
    case LISTEN_EV_SESSION_GONE:
        /* LIA no longer holds it: still ended at the door, as the page ends it; only an end's
         * answer releases the door's client for the next opening. */
        begin_closing(l, a, LIA_OUTCOME_SUPERSEDED, NOTICE_TAKEN_ELSEWHERE, now);
        break;
    case LISTEN_EV_BUDGET_REACHED:
        /* The ceiling the person set: closed as the page closes it (ADR-300 wave 3). */
        begin_closing(l, a, LIA_OUTCOME_BUDGET_REACHED, NOTICE_BUDGET_REACHED, now);
        break;
    case LISTEN_EV_NET_LOST:
        network_lost(l, a, now);
        break;
    case LISTEN_EV_TICK:
        tick_live(l, a, now);
        break;
    default:
        break;
    }
}

static void step_joining(listen_t *l, listen_actions_t *a, const listen_event_t *event,
                         int64_t now)
{
    switch (event->kind) {
    case LISTEN_EV_LINK_READY:
        l->phase = LISTEN_LIVE;
        l->live_since_ms = now; /* once: a connection resumed later is the same session */
        l->was_live = true;
        l->last_speech_ms = now;
        a->dot_changed = true;
        a->dot_green = true;
        a->notice = NOTICE_LISTENING_ON;
        break;
    case LISTEN_EV_BUTTON:
        begin_closing(l, a, LIA_OUTCOME_ENDED, NOTICE_LISTENING_OFF, now);
        break;
    case LISTEN_EV_LINK_ENDED:
        room_ended(l, a, event->link, now);
        break;
    case LISTEN_EV_SESSION_GONE:
        /* LIA no longer holds it: still ended at the door, as the page ends it; only an end's
         * answer releases the door's client for the next opening. */
        begin_closing(l, a, LIA_OUTCOME_SUPERSEDED, NOTICE_TAKEN_ELSEWHERE, now);
        break;
    case LISTEN_EV_NET_LOST:
        network_lost(l, a, now);
        break;
    case LISTEN_EV_TICK:
        if (waited_too_long(l, now, LISTEN_JOINING_MAX_MS)) {
            begin_closing(l, a, LIA_OUTCOME_ERROR, NOTICE_CONNECTION_LOST, now);
        } else {
            say_waiting(l, a, now, false);
        }
        break;
    default:
        break;
    }
}

static void step_closing(listen_t *l, listen_actions_t *a, const listen_event_t *event,
                         int64_t now)
{
    switch (event->kind) {
    case LISTEN_EV_LINK_ENDED:
        end_at_door(l, a, now);
        break;
    case LISTEN_EV_ENDED:
        at_rest(l, a, l->closing_notice, now);
        break;
    case LISTEN_EV_NET_LOST:
        network_lost(l, a, now);
        break;
    case LISTEN_EV_TICK:
        if (waited_too_long(l, now, LISTEN_CLOSING_MAX_MS)) {
            /* The room or the door never answered: the end is asked (if it was not), and the
             * device rests without waiting for it. */
            end_at_door(l, a, now);
            at_rest(l, a, l->closing_notice, now);
        }
        break;
    default:
        break;
    }
}

listen_actions_t listen_step(listen_t *listening, const listen_event_t *event, int64_t now_ms)
{
    listen_actions_t actions = {.notice = NOTICE_NONE};
    switch (listening->phase) {
    case LISTEN_IDLE:
        step_idle(listening, &actions, event, now_ms);
        break;
    case LISTEN_OPENING:
        step_opening(listening, &actions, event, now_ms);
        break;
    case LISTEN_JOINING:
        step_joining(listening, &actions, event, now_ms);
        break;
    case LISTEN_LIVE:
        step_live(listening, &actions, event, now_ms);
        break;
    case LISTEN_CLOSING:
        step_closing(listening, &actions, event, now_ms);
        break;
    }
    return actions;
}

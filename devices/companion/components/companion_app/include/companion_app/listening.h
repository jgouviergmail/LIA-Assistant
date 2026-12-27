/*
 * companion_app - the listening's lifecycle (spec § 6.4). The BOOT button, or a knock on the
 * screen (a press in every respect), opens a Live direct session on LIA's door, the agent's room is
 * joined, and the green dot shows once the agent is there; the session ends on the button or a
 * knock, after
 * 5 minutes without speech and without a lookup in flight, at its cap, when the agent or the room
 * ends it, when the network is lost, or when it was taken over elsewhere. A rolling cap is
 * extended in silence before its deadline; not extended in time, it ends there like a bounded
 * one, as the page ends it.
 *
 * On a network too weak for the voice nothing is launched, and the screen says so: at the press,
 * by what the last voice asked, the network asked again first what it carries; once LIA has said
 * which voice it is, by its own. Pressed again soon, LIA is asked all the same: the person may
 * have chosen another voice there.
 *
 * Pure code with an injected clock (milliseconds): an event in, the actions out; the port runs
 * them (the door, the link, the screen) and reports what follows as events. Closing waits for the
 * room to be gone before ending at the door, so that the last exchange reaches LIA first.
 *
 * No wait lasts for ever (LISTEN_*_MAX_MS, beyond the door's and the room's own bounds): an
 * answer lost leaves the device at rest, never stuck. What a session given up on still sends is
 * let go at rest: a late opening is ended, a late room left.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "lia_client/door.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    LISTEN_IDLE = 0, /**< Red dot. */
    LISTEN_OPENING,  /**< The door asked for a session. */
    LISTEN_JOINING,  /**< The agent's room being joined. */
    LISTEN_LIVE,     /**< The agent is there: green dot. */
    LISTEN_CLOSING,  /**< The room leaving, then the session ending at the door. */
} listen_phase_t;

/** The short lines the screen shows (resources/texts.json). */
typedef enum {
    NOTICE_NONE = 0,
    NOTICE_LISTENING_ON,
    NOTICE_LISTENING_OFF,
    NOTICE_CAP_REACHED,     /**< The session's bounded cap. */
    NOTICE_CONNECTION_LOST, /**< The network or the room was lost. */
    NOTICE_TAKEN_ELSEWHERE, /**< The session was taken over elsewhere. */
    NOTICE_UNREACHABLE,     /**< LIA could not be reached. */
    NOTICE_KEY_REFUSED,     /**< The device's key, or its access, was refused. */
    NOTICE_NOT_CONNECTED,   /**< No voice provider connected in LIA. */
    NOTICE_BUSY,            /**< Another conversation is under way. */
    NOTICE_TOO_SOON,        /**< Too many tries: later. */
    NOTICE_AGENT_UNSET,     /**< The voice agent is not ready on the provider's side. */
    NOTICE_MODEL_UNSUPPORTED, /**< The account's Live model speaks no wire this device does. */
    NOTICE_BUDGET_REACHED,  /**< A spend ceiling: the account's, or the instance's day. */
    NOTICE_REFUSED,         /**< Any other refusal. */
    NOTICE_WAITING,         /**< The session opens, the room is joined: « Patiente un peu… ». */
    NOTICE_FINISHING,       /**< LIA still closes the last session's books: the door is asked
                                 again by itself. */
    NOTICE_VOICE_UNAVAILABLE, /**< The device's own microphone did not start: the session is
                                 ended. Added last, as every new one is: a notice's number is
                                 kept across restarts (last_session.h). */
    NOTICE_ON_THE_PHONE,    /**< LIA is on a phone call of the account's: nothing opens until it
                                 ends. */
    NOTICE_WIFI_WEAK,       /**< The network carries less than the voice asks: nothing opens. */
    NOTICE_COUNT,           /**< How many there are, not one. */
} notice_t;

typedef enum {
    LISTEN_EV_BUTTON = 0,
    LISTEN_EV_KNOCK,         /**< A knock on the screen (inputs/knock.h): a press of BOOT, in
                                  every phase (the owner, 2026-12-21). */
    LISTEN_EV_OPENED,        /**< The door answered a session (the cap's fields). */
    LISTEN_EV_REFUSED,       /**< The door refused, or could not be reached (`notice`). */
    LISTEN_EV_LINK_READY,    /**< The agent is in the room. */
    LISTEN_EV_LINK_ENDED,    /**< The room is gone (`link`). */
    LISTEN_EV_LINK_STALLED,  /**< The network takes nothing of what the person says, for now. */
    LISTEN_EV_LOOKUP_ASKED,  /**< The agent asked a lookup. */
    LISTEN_EV_LOOKUP_DONE,   /**< A lookup was answered. */
    LISTEN_EV_SPEECH,        /**< Someone spoke. */
    LISTEN_EV_EXTENDED,      /**< The door moved the cap (`expires_in_s`). */
    LISTEN_EV_EXTEND_FAILED, /**< The door did not extend. */
    LISTEN_EV_SESSION_GONE,  /**< A door call answered that the session is gone. */
    LISTEN_EV_NET_LOST,      /**< The network was lost. */
    LISTEN_EV_ENDED,         /**< The door's end answered, or gave up. */
    LISTEN_EV_BUDGET_REACHED, /**< The meter reached the person's ceiling for a session. */
    LISTEN_EV_NET_TOLD,      /**< The network, asked at the press, said what it carries. */
    LISTEN_EV_TICK,
} listen_event_kind_t;

/** How the room ended, in the listening's words. */
typedef enum {
    LISTEN_LINK_LEFT = 0,  /**< The device left. */
    LISTEN_LINK_AGENT,     /**< The agent ended the session, or left. */
    LISTEN_LINK_LOST,      /**< The room failed, or no agent came. */
    LISTEN_LINK_REFUSED,   /**< The credential was not one the device can join. */
    LISTEN_LINK_RESUMPTION_FAILED, /**< Lost, and every resumption failed. */
    LISTEN_LINK_NO_MICROPHONE, /**< The device's own microphone did not start. */
} listen_link_end_t;

typedef struct {
    listen_event_kind_t kind;
    uint32_t expires_in_s;        /**< OPENED, EXTENDED: 0 when the session has no cap. */
    uint32_t session_max_minutes; /**< OPENED: 0 when the cap rolls (extended in silence). */
    uint32_t extension_prompt_s;  /**< OPENED: how long before the cap it is extended. */
    notice_t notice;              /**< REFUSED. */
    listen_link_end_t link;       /**< LINK_ENDED. */
    bool net_answers;             /**< BUTTON, KNOCK: the network says what it carries when it is
                                       asked: it is worth asking first. */
    bool too_weak;                /**< BUTTON, KNOCK, NET_TOLD: the network carries less than the
                                       last voice asked; OPENED: less than this session's asks. */
} listen_event_t;

/** What to do; several at once. */
typedef struct {
    bool open;          /**< Ask the door for a session. */
    bool join;          /**< Join the room with the session's credential. */
    bool leave;         /**< Hang up and leave the room. */
    bool extend;        /**< Ask the door for more time. */
    bool end;           /**< End the session at the door, with `outcome`. */
    lia_outcome_t outcome;
    bool ask_network;   /**< Have the network asked again, now, what it carries. */
    bool dot_changed;   /**< The dot turns `dot_green`, or red. */
    bool dot_green;
    notice_t notice;
    /** The attempt is over, the listening at rest again (once per press that opened, refused or
     *  not): how it ended (`over_notice`) and, when the voice came (`over_was_live`), how long it
     *  listened, its closing apart (`over_listened_s`). The status card's « Last session ». */
    bool over;
    notice_t over_notice;
    bool over_was_live;
    uint32_t over_listened_s;
} listen_actions_t;

typedef struct {
    listen_phase_t phase;
    bool asks_network;         /**< Opening, before LIA is asked: the network is, what it
                                    carries now. */
    bool end_on_open;          /**< The button while opening: end once the opening answers. */
    bool asks_again;           /**< Opening, between two calls: the door refused for a while
                                    (`refusal`), it is asked again at `reopen_at_ms`. */
    int64_t reopen_at_ms;
    int reopens;               /**< How many times this attempt asked the door again. */
    notice_t refusal;          /**< What the door answered last, of the two a wait may lift:
                                    NOTICE_FINISHING or NOTICE_BUSY. */
    bool end_sent;             /**< The door was asked to end the session: never twice. */
    int lookups;               /**< In flight. */
    int64_t last_lookup_ms;    /**< When the latest was asked: it holds the session so long. */
    int64_t live_since_ms;     /**< When the voice first came: the time awake counts from it. */
    bool was_live;             /**< The voice came (live_since_ms may be 0 on a test's clock). */
    bool stopped;              /**< It stopped listening: closing, or the network gone. */
    int64_t listened_ms;       /**< From the voice's coming to the stop. */
    int64_t last_speech_ms;
    int64_t expires_at_ms;     /**< 0: no cap. */
    bool cap_bounded;
    int64_t extension_prompt_ms;
    bool extending;
    int64_t extend_retry_at_ms;
    lia_outcome_t outcome;     /**< Why it is closing. */
    notice_t closing_notice;   /**< Shown once the session is over. */
    int64_t waiting_since_ms;  /**< When the current wait began (opening, room, end). */
    int64_t waiting_said_ms;   /**< When « Patiente un peu… » was last said. */
    int64_t weak_until_ms;     /**< At rest: until then, a press asks LIA on a weak network too. */
} listen_t;

void listen_init(listen_t *listening);

/** @brief One event at `now_ms`: the actions it calls for. */
listen_actions_t listen_step(listen_t *listening, const listen_event_t *event, int64_t now_ms);

#ifdef __cplusplus
}
#endif

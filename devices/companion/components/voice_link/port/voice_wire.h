/*
 * voice_link - what a wire is to the link, inside the component (design 2026-12-17, F2).
 *
 * A wire is how one provider's session is joined, spoken to and left: a LiveKit room (Fish
 * Audio's agents) or a WebSocket (the others). The link's core owns the task, the queue, the
 * media, the half-duplex gate and the application's callbacks; a wire owns its connection and
 * its protocol, runs on the link's task alone, and tells the core what happened through the
 * voice_core_* functions below. Its SDK's or socket's callbacks, on other tasks, only copy and
 * post (voice_core_post).
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>

#include "constants.h"
#include "esp_err.h"
#include "voice_link/transcript.h"
#include "voice_link/turn_gate.h"
#include "voice_link/voice_link.h"
#include "voice_link/voice_media.h"

typedef struct voice_wire voice_wire_t;

/** A message for the link's task: a public call's, or a wire's (from VOICE_MSG_WIRE on). */
typedef struct {
    int kind;
    int value;
    char *text; /* PSRAM, owned by the message: freed by whoever takes it */
    size_t len;
    char id[VOICE_STREAM_ID_MAX];
    const voice_wire_t *wire; /* a wire's message: its wire, which alone reads it */
} voice_msg_t;

enum {
    VOICE_MSG_JOIN = 0,    /* value: the wire's index; text: the credential, '\0', the setup */
    VOICE_MSG_LEAVE,       /* wakes the task: the flag is the request */
    VOICE_MSG_INTERRUPT,   /* likewise */
    VOICE_MSG_TOOL_RESULT, /* text: the call's id, '\0', LIA's text */
    VOICE_MSG_REJOIN,      /* text: a fresh credential */
    VOICE_MSG_WIRE,        /* the first of a wire's own kinds */
};

struct voice_wire {
    const char *name; /* LIA's name of the wire (LiveProvider.wires) */
    /* Once, when the link is made (its media made): what the wire needs for its whole life. */
    esp_err_t (*init)(const voice_media_t *media);
    /* Join with LIA's credential and the provider's setup (raw JSON, `setup_len` 0: none).
     * false: nothing was opened (the core then ends the session as refused). */
    bool (*join)(const char *credential, size_t credential_len, const char *setup,
                 size_t setup_len);
    /* Reconnect the session with a fresh credential (it asked one: voice_core_reconnect);
     * NULL for a wire that never does. */
    void (*rejoin)(const char *credential, size_t credential_len);
    /* Whether a connection exists or is being made. */
    bool (*connected)(void);
    /* Say goodbye when the provider can hear it, then close: the core's books follow. */
    void (*leave)(voice_link_end_t why);
    /* One of the wire's own messages (from VOICE_MSG_WIRE). */
    void (*handle)(voice_msg_t *msg);
    /* Answer the provider's lookup `call_id` with LIA's text. */
    void (*tool_result)(const char *call_id, const char *text);
    /* Tell the provider the person cut it short; false when it could not be told. */
    bool (*interrupt)(void);
    /* What the protocol asks with time (each VOICE_LINK_TICK_MS at least). */
    void (*tick)(void);
};

/* --- What the core offers its wires ------------------------------------------------------ */

/** Post a message to the link's task, from any task; dropped (and its text freed) when full. */
void voice_core_post(voice_msg_t *msg);

/** Offer the link's task a message carrying a copy of `bytes`, from any task; false: no room for
 *  it yet, or no memory, and it is still the caller's to offer again (VOICE_LINK_QUEUE_KEPT). */
bool voice_core_offer(const voice_msg_t *msg, const void *bytes, size_t len);

/** The bytes the messages given to the link's task hold that it has not read yet, the one it
 *  reads included: a wire counts them before it offers more than what they lead to can take. */
size_t voice_core_unread(void);

/** `bytes` copied in PSRAM, terminated; NULL when there is no room. */
char *voice_core_copy(const void *bytes, size_t len);

/** The link's state changes (told to the application). */
void voice_core_state(voice_link_state_t state);
voice_link_state_t voice_core_state_now(void);

/** The wire's session is over and its connection gone: the core closes its books (silence, the
 *  state, the flags) and tells the application why. `how`: in words, for the log and LIA's books
 *  ("" when `why` says it all), never a credential. Called once per join, last. */
void voice_core_ended(voice_link_end_t why, const char *how);

/** The provider asks a lookup; one of the conversation's turns; words heard either side. */
void voice_core_tool_call(const voice_tool_call_t *call);
void voice_core_tool_activity(bool started);
void voice_core_agent_error(bool provider, bool recovered);
void voice_core_turn(const transcript_turn_t *turn);
void voice_core_words(size_t len);

/** The provider's own id of the conversation, when the wire names one (the end hands it to LIA,
 *  for the vendor's bill and its records). */
void voice_core_conversation(const char *id);

/** The provider closes the connection soon and the session can be resumed: the application asks
 *  LIA a fresh credential, which comes back through the wire's rejoin. */
void voice_core_reconnect(void);

/** What the provider reports it counted: for the person's meter. */
void voice_core_usage(const voice_usage_t *usage);

/** The half-duplex gate the media read (turn_gate.h). */
turn_gate_t *voice_core_gate(void);

/* --- The wires ------------------------------------------------------------------------------ */

/** Fish Audio's agents, in their LiveKit room (wire_fish_agent.c). */
extern const voice_wire_t VOICE_WIRE_FISH_AGENT;

/** Fish Audio's Realtime API, the Gemini Live API and ElevenLabs' agents, over a WebSocket
 *  (wire_ws.c). */
extern const voice_wire_t VOICE_WIRE_FISH_REALTIME;
extern const voice_wire_t VOICE_WIRE_GEMINI;
extern const voice_wire_t VOICE_WIRE_ELEVENLABS;

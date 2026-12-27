/*
 * voice_link - the person's Live direct session with the provider, on the wire LIA opened it on
 * (design 2026-12-17): the microphone sent, the voice played (both made once by voice_media), the
 * provider's messages read and the device's sent, the conversation's turns rebuilt.
 *
 * A wire is one provider's way of being joined: Fish Audio's agents in their LiveKit room for
 * now. The link's core owns the task, the media and the half-duplex gate whatever the wire.
 *
 * Half duplex (turn_gate.h): the microphone sends silence while the voice is heard; the person
 * takes the turn by touching the screen (voice_link_interrupt). The full-duplex trial
 * (voice_capture.h) leaves the microphone open on the LiveKit wire, on a board that can: the
 * touch still cuts the voice short.
 *
 * One task owns the session: the SDK's and the sockets' callbacks only copy and post to it, and
 * everything the device says to the provider leaves from it. The callbacks below run on that
 * task and keep short (they post). The door to LIA is not this component's: the application
 * forwards the provider's lookups to LIA and the answers back (voice_link_tool_result), and
 * keeps the turns.
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>

#include "esp_err.h"
#include "voice_link/transcript.h"
#include "voice_link/voice_usage.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    VOICE_LINK_IDLE = 0,
    VOICE_LINK_JOINING,   /**< The provider's session is being joined. */
    VOICE_LINK_CONNECTED, /**< Joined, the voice not there yet. */
    VOICE_LINK_READY,     /**< The voice is there: the person may speak. */
} voice_link_state_t;

typedef enum {
    VOICE_LINK_END_LEFT = 0,        /**< The device left (voice_link_leave). */
    VOICE_LINK_END_AGENT,           /**< The provider ended the session. */
    VOICE_LINK_END_AGENT_GONE,      /**< The voice left without a word. */
    VOICE_LINK_END_CONNECTION_LOST, /**< The connection failed, or no voice within the wait. */
    VOICE_LINK_END_REFUSED,         /**< A wire or a credential this device cannot join. */
    VOICE_LINK_END_RESUMPTION_FAILED, /**< The connection was lost, and could not be resumed. */
    VOICE_LINK_END_NO_MICROPHONE,   /**< The device's own microphone did not start: a session
                                         that hears nobody is ended, never left open. */
} voice_link_end_t;

/** What a session is joined with: the door's answer, copied by voice_link_join. */
typedef struct {
    const char *wire;       /**< LIA's name of the wire (the door's `wire`). */
    const char *credential; /**< The provider's credential, whole. */
    const char *setup;      /**< The provider's setup, raw JSON; NULL: none. */
    size_t setup_len;
} voice_join_t;

/** A lookup the provider asks, whatever its wire. Valid during the callback. */
typedef struct {
    const char *call_id;   /**< To answer it with (voice_link_tool_result). */
    const char *name;      /**< The tool's name. */
    const char *args_json; /**< Its arguments: a JSON object, or "" for none. */
} voice_tool_call_t;

typedef struct {
    void (*on_state)(void *ctx, voice_link_state_t state);
    /** The session is over and the connection gone. */
    void (*on_ended)(void *ctx, voice_link_end_t why);
    /** The provider asks a lookup: the application asks LIA, then voice_link_tool_result. */
    void (*on_tool_call)(void *ctx, const voice_tool_call_t *call);
    /** A tool began (true) or ended, whoever runs it: the eyes may show it. */
    void (*on_tool_activity)(void *ctx, bool started);
    /** A stage of the provider failed; neither value means the session ended. */
    void (*on_agent_error)(void *ctx, bool provider, bool recovered);
    /** One exchange of the conversation, for LIA to keep. */
    void (*on_turn)(void *ctx, const transcript_turn_t *turn);
    /** Words were transcribed, the person's or the voice's: someone speaks (at most once every
     *  VOICE_WORDS_EVERY_MS). A level is not speech: a room's noise has no words. */
    void (*on_words)(void *ctx);
    /** The provider closes the connection soon and the session can be resumed: the application
     *  asks LIA a fresh credential and hands it to voice_link_rejoin. */
    void (*on_reconnect)(void *ctx);
    /** What the provider reports it counted (a token-billed model): the person's meter. */
    void (*on_usage)(void *ctx, const voice_usage_t *usage);
    void *ctx;
} voice_link_callbacks_t;

/**
 * @brief Make the media once (capture, renderer, the SDK's threads placed), each wire's own,
 *        and start the task.
 *
 * @return ESP_ERR_INVALID_STATE when called twice; ESP_ERR_NOT_FOUND without a codec;
 *         ESP_ERR_NO_MEM; ESP_FAIL when the SDK or a medium refuses.
 */
esp_err_t voice_link_init(const voice_link_callbacks_t *callbacks);

/** @brief The wires this voice link speaks, by LIA's names, in its order of preference: what an
 *  opening declares (a static list; valid before voice_link_init). */
const char *const *voice_link_wires(size_t *count);

/**
 * @brief Join the provider's session on `join->wire` (the door's answer, copied).
 *
 * @return false when a session is under way or it cannot be held; a wire this link does not
 *         speak, or a credential it cannot read, is answered by on_ended(VOICE_LINK_END_REFUSED).
 */
bool voice_link_join(const voice_join_t *join);

/**
 * @brief Reconnect the session the link asked a credential for (on_reconnect), with LIA's fresh
 *        one (copied). false when no session is under way or it cannot be held.
 */
bool voice_link_rejoin(const char *credential);

/**
 * @brief Hang up and leave; on_ended follows. Never lost once accepted: it is done within a tick
 *        even when the link's queue is full. false when no session is under way.
 */
bool voice_link_leave(void);

/**
 * @brief The person cut the voice short (a touch): when it is heard, the provider is told, what
 *        is left of its answer plays as silence and the microphone opens. From any task; acted
 *        within a tick, likewise never lost. false when no session.
 */
bool voice_link_interrupt(void);

/**
 * @brief Whether the echo canceller is at work now: the microphone is left open (the full-duplex
 *        trial, VOICE_FULL_DUPLEX_TRIAL, on a board that can) and the speaker sounds the
 *        agent's voice, its tail included (the capture's own reading of the gate): false in
 *        half duplex, and with no session.
 *        The canceller takes close to half of the face's core then, and only then: whoever
 *        makes room for it asks this. From any task.
 */
bool voice_link_cancelling(void);

/** @brief Whether the network takes nothing of what is said, for now (VOICE_WS_SLOW_MS): the
 *  session goes on, and ends by itself if it lasts. On a WebSocket wire; from any task. */
bool voice_link_stalled(void);

/**
 * @brief Answer the provider's lookup `call_id` with LIA's text, in its protocol's words.
 *
 * @return false when no session is under way or it cannot be held.
 */
bool voice_link_tool_result(const char *call_id, const char *text);

/** @brief The provider's own id of the session's conversation, "" when its wire names none:
 *  what the end hands LIA (for the vendor's bill). From any task. */
void voice_link_conversation_id(char *out, size_t out_size);

/** @brief How the last session ended, in words ("close 1008: quota exceeded", "network
 *  stalled"), "" when its on_ended said it all: for LIA's books and the log, never a screen. */
void voice_link_how_it_ended(char *out, size_t out_size);

/** @brief The person's volume, 0 to 100 % (0 mutes); kept for the next sessions. */
void voice_link_set_volume(int percent);

/** @brief What the microphone sends and what the speaker plays, in dBFS (-96: silence; the
 *  speaker's is silence too once no frame was played for VOICE_LEVEL_FRESH_MS, and while a cut
 *  answer plays as silence). */
float voice_link_mic_level_dbfs(void);
float voice_link_voice_level_dbfs(void);

#ifdef __cplusplus
}
#endif

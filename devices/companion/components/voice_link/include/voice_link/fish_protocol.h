/*
 * voice_link - the voice agent's words: Fish Audio Agents over LiveKit, the protocol of
 * @fishaudio/agent-protocol 1.1.0 (what LIA's browser speaks). Pure functions, run unchanged in
 * the host tests: the session token LIA hands over, the agent's messages (topic "agent-event"),
 * the device's (topic "client-event").
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "constants.h"

#ifdef __cplusplus
extern "C" {
#endif

#define FISH_TOPIC_AGENT "agent-event"
#define FISH_TOPIC_CLIENT "client-event"
#define FISH_TOPIC_TRANSCRIPTION "lk.transcription"

typedef enum {
    FISH_READ_OK = 0,
    FISH_READ_MALFORMED,   /**< Not the protocol's: no JSON, a field missing or of another kind. */
    FISH_READ_TOO_LONG,    /**< A value longer than the device keeps. */
    FISH_READ_UNSUPPORTED, /**< Well formed, but not what this device can join. */
} fish_read_t;

/** How to join the agent's room: LIA's credential for a Fish Audio session. */
typedef struct {
    char session_id[FISH_SESSION_ID_MAX];
    char url[FISH_URL_MAX];
    char token[LIA_CREDENTIAL_MAX];
} fish_token_t;

/**
 * @brief Read the session token LIA handed over (the credential of the door's answer).
 *
 * @return FISH_READ_UNSUPPORTED for another transport than LiveKit, or a room not reached over
 *         TLS (wss://: the token travels in the opening request).
 */
fish_read_t fish_read_token(const char *credential, size_t len, fish_token_t *out);

typedef enum {
    FISH_EVENT_IGNORED = 0,   /**< Nothing for the device: a type it does not act on, or a
                                   message the protocol says to ignore whole. */
    FISH_EVENT_TOOL_CALL,     /**< The agent asks the device for a lookup. */
    FISH_EVENT_TOOL_STARTED,  /**< A tool began, whoever runs it. */
    FISH_EVENT_TOOL_ENDED,    /**< A tool ended (tool_ok: completed, or failed). */
    FISH_EVENT_SESSION_ENDED, /**< The runtime ended the session (end_reason). */
    FISH_EVENT_ERROR,         /**< A stage failed; neither value means the session ended. */
} fish_event_kind_t;

typedef enum {
    FISH_END_USER_HANGUP = 0,
    FISH_END_AGENT_HANGUP,
    FISH_END_CONVERSATION_TIMEOUT,
    FISH_END_ESCALATED,
    FISH_END_LLM_ENDPOINT_FAILURE,
    FISH_END_INTERNAL_ERROR,
} fish_end_reason_t;

typedef struct {
    fish_event_kind_t kind;
    char call_id[LIA_CALL_ID_MAX + 1]; /**< Tool events; read first, so that a call too long to
                                            forward can still be answered. */
    char tool_name[LIA_TOOL_NAME_MAX + 1]; /**< As long as the door takes one (door_queue.h). */
    char params[LIA_TOOL_ARGS_MAX];    /**< Tool call: its arguments, the JSON object received. */
    bool expects_response;
    uint32_t timeout_ms;               /**< Tool call: the agent's wait; 0 when not said. */
    bool tool_ok;
    fish_end_reason_t end_reason;
    bool provider_error;               /**< Error: the provider's (true) or the runtime's. */
    bool recovered;                    /**< Error: the runtime answers the turn by itself. */
} fish_event_t;

/**
 * @brief Read one message of the agent (topic "agent-event").
 *
 * An unknown type, and an end whose reason is unknown (the protocol: "ignore the whole
 * message"), read as FISH_EVENT_IGNORED.
 *
 * @return FISH_READ_TOO_LONG for a tool call whose name or arguments do not fit: its call_id
 *         is then filled when it fits, for the device to answer with an error.
 */
fish_read_t fish_read_event(const char *payload, size_t len, fish_event_t *out);

/* --- What the device says (topic "client-event") ------------------------------------------ */

#define FISH_USER_ACTIVITY "{\"type\":\"user.activity\"}"
#define FISH_USER_INTERRUPT "{\"type\":\"user.interrupt\"}"
#define FISH_USER_HANGUP "{\"type\":\"user.hangup\"}"

/** @brief The device is ready to play the agent's voice, since `at_ms` (epoch milliseconds). */
bool fish_write_audio_ready(char *out, size_t max, int64_t at_ms);

/**
 * @brief A lookup's text for the agent. Over FISH_RESULT_MAX_BYTES (the whole message), or over
 *        `max`, the message is replaced by the vendor client's own short error, which asks the
 *        model for a summary.
 *
 * @return false when even that does not fit `max` (the text is then emptied).
 */
bool fish_write_tool_result(char *out, size_t max, const char *call_id, const char *text);

/** @brief A lookup the device cannot run: the error the agent reads (technical English). */
bool fish_write_tool_error(char *out, size_t max, const char *call_id, const char *reason);

#ifdef __cplusplus
}
#endif

/*
 * lia_client - the Live door's words (spec 2026-12-15 § 5.2, ADR-424): the bodies the device sends
 * and the answers it reads, each bounded and validated, and two rules the device keeps: when a
 * lookup stops waiting for LIA, and what may be written in a path. Portable C: it runs unchanged
 * in the host tests; the requests themselves are lia_client.c's (ESP-IDF).
 *
 * A body is built only when it fits and the door would take it: a value the door refuses (a
 * provider's conversation id it would not match, a tool name too long) is left out or refused
 * here, never sent to fail there.
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "constants.h"

#ifdef __cplusplus
extern "C" {
#endif

/** How a tariff counts (LIA's pricing units). */
typedef enum {
    LIA_PRICE_PER_1M_TOKENS = 0, /**< By the million tokens, by modality. */
    LIA_PRICE_PER_AUDIO_MINUTE,  /**< By the minute of the session: one rate, `input`. */
    LIA_PRICE_PER_AUDIO_HOUR,    /**< By the hour, likewise. */
} lia_price_unit_t;

/** The model's tariff as LIA declares it, in USD per unit: what the person's meter prices the
 *  provider's own usage with (indicative, kept on the device, recorded nowhere). */
typedef struct {
    lia_price_unit_t unit;
    double input;  /**< Text input; a duration-billed model's one rate. */
    double output; /**< Text output (and thinking). */
    bool has_audio_input;
    double audio_input;
    bool has_audio_output;
    double audio_output;
    bool has_cached_input; /**< What an input token read from the provider's cache costs. */
    double cached_input;
    double usd_eur; /**< The rate LIA converts with (above 0). */
} lia_rates_t;

/** What LIA answers to an opening: the session, and how to join the provider's. */
typedef struct {
    char session_id[LIA_SESSION_ID_MAX + 1];
    char provider[LIA_WORD_MAX];
    char wire[LIA_WORD_MAX];               /**< The wire to join on: one the device declared (a
                                                server of before: Fish Audio's agent). */
    char connection[LIA_WORD_MAX];         /**< "token": the device joins with the credential. */
    char audio_transport[LIA_WORD_MAX];    /**< "webrtc" or "websocket". */
    char credential[LIA_CREDENTIAL_MAX];   /**< The provider's, whole: the voice link reads it. */
    const char *setup;                     /**< The provider's setup, raw JSON inside the answer:
                                                valid while the answer is (the callback). */
    size_t setup_len;
    bool has_rates;                        /**< false: billed by the vendor, or unreadable. */
    lia_rates_t rates;
    bool has_budget;                       /**< The person's spend ceiling for a session. */
    double budget_eur;
    uint32_t connect_within_s;             /**< Joined within this, or the credential is spent. */
    uint32_t expires_in_s;                 /**< Before the session's cap. */
    uint32_t session_max_minutes;          /**< 0: no cap. */
    uint32_t extension_minutes;            /**< What one extension adds. */
    uint32_t extension_prompt_s;           /**< Offered this long before the cap. */
    uint32_t turn_text_max_chars;          /**< What LIA keeps of a turn, per role. */
    uint32_t tool_wait_s;                  /**< How long the agent waits for a lookup. */
    char lookup_failed_line[LIA_LINE_MAX]; /**< Said when a lookup cannot reach LIA. */
} lia_session_t;

/** What LIA answers to a lookup. */
typedef struct {
    char text[LIA_TOOL_TEXT_MAX]; /**< What the voice reads back. */
    bool ok;                      /**< False: refused or failed (the text says so). */
    bool has_activity;
    char family[LIA_WORD_MAX];    /**< The kind of work: reading, exploring, calculating… */
    char outcome[LIA_WORD_MAX];   /**< How it ended; "" when LIA does not know. */
} lia_tool_answer_t;

/** What LIA answers to an extension. */
typedef struct {
    uint32_t expires_in_s;
    bool has_credential; /**< A wire that needs a fresh credential to go on (not Fish Audio). */
    char credential[LIA_CREDENTIAL_MAX];
    uint32_t connect_within_s;
} lia_extend_answer_t;

/** A fresh credential for the session's own setup: a reconnection's. */
typedef struct {
    char credential[LIA_CREDENTIAL_MAX];
    uint32_t connect_within_s;
} lia_credential_t;

/** The vendor's own bill of a session it bills itself, read on the person's key: shown once,
 *  kept nowhere. A figure the device cannot read is left out. */
typedef struct {
    bool has_cost_usd;
    double cost_usd;
    bool has_credits;
    int64_t credits;
} lia_vendor_bill_t;

/** What LIA answers to an end. */
typedef struct {
    char relay[LIA_WORD_MAX]; /**< What becomes of the words; "" when nothing. */
    uint32_t duration_s;      /**< The time the session spent awake. */
    bool has_bill;            /**< A bill with at least one figure the device reads. */
    lia_vendor_bill_t bill;
} lia_end_answer_t;

typedef enum {
    DOOR_READ_OK = 0,
    DOOR_READ_MALFORMED, /**< Not the door's answer: no JSON, a field missing or of another kind. */
    DOOR_READ_TOO_LONG,  /**< A value longer than the device keeps. */
} door_read_t;

/** Why a session ended, in LIA's words (the voice sessions' outcomes a device can see). */
typedef enum {
    LIA_OUTCOME_ENDED = 0,       /**< The person ended it. */
    LIA_OUTCOME_IDLE_TIMEOUT,    /**< Nobody spoke for the listening's while. */
    LIA_OUTCOME_EXPIRED,         /**< The session's cap. */
    LIA_OUTCOME_PROVIDER_CLOSED, /**< The provider closed it. */
    LIA_OUTCOME_ERROR,           /**< The link failed. */
    LIA_OUTCOME_SUPERSEDED,      /**< Another opening took its place. */
    LIA_OUTCOME_BUDGET_REACHED,  /**< The account's spend ceiling. */
    LIA_OUTCOME_RESUMPTION_FAILED, /**< Lost, and every resumption failed. */
} lia_outcome_t;

/* --- Bodies: each returns false when it would not fit or the door would refuse it ------- */

/** `POST /sessions`, the first contract: the provider; the discussion when one is named (made if
 *  missing). */
bool door_start_body(char *out, size_t max, const char *provider, const char *discussion);

/** `POST /sessions` from LIA_DOOR_CONTRACT_WIRES: the wires the device speaks, in its order of
 *  preference (distinct, 1 to LIA_DEVICE_WIRES_MAX, each a lowercase word of letters, digits and
 *  inner dashes); the discussion as above. LIA opens the account's Live choice on one of them. */
bool door_start_body_wires(char *out, size_t max, const char *const *wires, size_t count,
                           const char *discussion);

/** `POST /sessions/{id}/tools`: the name, and the arguments when they are a JSON object
 *  (none: an empty object). */
bool door_tool_body(char *out, size_t max, const char *name, const char *args_json);

/** `POST /sessions/{id}/turns`: each text cut to `max_chars` characters (NULL: not heard). */
bool door_turn_body(char *out, size_t max, const char *user_text, const char *assistant_text,
                    uint32_t max_chars);

/** `POST /sessions/{id}/end`: why; the detail cut to what the door keeps; the provider's id of
 *  the conversation only when the door would match it. */
bool door_end_body(char *out, size_t max, lia_outcome_t outcome, const char *detail,
                   const char *provider_conversation_id);

/* --- Answers ---------------------------------------------------------------------------- */

door_read_t door_read_start(const char *body, size_t len, lia_session_t *out);
door_read_t door_read_tool(const char *body, size_t len, lia_tool_answer_t *out);
door_read_t door_read_extend(const char *body, size_t len, lia_extend_answer_t *out);
door_read_t door_read_credential(const char *body, size_t len, lia_credential_t *out);
door_read_t door_read_end(const char *body, size_t len, lia_end_answer_t *out);

/** LIA's public configuration (`GET /config`): the door contract it speaks, 1 when it publishes
 *  none (a server of before). MALFORMED for a page that is not LIA's configuration. */
door_read_t door_read_contract(const char *body, size_t len, int *contract);

/* --- Rules ------------------------------------------------------------------------------ */

/** What a call to the door came to. */
typedef enum {
    LIA_CALL_DONE = 0,    /**< Answered, and read. */
    LIA_CALL_REFUSED,     /**< LIA refused: the HTTP status and its code say why. */
    LIA_CALL_UNREACHABLE, /**< No answer: the network, the address, the deadline. */
    LIA_CALL_UNREADABLE,  /**< Not the door's answer, or longer than the device keeps. */
} lia_status_t;

/** How a call's exchange went, as the connection tells it. */
typedef enum {
    DOOR_EXCHANGE_ANSWERED = 0, /**< It went through: the answer it read is whole. */
    DOOR_EXCHANGE_TOO_LONG,     /**< Something was longer than the device keeps. */
    DOOR_EXCHANGE_FAILED,       /**< Nothing came: not sent, not answered, or cut. */
} door_exchange_t;

/**
 * @brief What a call came to: how its exchange went, the HTTP status it read, and whether the
 *        answer carried LIA's own mark (the `X-LIA-Status` header).
 *
 * An answer is someone's only with an HTTP status. An exchange that read none reached nobody,
 * whatever the connection says of it (a connection that died before its answer, a deadline, a
 * request that could not be written): it is LIA_CALL_UNREACHABLE, never a refusal. An end read
 * as refused counts as answered, and the session it was to end is then forgotten while LIA still
 * holds it (door_orphan.h).
 */
lia_status_t door_call_status(door_exchange_t exchange, int http_status, bool lia_signed);

/** How long a lookup waits for LIA: before the agent gives up (LIA_TOOL_DEADLINE_MARGIN_MS). */
uint32_t door_tool_deadline_ms(uint32_t agent_wait_s);

/** Whether `id` is 1 to `max` letters, digits, `_` or `-`: safe in a path, matched by the door. */
bool door_safe_id(const char *id, size_t max);

/** Whether a session's call (a lookup, a turn, an extension, a fresh credential) was answered
 *  that LIA no longer holds the session (`code`, the answer's X-LIA-Error): superseded elsewhere,
 *  or past its cap and grace, what the page reads as « gone » and ends as superseded. */
bool door_session_gone(const char *code);

#ifdef __cplusplus
}
#endif

/*
 * lia_client - the device's side of LIA's Live door (ADR-424, spec 2026-12-15 § 5.2). One task
 * sends what waits for LIA with the device's key, in the order door_queue keeps (a lookup first,
 * the turns as said, the end last), and hands every answer to the caller's callbacks, on that
 * task. Nothing else waits on the network: a lookup LIA cannot answer before the agent stops
 * waiting is answered with the session's own sentence.
 *
 * Every buffer is taken once, at start (PSRAM). The key is sent in its header and never logged,
 * nor are the credential, a lookup's text or a spoken word.
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "esp_err.h"
#include "lia_client/door.h"
#include "net/http.h"

#ifdef __cplusplus
extern "C" {
#endif

/** A call's outcome (lia_status_t: door.h, with the rule that reads it) and what LIA said. */
typedef struct {
    lia_status_t status;
    int http_status;
    char code[NET_HTTP_ERROR_CODE_MAX]; /**< X-LIA-Error, when LIA refused. */
    uint32_t retry_after_s;             /**< When LIA said to come back. */
} lia_result_t;

/**
 * The answers, on the door's task. A pointer is valid during the callback only. A callback keeps
 * short (it posts an event): while it runs, nothing else goes to LIA, a lookup included. Asking
 * from a callback is allowed (ending the session from on_open, for one).
 */
typedef struct {
    void (*on_open)(void *ctx, const lia_result_t *result, const lia_session_t *session);
    /** Always called: when LIA could not answer, `answer` holds the session's sentence. */
    void (*on_tool)(void *ctx, const char *call_id, const lia_tool_answer_t *answer);
    void (*on_extend)(void *ctx, const lia_result_t *result, const lia_extend_answer_t *answer);
    /** A reconnection's fresh credential (lia_client_reconnect), or why there is none. */
    void (*on_credential)(void *ctx, const lia_result_t *result,
                          const lia_credential_t *credential);
    void (*on_end)(void *ctx, const lia_result_t *result, const lia_end_answer_t *answer);
    /** LIA no longer holds the session (door_session_gone): said after a lookup, a turn, an
     *  extension or a fresh credential that was answered so, before that call's own callback.
     *  The page ends such a session as superseded; the session's end still goes to the door,
     *  whose answer releases this client for the next opening. */
    void (*on_session_gone)(void *ctx);
    void *ctx;
} lia_client_callbacks_t;

/**
 * @brief Take the buffers and start the door's task.
 *
 * @param wires The wires the voice link speaks, in its order of preference: what an opening
 *              declares to a server of LIA_DOOR_CONTRACT_WIRES (kept: a static list).
 * @return ESP_ERR_INVALID_STATE when the settings name no LIA or no key; ESP_ERR_INVALID_ARG
 *         when the address is refused (url_policy.h) or the wires cannot be declared;
 *         ESP_ERR_NO_MEM.
 */
esp_err_t lia_client_init(const lia_client_callbacks_t *callbacks, const char *const *wires,
                          size_t wire_count);

/**
 * @brief Open a session on the account's Live choice, over one of the wires declared at init (a
 *        server of the first contract: on the settings' provider), in the settings' discussion;
 *        false when one is open. A session left open, by the last start or by an end LIA never
 *        answered, is ended first (door_orphan.h): it may still hold the account's one voice slot.
 */
bool lia_client_open(void);

/** @brief The wire of the last session opened before this start, "" if none was. From any task. */
const char *lia_client_last_wire(void);

/**
 * @brief End the session the last start left open (its id kept in flash while it lived), if
 *        there is one; to be asked once LIA answers. false when there is none to end now.
 */
bool lia_client_close_orphan(void);

/** @brief A lookup the voice asked for; false when no session is open or it cannot be held. */
bool lia_client_tool(const char *call_id, const char *name, const char *args_json);

/**
 * @brief The last session's sentence for a lookup that cannot reach LIA ("" before any), for
 * the caller to answer a lookup lia_client_tool could not take. From any task.
 */
void lia_client_lookup_failed_line(char *out, size_t out_size);

/** @brief One exchange of the session; false when none is open or nothing was heard. */
bool lia_client_turn(const char *user_text, const char *assistant_text);

/** @brief Ask LIA for more time; false when no session is open. */
bool lia_client_extend(void);

/** @brief Ask a fresh credential for the session's own setup, to reconnect (a provider about to
 *  close the connection); it goes first. false when no session is open. */
bool lia_client_reconnect(void);

/**
 * @brief End the session once every turn has gone; false when none is open.
 *
 * An end asked while the opening is on its way is refused: the caller ends it from on_open.
 */
bool lia_client_end(lia_outcome_t outcome, const char *detail, const char *conversation_id);

#ifdef __cplusplus
}
#endif

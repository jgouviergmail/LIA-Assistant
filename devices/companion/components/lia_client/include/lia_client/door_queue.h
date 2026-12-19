/*
 * lia_client - what waits for LIA during a session, and in which order it goes: the lookups first
 * (the agent waits in silence for each), then the turns in the order they were said, then an
 * extension, then the end, which goes only once every turn before it has gone (spec 2026-12-15
 * § 6.3, net_worker: lookups first). Fixed capacity, nothing allocated: a turn beyond it is
 * dropped and counted. Portable C, not locked: its owner holds it under one mutex.
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "constants.h"
#include "lia_client/door.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    DOOR_JOB_NONE = 0,
    DOOR_JOB_CREDENTIAL,
    DOOR_JOB_TOOL,
    DOOR_JOB_TURN,
    DOOR_JOB_EXTEND,
    DOOR_JOB_END,
} door_job_kind_t;

typedef struct {
    char call_id[LIA_CALL_ID_MAX + 1];
    char name[LIA_TOOL_NAME_MAX + 1];
    char args[LIA_TOOL_ARGS_MAX];
} door_tool_job_t;

typedef struct {
    char user[LIA_TURN_TEXT_MAX_BYTES];      /**< "" when the person said nothing. */
    char assistant[LIA_TURN_TEXT_MAX_BYTES]; /**< "" when the voice said nothing. */
} door_turn_job_t;

typedef struct {
    lia_outcome_t outcome;
    char detail[LIA_END_DETAIL_MAX * 4 + 1];                /**< Bytes for its characters. */
    char conversation_id[LIA_CONVERSATION_ID_MAX + 1];
} door_end_job_t;

typedef struct {
    door_tool_job_t tools[LIA_TOOLS_PENDING_MAX];
    size_t tool_head;
    size_t tool_count;
    door_turn_job_t turns[LIA_TURNS_PENDING_MAX];
    size_t turn_head;
    size_t turn_count;
    uint32_t turns_dropped;
    bool credential;
    bool extend;
    bool end;
    door_end_job_t end_job;
} door_queue_t;

/** @brief Empty the queue (a new session). */
void door_queue_init(door_queue_t *q);

/** @brief A lookup the voice asked for; false when it cannot be held (it is then not asked). */
bool door_queue_tool(door_queue_t *q, const char *call_id, const char *name, const char *args);

/**
 * @brief One exchange, each text kept to the bytes a turn holds (cut at a character).
 *
 * @return false when nothing was heard on either side, or when the turns are full (the turn is
 *         then dropped and counted).
 */
bool door_queue_turn(door_queue_t *q, const char *user_text, const char *assistant_text);

/** @brief Ask for one extension (asking twice asks once). */
void door_queue_extend(door_queue_t *q);

/** @brief Ask for a fresh credential to reconnect (asking twice asks once): it goes first, the
 *  voice being about to be cut, but never once an end is asked. */
void door_queue_credential(door_queue_t *q);

/** @brief End the session once every turn has gone; a second end keeps the first. */
void door_queue_end(door_queue_t *q, lia_outcome_t outcome, const char *detail,
                    const char *conversation_id);

/** @brief What goes now. */
door_job_kind_t door_queue_next(const door_queue_t *q);

/** @brief The job that goes now, of its kind (NULL when it is not the one going now). */
const door_tool_job_t *door_queue_tool_now(const door_queue_t *q);
const door_turn_job_t *door_queue_turn_now(const door_queue_t *q);
const door_end_job_t *door_queue_end_now(const door_queue_t *q);

/**
 * @brief A job of `kind` taken from the queue has gone (answered or given up): it leaves.
 *
 * The one that leaves is the head of its kind, the one taken, even when something asked while it
 * was on its way now goes before it: a turn sent is never sent twice.
 *
 * @return false when nothing of `kind` waits (nothing then changes).
 */
bool door_queue_done(door_queue_t *q, door_job_kind_t kind);

#ifdef __cplusplus
}
#endif

/*
 * lia_client - the session the door still owes an end (spec 2026-12-15 § 6.4). LIA holds one voice
 * session per account, and a session nobody ended keeps that slot to its cap: the next opening is
 * refused beside it. The session's id is kept in flash while it lives, and an end is owed for it
 * in two cases: a restart while it lived (the id is found at the next start), and an end LIA never
 * answered (the id stays, in memory as in flash). What is owed goes before the next opening.
 * A session whose opening LIA granted but whose answer never came has no id here: LIA's own rule
 * covers it, a device's start closing the session the account holds (ADR-424, 2026-12-22).
 * Portable C, not locked: its owner holds it under its mutex.
 */
#pragma once

#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    DOOR_ORPHAN_NONE = 0,
    DOOR_ORPHAN_RESTART,    /**< Its id was found in flash at the start. */
    DOOR_ORPHAN_UNANSWERED, /**< Its end got no answer from LIA. */
} door_orphan_cause_t;

typedef struct {
    door_orphan_cause_t owed;
} door_orphan_t;

/** @brief At the start: a session's id found in flash is a session left open. */
void door_orphan_init(door_orphan_t *orphan, bool id_kept);

/** @brief Whether an end is owed. */
bool door_orphan_owed(const door_orphan_t *orphan);

/**
 * @brief Take the end that is owed, to send it before anything else.
 *
 * @return its close code (logged by LIA, never shown: it says how the session was left), NULL
 *         when nothing is owed. Once taken it is owed again only if it goes unanswered too
 *         (door_orphan_ended).
 */
const char *door_orphan_take(door_orphan_t *orphan);

/**
 * @brief An end went, a session's own or one that was owed.
 *
 * @param answered false when LIA could not be reached on any try. Whatever LIA answered (ended,
 *                 or a session it no longer holds), the session is not the device's to end.
 * @return true when the kept id is to be forgotten (LIA answered); false when it stays, its end
 *         owed.
 */
bool door_orphan_ended(door_orphan_t *orphan, bool answered);

/**
 * @brief An opening LIA granted: its id replaces the one kept and nothing is owed any more (one
 *        session per account: LIA held no other, or closed it for this start).
 */
void door_orphan_opened(door_orphan_t *orphan);

#ifdef __cplusplus
}
#endif

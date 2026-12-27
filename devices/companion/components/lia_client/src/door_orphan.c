/* lia_client - the session the door still owes an end (door_orphan.h). */
#include "lia_client/door_orphan.h"

#include <stddef.h>

/* How such an end names itself (a close code: logged by LIA, never shown). */
#define CODE_RESTART "device_restart"
#define CODE_UNANSWERED "device_end_unanswered"

void door_orphan_init(door_orphan_t *orphan, bool id_kept)
{
    orphan->owed = id_kept ? DOOR_ORPHAN_RESTART : DOOR_ORPHAN_NONE;
}

bool door_orphan_owed(const door_orphan_t *orphan)
{
    return orphan->owed != DOOR_ORPHAN_NONE;
}

const char *door_orphan_take(door_orphan_t *orphan)
{
    const door_orphan_cause_t owed = orphan->owed;
    orphan->owed = DOOR_ORPHAN_NONE;
    switch (owed) {
    case DOOR_ORPHAN_RESTART:
        return CODE_RESTART;
    case DOOR_ORPHAN_UNANSWERED:
        return CODE_UNANSWERED;
    default:
        return NULL;
    }
}

bool door_orphan_ended(door_orphan_t *orphan, bool answered)
{
    orphan->owed = answered ? DOOR_ORPHAN_NONE : DOOR_ORPHAN_UNANSWERED;
    return answered;
}

void door_orphan_opened(door_orphan_t *orphan)
{
    orphan->owed = DOOR_ORPHAN_NONE;
}

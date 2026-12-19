/* lia_client - what waits for LIA during a session (see door_queue.h). */
#include "lia_client/door_queue.h"

#include <string.h>

void door_queue_init(door_queue_t *q)
{
    memset(q, 0, sizeof(*q));
}

/* `src` into `dst` (`max` bytes, terminator included), cut where no character is split. */
static void copy_text(char *dst, size_t max, const char *src)
{
    if (src == NULL) {
        dst[0] = '\0';
        return;
    }
    size_t length = strlen(src);
    if (length > max - 1) {
        length = max - 1;
        /* The cut falls inside a character: back to where that character starts. */
        while (length > 0 && ((unsigned char)src[length] & 0xC0) == 0x80) {
            length--;
        }
    }
    memcpy(dst, src, length);
    dst[length] = '\0';
}

static bool heard(const char *text)
{
    return text != NULL && text[0] != '\0';
}

bool door_queue_tool(door_queue_t *q, const char *call_id, const char *name, const char *args)
{
    if (q->tool_count >= LIA_TOOLS_PENDING_MAX || !heard(call_id) ||
        strlen(call_id) > LIA_CALL_ID_MAX || !heard(name) || strlen(name) > LIA_TOOL_NAME_MAX) {
        return false;
    }
    /* Arguments are never cut: a cut JSON is no JSON. */
    if (args != NULL && strlen(args) >= LIA_TOOL_ARGS_MAX) {
        return false;
    }
    door_tool_job_t *job = &q->tools[(q->tool_head + q->tool_count) % LIA_TOOLS_PENDING_MAX];
    copy_text(job->call_id, sizeof(job->call_id), call_id);
    copy_text(job->name, sizeof(job->name), name);
    copy_text(job->args, sizeof(job->args), args);
    q->tool_count++;
    return true;
}

bool door_queue_turn(door_queue_t *q, const char *user_text, const char *assistant_text)
{
    if (!heard(user_text) && !heard(assistant_text)) {
        return false;
    }
    if (q->turn_count >= LIA_TURNS_PENDING_MAX) {
        q->turns_dropped++;
        return false;
    }
    door_turn_job_t *job = &q->turns[(q->turn_head + q->turn_count) % LIA_TURNS_PENDING_MAX];
    copy_text(job->user, sizeof(job->user), heard(user_text) ? user_text : NULL);
    copy_text(job->assistant, sizeof(job->assistant),
              heard(assistant_text) ? assistant_text : NULL);
    q->turn_count++;
    return true;
}

void door_queue_extend(door_queue_t *q)
{
    q->extend = true;
}

void door_queue_credential(door_queue_t *q)
{
    q->credential = true;
}

void door_queue_end(door_queue_t *q, lia_outcome_t outcome, const char *detail,
                    const char *conversation_id)
{
    if (q->end) {
        return; /* the first end says why */
    }
    q->end = true;
    q->end_job.outcome = outcome;
    copy_text(q->end_job.detail, sizeof(q->end_job.detail), detail);
    /* An id is whole or absent: a cut id names another conversation. */
    const bool fits = conversation_id != NULL && strlen(conversation_id) <= LIA_CONVERSATION_ID_MAX;
    copy_text(q->end_job.conversation_id, sizeof(q->end_job.conversation_id),
              fits ? conversation_id : NULL);
}

door_job_kind_t door_queue_next(const door_queue_t *q)
{
    if (q->credential && !q->end) {
        return DOOR_JOB_CREDENTIAL;
    }
    if (q->tool_count > 0) {
        return DOOR_JOB_TOOL;
    }
    if (q->turn_count > 0) {
        return DOOR_JOB_TURN;
    }
    if (q->extend) {
        return DOOR_JOB_EXTEND;
    }
    return q->end ? DOOR_JOB_END : DOOR_JOB_NONE;
}

const door_tool_job_t *door_queue_tool_now(const door_queue_t *q)
{
    return door_queue_next(q) == DOOR_JOB_TOOL ? &q->tools[q->tool_head] : NULL;
}

const door_turn_job_t *door_queue_turn_now(const door_queue_t *q)
{
    return door_queue_next(q) == DOOR_JOB_TURN ? &q->turns[q->turn_head] : NULL;
}

const door_end_job_t *door_queue_end_now(const door_queue_t *q)
{
    return door_queue_next(q) == DOOR_JOB_END ? &q->end_job : NULL;
}

bool door_queue_done(door_queue_t *q, door_job_kind_t kind)
{
    /* The job taken was the head of its kind; what came meanwhile went to the tail, or is of a
     * kind going before it: the head is still the one that went. */
    switch (kind) {
    case DOOR_JOB_CREDENTIAL:
        if (!q->credential) {
            return false;
        }
        q->credential = false;
        return true;
    case DOOR_JOB_TOOL:
        if (q->tool_count == 0) {
            return false;
        }
        q->tool_head = (q->tool_head + 1) % LIA_TOOLS_PENDING_MAX;
        q->tool_count--;
        return true;
    case DOOR_JOB_TURN:
        if (q->turn_count == 0) {
            return false;
        }
        q->turn_head = (q->turn_head + 1) % LIA_TURNS_PENDING_MAX;
        q->turn_count--;
        return true;
    case DOOR_JOB_EXTEND:
        if (!q->extend) {
            return false;
        }
        q->extend = false;
        return true;
    case DOOR_JOB_END:
        if (!q->end) {
            return false;
        }
        q->end = false;
        return true;
    default:
        return false;
    }
}

/* sources: components/lia_client/src components/json_lite/src */
/*
 * The session the door still owes an end: after a restart mid-conversation, and after an end LIA
 * never answered. LIA holds one voice session per account: one nobody ended keeps the device's
 * next opening out (seen 2026-12-22, the owner ending it from LIA's page).
 */
#include <stdbool.h>
#include <stddef.h>
#include <string.h>

#include "constants.h"
#include "lia_client/door_orphan.h"
#include "test.h"

static bool is(const char *code, const char *expected)
{
    return code != NULL && strcmp(code, expected) == 0;
}

static void a_start_that_finds_no_session_owes_nothing(void)
{
    door_orphan_t orphan;
    memset(&orphan, 0xA5, sizeof(orphan)); /* whatever the memory held */
    door_orphan_init(&orphan, false);
    CHECK(!door_orphan_owed(&orphan));
    CHECK(door_orphan_take(&orphan) == NULL);
}

static void a_session_a_restart_left_open_is_ended_first_and_once(void)
{
    door_orphan_t orphan;
    door_orphan_init(&orphan, true);
    CHECK(door_orphan_owed(&orphan));
    CHECK(is(door_orphan_take(&orphan), "device_restart"));
    /* Taken: on its way, not to be sent a second time beside itself. */
    CHECK(!door_orphan_owed(&orphan));
    CHECK(door_orphan_take(&orphan) == NULL);
}

static void an_end_lia_answered_owes_nothing_and_its_id_is_forgotten(void)
{
    door_orphan_t orphan;
    door_orphan_init(&orphan, false);
    CHECK(door_orphan_ended(&orphan, true)); /* the id is forgotten */
    CHECK(!door_orphan_owed(&orphan));
    CHECK(door_orphan_take(&orphan) == NULL);

    /* Whatever was owed for that id until then: LIA has answered for it. */
    door_orphan_init(&orphan, true);
    CHECK(door_orphan_ended(&orphan, true));
    CHECK(!door_orphan_owed(&orphan));
    CHECK(door_orphan_take(&orphan) == NULL);
}

static void an_end_lia_never_answered_is_owed_before_the_next_opening(void)
{
    door_orphan_t orphan;
    door_orphan_init(&orphan, false);
    CHECK(!door_orphan_ended(&orphan, false)); /* the id stays, here as in flash */
    CHECK(door_orphan_owed(&orphan));
    CHECK(is(door_orphan_take(&orphan), "device_end_unanswered"));
    CHECK(!door_orphan_owed(&orphan));
}

static void an_owed_end_that_goes_unanswered_too_is_owed_again(void)
{
    door_orphan_t orphan;
    door_orphan_init(&orphan, true);
    CHECK(is(door_orphan_take(&orphan), "device_restart"));
    CHECK(!door_orphan_ended(&orphan, false));
    CHECK(door_orphan_owed(&orphan));
    /* Its code says what happened last: LIA did not answer. */
    CHECK(is(door_orphan_take(&orphan), "device_end_unanswered"));
    CHECK(!door_orphan_ended(&orphan, false));
    CHECK(is(door_orphan_take(&orphan), "device_end_unanswered"));
    /* Answered at last, whatever LIA said: nothing left. */
    CHECK(door_orphan_ended(&orphan, true));
    CHECK(!door_orphan_owed(&orphan));
    CHECK(door_orphan_take(&orphan) == NULL);
}

static void an_opening_lia_granted_clears_what_was_owed(void)
{
    /* The id kept is now the new session's: an end sent for « what is owed » would end it. */
    door_orphan_t orphan;
    door_orphan_init(&orphan, false);
    CHECK(!door_orphan_ended(&orphan, false));
    door_orphan_opened(&orphan);
    CHECK(!door_orphan_owed(&orphan));
    CHECK(door_orphan_take(&orphan) == NULL);

    door_orphan_init(&orphan, true);
    door_orphan_opened(&orphan);
    CHECK(!door_orphan_owed(&orphan));
    CHECK(door_orphan_take(&orphan) == NULL);
}

static void a_session_opened_then_ended_owes_nothing_whatever_came_before(void)
{
    door_orphan_t orphan;
    door_orphan_init(&orphan, true);
    CHECK(is(door_orphan_take(&orphan), "device_restart"));
    CHECK(!door_orphan_ended(&orphan, false)); /* owed again */
    door_orphan_opened(&orphan);                /* the opening that followed was granted */
    CHECK(door_orphan_ended(&orphan, true));    /* the new session's own end, answered */
    CHECK(!door_orphan_owed(&orphan));
    CHECK(door_orphan_take(&orphan) == NULL);
}

static void each_code_is_one_lia_accepts_and_they_differ(void)
{
    door_orphan_t restart;
    door_orphan_init(&restart, true);
    const char *after_restart = door_orphan_take(&restart);
    door_orphan_t unanswered;
    door_orphan_init(&unanswered, false);
    (void)door_orphan_ended(&unanswered, false);
    const char *after_silence = door_orphan_take(&unanswered);
    CHECK(after_restart != NULL && after_silence != NULL);
    if (after_restart != NULL && after_silence != NULL) {
        CHECK(strlen(after_restart) > 0 && strlen(after_restart) <= (size_t)LIA_END_DETAIL_MAX);
        CHECK(strlen(after_silence) > 0 && strlen(after_silence) <= (size_t)LIA_END_DETAIL_MAX);
        CHECK(strcmp(after_restart, after_silence) != 0);
    }
}

int main(void)
{
    RUN(a_start_that_finds_no_session_owes_nothing);
    RUN(a_session_a_restart_left_open_is_ended_first_and_once);
    RUN(an_end_lia_answered_owes_nothing_and_its_id_is_forgotten);
    RUN(an_end_lia_never_answered_is_owed_before_the_next_opening);
    RUN(an_owed_end_that_goes_unanswered_too_is_owed_again);
    RUN(an_opening_lia_granted_clears_what_was_owed);
    RUN(a_session_opened_then_ended_owes_nothing_whatever_came_before);
    RUN(each_code_is_one_lia_accepts_and_they_differ);
    return test_summary("door_orphan");
}

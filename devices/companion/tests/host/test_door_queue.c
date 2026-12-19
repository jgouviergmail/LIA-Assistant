/* sources: components/lia_client/src components/json_lite/src */
/* What waits for LIA, in which order: lookups, then turns as said, then extension, then end. */
#include <stdbool.h>
#include <stdio.h>
#include <string.h>

#include "lia_client/door_queue.h"
#include "test.h"

static door_queue_t queue; /* 260 KB: kept out of the stack */

static void an_empty_queue_has_nothing_to_send(void)
{
    door_queue_init(&queue);
    CHECK(door_queue_next(&queue) == DOOR_JOB_NONE);
    CHECK(door_queue_tool_now(&queue) == NULL && door_queue_turn_now(&queue) == NULL);
    CHECK(door_queue_end_now(&queue) == NULL);
    CHECK(!door_queue_done(&queue, DOOR_JOB_TURN));
}

static void lookups_go_first_then_turns_then_extension_then_end(void)
{
    door_queue_init(&queue);
    door_queue_end(&queue, LIA_OUTCOME_ENDED, "close 1000", "conv_1");
    door_queue_extend(&queue);
    CHECK(door_queue_turn(&queue, "Bonjour", "Bonjour !"));
    CHECK(door_queue_tool(&queue, "call-1", "get_events_tool", "{\"day\":\"tomorrow\"}"));

    CHECK(door_queue_next(&queue) == DOOR_JOB_TOOL);
    const door_tool_job_t *tool = door_queue_tool_now(&queue);
    CHECK(tool != NULL && strcmp(tool->call_id, "call-1") == 0);
    CHECK(strcmp(tool->name, "get_events_tool") == 0);
    CHECK(strcmp(tool->args, "{\"day\":\"tomorrow\"}") == 0);
    CHECK(door_queue_turn_now(&queue) == NULL);
    CHECK(door_queue_done(&queue, DOOR_JOB_TOOL));

    CHECK(door_queue_next(&queue) == DOOR_JOB_TURN);
    const door_turn_job_t *turn = door_queue_turn_now(&queue);
    CHECK(turn != NULL && strcmp(turn->user, "Bonjour") == 0);
    CHECK(turn != NULL && strcmp(turn->assistant, "Bonjour !") == 0);
    CHECK(door_queue_done(&queue, DOOR_JOB_TURN));
    CHECK(door_queue_next(&queue) == DOOR_JOB_EXTEND);
    CHECK(door_queue_done(&queue, DOOR_JOB_EXTEND));

    CHECK(door_queue_next(&queue) == DOOR_JOB_END);
    const door_end_job_t *end = door_queue_end_now(&queue);
    CHECK(end != NULL && end->outcome == LIA_OUTCOME_ENDED);
    CHECK(strcmp(end->detail, "close 1000") == 0 && strcmp(end->conversation_id, "conv_1") == 0);
    CHECK(door_queue_done(&queue, DOOR_JOB_END));
    CHECK(door_queue_next(&queue) == DOOR_JOB_NONE);
}

static void the_end_waits_for_every_turn_said_before_or_after_it(void)
{
    door_queue_init(&queue);
    CHECK(door_queue_turn(&queue, "un", NULL));
    door_queue_end(&queue, LIA_OUTCOME_IDLE_TIMEOUT, NULL, NULL);
    CHECK(door_queue_turn(&queue, NULL, "deux"));
    const char *expected[] = {"un", "deux"};
    for (size_t i = 0; i < 2; i++) {
        CHECK(door_queue_next(&queue) == DOOR_JOB_TURN);
        const door_turn_job_t *turn = door_queue_turn_now(&queue);
        CHECK(turn != NULL);
        if (turn != NULL) {
            CHECK(strcmp(i == 0 ? turn->user : turn->assistant, expected[i]) == 0);
        }
        CHECK(door_queue_done(&queue, DOOR_JOB_TURN));
    }
    CHECK(door_queue_next(&queue) == DOOR_JOB_END);
    /* A second end keeps the first one's words. */
    door_queue_end(&queue, LIA_OUTCOME_ERROR, "later", NULL);
    CHECK(door_queue_end_now(&queue)->outcome == LIA_OUTCOME_IDLE_TIMEOUT);
}

static void turns_keep_their_order_and_a_turn_beyond_them_is_dropped(void)
{
    door_queue_init(&queue);
    char text[16];
    for (int i = 0; i < LIA_TURNS_PENDING_MAX; i++) {
        snprintf(text, sizeof(text), "turn %d", i);
        CHECK(door_queue_turn(&queue, text, NULL));
    }
    CHECK(!door_queue_turn(&queue, "one too many", NULL));
    CHECK(queue.turns_dropped == 1);
    /* Nothing heard: no turn, and nothing dropped. */
    CHECK(!door_queue_turn(&queue, NULL, NULL));
    CHECK(!door_queue_turn(&queue, "", ""));
    CHECK(queue.turns_dropped == 1);
    for (int i = 0; i < LIA_TURNS_PENDING_MAX; i++) {
        snprintf(text, sizeof(text), "turn %d", i);
        const door_turn_job_t *turn = door_queue_turn_now(&queue);
        CHECK(turn != NULL && strcmp(turn->user, text) == 0);
        CHECK(door_queue_done(&queue, DOOR_JOB_TURN));
        /* The ring wraps: a turn said now takes the freed place, after the others. */
        if (i == 3) {
            CHECK(door_queue_turn(&queue, "after the ring wrapped", NULL));
        }
    }
    const door_turn_job_t *last = door_queue_turn_now(&queue);
    CHECK(last != NULL && strcmp(last->user, "after the ring wrapped") == 0);
}

static void lookups_wait_in_order_up_to_their_limit(void)
{
    door_queue_init(&queue);
    char id[16];
    for (int i = 0; i < LIA_TOOLS_PENDING_MAX; i++) {
        snprintf(id, sizeof(id), "call-%d", i);
        CHECK(door_queue_tool(&queue, id, "get_weather_tool", NULL));
    }
    CHECK(!door_queue_tool(&queue, "call-x", "get_weather_tool", NULL));
    CHECK(strcmp(door_queue_tool_now(&queue)->args, "") == 0);
    for (int i = 0; i < LIA_TOOLS_PENDING_MAX; i++) {
        snprintf(id, sizeof(id), "call-%d", i);
        CHECK(strcmp(door_queue_tool_now(&queue)->call_id, id) == 0);
        CHECK(door_queue_done(&queue, DOOR_JOB_TOOL));
    }
    /* A lookup the door could never take is not held. */
    char name[LIA_TOOL_NAME_MAX + 2];
    memset(name, 'n', sizeof(name) - 1);
    name[sizeof(name) - 1] = '\0';
    CHECK(!door_queue_tool(&queue, "call-y", name, NULL));
    CHECK(!door_queue_tool(&queue, "", "get_weather_tool", NULL));
    char args[LIA_TOOL_ARGS_MAX + 1];
    memset(args, ' ', sizeof(args) - 1);
    args[sizeof(args) - 1] = '\0';
    CHECK(!door_queue_tool(&queue, "call-z", "get_weather_tool", args));
    CHECK(door_queue_next(&queue) == DOOR_JOB_NONE);
}

static void a_long_text_is_cut_at_a_character(void)
{
    door_queue_init(&queue);
    static char longer[LIA_TURN_TEXT_MAX_BYTES + 8];
    /* "é" is two bytes: the cut must not split the last one. */
    for (size_t i = 0; i + 2 <= sizeof(longer) - 1; i += 2) {
        longer[i] = '\xc3';
        longer[i + 1] = '\xa9';
    }
    longer[sizeof(longer) - 1] = '\0';
    CHECK(door_queue_turn(&queue, longer, "ok"));
    const door_turn_job_t *turn = door_queue_turn_now(&queue);
    const size_t kept = strlen(turn->user);
    CHECK(kept <= LIA_TURN_TEXT_MAX_BYTES - 1);
    CHECK(kept % 2 == 0 && kept >= LIA_TURN_TEXT_MAX_BYTES - 2);
    CHECK(strcmp(turn->assistant, "ok") == 0);
}

static void a_job_that_went_leaves_even_when_another_came_meanwhile(void)
{
    /* The door's task sends a turn; while it is on its way, the voice asks a lookup, which now
     * goes first. The turn that went must leave, not go a second time after the lookup. */
    door_queue_init(&queue);
    CHECK(door_queue_turn(&queue, "first", NULL));
    CHECK(door_queue_turn(&queue, "second", NULL));
    CHECK(door_queue_next(&queue) == DOOR_JOB_TURN);
    CHECK(door_queue_tool(&queue, "call-1", "get_events_tool", NULL));
    CHECK(door_queue_done(&queue, DOOR_JOB_TURN));
    CHECK(door_queue_next(&queue) == DOOR_JOB_TOOL);
    CHECK(door_queue_done(&queue, DOOR_JOB_TOOL));
    const door_turn_job_t *turn = door_queue_turn_now(&queue);
    CHECK(turn != NULL && strcmp(turn->user, "second") == 0);
    CHECK(door_queue_done(&queue, DOOR_JOB_TURN));
    CHECK(door_queue_next(&queue) == DOOR_JOB_NONE);

    /* The same for an extension a turn overtook while it was on its way. */
    door_queue_extend(&queue);
    CHECK(door_queue_next(&queue) == DOOR_JOB_EXTEND);
    CHECK(door_queue_turn(&queue, "meanwhile", NULL));
    CHECK(door_queue_done(&queue, DOOR_JOB_EXTEND));
    CHECK(door_queue_next(&queue) == DOOR_JOB_TURN);
    CHECK(door_queue_done(&queue, DOOR_JOB_TURN));
    CHECK(door_queue_next(&queue) == DOOR_JOB_NONE);

    /* Nothing of a kind waiting: nothing leaves. */
    CHECK(!door_queue_done(&queue, DOOR_JOB_TURN));
    CHECK(!door_queue_done(&queue, DOOR_JOB_END));
    CHECK(!door_queue_done(&queue, DOOR_JOB_NONE));
}

static void a_reconnection_goes_first_unless_the_session_is_ending(void)
{
    /* The voice is about to be cut (a provider's goAway): its fresh credential goes before a
     * lookup, asked twice it goes once. */
    door_queue_init(&queue);
    CHECK(door_queue_turn(&queue, "Bonjour", "Bonjour !"));
    CHECK(door_queue_tool(&queue, "call-1", "get_events_tool", NULL));
    door_queue_credential(&queue);
    door_queue_credential(&queue);
    CHECK(door_queue_next(&queue) == DOOR_JOB_CREDENTIAL);
    CHECK(door_queue_done(&queue, DOOR_JOB_CREDENTIAL));
    CHECK(door_queue_next(&queue) == DOOR_JOB_TOOL);
    CHECK(!door_queue_done(&queue, DOOR_JOB_CREDENTIAL));
    /* Once an end is asked, no credential: nothing would join it. */
    door_queue_credential(&queue);
    door_queue_end(&queue, LIA_OUTCOME_ENDED, NULL, NULL);
    CHECK(door_queue_next(&queue) == DOOR_JOB_TOOL);
    CHECK(door_queue_done(&queue, DOOR_JOB_TOOL));
    CHECK(door_queue_next(&queue) == DOOR_JOB_TURN);
    CHECK(door_queue_done(&queue, DOOR_JOB_TURN));
    CHECK(door_queue_next(&queue) == DOOR_JOB_END);
}

static void an_extension_asked_twice_goes_once(void)
{
    door_queue_init(&queue);
    door_queue_extend(&queue);
    door_queue_extend(&queue);
    CHECK(door_queue_next(&queue) == DOOR_JOB_EXTEND);
    CHECK(door_queue_done(&queue, DOOR_JOB_EXTEND));
    CHECK(door_queue_next(&queue) == DOOR_JOB_NONE);
}

int main(void)
{
    RUN(an_empty_queue_has_nothing_to_send);
    RUN(lookups_go_first_then_turns_then_extension_then_end);
    RUN(the_end_waits_for_every_turn_said_before_or_after_it);
    RUN(turns_keep_their_order_and_a_turn_beyond_them_is_dropped);
    RUN(lookups_wait_in_order_up_to_their_limit);
    RUN(a_long_text_is_cut_at_a_character);
    RUN(a_job_that_went_leaves_even_when_another_came_meanwhile);
    RUN(an_extension_asked_twice_goes_once);
    RUN(a_reconnection_goes_first_unless_the_session_is_ending);
    return test_summary("door_queue");
}

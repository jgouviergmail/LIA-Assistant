/* sources: components/companion_app/src components/lia_client/src components/json_lite/src */
/* sources: components/eyes_core/src components/texts/src */
/* sources: components/voice_link/src */
/*
 * What the eyes show of a lookup in flight: the kind of work LIA named for that very tool when it
 * answered it earlier in the session; never a guess (a tool not answered yet stays unknown).
 */
#include <stdbool.h>
#include <stdint.h>

#include "companion_app/lookup_families.h"
#include "constants.h"
#include "test.h"

static lookup_families_t f;

static void ask(const char *call, const char *tool)
{
    lookup_families_asked(&f, lookup_key(call), lookup_key(tool));
}

static void answer(const char *call, lookup_family_t family)
{
    lookup_families_answered(&f, lookup_key(call), family);
}

static void nothing_is_known_before_an_answer(void)
{
    lookup_families_init(&f);
    CHECK(lookup_families_now(&f) == LOOKUP_FAMILY_UNKNOWN);
    ask("c1", "search_web");
    CHECK(lookup_families_now(&f) == LOOKUP_FAMILY_UNKNOWN);
    answer("c1", LOOKUP_FAMILY_EXPLORING);
    /* Answered: nothing in flight any more. */
    CHECK(lookup_families_now(&f) == LOOKUP_FAMILY_UNKNOWN);
}

static void a_tool_answered_once_shows_its_kind_the_next_time(void)
{
    lookup_families_init(&f);
    ask("c1", "search_web");
    answer("c1", LOOKUP_FAMILY_EXPLORING);
    ask("c2", "search_web");
    CHECK(lookup_families_now(&f) == LOOKUP_FAMILY_EXPLORING);
    /* Another tool, not answered yet: unknown, whatever came before. */
    ask("c3", "get_events");
    CHECK(lookup_families_now(&f) == LOOKUP_FAMILY_UNKNOWN);
    answer("c3", LOOKUP_FAMILY_READING);
    /* The latest still in flight shows again. */
    CHECK(lookup_families_now(&f) == LOOKUP_FAMILY_EXPLORING);
    answer("c2", LOOKUP_FAMILY_EXPLORING);
    CHECK(lookup_families_now(&f) == LOOKUP_FAMILY_UNKNOWN);
    ask("c4", "get_events");
    CHECK(lookup_families_now(&f) == LOOKUP_FAMILY_READING);
}

static void an_answer_nobody_asked_teaches_nothing(void)
{
    lookup_families_init(&f);
    answer("ghost", LOOKUP_FAMILY_CALCULATING);
    ask("c1", "calculate");
    CHECK(lookup_families_now(&f) == LOOKUP_FAMILY_UNKNOWN);
    /* The same answer twice: the second finds no call. */
    answer("c1", LOOKUP_FAMILY_CALCULATING);
    answer("c1", LOOKUP_FAMILY_READING);
    ask("c2", "calculate");
    CHECK(lookup_families_now(&f) == LOOKUP_FAMILY_CALCULATING);
}

static void a_kind_learnt_again_replaces_the_old(void)
{
    lookup_families_init(&f);
    ask("c1", "browse");
    answer("c1", LOOKUP_FAMILY_EXPLORING);
    ask("c2", "browse");
    answer("c2", LOOKUP_FAMILY_UNKNOWN);
    ask("c3", "browse");
    CHECK(lookup_families_now(&f) == LOOKUP_FAMILY_UNKNOWN);
}

static void more_calls_than_places_keep_the_latest(void)
{
    lookup_families_init(&f);
    ask("a", "calculate");
    answer("a", LOOKUP_FAMILY_CALCULATING);
    /* More calls in flight than places: the oldest is let go, the latest still shows. */
    char call[8] = "p0";
    for (int i = 0; i < LIA_TOOLS_PENDING_MAX + 2; i++) {
        call[1] = (char)('0' + i);
        ask(call, "calculate");
    }
    CHECK(lookup_families_now(&f) == LOOKUP_FAMILY_CALCULATING);
    /* More tools than places: the oldest learnt is forgotten first, the newest kept. */
    lookup_families_init(&f);
    char tool[8] = "t00";
    for (int i = 0; i < LOOKUP_TOOLS_KNOWN_MAX + 1; i++) {
        tool[1] = (char)('0' + i / 10);
        tool[2] = (char)('0' + i % 10);
        ask("x", tool);
        answer("x", LOOKUP_FAMILY_READING);
    }
    ask("y", "t00");
    CHECK(lookup_families_now(&f) == LOOKUP_FAMILY_UNKNOWN);
    tool[1] = (char)('0' + LOOKUP_TOOLS_KNOWN_MAX / 10);
    tool[2] = (char)('0' + LOOKUP_TOOLS_KNOWN_MAX % 10);
    answer("y", LOOKUP_FAMILY_UNKNOWN);
    ask("z", tool);
    CHECK(lookup_families_now(&f) == LOOKUP_FAMILY_READING);
}

/* Full: the oldest call is let go, never the newest (whose tool is what shows). */
static void a_full_table_lets_the_oldest_call_go(void)
{
    lookup_families_init(&f);
    ask("l1", "read_mail");
    answer("l1", LOOKUP_FAMILY_READING);
    ask("l2", "browse");
    answer("l2", LOOKUP_FAMILY_EXPLORING);
    char call[4] = "q0";
    for (int i = 0; i < LIA_TOOLS_PENDING_MAX - 2; i++) {
        call[1] = (char)('0' + i);
        ask(call, "unseen");
    }
    ask("newest-but-one", "read_mail");
    ask("newest", "browse");
    /* One more: the oldest goes; once it is answered, the newest of the rest shows. */
    ask("extra", "unseen");
    answer("extra", LOOKUP_FAMILY_UNKNOWN);
    CHECK(lookup_families_now(&f) == LOOKUP_FAMILY_EXPLORING);
    answer("newest", LOOKUP_FAMILY_EXPLORING);
    CHECK(lookup_families_now(&f) == LOOKUP_FAMILY_READING);
}

/* A call the door could not take is withdrawn: it no longer shows, and teaches nothing. */
static void a_call_withdrawn_teaches_nothing(void)
{
    lookup_families_init(&f);
    ask("c1", "search_web");
    answer("c1", LOOKUP_FAMILY_EXPLORING);
    ask("c2", "get_events");
    ask("c3", "search_web");
    lookup_families_withdraw(&f, lookup_key("c3"));
    CHECK(lookup_families_now(&f) == LOOKUP_FAMILY_UNKNOWN);
    lookup_families_withdraw(&f, lookup_key("c2"));
    ask("c4", "search_web");
    CHECK(lookup_families_now(&f) == LOOKUP_FAMILY_EXPLORING);
    /* A call never asked: nothing moves. */
    lookup_families_withdraw(&f, lookup_key("ghost"));
    CHECK(lookup_families_now(&f) == LOOKUP_FAMILY_EXPLORING);
}

static void a_key_is_never_the_free_mark(void)
{
    /* A string whose FNV-1a hash is 0 (found by a search): its key is not. */
    CHECK(lookup_key("\xcc\x24\x31\xc4") != 0);
    CHECK(lookup_key("\xe0\x4d\x9f\xcb") != 0);
    CHECK(lookup_key("") != 0);
    CHECK(lookup_key(NULL) != 0);
    CHECK(lookup_key("search_web") == lookup_key("search_web"));
    CHECK(lookup_key("search_web") != lookup_key("search_wec"));
}

int main(void)
{
    RUN(nothing_is_known_before_an_answer);
    RUN(a_tool_answered_once_shows_its_kind_the_next_time);
    RUN(an_answer_nobody_asked_teaches_nothing);
    RUN(a_kind_learnt_again_replaces_the_old);
    RUN(more_calls_than_places_keep_the_latest);
    RUN(a_full_table_lets_the_oldest_call_go);
    RUN(a_call_withdrawn_teaches_nothing);
    RUN(a_key_is_never_the_free_mark);
    return test_summary("test_lookup_families");
}

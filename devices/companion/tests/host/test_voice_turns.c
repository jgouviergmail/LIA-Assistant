/* sources: components/voice_link/src components/json_lite/src */
/* The exchanges of a WebSocket wire's conversation, as LIA keeps them: the person's words, then
 * the voice's, whole or in fragments, closed when the voice's turn is over. */
#include <stdbool.h>
#include <string.h>

#include "test.h"
#include "voice_link/voice_turns.h"

static voice_turns_t turns;
static transcript_turn_t turn;

static void a_turn_is_what_each_side_said_until_the_voice_is_done(void)
{
    voice_turns_reset(&turns);
    voice_turns_heard(&turns, false, "What's on tomorrow?", false);
    voice_turns_heard(&turns, true, "Two events.", false);
    CHECK(voice_turns_done(&turns, &turn));
    CHECK(strcmp(turn.person, "What's on tomorrow?") == 0);
    CHECK(strcmp(turn.agent, "Two events.") == 0);
    /* Nothing heard since: no turn. */
    CHECK(!voice_turns_done(&turns, &turn));
}

static void fragments_join_as_they_come_whole_words_with_a_space(void)
{
    voice_turns_reset(&turns);
    voice_turns_heard(&turns, false, "Bon", true);
    voice_turns_heard(&turns, false, "jour", true);
    voice_turns_heard(&turns, true, "Salut", true);
    voice_turns_heard(&turns, true, " toi.", true);
    voice_turns_heard(&turns, true, "Encore ?", false);
    CHECK(voice_turns_done(&turns, &turn));
    CHECK(strcmp(turn.person, "Bonjour") == 0);
    CHECK(strcmp(turn.agent, "Salut toi. Encore ?") == 0);
    /* The person spoke twice before an answer: both kept. */
    voice_turns_heard(&turns, false, "Un.", false);
    voice_turns_heard(&turns, false, "Deux.", false);
    CHECK(voice_turns_done(&turns, &turn));
    CHECK(strcmp(turn.person, "Un. Deux.") == 0 && turn.agent[0] == '\0');
}

static void a_side_longer_than_lia_keeps_is_cut_at_a_character(void)
{
    static char long_text[LIA_TURN_TEXT_MAX_BYTES];
    const size_t room = LIA_TURN_TEXT_MAX_BYTES - 1; /* the bytes a side holds */
    memset(long_text, 'a', room - 2);
    long_text[room - 2] = '\0';
    /* Two bytes left: whole words need a space and their first é (three), so nothing goes, and
     * no space is left dangling; an é in a fragment fits whole. */
    voice_turns_reset(&turns);
    voice_turns_heard(&turns, false, long_text, false);
    voice_turns_heard(&turns, false, "\xc3\xa9t\xc3\xa9", false);
    voice_turns_heard(&turns, false, "\xc3\xa9", true);
    CHECK(voice_turns_done(&turns, &turn));
    CHECK(strlen(turn.person) == room);
    CHECK(memcmp(turn.person + room - 2, "\xc3\xa9", 2) == 0);
    /* One byte left: an é is never split in two. */
    memset(long_text, 'a', room - 1);
    long_text[room - 1] = '\0';
    voice_turns_heard(&turns, false, long_text, false);
    voice_turns_heard(&turns, false, "\xc3\xa9", true);
    CHECK(voice_turns_done(&turns, &turn));
    CHECK(strlen(turn.person) == room - 1 && turn.person[room - 2] == 'a');
}

static void blank_words_make_no_turn(void)
{
    voice_turns_reset(&turns);
    voice_turns_heard(&turns, false, "", false);
    voice_turns_heard(&turns, true, NULL, true);
    CHECK(!voice_turns_done(&turns, &turn));
}

int main(void)
{
    RUN(a_turn_is_what_each_side_said_until_the_voice_is_done);
    RUN(fragments_join_as_they_come_whole_words_with_a_space);
    RUN(a_side_longer_than_lia_keeps_is_cut_at_a_character);
    RUN(blank_words_make_no_turn);
    return test_summary("voice_turns");
}

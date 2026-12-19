/* sources: components/voice_link/src components/json_lite/src */
/*
 * The conversation's turns rebuilt from the transcription streams' shape (plan T9): the person's
 * versions replace or follow each other, the agent's pieces append, a turn closes when the
 * person speaks again after the agent, an answer cut keeps what was said.
 */
#include <stdbool.h>
#include <stdio.h>
#include <string.h>

#include "test.h"
#include "voice_link/transcript.h"

static transcript_t t;
static transcript_turn_t turn;

/* A whole stream: opened, its pieces, closed. Returns whether opening it completed a turn. */
static bool stream(const char *id, bool from_agent, const char *const *pieces, size_t count)
{
    const bool completed = transcript_open(&t, id, from_agent, &turn);
    for (size_t i = 0; i < count; i++) {
        transcript_chunk(&t, id, pieces[i], strlen(pieces[i]));
    }
    transcript_close(&t, id);
    return completed;
}

static bool said(const char *id, bool from_agent, const char *text)
{
    const char *pieces[] = {text};
    return stream(id, from_agent, pieces, 1);
}

static void a_question_and_its_answer_make_one_turn(void)
{
    transcript_reset(&t);
    CHECK(!said("p1", false, "Bonjour LIA"));
    const char *answer[] = {"Bonjour", " !", " Comment", " vas-tu ?"};
    CHECK(!stream("a1", true, answer, 4));
    CHECK(transcript_flush(&t, &turn));
    CHECK(strcmp(turn.person, "Bonjour LIA") == 0);
    CHECK(strcmp(turn.agent, "Bonjour ! Comment vas-tu ?") == 0);
    /* Flushed once: nothing left. */
    CHECK(!transcript_flush(&t, &turn));
}

static void the_persons_newer_versions_replace_the_older(void)
{
    transcript_reset(&t);
    said("p1", false, "Bonjour");
    said("p2", false, "Bonjour, Lia.");
    said("p3", false, "bonjour LIA, quel temps fait-il ?");
    said("a1", true, "Il fait beau.");
    CHECK(transcript_flush(&t, &turn));
    CHECK(strcmp(turn.person, "bonjour LIA, quel temps fait-il ?") == 0);
}

static void a_new_utterance_before_any_answer_follows(void)
{
    transcript_reset(&t);
    said("p1", false, "Bonjour.");
    said("p2", false, "Quel temps fait-il ?");
    said("p3", false, "Quel temps fait-il demain ?");
    CHECK(transcript_flush(&t, &turn));
    CHECK(strcmp(turn.person, "Bonjour. Quel temps fait-il demain ?") == 0);
    CHECK(turn.agent[0] == '\0');
}

static void the_turn_closes_when_the_person_speaks_again(void)
{
    transcript_reset(&t);
    said("p1", false, "Quelle heure est-il ?");
    said("a1", true, "Il est midi.");
    CHECK(said("p2", false, "Merci."));
    CHECK(strcmp(turn.person, "Quelle heure est-il ?") == 0);
    CHECK(strcmp(turn.agent, "Il est midi.") == 0);
    said("a2", true, "Avec plaisir.");
    CHECK(transcript_flush(&t, &turn));
    CHECK(strcmp(turn.person, "Merci.") == 0 && strcmp(turn.agent, "Avec plaisir.") == 0);
}

static void an_answer_in_several_parts_stays_one_turn(void)
{
    transcript_reset(&t);
    said("p1", false, "Quel temps fera-t-il demain ?");
    said("a1", true, "Un instant.");
    said("a2", true, "Il fera douze degr\xc3\xa9s.");
    CHECK(transcript_flush(&t, &turn));
    CHECK(strcmp(turn.agent, "Un instant. Il fera douze degr\xc3\xa9s.") == 0);
}

static void the_agent_speaking_first_makes_a_turn_of_its_own(void)
{
    transcript_reset(&t);
    said("a1", true, "Bonjour, je t'\xc3\xa9" "coute.");
    CHECK(said("p1", false, "Salut."));
    CHECK(turn.person[0] == '\0');
    CHECK(strcmp(turn.agent, "Bonjour, je t'\xc3\xa9" "coute.") == 0);
}

static void an_answer_cut_by_the_person_keeps_what_was_said(void)
{
    transcript_reset(&t);
    said("p1", false, "Raconte-moi une histoire.");
    CHECK(!transcript_open(&t, "a1", true, &turn));
    transcript_chunk(&t, "a1", "Il \xc3\xa9tait", strlen("Il \xc3\xa9tait"));
    transcript_chunk(&t, "a1", " une fois", 9);
    /* The person speaks over it: the turn closes with what was said. */
    CHECK(transcript_open(&t, "p2", false, &turn));
    CHECK(strcmp(turn.agent, "Il \xc3\xa9tait une fois") == 0);
    /* What the cut stream still brings belongs to no turn. */
    transcript_chunk(&t, "a1", " un roi", 7);
    transcript_close(&t, "a1");
    transcript_chunk(&t, "p2", "Stop.", 5);
    transcript_close(&t, "p2");
    said("a2", true, "D'accord.");
    CHECK(transcript_flush(&t, &turn));
    CHECK(strcmp(turn.person, "Stop.") == 0 && strcmp(turn.agent, "D'accord.") == 0);
}

static void a_version_closing_after_its_turn_is_dropped(void)
{
    transcript_reset(&t);
    said("p1", false, "Il pleut ?");
    /* A later version of the question, its words in, still open while the agent answers. */
    transcript_open(&t, "p2", false, &turn);
    transcript_chunk(&t, "p2", "Il pleut vraiment ?", 19);
    said("a1", true, "Non.");
    CHECK(said("p3", false, "Et demain ?"));
    CHECK(strcmp(turn.person, "Il pleut ?") == 0);
    /* It closes once its turn is gone: dropped, never moved into the next one. */
    transcript_close(&t, "p2");
    CHECK(transcript_flush(&t, &turn));
    CHECK(strcmp(turn.person, "Et demain ?") == 0);
}

static void a_stream_id_too_long_to_keep_is_not_followed(void)
{
    transcript_reset(&t);
    char id[VOICE_STREAM_ID_MAX + 1];
    memset(id, 'i', VOICE_STREAM_ID_MAX);
    id[VOICE_STREAM_ID_MAX] = '\0';
    CHECK(!transcript_open(&t, id, true, &turn));
    transcript_chunk(&t, id, "Perdu.", 6);
    CHECK(!transcript_flush(&t, &turn));
    /* One character shorter: followed. */
    id[VOICE_STREAM_ID_MAX - 1] = '\0';
    transcript_open(&t, id, true, &turn);
    transcript_chunk(&t, id, "Suivi.", 6);
    CHECK(transcript_flush(&t, &turn) && strcmp(turn.agent, "Suivi.") == 0);
}

static void a_stream_not_followed_is_ignored(void)
{
    transcript_reset(&t);
    transcript_chunk(&t, "unknown", "Bruit", 5);
    transcript_close(&t, "unknown");
    CHECK(!transcript_flush(&t, &turn));
    /* Beyond the streams followed at once: the extra one is dropped, never mixed in. */
    char id[8];
    for (int i = 0; i < VOICE_TRANSCRIPT_STREAMS; i++) {
        snprintf(id, sizeof(id), "p%d", i);
        transcript_open(&t, id, false, &turn);
    }
    CHECK(!transcript_open(&t, "extra", false, &turn));
    transcript_chunk(&t, "extra", "Intrus", 6);
    transcript_close(&t, "extra");
    transcript_chunk(&t, "p0", "Oui", 3);
    transcript_close(&t, "p0");
    CHECK(transcript_flush(&t, &turn));
    CHECK(strcmp(turn.person, "Oui") == 0);
    /* A closed stream frees its place. */
    for (int i = 1; i < VOICE_TRANSCRIPT_STREAMS; i++) {
        snprintf(id, sizeof(id), "p%d", i);
        transcript_close(&t, id);
    }
    CHECK(!transcript_open(&t, "next", true, &turn));
    transcript_chunk(&t, "next", "Bien.", 5);
    CHECK(transcript_flush(&t, &turn) && strcmp(turn.agent, "Bien.") == 0);
}

static void text_beyond_a_turns_bound_is_cut_at_a_character(void)
{
    transcript_reset(&t);
    transcript_open(&t, "a1", true, &turn);
    /* Two-byte characters, until well past the bound. */
    for (int i = 0; i < LIA_TURN_TEXT_MAX_BYTES; i++) {
        transcript_chunk(&t, "a1", "\xc3\xa9", 2);
    }
    transcript_close(&t, "a1");
    CHECK(transcript_flush(&t, &turn));
    const size_t length = strlen(turn.agent);
    CHECK(length > 0 && length < LIA_TURN_TEXT_MAX_BYTES);
    CHECK(length % 2 == 0); /* no character cut in its middle */
    /* A piece that would split a character at the bound is kept up to that character only. */
    transcript_reset(&t);
    transcript_open(&t, "a1", true, &turn);
    static char filler[LIA_TURN_TEXT_MAX_BYTES];
    memset(filler, 'x', sizeof(filler) - 2);
    filler[sizeof(filler) - 2] = '\0'; /* one byte of room left before the terminator */
    transcript_chunk(&t, "a1", filler, strlen(filler));
    transcript_chunk(&t, "a1", "\xc3\xa9", 2);
    CHECK(transcript_flush(&t, &turn));
    CHECK(strlen(turn.agent) == sizeof(filler) - 2);
}

static void nothing_heard_makes_no_turn(void)
{
    transcript_reset(&t);
    CHECK(!transcript_flush(&t, &turn));
    said("p1", false, "");
    const char *nothing[] = {""};
    stream("a1", true, nothing, 1);
    CHECK(!transcript_flush(&t, &turn));
}

int main(void)
{
    RUN(a_question_and_its_answer_make_one_turn);
    RUN(the_persons_newer_versions_replace_the_older);
    RUN(a_new_utterance_before_any_answer_follows);
    RUN(the_turn_closes_when_the_person_speaks_again);
    RUN(an_answer_in_several_parts_stays_one_turn);
    RUN(the_agent_speaking_first_makes_a_turn_of_its_own);
    RUN(an_answer_cut_by_the_person_keeps_what_was_said);
    RUN(a_version_closing_after_its_turn_is_dropped);
    RUN(a_stream_id_too_long_to_keep_is_not_followed);
    RUN(a_stream_not_followed_is_ignored);
    RUN(text_beyond_a_turns_bound_is_cut_at_a_character);
    RUN(nothing_heard_makes_no_turn);
    return test_summary("test_transcript");
}

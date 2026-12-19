/* sources: components/companion_app/src components/lia_client/src components/json_lite/src */
/* sources: components/eyes_core/src components/texts/src */
/* sources: components/voice_link/src */
/*
 * What the eyes show of the conversation: the phase first, then in a live session the lookup,
 * the agent's voice, the person's, the thinking between them; levels held a little.
 */
#include <stdbool.h>

#include "companion_app/eye_mapping.h"
#include "test.h"

#define QUIET (-96.0f)
#define LOUD (-20.0f)

static eye_mapping_t m;

static eyes_state_t live(float mic, float voice, int lookups, int64_t now)
{
    return eye_state(&m, LISTEN_LIVE, mic, voice, lookups, LOOKUP_FAMILY_UNKNOWN, now);
}

static void the_phase_shows_outside_a_live_session(void)
{
    eye_mapping_init(&m);
    CHECK(eye_state(&m, LISTEN_IDLE, LOUD, LOUD, 1, LOOKUP_FAMILY_READING, 0) == EYES_IDLE);
    CHECK(eye_state(&m, LISTEN_OPENING, QUIET, QUIET, 0, LOOKUP_FAMILY_UNKNOWN, 0) ==
          EYES_CONNECTING);
    CHECK(eye_state(&m, LISTEN_JOINING, LOUD, QUIET, 0, LOOKUP_FAMILY_UNKNOWN, 0) ==
          EYES_CONNECTING);
    CHECK(eye_state(&m, LISTEN_CLOSING, LOUD, LOUD, 0, LOOKUP_FAMILY_UNKNOWN, 0) == EYES_ENDING);
}

static void a_quiet_live_session_is_attentive(void)
{
    eye_mapping_init(&m);
    CHECK(live(QUIET, QUIET, 0, 1000) == EYES_ATTENTIVE);
    /* Just under the thresholds: still nobody. */
    CHECK(live(EYES_MIC_SPEECH_DBFS - 0.1f, EYES_VOICE_SPEECH_DBFS - 0.1f, 0, 1100) ==
          EYES_ATTENTIVE);
}

static void the_person_speaking_is_heard_and_held(void)
{
    eye_mapping_init(&m);
    CHECK(live(EYES_MIC_SPEECH_DBFS, QUIET, 0, 1000) == EYES_HEARING);
    /* Between two words, the eyes keep hearing. */
    CHECK(live(QUIET, QUIET, 0, 1000 + EYES_SPEECH_HOLD_MS - 1) == EYES_HEARING);
    /* Then the agent has not answered yet: thinking. */
    CHECK(live(QUIET, QUIET, 0, 1000 + EYES_SPEECH_HOLD_MS) == EYES_THINKING);
}

static void thinking_lasts_until_the_answer_or_its_while(void)
{
    eye_mapping_init(&m);
    live(LOUD, QUIET, 0, 1000);
    CHECK(live(QUIET, QUIET, 0, 1000 + EYES_THINKING_MAX_MS - 1) == EYES_THINKING);
    CHECK(live(QUIET, QUIET, 0, 1000 + EYES_THINKING_MAX_MS) == EYES_ATTENTIVE);
    /* The agent answers: speaking, held, then attentive (not thinking again). */
    eye_mapping_init(&m);
    live(LOUD, QUIET, 0, 1000);
    CHECK(live(QUIET, LOUD, 0, 2000) == EYES_SPEAKING);
    CHECK(live(QUIET, QUIET, 0, 2000 + EYES_SPEECH_HOLD_MS - 1) == EYES_SPEAKING);
    CHECK(live(QUIET, QUIET, 0, 2000 + EYES_SPEECH_HOLD_MS) == EYES_ATTENTIVE);
}

static void the_agents_voice_comes_before_the_person(void)
{
    eye_mapping_init(&m);
    /* Both at once (the person cuts in): the eyes show who is heard aloud, the agent. */
    CHECK(live(LOUD, LOUD, 0, 1000) == EYES_SPEAKING);
    CHECK(live(LOUD, EYES_VOICE_SPEECH_DBFS, 0, 1100) == EYES_SPEAKING);
    /* The voice exactly at its threshold, on fresh eyes, is a voice. */
    eye_mapping_init(&m);
    CHECK(live(QUIET, EYES_VOICE_SPEECH_DBFS, 0, 5000) == EYES_SPEAKING);
}

static void a_lookup_in_flight_shows_its_family(void)
{
    eye_mapping_init(&m);
    CHECK(live(LOUD, LOUD, 1, 1000) == EYES_LOOKUP_GENERIC);
    CHECK(eye_state(&m, LISTEN_LIVE, QUIET, QUIET, 2, LOOKUP_FAMILY_READING, 1100) ==
          EYES_LOOKUP_READING);
    CHECK(eye_state(&m, LISTEN_LIVE, QUIET, QUIET, 1, LOOKUP_FAMILY_EXPLORING, 1200) ==
          EYES_LOOKUP_EXPLORING);
    CHECK(eye_state(&m, LISTEN_LIVE, QUIET, QUIET, 1, LOOKUP_FAMILY_CALCULATING, 1300) ==
          EYES_LOOKUP_CALCULATING);
    CHECK(eye_state(&m, LISTEN_LIVE, QUIET, QUIET, 1, LOOKUP_FAMILY_ORGANIZING, 1400) ==
          EYES_LOOKUP_ORGANIZING);
    CHECK(eye_state(&m, LISTEN_LIVE, QUIET, QUIET, 1, LOOKUP_FAMILY_COMMUNICATING, 1500) ==
          EYES_LOOKUP_COMMUNICATING);
    CHECK(eye_state(&m, LISTEN_LIVE, QUIET, QUIET, 1, LOOKUP_FAMILY_CREATING, 1600) ==
          EYES_LOOKUP_CREATING);
    /* A family that is none of this device's: any other lookup. */
    CHECK(eye_state(&m, LISTEN_LIVE, QUIET, QUIET, 1, LOOKUP_FAMILY_COUNT, 1700) ==
          EYES_LOOKUP_GENERIC);
    CHECK(eye_state(&m, LISTEN_LIVE, QUIET, QUIET, 1, (lookup_family_t)-1, 1800) ==
          EYES_LOOKUP_GENERIC);
    /* No lookup left: the family no longer matters. */
    CHECK(eye_state(&m, LISTEN_LIVE, QUIET, QUIET, 0, LOOKUP_FAMILY_READING, 1900 + 10000) ==
          EYES_ATTENTIVE);
}

static void every_family_has_a_face_of_its_own(void)
{
    /* Seven families at LIA's door, seven states of the eyes: no two families share one. */
    eyes_state_t shown[LOOKUP_FAMILY_COUNT];
    for (int family = 0; family < LOOKUP_FAMILY_COUNT; family++) {
        eye_mapping_init(&m);
        shown[family] =
            eye_state(&m, LISTEN_LIVE, QUIET, QUIET, 1, (lookup_family_t)family, 1000);
        for (int other = 0; other < family; other++) {
            CHECK(shown[family] != shown[other]);
        }
    }
    CHECK(LOOKUP_FAMILY_COUNT == 7);
}

static void lias_family_words_are_read(void)
{
    /* The seven words of LIA's door (`ActivityFamily`), each its family. */
    CHECK(lookup_family_of("reading") == LOOKUP_FAMILY_READING);
    CHECK(lookup_family_of("organizing") == LOOKUP_FAMILY_ORGANIZING);
    CHECK(lookup_family_of("communicating") == LOOKUP_FAMILY_COMMUNICATING);
    CHECK(lookup_family_of("calculating") == LOOKUP_FAMILY_CALCULATING);
    CHECK(lookup_family_of("creating") == LOOKUP_FAMILY_CREATING);
    CHECK(lookup_family_of("exploring") == LOOKUP_FAMILY_EXPLORING);
    CHECK(lookup_family_of("generic") == LOOKUP_FAMILY_UNKNOWN);
    /* A word this device does not know (a family LIA gains one day), a word written another
     * way, none: any other lookup, never a guess. */
    CHECK(lookup_family_of("drawing") == LOOKUP_FAMILY_UNKNOWN);
    CHECK(lookup_family_of("Reading") == LOOKUP_FAMILY_UNKNOWN);
    CHECK(lookup_family_of("reading ") == LOOKUP_FAMILY_UNKNOWN);
    CHECK(lookup_family_of("read") == LOOKUP_FAMILY_UNKNOWN);
    CHECK(lookup_family_of("") == LOOKUP_FAMILY_UNKNOWN);
    CHECK(lookup_family_of(NULL) == LOOKUP_FAMILY_UNKNOWN);
}

static void only_evidence_marks_a_lookup(void)
{
    /* LIA's six words for how a lookup ended (`ActivityOutcome`). Three are evidence of an end:
     * done, prepared and awaiting a word, failed. The others (cancelled, waiting, unknown), a
     * word this device does not know and no word at all are evidence of nothing. */
    CHECK(lookup_outcome_of("succeeded") == LOOKUP_OUTCOME_SUCCEEDED);
    CHECK(lookup_outcome_of("prepared") == LOOKUP_OUTCOME_PREPARED);
    CHECK(lookup_outcome_of("failed") == LOOKUP_OUTCOME_FAILED);
    CHECK(lookup_outcome_of("cancelled") == LOOKUP_OUTCOME_NONE);
    CHECK(lookup_outcome_of("waiting") == LOOKUP_OUTCOME_NONE);
    CHECK(lookup_outcome_of("unknown") == LOOKUP_OUTCOME_NONE);
    CHECK(lookup_outcome_of("Succeeded") == LOOKUP_OUTCOME_NONE);
    CHECK(lookup_outcome_of("success") == LOOKUP_OUTCOME_NONE);
    CHECK(lookup_outcome_of("") == LOOKUP_OUTCOME_NONE);
    CHECK(lookup_outcome_of(NULL) == LOOKUP_OUTCOME_NONE);
    /* Each end has its mark, the last lookup back; what is no evidence marks nothing. */
    CHECK(eye_lookup_mark(LOOKUP_OUTCOME_SUCCEEDED, 0) == EYES_SCENE_LOOKUP_DONE);
    CHECK(eye_lookup_mark(LOOKUP_OUTCOME_PREPARED, 0) == EYES_SCENE_LOOKUP_READY);
    CHECK(eye_lookup_mark(LOOKUP_OUTCOME_FAILED, 0) == EYES_SCENE_LOOKUP_FAILED);
    CHECK(eye_lookup_mark(LOOKUP_OUTCOME_NONE, 0) == EYES_SCENE_NONE);
    CHECK(eye_lookup_mark((lookup_outcome_t)LOOKUP_OUTCOME_COUNT, 0) == EYES_SCENE_NONE);
    CHECK(eye_lookup_mark((lookup_outcome_t)-1, 0) == EYES_SCENE_NONE);
    /* While another lookup still runs the eyes stay on the work: a blink, whatever the end. */
    CHECK(eye_lookup_mark(LOOKUP_OUTCOME_SUCCEEDED, 1) == EYES_SCENE_BLINK);
    CHECK(eye_lookup_mark(LOOKUP_OUTCOME_PREPARED, 2) == EYES_SCENE_BLINK);
    CHECK(eye_lookup_mark(LOOKUP_OUTCOME_FAILED, 1) == EYES_SCENE_BLINK);
    CHECK(eye_lookup_mark(LOOKUP_OUTCOME_NONE, 1) == EYES_SCENE_NONE);
}

/* A session played tick by tick, as the application does: the state the eyes are given, and
 * whether the turn is handed over at that tick. */
static bool s_handed;

static eyes_state_t tick(float mic, float voice, int lookups, int64_t now)
{
    const eyes_state_t state = live(mic, voice, lookups, now);
    s_handed = eye_hand_over(&m, state, now);
    return state;
}

/* The agent's voice from `from` to `until` (a tick every 100 ms); returns how many times the
 * turn was handed over meanwhile. */
static int speak(int64_t from, int64_t until)
{
    int handed = 0;
    for (int64_t now = from; now < until; now += 100) {
        tick(QUIET, LOUD, 0, now);
        handed += s_handed ? 1 : 0;
    }
    return handed;
}

static int silence(int64_t from, int64_t until)
{
    int handed = 0;
    for (int64_t now = from; now < until; now += 100) {
        tick(QUIET, QUIET, 0, now);
        handed += s_handed ? 1 : 0;
    }
    return handed;
}

static void the_turn_is_handed_over_once_lia_has_finished(void)
{
    eye_mapping_init(&m);
    /* Nobody spoke yet: a silence hands nothing over. */
    CHECK(silence(0, 5000) == 0);
    /* LIA speaks for three seconds, its last word at 7900. */
    CHECK(speak(5000, 8000) == 0);
    /* Not while its voice still counts, nor in the silence that could be a pause... */
    CHECK(silence(8000, 7900 + EYES_HAND_OVER_AFTER_MS) == 0);
    /* ... then, once: « over to you », on an attentive face. */
    CHECK(tick(QUIET, QUIET, 0, 7900 + EYES_HAND_OVER_AFTER_MS) == EYES_ATTENTIVE);
    CHECK(s_handed);
    CHECK(silence(8000 + EYES_HAND_OVER_AFTER_MS, 30000) == 0);
    /* Its next answer is handed over as the first was. */
    CHECK(speak(30000, 31000) == 0);
    CHECK(silence(31000, 40000) == 1);
}

static void a_pause_in_a_sentence_hands_nothing_over(void)
{
    eye_mapping_init(&m);
    CHECK(speak(1000, 3000) == 0);
    /* A breath between two sentences, a little shorter than the wait: nothing; and the wait
     * starts again from the last word. */
    CHECK(silence(3000, 2900 + EYES_HAND_OVER_AFTER_MS) == 0);
    CHECK(speak(2900 + EYES_HAND_OVER_AFTER_MS, 6000) == 0);
    CHECK(silence(6000, 5900 + EYES_HAND_OVER_AFTER_MS) == 0);
    CHECK(silence(5900 + EYES_HAND_OVER_AFTER_MS, 12000) == 1);
}

static void a_person_who_takes_the_turn_is_handed_nothing(void)
{
    eye_mapping_init(&m);
    CHECK(speak(1000, 3000) == 0);
    /* The person answers before the wait is over: the turn is theirs already. */
    CHECK(tick(LOUD, QUIET, 0, 3500) == EYES_HEARING);
    CHECK(!s_handed);
    CHECK(silence(3600, 20000) == 0);
    /* They speak over LIA's last words (both at once): still LIA's turn to end. */
    eye_mapping_init(&m);
    CHECK(speak(1000, 3000) == 0);
    tick(LOUD, LOUD, 0, 3000);
    CHECK(!s_handed);
    CHECK(silence(3100, 12000) == 1);
}

static void a_lookup_is_no_end_of_a_turn(void)
{
    eye_mapping_init(&m);
    /* « Let me look »... and a lookup of five seconds: no silence of LIA's is a turn's end
     * while it works. */
    CHECK(speak(1000, 2000) == 0);
    int handed = 0;
    for (int64_t now = 2000; now < 7000; now += 100) {
        CHECK(tick(QUIET, QUIET, 1, now) == EYES_LOOKUP_GENERIC);
        handed += s_handed ? 1 : 0;
    }
    CHECK(handed == 0);
    /* Back from it, LIA owes its answer: the eyes think, they do not hand the turn over... */
    CHECK(tick(QUIET, QUIET, 0, 7000) == EYES_THINKING);
    CHECK(!s_handed);
    CHECK(silence(7100, 7500) == 0);
    /* ... the answer comes, and its end is handed over. */
    CHECK(tick(QUIET, LOUD, 0, 7500) == EYES_SPEAKING);
    CHECK(speak(7600, 9000) == 0);
    CHECK(silence(9000, 20000) == 1);
    /* An answer that never comes: the eyes think their while, then the turn is the person's. */
    eye_mapping_init(&m);
    CHECK(speak(1000, 2000) == 0);
    tick(QUIET, QUIET, 1, 2000);
    tick(QUIET, QUIET, 1, 6900);
    CHECK(tick(QUIET, QUIET, 0, 7000) == EYES_THINKING);
    CHECK(tick(QUIET, QUIET, 0, 6900 + EYES_THINKING_MAX_MS - 100) == EYES_THINKING);
    CHECK(!s_handed);
    CHECK(tick(QUIET, QUIET, 0, 6900 + EYES_THINKING_MAX_MS) == EYES_ATTENTIVE);
    CHECK(s_handed);
}

static void a_session_that_ends_owes_no_turn(void)
{
    eye_mapping_init(&m);
    CHECK(speak(1000, 3000) == 0);
    /* The session closes on LIA's last word, and another opens later: nothing is owed there. */
    CHECK(eye_state(&m, LISTEN_CLOSING, QUIET, QUIET, 0, LOOKUP_FAMILY_UNKNOWN, 3100) ==
          EYES_ENDING);
    CHECK(!eye_hand_over(&m, EYES_ENDING, 3100));
    CHECK(eye_state(&m, LISTEN_IDLE, QUIET, QUIET, 0, LOOKUP_FAMILY_UNKNOWN, 5000) == EYES_IDLE);
    CHECK(!eye_hand_over(&m, EYES_IDLE, 5000));
    CHECK(silence(60000, 70000) == 0);
    /* And a state that is not the attentive one is never an end of turn, whatever is owed. */
    eye_mapping_init(&m);
    CHECK(speak(1000, 3000) == 0);
    CHECK(!eye_hand_over(&m, EYES_SPEAKING, 20000));
    CHECK(!eye_hand_over(&m, EYES_THINKING, 20000));
    CHECK(eye_hand_over(&m, EYES_ATTENTIVE, 20000));
}

static void a_level_is_read_from_silence_to_a_loud_voice(void)
{
    CHECK_NEAR(eye_level_of(QUIET), 0.0f, 0.0001f);
    CHECK_NEAR(eye_level_of(EYES_LEVEL_FLOOR_DBFS), 0.0f, 0.0001f);
    CHECK_NEAR(eye_level_of(EYES_LEVEL_TOP_DBFS), 1.0f, 0.0001f);
    CHECK_NEAR(eye_level_of(0.0f), 1.0f, 0.0001f);
    CHECK_NEAR(eye_level_of((EYES_LEVEL_FLOOR_DBFS + EYES_LEVEL_TOP_DBFS) / 2.0f), 0.5f, 0.0001f);
}

int main(void)
{
    RUN(a_level_is_read_from_silence_to_a_loud_voice);
    RUN(the_phase_shows_outside_a_live_session);
    RUN(a_quiet_live_session_is_attentive);
    RUN(the_person_speaking_is_heard_and_held);
    RUN(thinking_lasts_until_the_answer_or_its_while);
    RUN(the_agents_voice_comes_before_the_person);
    RUN(a_lookup_in_flight_shows_its_family);
    RUN(every_family_has_a_face_of_its_own);
    RUN(lias_family_words_are_read);
    RUN(only_evidence_marks_a_lookup);
    RUN(the_turn_is_handed_over_once_lia_has_finished);
    RUN(a_pause_in_a_sentence_hands_nothing_over);
    RUN(a_person_who_takes_the_turn_is_handed_nothing);
    RUN(a_lookup_is_no_end_of_a_turn);
    RUN(a_session_that_ends_owes_no_turn);
    return test_summary("test_eye_mapping");
}

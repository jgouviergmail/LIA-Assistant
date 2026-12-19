/* sources: components/voice_link/src components/json_lite/src */
/*
 * The turns of a half-duplex conversation (the owner's decision, 2026-12-17: no echo cancelling
 * for now). The microphone is closed while the speaker sounds the agent's voice, and a tail after
 * its last sound (the speaker's buffer, the room's echo). A touch while the agent is heard cuts its
 * answer short: what is left of it is played as silence while it still arrives, the microphone
 * opening a tail after the last sound; a new answer is heard again.
 */
#include <stdbool.h>
#include <stdint.h>

#include "constants.h"
#include "test.h"
#include "voice_link/turn_gate.h"

#define LOUD (VOICE_TURN_VOICE_DBFS + 10.0f)
#define SOFT (VOICE_TURN_VOICE_DBFS - 0.5f)

static turn_gate_t g;

static void the_microphone_is_open_until_the_agent_speaks(void)
{
    turn_gate_init(&g, 1000);
    CHECK(turn_gate_mic_open(&g, 1000) && !turn_gate_heard(&g, 1000));
    /* A quiet frame (a breath, comfort noise) is played and closes nothing. */
    CHECK(!turn_gate_play(&g, SOFT, 1100));
    CHECK(turn_gate_mic_open(&g, 1100) && !turn_gate_heard(&g, 1100));
    CHECK(!turn_gate_play(&g, VOICE_TURN_VOICE_DBFS, 1200));
    CHECK(!turn_gate_mic_open(&g, 1200) && turn_gate_heard(&g, 1200));
}

static void the_microphone_reopens_a_tail_after_the_voice(void)
{
    turn_gate_init(&g, 0);
    CHECK(!turn_gate_play(&g, LOUD, 5000));
    /* A pause shorter than the tail keeps it closed; quiet frames in it change nothing. */
    CHECK(!turn_gate_play(&g, SOFT, 5000 + VOICE_TURN_TAIL_MS / 2));
    CHECK(!turn_gate_play(&g, LOUD, 5000 + VOICE_TURN_TAIL_MS - 1));
    CHECK(!turn_gate_mic_open(&g, 5000 + 2 * VOICE_TURN_TAIL_MS - 2));
    CHECK(turn_gate_mic_open(&g, 5000 + 2 * VOICE_TURN_TAIL_MS - 1));
    CHECK(!turn_gate_heard(&g, 5000 + 2 * VOICE_TURN_TAIL_MS - 1));
}

static void a_touch_while_it_is_heard_cuts_its_answer(void)
{
    turn_gate_init(&g, 0);
    CHECK(!turn_gate_play(&g, LOUD, 2000));
    CHECK(turn_gate_interrupt(&g, 2100));
    /* The answer still arriving plays as silence... */
    CHECK(turn_gate_play(&g, LOUD, 2120));
    CHECK(turn_gate_play(&g, SOFT, 2140));
    /* ... and the microphone opens a tail after the last sound (what the speaker still held, the
     * room's echo), not later: the muted answer sounds nothing. */
    CHECK(!turn_gate_mic_open(&g, 2000 + VOICE_TURN_TAIL_MS - 1));
    CHECK(turn_gate_play(&g, LOUD, 2000 + VOICE_TURN_TAIL_MS));
    CHECK(turn_gate_mic_open(&g, 2000 + VOICE_TURN_TAIL_MS));
    /* Nothing sounded since: a second touch cuts nothing. */
    CHECK(!turn_gate_interrupt(&g, 2200));
    CHECK(!turn_gate_heard(&g, 2000 + VOICE_TURN_TAIL_MS));
}

static void a_touch_in_the_tail_cuts_what_is_left_of_the_answer(void)
{
    turn_gate_init(&g, 0);
    CHECK(!turn_gate_play(&g, LOUD, 1000));
    CHECK(turn_gate_interrupt(&g, 1000 + VOICE_TURN_TAIL_MS - 1));
    /* The answer goes on after its pause: still the cut one. */
    CHECK(turn_gate_play(&g, LOUD, 1000 + VOICE_TURN_TAIL_MS + 100));
    CHECK(turn_gate_mic_open(&g, 1000 + VOICE_TURN_TAIL_MS + 100));
}

static void a_continuation_within_the_guard_is_still_the_cut_answer(void)
{
    turn_gate_init(&g, 0);
    CHECK(!turn_gate_play(&g, LOUD, 1000));
    CHECK(turn_gate_interrupt(&g, 1100));
    /* The agent has not heard the cut yet: after a pause, its answer goes on, muted. */
    const uint32_t later = 1100 + VOICE_TURN_GUARD_MS;
    CHECK(turn_gate_play(&g, LOUD, later));
    CHECK(turn_gate_mic_open(&g, later));
    CHECK(turn_gate_play(&g, LOUD, later + 200));
    CHECK(turn_gate_mic_open(&g, later + 200));
}

static void a_new_answer_after_the_guard_is_heard(void)
{
    turn_gate_init(&g, 0);
    CHECK(!turn_gate_play(&g, LOUD, 1000));
    CHECK(turn_gate_interrupt(&g, 1100));
    const uint32_t answer = 1100 + VOICE_TURN_GUARD_MS + 1;
    CHECK(!turn_gate_play(&g, LOUD, answer));
    CHECK(turn_gate_heard(&g, answer) && !turn_gate_mic_open(&g, answer));
    /* ... and it may be cut short in its turn. */
    CHECK(turn_gate_interrupt(&g, answer + 100));
    CHECK(turn_gate_play(&g, LOUD, answer + 120));
}

static void an_answer_that_never_stops_is_heard_after_the_longest_mute(void)
{
    turn_gate_init(&g, 0);
    CHECK(!turn_gate_play(&g, LOUD, 1000));
    CHECK(turn_gate_interrupt(&g, 1000));
    bool muted_all_along = true;
    for (uint32_t t = 1020; t < 1000 + VOICE_TURN_MUTE_MAX_MS; t += 20) {
        muted_all_along = muted_all_along && turn_gate_play(&g, LOUD, t);
    }
    CHECK(muted_all_along);
    CHECK(turn_gate_mic_open(&g, 1000 + VOICE_TURN_MUTE_MAX_MS - 1));
    const uint32_t end = 1000 + VOICE_TURN_MUTE_MAX_MS;
    CHECK(!turn_gate_play(&g, LOUD, end));
    CHECK(turn_gate_heard(&g, end) && !turn_gate_mic_open(&g, end));
    CHECK(turn_gate_interrupt(&g, end + 20) && turn_gate_play(&g, LOUD, end + 40));
}

static void a_touch_while_it_is_silent_cuts_nothing(void)
{
    turn_gate_init(&g, 0);
    CHECK(!turn_gate_interrupt(&g, 100));
    CHECK(turn_gate_mic_open(&g, 100));
    CHECK(!turn_gate_play(&g, LOUD, 1000));
    CHECK(!turn_gate_interrupt(&g, 1000 + VOICE_TURN_TAIL_MS));
    CHECK(!turn_gate_play(&g, LOUD, 5000) && turn_gate_heard(&g, 5000));
}

static void a_new_session_forgets_the_last_cut(void)
{
    turn_gate_init(&g, 0);
    CHECK(!turn_gate_play(&g, LOUD, 100));
    CHECK(turn_gate_interrupt(&g, 150));
    turn_gate_init(&g, 200);
    CHECK(turn_gate_mic_open(&g, 200));
    CHECK(!turn_gate_play(&g, LOUD, 250) && turn_gate_heard(&g, 250));
}

static void the_clock_wrapping_round_changes_nothing(void)
{
    const uint32_t start = UINT32_MAX - 100;
    turn_gate_init(&g, start);
    CHECK(!turn_gate_play(&g, LOUD, start));
    CHECK(!turn_gate_mic_open(&g, start + 50));
    CHECK(!turn_gate_mic_open(&g, start + VOICE_TURN_TAIL_MS - 1));
    CHECK(turn_gate_mic_open(&g, start + VOICE_TURN_TAIL_MS));
    CHECK(!turn_gate_play(&g, LOUD, start + 200));
    CHECK(turn_gate_interrupt(&g, start + 300));
    CHECK(turn_gate_play(&g, LOUD, start + 300 + VOICE_TURN_GUARD_MS));
    CHECK(turn_gate_mic_open(&g, start + 300 + VOICE_TURN_GUARD_MS));
    const uint32_t answer = start + 300 + VOICE_TURN_GUARD_MS + VOICE_TURN_TAIL_MS + 1;
    CHECK(!turn_gate_play(&g, LOUD, answer) && turn_gate_heard(&g, answer));
}

int main(void)
{
    RUN(the_microphone_is_open_until_the_agent_speaks);
    RUN(the_microphone_reopens_a_tail_after_the_voice);
    RUN(a_touch_while_it_is_heard_cuts_its_answer);
    RUN(a_touch_in_the_tail_cuts_what_is_left_of_the_answer);
    RUN(a_continuation_within_the_guard_is_still_the_cut_answer);
    RUN(a_new_answer_after_the_guard_is_heard);
    RUN(an_answer_that_never_stops_is_heard_after_the_longest_mute);
    RUN(a_touch_while_it_is_silent_cuts_nothing);
    RUN(a_new_session_forgets_the_last_cut);
    RUN(the_clock_wrapping_round_changes_nothing);
    return test_summary("test_turn_gate");
}

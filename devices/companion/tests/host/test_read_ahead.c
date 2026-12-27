/* sources: components/voice_link/src components/json_lite/src */
/*
 * An answer sent at once is taken in by steps, one more each time the core has run out of other
 * work: its other tasks keep their turn, whatever the size of the pieces it comes in, and the
 * voice goes on even on a core that never rests.
 */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "constants.h"
#include "test.h"
#include "voice_link/read_ahead.h"

#define STEP ((size_t)VOICE_AHEAD_MS)
#define ANSWER_MS ((size_t)75000)

/* What providers send at a time. */
static const size_t k_pieces_ms[] = {20, 100, 250};
#define PIECES (sizeof(k_pieces_ms) / sizeof(k_pieces_ms[0]))

/* A voice, in milliseconds of it: an answer with no end to it, sent as fast as it is taken. */
typedef struct {
    read_ahead_t ahead;
    size_t piece;
    size_t waits;
} voice_t;

static voice_t voice_of(size_t piece_ms)
{
    return (voice_t){.ahead = READ_AHEAD_START, .piece = piece_ms};
}

static bool take(voice_t *v, bool rested)
{
    const bool taken =
        v->waits < ANSWER_MS && read_ahead_takes(&v->ahead, v->waits + v->piece, STEP, rested);
    v->waits += taken ? v->piece : 0;
    return taken;
}

/* All that is taken without the core resting again; how much. */
static size_t take_on(voice_t *v)
{
    const size_t from = v->waits;
    while (take(v, false)) {
    }
    return v->waits - from;
}

static void one_step_is_taken_without_a_rest(void)
{
    for (size_t i = 0; i < PIECES; i++) {
        voice_t v = voice_of(k_pieces_ms[i]);
        const size_t taken = take_on(&v);
        CHECK(taken >= STEP);
        CHECK(taken <= STEP + v.piece);
    }
}

static void each_rest_gives_one_more(void)
{
    for (size_t i = 0; i < PIECES; i++) {
        voice_t v = voice_of(k_pieces_ms[i]);
        take_on(&v);
        for (int rests = 0; rests < 40; rests++) {
            const size_t from = v.waits;
            CHECK(take(&v, true));
            take_on(&v);
            CHECK(v.waits - from >= STEP);
            CHECK(v.waits - from <= STEP + v.piece);
        }
    }
}

static void what_is_heard_is_taken_again_on_a_core_that_never_rests(void)
{
    for (size_t i = 0; i < PIECES; i++) {
        voice_t v = voice_of(k_pieces_ms[i]);
        take_on(&v);
        for (size_t heard = 0; heard < 60000; heard += VOICE_PLAY_BLOCK_MS) {
            v.waits -= VOICE_PLAY_BLOCK_MS;
            take_on(&v);
            CHECK(v.waits + v.piece >= STEP);
            CHECK(v.waits <= STEP + v.piece);
        }
    }
}

/* What had been taken of an answer that is cut gives the next one nothing. */
static void after_a_cut_the_next_answer_takes_one_step_too(void)
{
    for (size_t i = 0; i < PIECES; i++) {
        voice_t v = voice_of(k_pieces_ms[i]);
        for (int rests = 0; rests < 40; rests++) {
            take(&v, true);
            take_on(&v);
        }
        CHECK(v.waits >= 40 * STEP);
        v.waits = 0;
        const size_t taken = take_on(&v);
        CHECK(taken >= STEP);
        CHECK(taken <= STEP + v.piece);
    }
}

static void a_piece_longer_than_a_step_never_breaks_the_voice(void)
{
    voice_t v = voice_of(4 * STEP);
    CHECK(take_on(&v) > 0);
    for (size_t heard = 0; heard < 60000; heard += VOICE_PLAY_BLOCK_MS) {
        CHECK(v.waits >= VOICE_PLAY_BLOCK_MS);
        v.waits -= VOICE_PLAY_BLOCK_MS;
        take_on(&v);
        CHECK(v.waits <= v.piece + STEP);
    }
}

int main(void)
{
    RUN(one_step_is_taken_without_a_rest);
    RUN(each_rest_gives_one_more);
    RUN(what_is_heard_is_taken_again_on_a_core_that_never_rests);
    RUN(after_a_cut_the_next_answer_takes_one_step_too);
    RUN(a_piece_longer_than_a_step_never_breaks_the_voice);
    return test_summary("test_read_ahead");
}

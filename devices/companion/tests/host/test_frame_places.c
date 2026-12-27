/* sources: components/livekit_trial/portable */
/* Which place of a frame each input of the converter is (livekit_trial/frame_places.h): the
 * decision held on levels as a bench measures them, clean, doubtful and contradictory. */
#include <math.h>
#include <stdbool.h>
#include <string.h>

#include "livekit_trial/frame_places.h"
#include "test.h"

#define LEAST_DB 10.0f

/* A quiet room read with no input raised: the two microphones' places a little over the others. */
static const float k_floor[FRAME_PLACES] = {-90.0f, -84.0f, -96.0f, -85.0f};

/* The levels with each input raised alone, as the ES7210 sends its inputs read two samples a
 * word: the third input (the speaker's signal) first, then the first, the fourth, the second. */
static void as_the_converter_sends(float raised[FRAME_INPUTS][FRAME_PLACES])
{
    for (int input = 0; input < FRAME_INPUTS; input++) {
        memcpy(raised[input], k_floor, sizeof k_floor);
    }
    raised[0][1] = -52.0f; /* the first microphone: its place 32 dB up */
    raised[1][3] = -50.0f; /* the second: 35 dB up */
    raised[2][0] = -68.0f; /* the third input, nothing played: its own noise, 22 dB up */
}

static void each_input_has_the_place_that_followed_it(void)
{
    float raised[FRAME_INPUTS][FRAME_PLACES];
    as_the_converter_sends(raised);
    frame_places_t found;
    CHECK(frame_places_find(k_floor, raised, LEAST_DB, &found));
    CHECK(found.place[0] == 1);
    CHECK(found.place[1] == 3);
    CHECK(found.place[2] == 0);
    CHECK_NEAR(found.rise_db[0], 32.0f, 0.01f);
    CHECK_NEAR(found.rise_db[1], 35.0f, 0.01f);
    CHECK_NEAR(found.rise_db[2], 22.0f, 0.01f);
    /* The pair of a word: the first input's place and the third's are one word's. */
    CHECK(frame_place_of_the_same_word(found.place[0]) == found.place[2]);
    CHECK(frame_place_of_the_same_word(0) == 1);
    CHECK(frame_place_of_the_same_word(1) == 0);
    CHECK(frame_place_of_the_same_word(2) == 3);
    CHECK(frame_place_of_the_same_word(3) == 2);
    /* What is no place has no pair. */
    CHECK(frame_place_of_the_same_word(-1) == FRAME_NO_PLACE);
    CHECK(frame_place_of_the_same_word(FRAME_PLACES) == FRAME_NO_PLACE);
    CHECK(frame_place_of_the_same_word(FRAME_NO_PLACE) == FRAME_NO_PLACE);
}

/* Any other order of the places is found the same: nothing is assumed of the order. */
static void no_order_of_the_places_is_assumed(void)
{
    static const int k_orders[][FRAME_INPUTS] = {
        {0, 1, 2}, {0, 2, 1}, {1, 0, 3}, {2, 3, 0}, {3, 2, 1}, {3, 0, 2},
    };
    for (size_t o = 0; o < sizeof k_orders / sizeof k_orders[0]; o++) {
        float raised[FRAME_INPUTS][FRAME_PLACES];
        for (int input = 0; input < FRAME_INPUTS; input++) {
            memcpy(raised[input], k_floor, sizeof k_floor);
            raised[input][k_orders[o][input]] += 25.0f;
        }
        frame_places_t found;
        CHECK(frame_places_find(k_floor, raised, LEAST_DB, &found));
        for (int input = 0; input < FRAME_INPUTS; input++) {
            CHECK(found.place[input] == k_orders[o][input]);
        }
    }
}

/* An input that moves no place enough has none, and the others keep theirs: the answer is no,
 * with what was found. */
static void an_input_that_moves_nothing_has_no_place(void)
{
    float raised[FRAME_INPUTS][FRAME_PLACES];
    as_the_converter_sends(raised);
    raised[2][0] = k_floor[0] + 9.9f; /* under the least */
    frame_places_t found;
    CHECK(!frame_places_find(k_floor, raised, LEAST_DB, &found));
    CHECK(found.place[0] == 1);
    CHECK(found.place[1] == 3);
    CHECK(found.place[2] == FRAME_NO_PLACE);
    CHECK_NEAR(found.rise_db[2], 9.9f, 0.01f); /* the most any place did */
    /* Just at the least, it is found. */
    raised[2][0] = k_floor[0] + LEAST_DB;
    CHECK(frame_places_find(k_floor, raised, LEAST_DB, &found));
    CHECK(found.place[2] == 0);
}

/* One input, one place: an input with which two places rise (a wire that reaches two, a sound
 * in the room meanwhile) has none. */
static void an_input_that_moves_two_places_has_none(void)
{
    float raised[FRAME_INPUTS][FRAME_PLACES];
    as_the_converter_sends(raised);
    raised[0][3] = k_floor[3] + 16.0f; /* half of the 32 dB its own place rose */
    frame_places_t found;
    CHECK(!frame_places_find(k_floor, raised, LEAST_DB, &found));
    CHECK(found.place[0] == FRAME_NO_PLACE);
    CHECK(found.place[1] == 3);
    CHECK(found.place[2] == 0);
    /* A little under half, the other place is a neighbour's leak: found. */
    raised[0][3] = k_floor[3] + 15.9f;
    CHECK(frame_places_find(k_floor, raised, LEAST_DB, &found));
    CHECK(found.place[0] == 1);
}

/* Two inputs that claim the same place have none, either of them: one of the two is read wrong
 * and nothing says which. */
static void two_inputs_never_share_a_place(void)
{
    float raised[FRAME_INPUTS][FRAME_PLACES];
    as_the_converter_sends(raised);
    memcpy(raised[1], k_floor, sizeof k_floor);
    raised[1][1] = -50.0f; /* the second microphone seen at the first's place */
    frame_places_t found;
    CHECK(!frame_places_find(k_floor, raised, LEAST_DB, &found));
    CHECK(found.place[0] == FRAME_NO_PLACE);
    CHECK(found.place[1] == FRAME_NO_PLACE);
    CHECK(found.place[2] == 0);
}

/* A level that is no number is no rise, and a least of nothing or less finds nothing. */
static void what_is_no_number_finds_nothing(void)
{
    float raised[FRAME_INPUTS][FRAME_PLACES];
    as_the_converter_sends(raised);
    raised[0][1] = NAN;
    frame_places_t found;
    CHECK(!frame_places_find(k_floor, raised, LEAST_DB, &found));
    CHECK(found.place[0] == FRAME_NO_PLACE);
    as_the_converter_sends(raised);
    float floor[FRAME_PLACES];
    memcpy(floor, k_floor, sizeof floor);
    floor[1] = NAN;
    CHECK(!frame_places_find(floor, raised, LEAST_DB, &found));
    CHECK(found.place[0] == FRAME_NO_PLACE);
    CHECK(found.place[1] == 3);
    /* A place that reads no number is left out, wherever it is: the others are still told. */
    as_the_converter_sends(raised);
    memcpy(floor, k_floor, sizeof floor);
    floor[2] = NAN; /* the fourth input's place, which no input is at */
    CHECK(frame_places_find(floor, raised, LEAST_DB, &found));
    CHECK(found.place[0] == 1 && found.place[1] == 3 && found.place[2] == 0);
    floor[2] = k_floor[2];
    floor[0] = NAN; /* the first place read: the inputs at the others are found all the same */
    CHECK(!frame_places_find(floor, raised, LEAST_DB, &found));
    CHECK(found.place[0] == 1 && found.place[1] == 3 && found.place[2] == FRAME_NO_PLACE);
    as_the_converter_sends(raised);
    CHECK(!frame_places_find(k_floor, raised, 0.0f, &found));
    CHECK(!frame_places_find(k_floor, raised, -3.0f, &found));
    CHECK(!frame_places_find(k_floor, raised, NAN, &found));
    for (int input = 0; input < FRAME_INPUTS; input++) {
        CHECK(found.place[input] == FRAME_NO_PLACE);
    }
}

int main(void)
{
    RUN(each_input_has_the_place_that_followed_it);
    RUN(no_order_of_the_places_is_assumed);
    RUN(an_input_that_moves_nothing_has_no_place);
    RUN(an_input_that_moves_two_places_has_none);
    RUN(two_inputs_never_share_a_place);
    RUN(what_is_no_number_finds_nothing);
    return test_summary("test_frame_places");
}

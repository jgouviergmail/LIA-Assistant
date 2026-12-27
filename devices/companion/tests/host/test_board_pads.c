/* sources: components/board/src */
/* The pads a board leaves unused (board/board_pads.h): their inputs are switched off for good,
 * so that none is left an open input (the chip restarts on waking from a sleep when such a pad
 * takes an electrostatic pulse). What a board uses, and what the chip keeps for itself, is never
 * among them. */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "board/board_pads.h"
#include "test.h"

#define COUNT(list) (sizeof(list) / sizeof((list)[0]))

static bool has(uint64_t pads, int pad)
{
    return (pads >> pad & 1u) != 0u;
}

static int how_many(uint64_t pads)
{
    int count = 0;
    for (int pad = 0; pad < 64; pad++) {
        count += has(pads, pad) ? 1 : 0;
    }
    return count;
}

static uint64_t pads_of(const int8_t *list, size_t count)
{
    uint64_t pads = 0;
    for (size_t i = 0; i < count; i++) {
        pads |= 1ULL << list[i];
    }
    return pads;
}

/* A board that uses nothing: every pad the chip has but those it keeps for itself. */
static void the_chip_keeps_its_own_pads_whatever_the_board(void)
{
    const uint64_t unused = board_pads_unused(NULL, 0);
    /* The console's and the flashing's USB link. */
    CHECK(!has(unused, 19) && !has(unused, 20));
    /* Its flash and its extra memory. */
    for (int pad = 26; pad <= 37; pad++) {
        CHECK(!has(unused, pad));
    }
    /* Pads the chip does not have. */
    for (int pad = 22; pad <= 25; pad++) {
        CHECK(!has(unused, pad));
    }
    for (int pad = 49; pad < 64; pad++) {
        CHECK(!has(unused, pad));
    }
    /* Every other one, first and last included. */
    CHECK(has(unused, 0) && has(unused, 18) && has(unused, 21) && has(unused, 38) &&
          has(unused, 48));
    CHECK(how_many(unused) == BOARD_PADS - 4 - 2 - 12);
}

/* What a board uses is never switched off, and nothing else is kept. */
static void what_a_board_uses_is_never_switched_off(void)
{
    const int8_t used[] = {0, 18, 21, 38, 48};
    const uint64_t unused = board_pads_unused(used, COUNT(used));
    for (size_t i = 0; i < COUNT(used); i++) {
        CHECK(!has(unused, used[i]));
    }
    CHECK(unused == (board_pads_unused(NULL, 0) & ~pads_of(used, COUNT(used))));
    CHECK(has(unused, 1) && has(unused, 17) && has(unused, 39) && has(unused, 47));
}

/* A line a board does not have (no pad: -1), a number that is no pad, a pad named twice or one
 * of the chip's own: none changes what the others are. */
static void a_line_a_board_does_not_have_changes_nothing(void)
{
    const int8_t plain[] = {4, 5};
    const int8_t odd[] = {-1, 4, 49, 5, 64, 4, 127, -128, 19, 30, 23};
    CHECK(board_pads_unused(odd, COUNT(odd)) == board_pads_unused(plain, COUNT(plain)));
    CHECK(board_pads_unused(odd, 0) == board_pads_unused(NULL, 0));
}

/* The round board's lines, as its profile has them (boards/waveshare_amoled_1_75c.c, and the
 * bus every board shares): the eleven pads it leaves are the ones switched off. */
static void the_round_board_leaves_eleven_pads(void)
{
    const int8_t used[] = {15, 14, 38, 12, 4, 5, 6, 7, 1, 13, 11, 2, 0, 3, 16, 9, 45, 8, 10, 46};
    const int8_t left[] = {17, 18, 21, 39, 40, 41, 42, 43, 44, 47, 48};
    CHECK(board_pads_unused(used, COUNT(used)) == pads_of(left, COUNT(left)));
}

/* The 1.8's (boards/waveshare_amoled_1_8.c): its resets and its PWR button are its expander's,
 * three pads more are left. */
static void the_1_8_leaves_fourteen_pads(void)
{
    const int8_t used[] = {15, 14, 11, 12, 4, 5, 6, 7, -1, 13, 21, -1, 0, -1, 16, 9, 45, 8, 10, 46};
    const int8_t left[] = {1, 2, 3, 17, 18, 38, 39, 40, 41, 42, 43, 44, 47, 48};
    CHECK(board_pads_unused(used, COUNT(used)) == pads_of(left, COUNT(left)));
}

int main(void)
{
    RUN(the_chip_keeps_its_own_pads_whatever_the_board);
    RUN(what_a_board_uses_is_never_switched_off);
    RUN(a_line_a_board_does_not_have_changes_nothing);
    RUN(the_round_board_leaves_eleven_pads);
    RUN(the_1_8_leaves_fourteen_pads);
    return test_summary("test_board_pads");
}

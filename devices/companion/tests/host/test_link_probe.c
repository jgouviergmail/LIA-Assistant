/* sources: components/net/src */
/*
 * What the network in use carries: a short burst of echoes the access point's side sends back
 * (link_probe.h), played here against links of a known pace.
 */
#include <stdbool.h>
#include <stdint.h>
#include <string.h>

#include "constants.h"
#include "net/link_probe.h"
#include "test.h"

#define ID 0x4C49u

static uint8_t echo[LINK_ECHO_BYTES];
static uint8_t packet[60 + LINK_ECHO_BYTES];
static link_burst_t burst;

/* The Internet checksum of a whole message, its own field included: 0 when it is right. */
static uint16_t checksum_left(const uint8_t *bytes, size_t len)
{
    uint32_t sum = 0;
    for (size_t i = 0; i + 1 < len; i += 2) {
        sum += (uint32_t)bytes[i] << 8 | bytes[i + 1];
    }
    if (len % 2 != 0) {
        sum += (uint32_t)bytes[len - 1] << 8;
    }
    while (sum >> 16 != 0) {
        sum = (sum & 0xFFFFu) + (sum >> 16);
    }
    return (uint16_t)~sum;
}

/* The answer to the echo `number` as the stack hands it: an IPv4 header of `header` bytes, then
 * the same message sent back as a reply. Its length. */
static size_t answer_to(uint16_t number, uint8_t type, uint16_t id, size_t header)
{
    link_echo_write(echo, id, number);
    memset(packet, 0, sizeof(packet));
    packet[0] = (uint8_t)(0x40u | header / 4u);
    packet[9] = 1; /* ICMP */
    memcpy(packet + header, echo, sizeof(echo));
    packet[header] = type;
    return header + sizeof(echo);
}

static void an_echo_is_one_any_host_answers(void)
{
    const uint16_t numbers[] = {0, 1, 255, 256, 65535};
    for (size_t i = 0; i < sizeof(numbers) / sizeof(numbers[0]); i++) {
        memset(echo, 0xA5, sizeof(echo));
        link_echo_write(echo, ID, numbers[i]);
        CHECK(echo[0] == 8 && echo[1] == 0); /* an echo request (RFC 792) */
        CHECK(echo[4] == (ID >> 8) && echo[5] == (ID & 0xFFu));
        CHECK(echo[6] == numbers[i] >> 8 && echo[7] == (numbers[i] & 0xFFu));
        CHECK(checksum_left(echo, sizeof(echo)) == 0);
    }
    /* Whole in one frame of the network: its headers and it, never cut in two. */
    CHECK(20 + sizeof(echo) <= 1500);
}

static void only_the_answer_to_one_of_ours_is_read(void)
{
    uint16_t number = 7;
    size_t len = answer_to(513, 0, ID, 20);
    CHECK(link_echo_read(packet, len, ID, &number) && number == 513);
    len = answer_to(65535, 0, ID, 24); /* a header with options */
    CHECK(link_echo_read(packet, len, ID, &number) && number == 65535);
    /* As much of it as was kept: its two headers are enough. */
    CHECK(link_echo_read(packet, 24 + 8, ID, &number) && number == 65535);
    number = 7;
    len = answer_to(513, 8, ID, 20); /* a request: another host asks us */
    CHECK(!link_echo_read(packet, len, ID, &number));
    len = answer_to(513, 0, ID + 1u, 20); /* another program's */
    CHECK(!link_echo_read(packet, len, ID, &number));
    len = answer_to(513, 0, ID, 20);
    CHECK(!link_echo_read(packet, 27, ID, &number)); /* cut inside its header */
    CHECK(!link_echo_read(packet, 0, ID, &number));
    packet[9] = 17; /* not even an ICMP message */
    CHECK(!link_echo_read(packet, len, ID, &number));
    len = answer_to(513, 0, ID, 20);
    packet[0] = 0x4F; /* a header said longer than what came */
    CHECK(!link_echo_read(packet, 40, ID, &number));
    packet[0] = 0x44; /* and one shorter than any */
    CHECK(!link_echo_read(packet, len, ID, &number));
    CHECK(number == 7); /* nothing was written */
}

/* A link that takes `pace_us` to carry one echo there and back, one after the other, after
 * `delay_us` of its own; `loses` of every `out_of` are lost on the way. Plays a burst on it, a
 * turn every millisecond, and says what it carried, in bytes per second. */
static int32_t played_on(uint32_t pace_us, uint32_t delay_us, uint32_t loses, uint32_t out_of,
                         int64_t *lasted_ms)
{
    enum { ROAD_MAX = 4096 };
    static struct {
        int64_t back_us;
        uint16_t number;
        bool lost;
    } road[ROAD_MAX];
    size_t gone = 0;
    size_t read = 0;
    int64_t free_at_us = 0;
    uint32_t draw = 2463534242u;
    link_burst_start(&burst, 65530u, 1000);
    int64_t now_ms = 1000;
    while (!link_burst_over(&burst, now_ms)) {
        const int64_t now_us = now_ms * 1000;
        while (read < gone && road[read].back_us <= now_us) {
            if (!road[read].lost) {
                link_burst_answered(&burst, road[read].number);
            }
            read++;
        }
        uint16_t number;
        while (gone < ROAD_MAX && link_burst_next(&burst, now_ms, &number)) {
            draw ^= draw << 13;
            draw ^= draw >> 17;
            draw ^= draw << 5;
            free_at_us = (free_at_us > now_us ? free_at_us : now_us) + pace_us;
            road[gone].back_us = free_at_us + delay_us;
            road[gone].number = number;
            road[gone].lost = out_of > 0 && draw % out_of < loses;
            gone++;
        }
        now_ms++;
    }
    *lasted_ms = now_ms - 1000;
    return link_burst_carried(&burst, now_ms);
}

static void a_burst_tells_the_pace_of_the_link(void)
{
    /* What each pace carries: one echo's bytes in its time. */
    const uint32_t carried[] = {10000, 24000, 45000, 66000, 100000, 200000};
    for (size_t i = 0; i < sizeof(carried) / sizeof(carried[0]); i++) {
        int64_t lasted = 0;
        const uint32_t pace_us = (uint32_t)(1000000ull * LINK_ECHO_BYTES / carried[i]);
        const int32_t said = played_on(pace_us, 2000, 0, 0, &lasted);
        printf("     a link of %u bytes/s: %d said, in %d ms\n", (unsigned)carried[i], (int)said,
               (int)lasted);
        CHECK(fabsf((float)said / (float)carried[i] - 1.0f) < 0.12f);
        CHECK(lasted <= NET_LINK_BURST_MAX_MS);
    }
}

static void a_good_link_answers_at_once(void)
{
    int64_t lasted = 0;
    CHECK(played_on(700, 2000, 0, 0, &lasted) > NET_LINK_PLENTY_BYTES_PER_S);
    CHECK(lasted < 100);
    /* An answer that takes its time to come back (a phone that shares its connection wakes
     * now and then) costs no more than the echoes on their way at once allow. */
    CHECK(played_on(700, 60000, 0, 0, &lasted) > 100000);
}

static void a_few_lost_do_not_hide_a_good_link(void)
{
    int64_t lasted = 0;
    const int32_t said = played_on(2000, 2000, 1, 12, &lasted);
    printf("     one lost in twelve: %d said, in %d ms, %d lost\n", (int)said, (int)lasted,
           burst.lost);
    CHECK(said > 100000);
    CHECK(burst.lost > 0);
}

static void a_link_that_loses_most_carries_little(void)
{
    int64_t lasted = 0;
    const int32_t said = played_on(2000, 2000, 7, 10, &lasted);
    printf("     seven lost in ten: %d said, in %d ms, %d lost\n", (int)said, (int)lasted,
           burst.lost);
    CHECK(said < 45000);
}

static void a_dead_link_carries_nothing_and_ends_in_time(void)
{
    int64_t lasted = 0;
    CHECK(played_on(2000, 0, 1, 1, &lasted) == 0);
    CHECK(lasted == NET_LINK_BURST_MAX_MS);
    CHECK(burst.answered == 0 && burst.lost > 0);
}

static void it_never_has_more_on_the_way_than_the_stack_keeps(void)
{
    link_burst_start(&burst, 0, 0);
    uint16_t number;
    int flying = 0;
    while (link_burst_next(&burst, 0, &number)) {
        CHECK(number == flying);
        flying++;
    }
    CHECK(flying == NET_LINK_WINDOW);
    /* One back, one more goes; and the same answer twice makes room once. */
    link_burst_answered(&burst, 0);
    link_burst_answered(&burst, 0);
    CHECK(burst.answered == 1 && burst.lost == 0);
    CHECK(link_burst_next(&burst, 1, &number) && number == NET_LINK_WINDOW);
    CHECK(!link_burst_next(&burst, 1, &number));
    /* When nothing comes back, those on their way are given up in the end, and others go. */
    CHECK(!link_burst_next(&burst, NET_LINK_LOST_MS - 1, &number));
    CHECK(burst.lost == 0);
    CHECK(link_burst_next(&burst, NET_LINK_LOST_MS, &number) && number == NET_LINK_WINDOW + 1);
    CHECK(burst.lost == NET_LINK_WINDOW - 1); /* the one gone a moment later still flies */
}

static void one_overtaken_is_lost_at_once(void)
{
    link_burst_start(&burst, 65534u, 0); /* the numbers go round in the middle of it */
    uint16_t number;
    while (link_burst_next(&burst, 0, &number)) {
    }
    link_burst_answered(&burst, 1); /* the fourth that went: 65534, 65535 and 0 did not come */
    CHECK(burst.answered == 1 && burst.lost == 3);
    int gone = 0;
    while (link_burst_next(&burst, 0, &number)) {
        gone++;
    }
    CHECK(gone == 4);
    link_burst_answered(&burst, 65535u); /* it comes after all: too late to count */
    CHECK(burst.answered == 1 && burst.lost == 3);
    link_burst_answered(&burst, 2);
    CHECK(burst.answered == 2 && burst.lost == 3);
}

static void an_answer_to_an_earlier_burst_counts_for_nothing(void)
{
    link_burst_start(&burst, 100, 0);
    uint16_t number;
    CHECK(link_burst_next(&burst, 0, &number) && number == 100);
    link_burst_answered(&burst, 99);
    link_burst_answered(&burst, 101); /* nor one that has not gone yet */
    CHECK(burst.answered == 0);
    link_burst_answered(&burst, 100);
    CHECK(burst.answered == 1);
}

/* What a voice's connection lost goes again only once its far end has missed it: a network that
 * loses now and then carries it less than its own pace says. */
static void each_loss_costs_a_round_trip(void)
{
    uint16_t number;
    link_burst_start(&burst, 0, 0);
    while (link_burst_next(&burst, 0, &number)) {
    }
    link_burst_answered(&burst, 0);
    CHECK(link_burst_carried(&burst, 100) == LINK_ECHO_BYTES * 10);
    link_burst_answered(&burst, 3); /* two were overtaken */
    CHECK(burst.lost == 2);
    CHECK(link_burst_carried(&burst, 100) ==
          2 * LINK_ECHO_BYTES * 1000 / (100 + 2 * NET_LINK_LOSS_COST_MS));
    /* On a fast link that loses one in five, a voice in clear samples does not hold; an agent's
     * compressed one does. */
    int64_t lasted = 0;
    const int32_t said = played_on(2000, 2000, 1, 5, &lasted);
    printf("     one lost in five: %d said, in %d ms, %d lost\n", (int)said, (int)lasted,
           burst.lost);
    CHECK(said < 66000 && said > 24000);
}

int main(void)
{
    RUN(an_echo_is_one_any_host_answers);
    RUN(only_the_answer_to_one_of_ours_is_read);
    RUN(a_burst_tells_the_pace_of_the_link);
    RUN(a_good_link_answers_at_once);
    RUN(a_few_lost_do_not_hide_a_good_link);
    RUN(a_link_that_loses_most_carries_little);
    RUN(a_dead_link_carries_nothing_and_ends_in_time);
    RUN(it_never_has_more_on_the_way_than_the_stack_keeps);
    RUN(one_overtaken_is_lost_at_once);
    RUN(an_answer_to_an_earlier_burst_counts_for_nothing);
    RUN(each_loss_costs_a_round_trip);
    return test_summary("test_link_probe");
}

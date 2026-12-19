/* sources: components/sys/src */
/*
 * The bond: what the device remembers of its days with the person. Days counted once each, a
 * hello on the first visit of a day, a reunion after days away, a warmth that grows with the days
 * and falls while they stay away, a surprise a day at most; and two memories that are trusted
 * only when they read as written.
 */
#include <math.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "constants.h"
#include "sys/bond.h"
#include "test.h"

#define DAY_S 86400

static bond_t s_bond;

/* The check this code signs its text with (FNV-1a, 32 bits): part of what the flash holds, and
 * what lets a test write a text this code did not write. */
static uint32_t signed_with(const char *text, size_t count)
{
    uint32_t check = 2166136261u;
    for (size_t i = 0; i < count; i++) {
        check = (check ^ (uint8_t)text[i]) * 16777619u;
    }
    return check;
}

/* The same facts (not the same bytes: what lies between two fields holds nothing). */
static bool same(const bond_t *a, const bond_t *b)
{
    return a->days == b->days && a->last_day == b->last_day && a->surprise_day == b->surprise_day;
}

/* A local time on the n-th day after Friday 18 December 2026, at this hour of the clock. */
static int64_t at(int day, int hour, int minute)
{
    return bond_local_seconds(2026, 12, 18, hour, minute, 0) + (int64_t)day * DAY_S;
}

static void a_date_is_its_seconds_and_a_date_no_calendar_has_is_none(void)
{
    /* Friday 18 December 2026 is the 20 805th day after 1 January 1970. */
    CHECK(bond_local_seconds(2026, 12, 18, 0, 0, 0) == (int64_t)20805 * DAY_S);
    CHECK(bond_local_seconds(2026, 12, 18, 13, 5, 9) ==
          (int64_t)20805 * DAY_S + 13 * 3600 + 5 * 60 + 9);
    /* Leap days: 2028 has one, 2100 has none; a year turns over. */
    CHECK(bond_local_seconds(2028, 3, 1, 0, 0, 0) - bond_local_seconds(2028, 2, 28, 0, 0, 0) ==
          2 * DAY_S);
    CHECK(bond_local_seconds(2100, 3, 1, 0, 0, 0) - bond_local_seconds(2100, 2, 28, 0, 0, 0) ==
          DAY_S);
    CHECK(bond_local_seconds(2027, 1, 1, 0, 0, 0) - bond_local_seconds(2026, 12, 31, 0, 0, 0) ==
          DAY_S);
    /* A clock nobody set (it starts in 1970), and dates no calendar has. */
    CHECK(bond_local_seconds(1970, 1, 1, 0, 0, 30) == BOND_TIME_UNKNOWN);
    CHECK(bond_local_seconds(1999, 12, 31, 23, 59, 59) == BOND_TIME_UNKNOWN);
    CHECK(bond_local_seconds(2000, 1, 1, 0, 0, 0) != BOND_TIME_UNKNOWN);
    CHECK(bond_local_seconds(2026, 0, 10, 0, 0, 0) == BOND_TIME_UNKNOWN);
    CHECK(bond_local_seconds(2026, 13, 10, 0, 0, 0) == BOND_TIME_UNKNOWN);
    CHECK(bond_local_seconds(2026, 6, 0, 0, 0, 0) == BOND_TIME_UNKNOWN);
    CHECK(bond_local_seconds(2026, 6, 32, 0, 0, 0) == BOND_TIME_UNKNOWN);
    CHECK(bond_local_seconds(2026, 6, 10, 24, 0, 0) == BOND_TIME_UNKNOWN);
    CHECK(bond_local_seconds(2026, 6, 10, -1, 0, 0) == BOND_TIME_UNKNOWN);
    CHECK(bond_local_seconds(2026, 6, 10, 0, 60, 0) == BOND_TIME_UNKNOWN);
    CHECK(bond_local_seconds(2026, 6, 10, 0, 0, 61) == BOND_TIME_UNKNOWN);
    CHECK(bond_local_seconds(2026, 6, 10, 0, 0, 60) != BOND_TIME_UNKNOWN); /* a leap second */
}

static void a_day_begins_in_the_small_hours_not_at_midnight(void)
{
    /* One in the morning is still the evening before; the day turns at BOND_DAY_STARTS_HOUR. */
    const int32_t evening = bond_day_of(at(0, 22, 0));
    CHECK(evening > 0);
    CHECK(bond_day_of(at(1, 1, 0)) == evening);
    CHECK(bond_day_of(at(1, BOND_DAY_STARTS_HOUR, 0) - 1) == evening);
    CHECK(bond_day_of(at(1, BOND_DAY_STARTS_HOUR, 0)) == evening + 1);
    CHECK(bond_day_of(at(1, 22, 0)) == evening + 1);
    CHECK(bond_day_of(BOND_TIME_UNKNOWN) == 0);
    CHECK(bond_day_of(-5) == 0);
    /* Any time before time is no time: never a day before the first. */
    CHECK(bond_day_of(-(int64_t)10 * DAY_S) == 0);
    CHECK(bond_day_of(INT64_MIN) == 0);
    CHECK(bond_day_of(0) == 0);
    CHECK(bond_day_of(INT64_MAX) == INT32_MAX);
}

static void the_first_visit_of_a_day_is_counted_and_greeted_once(void)
{
    bond_init(&s_bond);
    CHECK(s_bond.days == 0 && s_bond.last_day == 0 && s_bond.surprise_day == 0);
    /* The very first time: a hello. */
    CHECK(bond_contact(&s_bond, at(0, 9, 0)) == BOND_GREETING_HELLO);
    CHECK(s_bond.days == 1);
    /* Again the same day, as often as they like: nothing more. */
    CHECK(bond_contact(&s_bond, at(0, 9, 1)) == BOND_GREETING_NONE);
    CHECK(bond_contact(&s_bond, at(0, 23, 30)) == BOND_GREETING_NONE);
    CHECK(bond_contact(&s_bond, at(1, 2, 0)) == BOND_GREETING_NONE); /* the small hours */
    CHECK(s_bond.days == 1);
    /* The next day, and the one after. */
    CHECK(bond_contact(&s_bond, at(1, 8, 0)) == BOND_GREETING_HELLO);
    CHECK(bond_contact(&s_bond, at(2, 19, 0)) == BOND_GREETING_HELLO);
    CHECK(s_bond.days == 3);
    CHECK(s_bond.last_day == bond_day_of(at(2, 19, 0)));
}

static void back_after_days_away_is_a_reunion(void)
{
    bond_init(&s_bond);
    bond_contact(&s_bond, at(0, 9, 0));
    /* One day short of it: a hello. */
    CHECK(bond_contact(&s_bond, at(BOND_REUNION_DAYS - 1, 9, 0)) == BOND_GREETING_HELLO);
    /* Away for long enough: a reunion, counted as one day like any other. */
    const int back = BOND_REUNION_DAYS - 1 + BOND_REUNION_DAYS;
    CHECK(bond_contact(&s_bond, at(back, 9, 0)) == BOND_GREETING_REUNION);
    CHECK(s_bond.days == 3);
    CHECK(bond_contact(&s_bond, at(back, 9, 5)) == BOND_GREETING_NONE);
    /* Three weeks on holiday. */
    CHECK(bond_contact(&s_bond, at(back + 21, 18, 0)) == BOND_GREETING_REUNION);
    CHECK(s_bond.days == 4);
}

static void an_hour_nobody_knows_claims_nothing(void)
{
    bond_init(&s_bond);
    CHECK(bond_contact(&s_bond, BOND_TIME_UNKNOWN) == BOND_GREETING_NONE);
    CHECK(s_bond.days == 0 && s_bond.last_day == 0);
    bond_contact(&s_bond, at(0, 9, 0));
    const bond_t before = s_bond;
    CHECK(bond_contact(&s_bond, BOND_TIME_UNKNOWN) == BOND_GREETING_NONE);
    CHECK(bond_contact(&s_bond, -7) == BOND_GREETING_NONE);
    CHECK(bond_contact(&s_bond, -(int64_t)400 * DAY_S) == BOND_GREETING_NONE);
    CHECK(same(&before, &s_bond));
    CHECK(!bond_surprise(&s_bond, BOND_TIME_UNKNOWN, 0));
    /* Nobody is missed by a face that does not know what day it is. */
    for (int day = 1; day <= BOND_DAYS_TO_KNOW; day++) {
        bond_contact(&s_bond, at(day, 9, 0));
    }
    CHECK_NEAR(bond_warmth(&s_bond, BOND_TIME_UNKNOWN), 1.0f, 0.001f);
    /* Whatever the memory holds: a record no visit could have written (days, and no last day)
     * claims nothing either, with or without an hour. */
    const bond_t odd = {5, 0, 7};
    s_bond = odd;
    CHECK(!bond_surprise(&s_bond, BOND_TIME_UNKNOWN, 0));
    CHECK(same(&s_bond, &odd));
    CHECK_NEAR(bond_warmth(&s_bond, BOND_TIME_UNKNOWN), 5.0f / (float)BOND_DAYS_TO_KNOW, 0.001f);
    CHECK_NEAR(bond_warmth(&s_bond, at(0, 9, 0)), 5.0f / (float)BOND_DAYS_TO_KNOW, 0.001f);
    CHECK(!bond_surprise(&s_bond, at(0, 9, 0), 0)); /* nobody came today */
}

static void a_clock_set_back_counts_nothing_and_the_bond_goes_on_from_there(void)
{
    bond_init(&s_bond);
    bond_contact(&s_bond, at(0, 9, 0));
    bond_contact(&s_bond, at(1, 9, 0));
    /* The clock was wrong (a year ahead), and someone came: a reunion was claimed once. */
    CHECK(bond_contact(&s_bond, at(366, 9, 0)) == BOND_GREETING_REUNION);
    CHECK(s_bond.days == 3);
    /* It is set right: an earlier day. Nothing is counted, nobody is greeted for it ... */
    CHECK(bond_contact(&s_bond, at(1, 10, 0)) == BOND_GREETING_NONE);
    CHECK(s_bond.days == 3);
    CHECK(s_bond.last_day == bond_day_of(at(1, 10, 0)));
    /* ... and the days go on from there. */
    CHECK(bond_contact(&s_bond, at(2, 9, 0)) == BOND_GREETING_HELLO);
    CHECK(s_bond.days == 4);
    /* The surprise of a day that is no longer ahead does not bar today's. */
    s_bond.surprise_day = bond_day_of(at(400, 9, 0));
    bond_contact(&s_bond, at(3, 9, 0));
    CHECK(bond_surprise(&s_bond, at(3, 10, 0), 0));
}

static void the_days_are_counted_to_the_end_of_their_room_and_no_further(void)
{
    bond_init(&s_bond);
    s_bond.days = UINT16_MAX - 1;
    s_bond.last_day = bond_day_of(at(0, 9, 0));
    CHECK(bond_contact(&s_bond, at(1, 9, 0)) == BOND_GREETING_HELLO);
    CHECK(s_bond.days == UINT16_MAX);
    CHECK(bond_contact(&s_bond, at(2, 9, 0)) == BOND_GREETING_HELLO);
    CHECK(s_bond.days == UINT16_MAX);
}

static void the_face_warms_with_the_days_and_misses_those_it_knows(void)
{
    bond_init(&s_bond);
    CHECK(bond_warmth(&s_bond, at(0, 9, 0)) == 0.0f); /* nobody yet: neither known nor missed */
    float before = 0.0f;
    for (int day = 0; day < BOND_DAYS_TO_KNOW; day++) {
        bond_contact(&s_bond, at(day, 9, 0));
        const float warmth = bond_warmth(&s_bond, at(day, 9, 30));
        CHECK(warmth > before);
        before = warmth;
    }
    CHECK_NEAR(before, 1.0f, 0.001f);
    /* More days add nothing: it knows them. */
    bond_contact(&s_bond, at(BOND_DAYS_TO_KNOW, 9, 0));
    CHECK_NEAR(bond_warmth(&s_bond, at(BOND_DAYS_TO_KNOW, 9, 30)), 1.0f, 0.001f);
    /* They stay away: the day after is nothing, then it cools day after day, to as cold at
     * BOND_MISSED_FULL_DAYS as it was warm, and no colder. */
    const int last = BOND_DAYS_TO_KNOW;
    CHECK_NEAR(bond_warmth(&s_bond, at(last + BOND_MISSED_FROM_DAYS, 20, 0)), 1.0f, 0.001f);
    float cooling = 1.0f;
    for (int away = BOND_MISSED_FROM_DAYS + 1; away <= BOND_MISSED_FULL_DAYS; away++) {
        const float warmth = bond_warmth(&s_bond, at(last + away, 12, 0));
        CHECK(warmth < cooling);
        cooling = warmth;
    }
    CHECK_NEAR(cooling, -1.0f, 0.001f);
    CHECK_NEAR(bond_warmth(&s_bond, at(last + 60, 12, 0)), -1.0f, 0.001f);
    /* A long weekend is still warm (the reunion is a glad one); two weeks is cold (it sulks). */
    CHECK(bond_warmth(&s_bond, at(last + BOND_REUNION_DAYS, 12, 0)) > 0.0f);
    CHECK(bond_warmth(&s_bond, at(last + 14, 12, 0)) < -0.5f);
    /* They come back: it knows them as before, at once. */
    CHECK(bond_contact(&s_bond, at(last + 60, 12, 0)) == BOND_GREETING_REUNION);
    CHECK_NEAR(bond_warmth(&s_bond, at(last + 60, 12, 1)), 1.0f, 0.001f);
    /* Someone it hardly knows is hardly missed. */
    bond_init(&s_bond);
    bond_contact(&s_bond, at(0, 9, 0));
    const float new_friend = bond_warmth(&s_bond, at(0, 10, 0));
    CHECK(new_friend > 0.0f && new_friend < 0.1f);
    CHECK_NEAR(bond_warmth(&s_bond, at(30, 10, 0)), -new_friend, 0.001f);
}

static void a_day_has_one_surprise_at_most_and_only_for_someone_who_came(void)
{
    bond_init(&s_bond);
    /* They have not known each other long enough: none. */
    for (int day = 0; day < BOND_SURPRISE_FROM_DAYS - 1; day++) {
        bond_contact(&s_bond, at(day, 9, 0));
        CHECK(!bond_surprise(&s_bond, at(day, 10, 0), 0));
    }
    const int day = BOND_SURPRISE_FROM_DAYS - 1;
    bond_contact(&s_bond, at(day, 9, 0));
    CHECK(s_bond.days == BOND_SURPRISE_FROM_DAYS);
    /* By chance only: one draw in BOND_SURPRISE_ODDS. */
    int given = 0;
    for (uint32_t draw = 1; draw < BOND_SURPRISE_ODDS; draw++) {
        given += bond_surprise(&s_bond, at(day, 10, 0), draw) ? 1 : 0;
    }
    CHECK(given == 0 && s_bond.surprise_day == 0);
    CHECK(bond_surprise(&s_bond, at(day, 10, 0), 5u * BOND_SURPRISE_ODDS));
    CHECK(s_bond.surprise_day == bond_day_of(at(day, 10, 0)));
    /* It has had it: no other today, whatever is drawn. */
    for (uint32_t draw = 0; draw < 3u * BOND_SURPRISE_ODDS; draw++) {
        CHECK(!bond_surprise(&s_bond, at(day, 15, 0), draw));
    }
    /* The next day nobody comes: no surprise for an empty room. */
    CHECK(!bond_surprise(&s_bond, at(day + 1, 10, 0), 0));
    /* They come: today may have its own. */
    bond_contact(&s_bond, at(day + 1, 11, 0));
    CHECK(bond_surprise(&s_bond, at(day + 1, 11, 30), 0));
}

static void the_facts_go_to_a_text_and_back(void)
{
    char text[BOND_TEXT_BYTES];
    bond_t read;
    const bond_t cases[] = {
        {0, 0, 0},
        {1, 20805, 0},
        {365, 21170, 21169},
        {UINT16_MAX, INT32_MAX, INT32_MAX},
    };
    for (unsigned i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
        memset(text, 0x7F, sizeof(text));
        bond_write(&cases[i], text);
        CHECK(strlen(text) < BOND_TEXT_BYTES);
        memset(&read, 0xA5, sizeof(read));
        CHECK(bond_read(text, &read));
        CHECK(read.days == cases[i].days && read.last_day == cases[i].last_day &&
              read.surprise_day == cases[i].surprise_day);
    }
}

static void a_text_this_code_did_not_write_is_not_read(void)
{
    char text[BOND_TEXT_BYTES];
    const bond_t kept = {12, 20805, 20800};
    bond_write(&kept, text);
    const size_t length = strlen(text);
    bond_t read = {7, 7, 7};
    const bond_t untouched = read;
    /* Any one character changed, anywhere. */
    for (size_t i = 0; i < length; i++) {
        char changed[BOND_TEXT_BYTES];
        memcpy(changed, text, sizeof(changed));
        changed[i] = changed[i] == '0' ? '1' : '0';
        CHECK(!bond_read(changed, &read));
        CHECK(same(&read, &untouched));
    }
    /* Cut short, or with something after it. */
    for (size_t cut = 0; cut < length; cut++) {
        char shorter[BOND_TEXT_BYTES];
        memcpy(shorter, text, cut);
        shorter[cut] = '\0';
        CHECK(!bond_read(shorter, &read));
    }
    char longer[BOND_TEXT_BYTES + 4];
    memcpy(longer, text, length);
    longer[length] = '0';
    longer[length + 1] = '\0';
    CHECK(!bond_read(longer, &read));
    /* Nothing, and what is not ours. */
    CHECK(!bond_read(NULL, &read));
    CHECK(!bond_read("", &read));
    CHECK(!bond_read("60", &read)); /* what the volume's key holds */
    /* Days that cannot be: a day before any, kept by a memory gone wrong. */
    const bond_t absurd = {3, -4, 0};
    bond_write(&absurd, text);
    CHECK(!bond_read(text, &read));
    CHECK(same(&read, &untouched));
    /* Another layout's text, well signed (a later firmware's, read after a step back): not
     * this one's. */
    bond_write(&kept, text);
    text[1] = '2';
    snprintf(text + 26, 9, "%08x", (unsigned)signed_with(text, 26));
    CHECK(!bond_read(text, &read));
    CHECK(same(&read, &untouched));
    /* The same figures in capitals: not as this code writes them. */
    bool shouted_one = false;
    for (uint16_t days = 1; days < 64 && !shouted_one; days++) {
        const bond_t some = {days, 20805, 20800};
        char shouted[BOND_TEXT_BYTES];
        bond_write(&some, shouted);
        for (size_t i = 26; i < length; i++) {
            if (shouted[i] >= 'a' && shouted[i] <= 'f') {
                shouted[i] = (char)(shouted[i] - 'a' + 'A');
                shouted_one = true;
            }
        }
        if (shouted_one) {
            CHECK(!bond_read(shouted, &read));
        }
    }
    CHECK(shouted_one);
    /* The right text is still read; and one this test signs itself as this code does (so the
     * two refusals above are of the layout and of the writing, not of the signature). */
    bond_write(&kept, text);
    CHECK(bond_read(text, &read) && read.days == 12);
    char resigned[BOND_TEXT_BYTES];
    memcpy(resigned, text, sizeof(resigned));
    snprintf(resigned + 26, 9, "%08x", (unsigned)signed_with(resigned, 26));
    CHECK(strcmp(resigned, text) == 0);
}

static void a_restart_finds_the_facts_and_the_mood_it_left(void)
{
    bond_memory_t memory;
    memset(&memory, 0xA5, sizeof(memory)); /* as a power-on leaves it: whatever was there */
    bond_t found = {9, 9, 9};
    int8_t mood[BOND_MOOD_AXES] = {1, 2, 3, 4, 5};
    bool mood_kept = true;
    CHECK(!bond_recall(&memory, &found, mood, &mood_kept));
    CHECK(found.days == 9 && mood[0] == 1 && mood_kept); /* nothing written */
    memset(&memory, 0, sizeof(memory));
    CHECK(!bond_recall(&memory, &found, mood, &mood_kept));

    const bond_t kept = {40, 20805, 20801};
    const int8_t felt[BOND_MOOD_AXES] = {-35, 60, -100, 100, 7};
    bond_keep(&memory, &kept, felt);
    CHECK(bond_recall(&memory, &found, mood, &mood_kept));
    CHECK(same(&found, &kept));
    CHECK(mood_kept && memcmp(mood, felt, sizeof(felt)) == 0);
    /* The facts without a mood (before the face has one to give). */
    bond_keep(&memory, &kept, NULL);
    mood_kept = true;
    CHECK(bond_recall(&memory, &found, mood, &mood_kept));
    CHECK(!mood_kept);
    /* Any one bit of it flipped while the device was down: not trusted, nothing written. What
     * the layout leaves between two fields holds nothing: a bit flipped there changes nothing
     * of what is read. */
    bond_keep(&memory, &kept, felt);
    bool holds[sizeof(bond_memory_t)] = {false}; /* the bytes that belong to a field */
#define FIELD(member)                                                                     \
    for (size_t b = offsetof(bond_memory_t, member);                                      \
         b < offsetof(bond_memory_t, member) + sizeof(memory.member); b++) {              \
        holds[b] = true;                                                                  \
    }
    FIELD(mark)
    FIELD(check)
    FIELD(bond.days)
    FIELD(bond.last_day)
    FIELD(bond.surprise_day)
    FIELD(mood)
    FIELD(mood_kept)
#undef FIELD
    int in_fields = 0;
    for (size_t byte = 0; byte < sizeof(memory); byte++) {
        in_fields += holds[byte] ? 1 : 0;
        for (int bit = 0; bit < 8; bit++) {
            bond_memory_t damaged = memory;
            ((uint8_t *)&damaged)[byte] ^= (uint8_t)(1u << bit);
            bond_t other = {1, 1, 1};
            int8_t other_mood[BOND_MOOD_AXES] = {0};
            bool other_kept = false;
            const bool trusted = bond_recall(&damaged, &other, other_mood, &other_kept);
            if (holds[byte]) {
                CHECK(!trusted);
                CHECK(other.days == 1 && other.last_day == 1 && !other_kept && other_mood[0] == 0);
            } else {
                CHECK(trusted && same(&other, &kept) && other_kept &&
                      memcmp(other_mood, felt, sizeof(felt)) == 0);
            }
        }
    }
    CHECK(in_fields == 4 + 4 + 2 + 4 + 4 + BOND_MOOD_AXES + 1);
    /* A day that cannot be is not trusted either, however well it is signed. */
    const bond_t absurd = {3, 0, -9};
    bond_keep(&memory, &absurd, felt);
    CHECK(!bond_recall(&memory, &found, mood, &mood_kept));
}

static void a_mood_is_kept_in_hundredths_whatever_it_is_given(void)
{
    /* Each axis to the nearest hundredth, and back within half of one. */
    const float felt[BOND_MOOD_AXES] = {0.319f, -1.0f, 1.0f, 0.0f, -0.004f};
    int8_t kept[BOND_MOOD_AXES];
    memset(kept, 0x55, sizeof(kept));
    bond_mood_pack(felt, kept);
    CHECK(kept[0] == 32 && kept[1] == -100 && kept[2] == 100 && kept[3] == 0 && kept[4] == 0);
    float back[BOND_MOOD_AXES];
    bond_mood_unpack(kept, back);
    for (int axis = 0; axis < BOND_MOOD_AXES; axis++) {
        CHECK_NEAR(back[axis], felt[axis], 0.0051f);
    }
    const float halves[BOND_MOOD_AXES] = {0.125f, -0.125f, 0.994f, -0.996f, 0.5f};
    bond_mood_pack(halves, kept);
    CHECK(kept[0] == 13 && kept[1] == -13 && kept[2] == 99 && kept[3] == -100 && kept[4] == 50);
    /* A mood is never out of its range, but a memory is asked anything: brought in; and what is
     * no number is kept as none, never as garbage. */
    const float odd[BOND_MOOD_AXES] = {7.0f, -7.0f, NAN, INFINITY, -INFINITY};
    bond_mood_pack(odd, kept);
    CHECK(kept[0] == 100 && kept[1] == -100 && kept[2] == 0 && kept[3] == 0 && kept[4] == 0);
    const float huge[BOND_MOOD_AXES] = {3.0e38f, -3.0e38f, 1.0e-30f, -1.0e-30f, 0.0f};
    bond_mood_pack(huge, kept);
    CHECK(kept[0] == 100 && kept[1] == -100 && kept[2] == 0 && kept[3] == 0 && kept[4] == 0);
    /* What the memory holds is given back as it is, in units. */
    const int8_t held[BOND_MOOD_AXES] = {INT8_MIN, INT8_MAX, -100, 100, 1};
    bond_mood_unpack(held, back);
    CHECK_NEAR(back[0], -1.28f, 0.001f);
    CHECK_NEAR(back[1], 1.27f, 0.001f);
    CHECK_NEAR(back[2], -1.0f, 0.001f);
    CHECK_NEAR(back[3], 1.0f, 0.001f);
    CHECK_NEAR(back[4], 0.01f, 0.001f);
}

int main(void)
{
    RUN(a_mood_is_kept_in_hundredths_whatever_it_is_given);
    RUN(a_date_is_its_seconds_and_a_date_no_calendar_has_is_none);
    RUN(a_day_begins_in_the_small_hours_not_at_midnight);
    RUN(the_first_visit_of_a_day_is_counted_and_greeted_once);
    RUN(back_after_days_away_is_a_reunion);
    RUN(an_hour_nobody_knows_claims_nothing);
    RUN(a_clock_set_back_counts_nothing_and_the_bond_goes_on_from_there);
    RUN(the_days_are_counted_to_the_end_of_their_room_and_no_further);
    RUN(the_face_warms_with_the_days_and_misses_those_it_knows);
    RUN(a_day_has_one_surprise_at_most_and_only_for_someone_who_came);
    RUN(the_facts_go_to_a_text_and_back);
    RUN(a_text_this_code_did_not_write_is_not_read);
    RUN(a_restart_finds_the_facts_and_the_mood_it_left);
    return test_summary("test_bond");
}

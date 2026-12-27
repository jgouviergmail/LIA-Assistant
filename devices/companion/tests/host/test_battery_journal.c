/* sources: components/sys/src */
/* The battery's journal: what the gauge says, noted while the device runs on its cell, so that
 * what a state costs can be read once it is plugged in again. */
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "constants.h"
#include "sys/battery_journal.h"
#include "test.h"

/** How often the caller reads the power manager. */
#define READ_MS ((int64_t)BATTERY_READ_PERIOD_MS)

static battery_journal_t s_journal;
static int64_t s_now;

static void start(void)
{
    battery_journal_config_t cfg;
    battery_journal_config_default(&cfg);
    battery_journal_init(&s_journal, &cfg);
    s_now = 0;
}

/* One reading, a read period after the last; whether a line is noted. */
static bool read_it(bool external, battery_journal_doing_t doing)
{
    s_now += READ_MS;
    const battery_journal_reading_t reading = {.external = external, .battery = true,
                                               .percent = 80, .mv = 3900, .doing = doing,
                                               .light_percent = 70};
    return battery_journal_step(&s_journal, s_now, &reading);
}

/* Readings for `ms` in one supply, doing one thing; how many lines were noted. */
static int lines_over(int64_t ms, bool external, battery_journal_doing_t doing)
{
    int lines = 0;
    for (int64_t t = 0; t < ms; t += READ_MS) {
        lines += read_it(external, doing) ? 1 : 0;
    }
    return lines;
}

/* Readings in one supply, doing one thing, until a line is noted: how long it took, or -1 when
 * none came within `at_most_ms`. */
static int64_t until_a_line(bool external, battery_journal_doing_t doing, int64_t at_most_ms)
{
    const int64_t from = s_now;
    while (s_now - from < at_most_ms) {
        if (read_it(external, doing)) {
            return s_now - from;
        }
    }
    return -1;
}

/* Plugged in, nothing discharges: nothing is noted, however long, whatever the device does. */
static void nothing_is_noted_while_plugged_in(void)
{
    start();
    CHECK(lines_over(3 * BATTERY_JOURNAL_PERIOD_MS, true, BATTERY_JOURNAL_AT_REST) == 0);
    CHECK(lines_over(BATTERY_JOURNAL_PERIOD_MS, true, BATTERY_JOURNAL_TALKING) == 0);
    CHECK(lines_over(BATTERY_JOURNAL_PERIOD_MS, true, BATTERY_JOURNAL_ASLEEP) == 0);
}

/* Unplugged: a line at once (where the discharge starts), then one a period, no more. */
static void unplugged_a_line_is_noted_at_once_then_one_a_period(void)
{
    start();
    CHECK(lines_over(BATTERY_JOURNAL_PERIOD_MS / 2, true, BATTERY_JOURNAL_AT_REST) == 0);
    CHECK(read_it(false, BATTERY_JOURNAL_AT_REST));
    const int64_t unplugged_at = s_now;
    /* Nothing until a period has gone by since that line, then a line, and so on. */
    int lines = 0;
    int64_t first_after = 0;
    while (s_now - unplugged_at < 5 * BATTERY_JOURNAL_PERIOD_MS) {
        if (read_it(false, BATTERY_JOURNAL_AT_REST)) {
            lines++;
            first_after = first_after == 0 ? s_now : first_after;
        }
    }
    CHECK(first_after - unplugged_at >= BATTERY_JOURNAL_PERIOD_MS);
    CHECK(first_after - unplugged_at < BATTERY_JOURNAL_PERIOD_MS + READ_MS);
    CHECK(lines == 5);
}

/* A start on the battery: its first reading is where the journal of that start begins. */
static void started_on_the_battery_its_first_reading_is_noted(void)
{
    start();
    CHECK(read_it(false, BATTERY_JOURNAL_AT_REST));
    CHECK(!read_it(false, BATTERY_JOURNAL_AT_REST));
    /* A start on USB notes nothing at its first reading. */
    start();
    CHECK(!read_it(true, BATTERY_JOURNAL_AT_REST));
}

/* Plugged in again: the end of the discharge is noted at once, however close the last line. */
static void plugged_in_again_the_end_is_noted_at_once(void)
{
    start();
    CHECK(read_it(false, BATTERY_JOURNAL_AT_REST));
    CHECK(read_it(true, BATTERY_JOURNAL_AT_REST)); /* one read period later: closer than the gap */
    CHECK(READ_MS < BATTERY_JOURNAL_MIN_GAP_MS);
    CHECK(lines_over(2 * BATTERY_JOURNAL_PERIOD_MS, true, BATTERY_JOURNAL_AT_REST) == 0);
    /* ... and unplugged again, the next discharge starts at once. */
    CHECK(read_it(false, BATTERY_JOURNAL_AT_REST));
}

/* On the battery, what the device does changes: a line says so, so that a conversation's or a
 * sleep's own share of the cell can be read. */
static void what_the_device_does_changes_and_a_line_says_so(void)
{
    start();
    CHECK(read_it(false, BATTERY_JOURNAL_AT_REST));
    CHECK(lines_over(BATTERY_JOURNAL_MIN_GAP_MS, false, BATTERY_JOURNAL_AT_REST) == 0);
    CHECK(read_it(false, BATTERY_JOURNAL_TALKING)); /* a conversation opens */
    CHECK(lines_over(BATTERY_JOURNAL_MIN_GAP_MS, false, BATTERY_JOURNAL_TALKING) == 0);
    CHECK(read_it(false, BATTERY_JOURNAL_AT_REST)); /* ... and ends */
    CHECK(lines_over(BATTERY_JOURNAL_MIN_GAP_MS, false, BATTERY_JOURNAL_AT_REST) == 0);
    CHECK(read_it(false, BATTERY_JOURNAL_ASLEEP)); /* the eyes close */
    /* The period counts from the last line, whatever made it. */
    const int64_t waited =
        until_a_line(false, BATTERY_JOURNAL_ASLEEP, 2 * BATTERY_JOURNAL_PERIOD_MS);
    CHECK(waited >= BATTERY_JOURNAL_PERIOD_MS);
    CHECK(waited < BATTERY_JOURNAL_PERIOD_MS + READ_MS);
}

/* Changes too close together wait for the gap: a device that flickers between two states does
 * not wear the flash; one that went and came back within the gap has nothing to say. */
static void changes_too_close_together_wait_for_the_gap(void)
{
    start();
    CHECK(read_it(false, BATTERY_JOURNAL_AT_REST));
    /* A conversation opened right after a line: said once the gap has gone by, no sooner. */
    const int64_t waited =
        until_a_line(false, BATTERY_JOURNAL_TALKING, BATTERY_JOURNAL_PERIOD_MS);
    CHECK(waited >= BATTERY_JOURNAL_MIN_GAP_MS);
    CHECK(waited < BATTERY_JOURNAL_MIN_GAP_MS + READ_MS);
    /* Flickering at every reading for an hour: never two lines closer than the gap. */
    int lines = 0;
    int64_t last = s_now;
    int64_t closest = INT64_MAX;
    for (int64_t t = 0; t < 6 * BATTERY_JOURNAL_PERIOD_MS; t += READ_MS) {
        const battery_journal_doing_t doing =
            (t / READ_MS) % 2 == 0 ? BATTERY_JOURNAL_AT_REST : BATTERY_JOURNAL_TALKING;
        if (read_it(false, doing)) {
            lines++;
            closest = s_now - last < closest ? s_now - last : closest;
            last = s_now;
        }
    }
    CHECK(lines > 0);
    CHECK(closest >= BATTERY_JOURNAL_MIN_GAP_MS);
    /* Gone and back within the gap: nothing. */
    start();
    CHECK(read_it(false, BATTERY_JOURNAL_AT_REST));
    CHECK(!read_it(false, BATTERY_JOURNAL_TALKING));
    CHECK(lines_over(BATTERY_JOURNAL_MIN_GAP_MS, false, BATTERY_JOURNAL_AT_REST) == 0);
}

/* A board with no battery has nothing to journal, unplugged readings included. */
static void with_no_battery_nothing_is_noted(void)
{
    start();
    int lines = 0;
    for (int i = 0; i < 200; i++) {
        s_now += READ_MS;
        const battery_journal_reading_t reading = {.external = i % 50 < 25, .battery = false,
                                                   .percent = -1, .doing = BATTERY_JOURNAL_AT_REST};
        lines += battery_journal_step(&s_journal, s_now, &reading) ? 1 : 0;
    }
    CHECK(lines == 0);
}

/* A night on the battery at the period alone fits the ring the flash keeps. */
static void a_night_on_the_battery_fits_the_ring(void)
{
    start();
    const int64_t night_ms = 8LL * 60 * 60 * 1000;
    const int lines = lines_over(night_ms, false, BATTERY_JOURNAL_ASLEEP);
    CHECK(lines >= (int)(night_ms / BATTERY_JOURNAL_PERIOD_MS));
    CHECK(lines <= BATTERY_JOURNAL_LINES);
}

static const char *line_of(int run, int64_t now_ms, int minute, bool external, int percent, int mv,
                           battery_journal_doing_t doing, int light, int slept)
{
    static char line[BATTERY_JOURNAL_LINE_BYTES];
    const battery_journal_reading_t reading = {.external = external, .battery = true,
                                               .percent = percent, .mv = mv, .doing = doing,
                                               .light_percent = light, .slept_percent = slept};
    battery_journal_line(run, now_ms, minute, &reading, line, sizeof(line));
    return line;
}

/* A line says it all in one short text: the start it belongs to, when, what the gauge and the
 * voltage read, what the device did, the light, the supply, how much of the time since the line
 * before the processor slept. What is not known is said so. */
static void a_line_says_it_all_in_one_short_text(void)
{
    CHECK(strcmp(line_of(3, 1234567, 14 * 60 + 7, false, 87, 3912, BATTERY_JOURNAL_AT_REST, 50, 0),
                 "3;1234;1407;87;3912;r;50;b;0") == 0);
    CHECK(strcmp(line_of(12, 60000, 0, true, 100, 4179, BATTERY_JOURNAL_ASLEEP, 20, 69),
                 "12;60;0000;100;4179;s;20;u;69") == 0);
    CHECK(strcmp(line_of(0, 999, 23 * 60 + 59, false, 5, 3351, BATTERY_JOURNAL_TALKING, 100, 7),
                 "0;0;2359;5;3351;t;100;b;7") == 0);
    CHECK(strcmp(line_of(7, 7200000, 61, false, 0, 3349, BATTERY_JOURNAL_TURNING_OFF, 10, 100),
                 "7;7200;0101;0;3349;o;10;b;100") == 0);
    /* Not known: the time before the network gave it, a gauge or a voltage not read. */
    CHECK(strcmp(line_of(1, 5000, -1, false, -1, 0, BATTERY_JOURNAL_AT_REST, 70, 0),
                 "1;5;----;?;?;r;70;b;0") == 0);
    CHECK(strcmp(line_of(1, 5000, 24 * 60, false, 101, -20, BATTERY_JOURNAL_AT_REST, 70, 0),
                 "1;5;----;?;?;r;70;b;0") == 0);
    CHECK(strcmp(line_of(1, 5000, 24 * 60 - 1, false, 100, 10000, BATTERY_JOURNAL_AT_REST, 70, 0),
                 "1;5;2359;100;?;r;70;b;0") == 0);
    /* Beyond what a line counts: the run wraps, the seconds, the light and the sleep stop at
     * their most, a state that is none reads as unknown. */
    CHECK(strcmp(line_of(203, 5000LL * 1000 * 1000, 61, false, 50, 3700,
                         (battery_journal_doing_t)9, 250, 130),
                 "3;999999;0101;50;3700;?;100;b;100") == 0);
    CHECK(strcmp(line_of(-4, -7000, 61, false, 50, 3700, BATTERY_JOURNAL_AT_REST, -3, -8),
                 "0;0;0101;50;3700;r;0;b;0") == 0);
}

/* What the processor slept since the line before, in percent of that time: told from what it
 * slept since the start, which only grows. */
static void what_was_slept_since_the_line_before_is_a_share_of_that_time(void)
{
    battery_journal_slept_t since;
    battery_journal_slept_init(&since);
    /* The first line of a start: since the start. */
    CHECK(battery_journal_slept_percent(&since, 10000, 0) == 0);
    /* Ten seconds later, seven of them slept. */
    CHECK(battery_journal_slept_percent(&since, 20000, 7000000ULL) == 70);
    /* Only what was slept since that line counts, over the time since that line. */
    CHECK(battery_journal_slept_percent(&since, 60000, 7000000ULL + 10000000ULL) == 25);
    CHECK(battery_journal_slept_percent(&since, 61000, 17000000ULL) == 0);
    /* A whole span asleep; a share is rounded down. */
    CHECK(battery_journal_slept_percent(&since, 62000, 18000000ULL) == 100);
    CHECK(battery_journal_slept_percent(&since, 65000, 18000000ULL + 2999999ULL) == 99);
    /* More slept than the time gone by (two clocks, read one after the other): the whole of
     * it, no more. */
    CHECK(battery_journal_slept_percent(&since, 66000, 30000000ULL) == 100);
    /* No time since the line before, or a time that went back: nothing to tell, and the next
     * line counts from here. */
    CHECK(battery_journal_slept_percent(&since, 66000, 31000000ULL) == 0);
    CHECK(battery_journal_slept_percent(&since, 65000, 32000000ULL) == 0);
    CHECK(battery_journal_slept_percent(&since, 67000, 33000000ULL) == 50);
    /* A count that went back (it cannot: a start's is zero): nothing slept. */
    CHECK(battery_journal_slept_percent(&since, 70000, 1000000ULL) == 0);
    CHECK(battery_journal_slept_percent(&since, 72000, 2000000ULL) == 50);
    /* A start knows nothing of the one before. */
    battery_journal_slept_init(&since);
    CHECK(battery_journal_slept_percent(&since, 4000, 1000000ULL) == 25);
    /* Hours of it lose nothing to the size of a number: a day asleep nine tenths of the time. */
    battery_journal_slept_init(&since);
    const int64_t day_ms = 24LL * 3600 * 1000;
    CHECK(battery_journal_slept_percent(&since, day_ms, (uint64_t)day_ms * 900ULL) == 90);
}

/* The longest line there can be is held whole by one text of the flash's memory, and a room too
 * small gets nothing rather than a cut line. */
static void the_longest_line_fits_and_none_is_ever_cut(void)
{
    char line[BATTERY_JOURNAL_LINE_BYTES];
    const battery_journal_reading_t reading = {.external = true, .battery = true, .percent = 100,
                                               .mv = 9999, .doing = BATTERY_JOURNAL_TALKING,
                                               .light_percent = 100, .slept_percent = 100};
    const size_t length =
        battery_journal_line(99, 999999LL * 1000, 23 * 60 + 59, &reading, line, sizeof(line));
    CHECK(length == strlen("99;999999;2359;100;9999;t;100;u;100"));
    CHECK(strcmp(line, "99;999999;2359;100;9999;t;100;u;100") == 0);
    CHECK(length < BATTERY_JOURNAL_LINE_BYTES);
    /* Two spans of the flash's memory at the most (sys/store.h: 32 bytes each). */
    CHECK(BATTERY_JOURNAL_LINE_BYTES <= 64);
    char small[12] = "untouched";
    CHECK(battery_journal_line(99, 999999LL * 1000, 23 * 60 + 59, &reading, small,
                               sizeof(small)) == 0);
    CHECK(small[0] == '\0');
    /* A room one character short (the line, and no place for its end) gets nothing either. */
    char short_by_one[BATTERY_JOURNAL_LINE_BYTES] = "untouched";
    CHECK(battery_journal_line(99, 999999LL * 1000, 23 * 60 + 59, &reading, short_by_one,
                               length) == 0);
    CHECK(short_by_one[0] == '\0');
    /* Nowhere to write, or a room of no size: nothing is written. */
    CHECK(battery_journal_line(1, 0, 0, &reading, NULL, sizeof(line)) == 0);
    char no_room[8] = "intact";
    CHECK(battery_journal_line(1, 0, 0, &reading, no_room, 0) == 0);
    CHECK(strcmp(no_room, "intact") == 0);
}

/* --- The ring the lines are kept in ----------------------------------------------------------- */

static battery_journal_ring_t s_ring;

/* The flash's memory, as the caller uses it: a text under a name. */
static char s_flash_keys[BATTERY_JOURNAL_LINES][BATTERY_JOURNAL_KEY_BYTES];
static char s_flash_lines[BATTERY_JOURNAL_LINES][BATTERY_JOURNAL_LINE_BYTES];
static int s_flash_count;

static const char *flash_get(const char *key)
{
    for (int i = 0; i < s_flash_count; i++) {
        if (strcmp(s_flash_keys[i], key) == 0) {
            return s_flash_lines[i];
        }
    }
    return NULL;
}

static void flash_set(const char *key, const char *line)
{
    int at = 0;
    while (at < s_flash_count && strcmp(s_flash_keys[at], key) != 0) {
        at++;
    }
    CHECK(at < BATTERY_JOURNAL_LINES); /* never more names than the ring has places */
    if (at >= BATTERY_JOURNAL_LINES) {
        return;
    }
    if (at == s_flash_count) {
        s_flash_count++;
        strcpy(s_flash_keys[at], key);
    }
    strcpy(s_flash_lines[at], line);
}

static void start_the_ring(int next)
{
    battery_journal_ring_init(&s_ring, next);
    s_flash_count = 0;
}

/* Keep a line as the caller does: held, taken, written under the name it was given. */
static void keep(const char *line)
{
    char key[BATTERY_JOURNAL_KEY_BYTES] = "";
    char taken[BATTERY_JOURNAL_LINE_BYTES] = "";
    CHECK(battery_journal_ring_hold(&s_ring, line));
    const bool took = battery_journal_ring_take(&s_ring, key, taken);
    CHECK(took);
    if (!took) {
        return;
    }
    CHECK(strcmp(taken, line) == 0);
    flash_set(key, taken);
}

static void keep_numbered(int from, int to)
{
    for (int n = from; n < to; n++) {
        char line[BATTERY_JOURNAL_LINE_BYTES];
        snprintf(line, sizeof(line), "n%d", n);
        keep(line);
    }
}

/* The journal read in its order: the kept lines' numbers, the oldest first, the empty places
 * skipped; how many were read. */
static int read_the_journal(const battery_journal_ring_t *ring, int numbers[BATTERY_JOURNAL_LINES])
{
    int count = 0;
    for (int nth = 0; nth < BATTERY_JOURNAL_LINES; nth++) {
        char key[BATTERY_JOURNAL_KEY_BYTES];
        battery_journal_ring_key(ring, nth, key);
        const char *line = flash_get(key);
        if (line != NULL) {
            numbers[count++] = atoi(line + 1);
        }
    }
    return count;
}

/* A few lines kept: they are read in the order they were noted, after the places still empty. */
static void a_few_lines_are_read_in_the_order_they_were_noted(void)
{
    int numbers[BATTERY_JOURNAL_LINES];
    start_the_ring(0);
    CHECK(read_the_journal(&s_ring, numbers) == 0);
    keep_numbered(0, 3);
    CHECK(read_the_journal(&s_ring, numbers) == 3);
    CHECK(numbers[0] == 0 && numbers[1] == 1 && numbers[2] == 2);
    /* The newest is the last read, the place the next line takes the first. */
    char key[BATTERY_JOURNAL_KEY_BYTES];
    battery_journal_ring_key(&s_ring, BATTERY_JOURNAL_LINES - 1, key);
    CHECK(flash_get(key) != NULL && strcmp(flash_get(key), "n2") == 0);
    battery_journal_ring_key(&s_ring, 0, key);
    CHECK(flash_get(key) == NULL);
}

/* More lines than the ring has places: the oldest are overwritten, and the last
 * BATTERY_JOURNAL_LINES are read in their order. */
static void more_lines_than_places_and_the_oldest_are_overwritten(void)
{
    int numbers[BATTERY_JOURNAL_LINES];
    start_the_ring(0);
    keep_numbered(0, BATTERY_JOURNAL_LINES);
    CHECK(s_flash_count == BATTERY_JOURNAL_LINES); /* a place each, a name each */
    CHECK(read_the_journal(&s_ring, numbers) == BATTERY_JOURNAL_LINES);
    CHECK(numbers[0] == 0 && numbers[BATTERY_JOURNAL_LINES - 1] == BATTERY_JOURNAL_LINES - 1);
    keep_numbered(BATTERY_JOURNAL_LINES, BATTERY_JOURNAL_LINES + 5);
    CHECK(s_flash_count == BATTERY_JOURNAL_LINES);
    CHECK(read_the_journal(&s_ring, numbers) == BATTERY_JOURNAL_LINES);
    for (int i = 0; i < BATTERY_JOURNAL_LINES; i++) {
        CHECK(numbers[i] == i + 5);
    }
}

/* A restart finds the ring where the flash's memory says it was, and goes on from there. */
static void a_restart_finds_the_ring_where_it_was(void)
{
    int numbers[BATTERY_JOURNAL_LINES];
    start_the_ring(0);
    keep_numbered(0, BATTERY_JOURNAL_LINES + 9);
    const int kept_next = s_ring.next;
    CHECK(kept_next == 9);
    battery_journal_ring_init(&s_ring, kept_next); /* the restart: the flash is as it was */
    CHECK(read_the_journal(&s_ring, numbers) == BATTERY_JOURNAL_LINES);
    CHECK(numbers[0] == 9 && numbers[BATTERY_JOURNAL_LINES - 1] == BATTERY_JOURNAL_LINES + 8);
    keep_numbered(BATTERY_JOURNAL_LINES + 9, BATTERY_JOURNAL_LINES + 10);
    CHECK(read_the_journal(&s_ring, numbers) == BATTERY_JOURNAL_LINES);
    CHECK(numbers[0] == 10 && numbers[BATTERY_JOURNAL_LINES - 1] == BATTERY_JOURNAL_LINES + 9);
}

/* What the flash remembers may be no place of the ring (nothing kept yet, a ring of another
 * size): the ring starts again at its first place, and its last place is one. */
static void a_place_that_is_none_starts_the_ring_again(void)
{
    const int none[] = {-1, BATTERY_JOURNAL_LINES, BATTERY_JOURNAL_LINES + 1, 255, -300};
    for (size_t i = 0; i < sizeof(none) / sizeof(none[0]); i++) {
        start_the_ring(none[i]);
        CHECK(s_ring.next == 0);
        CHECK(s_ring.waiting == 0);
    }
    start_the_ring(BATTERY_JOURNAL_LINES - 1);
    CHECK(s_ring.next == BATTERY_JOURNAL_LINES - 1);
    keep("last place");
    CHECK(s_ring.next == 0);
}

/* Every place has a name of its own, short enough for the flash's memory (15 characters). */
static void every_place_has_a_name_of_its_own(void)
{
    start_the_ring(0);
    keep_numbered(0, BATTERY_JOURNAL_LINES);
    CHECK(BATTERY_JOURNAL_KEY_BYTES - 1 <= 15);
    for (int i = 0; i < s_flash_count; i++) {
        CHECK(strlen(s_flash_keys[i]) > 0);
        CHECK(strlen(s_flash_keys[i]) < BATTERY_JOURNAL_KEY_BYTES);
    }
    CHECK(strcmp(s_flash_keys[0], "bj00") == 0);
    CHECK(strcmp(s_flash_keys[7], "bj07") == 0);
    char last[16];
    snprintf(last, sizeof(last), "bj%02d", BATTERY_JOURNAL_LINES - 1);
    CHECK(strcmp(s_flash_keys[BATTERY_JOURNAL_LINES - 1], last) == 0);
    /* A name is written whole, its end included, whatever the room held. */
    char key[BATTERY_JOURNAL_KEY_BYTES];
    memset(key, 'z', sizeof(key));
    battery_journal_ring_key(&s_ring, 0, key); /* the ring went round: its first place again */
    CHECK(memcmp(key, "bj00", 5) == 0);
}

/* While a conversation runs the lines wait, and are taken in the order they came; beyond
 * BATTERY_JOURNAL_WAITING_LINES the newest is lost, the first ones stay. */
static void lines_wait_their_turn_and_the_newest_is_lost_beyond(void)
{
    start_the_ring(0);
    for (int n = 0; n < BATTERY_JOURNAL_WAITING_LINES; n++) {
        char line[BATTERY_JOURNAL_LINE_BYTES];
        snprintf(line, sizeof(line), "w%d", n);
        CHECK(battery_journal_ring_hold(&s_ring, line));
        CHECK(s_ring.waiting == n + 1);
    }
    CHECK(!battery_journal_ring_hold(&s_ring, "one too many"));
    CHECK(s_ring.waiting == BATTERY_JOURNAL_WAITING_LINES);
    CHECK(s_ring.next == 0); /* nothing kept yet: the ring has not moved */
    for (int n = 0; n < BATTERY_JOURNAL_WAITING_LINES; n++) {
        char key[BATTERY_JOURNAL_KEY_BYTES] = "";
        char taken[BATTERY_JOURNAL_LINE_BYTES] = "";
        char expected[BATTERY_JOURNAL_LINE_BYTES];
        snprintf(expected, sizeof(expected), "w%d", n);
        CHECK(battery_journal_ring_take(&s_ring, key, taken));
        CHECK(strcmp(taken, expected) == 0);
        if (key[0] != '\0') {
            flash_set(key, taken);
        }
        CHECK(s_ring.next == n + 1);
    }
    char key[BATTERY_JOURNAL_KEY_BYTES] = "none";
    char taken[BATTERY_JOURNAL_LINE_BYTES] = "untouched";
    CHECK(!battery_journal_ring_take(&s_ring, key, taken));
    CHECK(s_ring.next == BATTERY_JOURNAL_WAITING_LINES);
    CHECK(strcmp(key, "none") == 0 && strcmp(taken, "untouched") == 0);
    /* Each went to a place of its own, in its order; and there is room to wait again. */
    int numbers[BATTERY_JOURNAL_LINES];
    CHECK(read_the_journal(&s_ring, numbers) == BATTERY_JOURNAL_WAITING_LINES);
    for (int n = 0; n < BATTERY_JOURNAL_WAITING_LINES; n++) {
        CHECK(numbers[n] == n);
    }
    CHECK(battery_journal_ring_hold(&s_ring, "room again"));
    /* What waited was in RAM: a start finds nothing waiting. */
    CHECK(s_ring.waiting == 1);
    battery_journal_ring_init(&s_ring, s_ring.next);
    CHECK(s_ring.waiting == 0);
    CHECK(!battery_journal_ring_take(&s_ring, key, taken));
}

/* A line is never cut: one longer than a line may be is not held, the longest there can be is,
 * and comes back whole. */
static void a_line_longer_than_a_line_may_be_is_not_held(void)
{
    char longest[BATTERY_JOURNAL_LINE_BYTES];
    char too_long[BATTERY_JOURNAL_LINE_BYTES + 1];
    memset(longest, 'x', sizeof(longest) - 1);
    longest[sizeof(longest) - 1] = '\0';
    memset(too_long, 'y', sizeof(too_long) - 1);
    too_long[sizeof(too_long) - 1] = '\0';
    start_the_ring(0);
    CHECK(!battery_journal_ring_hold(&s_ring, too_long));
    CHECK(s_ring.waiting == 0);
    keep(longest);
    CHECK(flash_get("bj00") != NULL && strcmp(flash_get("bj00"), longest) == 0);
    /* A short line after it keeps nothing of the long one. */
    keep("short");
    CHECK(flash_get("bj01") != NULL && strcmp(flash_get("bj01"), "short") == 0);
}

int main(void)
{
    RUN(nothing_is_noted_while_plugged_in);
    RUN(unplugged_a_line_is_noted_at_once_then_one_a_period);
    RUN(started_on_the_battery_its_first_reading_is_noted);
    RUN(plugged_in_again_the_end_is_noted_at_once);
    RUN(what_the_device_does_changes_and_a_line_says_so);
    RUN(changes_too_close_together_wait_for_the_gap);
    RUN(with_no_battery_nothing_is_noted);
    RUN(a_night_on_the_battery_fits_the_ring);
    RUN(a_line_says_it_all_in_one_short_text);
    RUN(what_was_slept_since_the_line_before_is_a_share_of_that_time);
    RUN(the_longest_line_fits_and_none_is_ever_cut);
    RUN(a_few_lines_are_read_in_the_order_they_were_noted);
    RUN(more_lines_than_places_and_the_oldest_are_overwritten);
    RUN(a_restart_finds_the_ring_where_it_was);
    RUN(a_place_that_is_none_starts_the_ring_again);
    RUN(every_place_has_a_name_of_its_own);
    RUN(lines_wait_their_turn_and_the_newest_is_lost_beyond);
    RUN(a_line_longer_than_a_line_may_be_is_not_held);
    return test_summary("test_battery_journal");
}

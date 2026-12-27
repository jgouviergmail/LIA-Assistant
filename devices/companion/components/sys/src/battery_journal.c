/* sys - the battery's journal (see battery_journal.h). */
#include "sys/battery_journal.h"

#include <stdio.h>
#include <string.h>

#include "constants.h"

/* What a line counts up to: with them its longest text, « 99;999999;2359;100;9999;t;100;u;100 »,
 * is held whole by BATTERY_JOURNAL_LINE_BYTES. */
#define LINE_SECONDS_MAX 999999
#define LINE_MV_MAX 9999
#define MINUTES_A_DAY (24 * 60)
/** Room for any number's text. */
#define NUMBER_BYTES 12

_Static_assert(BATTERY_JOURNAL_LINES > 0 && BATTERY_JOURNAL_LINES <= 100,
               "a place's name counts two digits");
_Static_assert(BATTERY_JOURNAL_WAITING_LINES > 0, "a line waits before it is kept");

void battery_journal_config_default(battery_journal_config_t *cfg)
{
    *cfg = (battery_journal_config_t){
        .period_ms = BATTERY_JOURNAL_PERIOD_MS,
        .min_gap_ms = BATTERY_JOURNAL_MIN_GAP_MS,
    };
}

void battery_journal_init(battery_journal_t *journal, const battery_journal_config_t *cfg)
{
    memset(journal, 0, sizeof(*journal));
    journal->cfg = *cfg;
}

static bool note(battery_journal_t *journal, int64_t now_ms, battery_journal_doing_t doing)
{
    journal->noted_ms = now_ms;
    journal->doing = doing;
    return true;
}

bool battery_journal_step(battery_journal_t *journal, int64_t now_ms,
                          const battery_journal_reading_t *reading)
{
    if (!reading->battery) {
        return false; /* no cell: nothing discharges */
    }
    /* A start's first reading counts as a change when it finds the battery: that is where the
     * start's journal begins. */
    const bool supply_changed =
        journal->seen ? reading->external != journal->external : !reading->external;
    journal->seen = true;
    journal->external = reading->external;
    if (supply_changed) {
        return note(journal, now_ms, reading->doing);
    }
    if (reading->external) {
        return false;
    }
    const int64_t since = now_ms - journal->noted_ms;
    if (since < journal->cfg.min_gap_ms) {
        return false;
    }
    if (reading->doing != journal->doing || since >= journal->cfg.period_ms) {
        return note(journal, now_ms, reading->doing);
    }
    return false;
}

static int within(int value, int lowest, int highest)
{
    return value < lowest ? lowest : value > highest ? highest : value;
}

static char letter_of(battery_journal_doing_t doing)
{
    switch (doing) {
    case BATTERY_JOURNAL_AT_REST:
        return 'r';
    case BATTERY_JOURNAL_ASLEEP:
        return 's';
    case BATTERY_JOURNAL_TALKING:
        return 't';
    case BATTERY_JOURNAL_TURNING_OFF:
        return 'o';
    }
    return '?';
}

size_t battery_journal_line(int run, int64_t now_ms, int minute_of_day,
                            const battery_journal_reading_t *reading, char *out, size_t size)
{
    if (out == NULL || size == 0) {
        return 0;
    }
    char hour[NUMBER_BYTES] = "----";
    char percent[NUMBER_BYTES] = "?";
    char mv[NUMBER_BYTES] = "?";
    if (minute_of_day >= 0 && minute_of_day < MINUTES_A_DAY) {
        snprintf(hour, sizeof(hour), "%02d%02d", minute_of_day / 60, minute_of_day % 60);
    }
    if (reading->percent >= 0 && reading->percent <= 100) {
        snprintf(percent, sizeof(percent), "%d", reading->percent);
    }
    if (reading->mv > 0 && reading->mv <= LINE_MV_MAX) {
        snprintf(mv, sizeof(mv), "%d", reading->mv);
    }
    const int64_t seconds = now_ms / 1000;
    const int length =
        snprintf(out, size, "%d;%d;%s;%s;%s;%c;%d;%c;%d", run > 0 ? run % BATTERY_JOURNAL_RUNS : 0,
                 seconds < 0 ? 0 : seconds > LINE_SECONDS_MAX ? LINE_SECONDS_MAX : (int)seconds,
                 hour, percent, mv, letter_of(reading->doing),
                 within(reading->light_percent, 0, 100), reading->external ? 'u' : 'b',
                 within(reading->slept_percent, 0, 100));
    if ((size_t)length >= size) {
        out[0] = '\0'; /* never a cut line */
        return 0;
    }
    return (size_t)length;
}

void battery_journal_slept_init(battery_journal_slept_t *since)
{
    *since = (battery_journal_slept_t){0};
}

int battery_journal_slept_percent(battery_journal_slept_t *since, int64_t now_ms,
                                  uint64_t slept_us)
{
    const int64_t span_ms = now_ms - since->at_ms;
    const bool grew = slept_us >= since->slept_us;
    const uint64_t slept_ms = grew ? (slept_us - since->slept_us) / 1000u : 0u;
    since->slept_us = slept_us;
    since->at_ms = now_ms;
    if (span_ms <= 0) {
        return 0;
    }
    const uint64_t share = slept_ms * 100u / (uint64_t)span_ms;
    return share > 100u ? 100 : (int)share;
}

/* --- The ring the lines are kept in ----------------------------------------------------------- */

/* The name a place's line is kept under: « bj » and the place's two digits. */
static void key_of(int place, char key[BATTERY_JOURNAL_KEY_BYTES])
{
    key[0] = 'b';
    key[1] = 'j';
    key[2] = (char)('0' + place / 10);
    key[3] = (char)('0' + place % 10);
    key[4] = '\0';
}

void battery_journal_ring_init(battery_journal_ring_t *ring, int next)
{
    memset(ring, 0, sizeof(*ring));
    ring->next = next >= 0 && next < BATTERY_JOURNAL_LINES ? next : 0;
}

bool battery_journal_ring_hold(battery_journal_ring_t *ring, const char *line)
{
    const size_t length = strnlen(line, BATTERY_JOURNAL_LINE_BYTES);
    if (ring->waiting >= BATTERY_JOURNAL_WAITING_LINES || length >= BATTERY_JOURNAL_LINE_BYTES) {
        return false;
    }
    memcpy(ring->lines[ring->waiting], line, length);
    ring->lines[ring->waiting][length] = '\0';
    ring->waiting++;
    return true;
}

bool battery_journal_ring_take(battery_journal_ring_t *ring, char key[BATTERY_JOURNAL_KEY_BYTES],
                               char line[BATTERY_JOURNAL_LINE_BYTES])
{
    if (ring->waiting <= 0) {
        return false;
    }
    key_of(ring->next, key);
    memcpy(line, ring->lines[0], BATTERY_JOURNAL_LINE_BYTES);
    ring->waiting--;
    memmove(ring->lines, ring->lines + 1, (size_t)ring->waiting * BATTERY_JOURNAL_LINE_BYTES);
    ring->next = (ring->next + 1) % BATTERY_JOURNAL_LINES;
    return true;
}

void battery_journal_ring_key(const battery_journal_ring_t *ring, int nth,
                              char key[BATTERY_JOURNAL_KEY_BYTES])
{
    key_of((ring->next + nth) % BATTERY_JOURNAL_LINES, key);
}

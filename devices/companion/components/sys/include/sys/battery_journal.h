/*
 * sys - the battery's journal: what the gauge says, noted now and then while the device runs on
 * its cell, to be read once it is plugged in again. The board's power manager reads no current
 * and the serial log is read on USB, when nothing discharges: the journal is how what a state
 * costs (at rest, asleep, in a conversation) gets measured at all.
 *
 * A line is noted at once when the supply changes (unplugged, plugged in) and at the first
 * reading of a start on the battery; on the battery, when what the device does changes, and
 * every BATTERY_JOURNAL_PERIOD_MS, no two such lines closer than BATTERY_JOURNAL_MIN_GAP_MS.
 * Plugged in, nothing discharges and nothing is noted.
 *
 * The lines are kept in a ring of BATTERY_JOURNAL_LINES places, the oldest overwritten; a line
 * waits its turn first (battery_journal_ring_hold), for the flash is not written while a
 * conversation runs.
 *
 * Pure: the caller reads the power manager, writes each line where it survives a power cut and
 * prints them on USB (sys/battery_journal_keep.h).
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "constants.h"

#ifdef __cplusplus
extern "C" {
#endif

/** The longest line, its terminator included (« 99;999999;2359;100;9999;t;100;u;100 »): two spans
 *  of the flash's memory (sys/store.h), where eight fields took one. */
#define BATTERY_JOURNAL_LINE_BYTES 40

/** The name a line is kept under, its terminator included (« bj07 »). */
#define BATTERY_JOURNAL_KEY_BYTES 8

/** A line's run counts up to this, then starts again. */
#define BATTERY_JOURNAL_RUNS 100

/** What the device does, as a line says it: 'r', 's', 't', 'o'. */
typedef enum {
    BATTERY_JOURNAL_AT_REST = 0,
    BATTERY_JOURNAL_ASLEEP,
    BATTERY_JOURNAL_TALKING,
    BATTERY_JOURNAL_TURNING_OFF, /**< The last line before the device turns off. */
} battery_journal_doing_t;

/** One reading of what powers the device, and of what it does with it. */
typedef struct {
    bool external;                 /**< A supply on the USB connector. */
    bool battery;                  /**< A battery connected. */
    int percent;                   /**< The gauge's estimate, 0..100; -1 when unknown. */
    int mv;                        /**< The cell's voltage, millivolts; 0 when not read. */
    battery_journal_doing_t doing; /**< What the device does. */
    int light_percent;             /**< The person's level of light (display_out/brightness.h). */
    int slept_percent;             /**< The share of the time since the line before that the
                                        processor slept (battery_journal_slept_percent). */
} battery_journal_reading_t;

typedef struct {
    int64_t period_ms;  /**< On the battery, a line this often at the least. */
    int64_t min_gap_ms; /**< Two lines no closer than this, a change of supply aside. */
} battery_journal_config_t;

typedef struct {
    battery_journal_config_t cfg;
    bool seen;                     /* a reading was taken since the start */
    bool external;                 /* ... and the supply it found */
    battery_journal_doing_t doing; /* what the last line said the device did */
    int64_t noted_ms;              /* when the last line was noted */
} battery_journal_t;

/** @brief Fill a configuration with the values of config/constants.h. */
void battery_journal_config_default(battery_journal_config_t *cfg);

void battery_journal_init(battery_journal_t *journal, const battery_journal_config_t *cfg);

/**
 * @brief One reading at `now_ms` (since the start): whether a line is to be noted now.
 */
bool battery_journal_step(battery_journal_t *journal, int64_t now_ms,
                          const battery_journal_reading_t *reading);

/** What the processor had slept at the line before (sys/power.h), to tell each line's share. */
typedef struct {
    uint64_t slept_us; /* all it had slept since the start */
    int64_t at_ms;     /* ... and when that line was noted */
} battery_journal_slept_t;

/** @brief A start: nothing slept yet, the first line counts from the start. */
void battery_journal_slept_init(battery_journal_slept_t *since);

/**
 * @brief The share of the time since the line before that the processor slept, for the line
 *        noted now: in percent, rounded down, never over 100 (the time and the sleep are read
 *        off two clocks). The next line counts from this one.
 *
 * @param slept_us All the processor slept since the start: it only grows.
 * @return 0 as well when no time went by, or when either went back.
 */
int battery_journal_slept_percent(battery_journal_slept_t *since, int64_t now_ms,
                                  uint64_t slept_us);

/**
 * @brief Write a reading's line: « run;seconds;hhmm;percent;mv;doing;light;supply;slept ». `run`
 * tells one start from the next (0..99, beyond it wraps); the seconds are since the start (capped
 * at 999999); `minute_of_day` is the local time, « ---- » when it is not known (negative); a
 * gauge or a voltage not read is « ? »; the supply is 'b' on the battery, 'u' plugged in; the
 * sleep is the reading's share, held within 0..100.
 * « 3;1234;1407;87;3912;s;50;b;69 »: the third start, 20 min 34 s in, at 14:07, 87 %, 3 912 mV,
 * the eyes asleep, the light at 50 %, on the battery, the processor asleep 69 % of the time since
 * the line before. A line noted before 2026-12-24 has eight fields.
 *
 * @return The line's length; 0, and an empty line, when `size` does not hold it whole: a line is
 *         never cut.
 */
size_t battery_journal_line(int run, int64_t now_ms, int minute_of_day,
                            const battery_journal_reading_t *reading, char *out, size_t size);

/* --- The ring the lines are kept in ----------------------------------------------------------- */

typedef struct {
    int next;    /* the place, 0 .. BATTERY_JOURNAL_LINES - 1, the next line goes to */
    int waiting; /* lines waiting to be kept, the oldest first */
    char lines[BATTERY_JOURNAL_WAITING_LINES][BATTERY_JOURNAL_LINE_BYTES];
} battery_journal_ring_t;

/**
 * @brief Start the ring at the place the flash's memory remembers for the next line; one that is
 *        no place of the ring (nothing kept yet, or a ring of another size) is the first.
 */
void battery_journal_ring_init(battery_journal_ring_t *ring, int next);

/**
 * @brief A line to keep: it waits until taken.
 * @return False, and the line is lost, when BATTERY_JOURNAL_WAITING_LINES wait already, or when
 *         it is longer than a line may be.
 */
bool battery_journal_ring_hold(battery_journal_ring_t *ring, const char *line);

/**
 * @brief Take the oldest waiting line, and the name it is kept under; the ring's next place moves
 *        on (the caller keeps the line, then `ring->next`).
 * @return False when none waits.
 */
bool battery_journal_ring_take(battery_journal_ring_t *ring, char key[BATTERY_JOURNAL_KEY_BYTES],
                               char line[BATTERY_JOURNAL_LINE_BYTES]);

/**
 * @brief The name of the `nth` kept line, the oldest first (0 .. BATTERY_JOURNAL_LINES - 1): to
 *        read the journal in its order. A place may hold nothing yet.
 */
void battery_journal_ring_key(const battery_journal_ring_t *ring, int nth,
                              char key[BATTERY_JOURNAL_KEY_BYTES]);

#ifdef __cplusplus
}
#endif

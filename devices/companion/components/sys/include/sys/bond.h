/*
 * sys - the bond: what the device remembers of its days with the person.
 *
 * Three facts: on how many days they came, which was the last, and the day of the last surprise.
 * From them: what the face owes someone who comes (a hello on the first visit of a day, a
 * reunion after days away), how warm it is at rest (it knows them better with the days, and
 * misses them when they stay away), and whether today may have its surprise.
 *
 * Everything is told in local days, and a day begins at BOND_DAY_STARTS_HOUR: someone up at one
 * in the morning is still of the evening before. An hour nobody knows claims nothing: no day is
 * counted, nobody is greeted, nothing is missed.
 *
 * Two memories, both the caller's. The one a restart keeps (RTC, not initialised at start) holds
 * the facts and the mood of a moment ago: a face that restarts is found as it was left. The
 * flash holds the facts alone, as a short text: a mood an hour old is no mood. Neither is
 * trusted unless it reads as this code wrote it.
 *
 * Pure code, tested on a PC. No name, no hour of the day, nothing of what was said or done:
 * counts and day numbers.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/** The axes of a mood, as the face has them (eyes_mood_t), in hundredths. */
#define BOND_MOOD_AXES 5
/** Room for the facts as a text, its end included. */
#define BOND_TEXT_BYTES 40
/** A time nobody knows. */
#define BOND_TIME_UNKNOWN (-1)

typedef struct {
    uint16_t days;        /**< Days on which the person came, each counted once. */
    int32_t last_day;     /**< The last of them (bond_day_of); 0: none yet. */
    int32_t surprise_day; /**< The day of the last surprise; 0: none yet. */
} bond_t;

/** What the face owes someone who comes. */
typedef enum {
    BOND_GREETING_NONE = 0, /**< They were here already today, or the hour is not known. */
    BOND_GREETING_HELLO,    /**< The first visit of a day. */
    BOND_GREETING_REUNION,  /**< ... after BOND_REUNION_DAYS away or more. */
} bond_greeting_t;

/** What survives a restart; the caller places it in memory a restart keeps. */
typedef struct {
    uint32_t mark;  /**< This code's own: anything else is read as empty. */
    uint32_t check; /**< Over what follows. */
    bond_t bond;
    int8_t mood[BOND_MOOD_AXES];
    uint8_t mood_kept; /**< A mood was noted with the facts. */
} bond_memory_t;

/** @brief Nothing known yet: no day, nobody. */
void bond_init(bond_t *bond);

/**
 * @brief A local date and time as seconds, to give the calls below.
 *
 * @param year The year, in full (2026); month 1 to 12, day 1 to 31, as a calendar says them.
 * @return Seconds since 1970-01-01 00:00 of that same local clock; BOND_TIME_UNKNOWN for a date
 *         no calendar has or one before 2000 (a clock nobody set).
 */
int64_t bond_local_seconds(int year, int month, int day, int hour, int minute, int second);

/** @brief The day a local time belongs to (it begins at BOND_DAY_STARTS_HOUR); 0 for a time
 *  nobody knows. */
int32_t bond_day_of(int64_t local_s);

/**
 * @brief The person is there (a touch, a button, the device picked up).
 *
 * The first visit of a day is counted and greeted. A clock set back to an earlier day counts
 * nothing and greets nobody: the bond follows it, and goes on from there.
 *
 * @param local_s Now (bond_local_seconds); BOND_TIME_UNKNOWN: nothing is claimed, nothing changes.
 */
bond_greeting_t bond_contact(bond_t *bond, int64_t local_s);

/**
 * @brief How warm the face is to the person at rest, -1 to 1.
 *
 * As warm as it knows them while they are about: that grows with the days they came, to 1 after
 * BOND_DAYS_TO_KNOW. While they stay away it misses them, the more the better it knows them: a
 * day is nothing, then it cools, to as cold after BOND_MISSED_FULL_DAYS as it was warm. Someone
 * it hardly knows is hardly missed. With no hour known, nobody is missed.
 */
float bond_warmth(const bond_t *bond, int64_t local_s);

/**
 * @brief Whether a surprise is played now: one a day at most, on a day the person came, once
 *        they have known each other for BOND_SURPRISE_FROM_DAYS, and then by chance.
 *
 * @param draw A number drawn at random by the caller: one chance in BOND_SURPRISE_ODDS.
 * @return true: the day has had its surprise (the bond notes it).
 */
bool bond_surprise(bond_t *bond, int64_t local_s, uint32_t draw);

/** @brief The facts as a short text, for the flash. */
void bond_write(const bond_t *bond, char out[BOND_TEXT_BYTES]);

/** @brief The facts from such a text. false, and *out untouched, for anything else: another
 *  layout, a text cut short, a figure changed. NULL reads as nothing. */
bool bond_read(const char *text, bond_t *out);

/**
 * @brief A mood as the memory keeps it: each axis (in units, -1 to 1) to the nearest hundredth.
 *        An axis out of its range is brought in; one that is no number is kept as 0.
 */
void bond_mood_pack(const float mood[BOND_MOOD_AXES], int8_t out[BOND_MOOD_AXES]);

/** @brief ... and back, in units. */
void bond_mood_unpack(const int8_t kept[BOND_MOOD_AXES], float mood[BOND_MOOD_AXES]);

/** @brief Note the facts, and the mood of the moment (NULL: none), in the memory a restart
 *  keeps. */
void bond_keep(bond_memory_t *memory, const bond_t *bond, const int8_t mood[BOND_MOOD_AXES]);

/**
 * @brief What the memory a restart keeps holds.
 *
 * @param[out] mood The mood noted, when one was (BOND_MOOD_AXES values).
 * @param[out] mood_kept Whether one was.
 * @return false, and nothing written, for a memory this code did not write (a power loss,
 *         another layout).
 */
bool bond_recall(const bond_memory_t *memory, bond_t *bond, int8_t mood[BOND_MOOD_AXES],
                 bool *mood_kept);

#ifdef __cplusplus
}
#endif

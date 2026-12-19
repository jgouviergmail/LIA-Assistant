/* sys - the bond (see bond.h). */
#include "sys/bond.h"

#include <math.h>
#include <stddef.h>
#include <string.h>

#include "constants.h"

#define DAY_S 86400
/** A clock before this year was never set: it counts from 1970 on its own. */
#define FIRST_YEAR 2000
/** This code's mark on the memory a restart keeps ("BOND"). */
#define MEMORY_MARK 0x424F4E44u
/** The text: its layout's name, then the days, the last day, the surprise's day and a check over
 *  what precedes it, in hexadecimal, colons between them. */
#define TEXT_LAYOUT "b1"
#define TEXT_LENGTH (2 + 1 + 4 + 1 + 8 + 1 + 8 + 1 + 8)

_Static_assert(TEXT_LENGTH < BOND_TEXT_BYTES, "the text and its end fit their room");

/* A check that any one changed byte changes (FNV-1a, 32 bits). */
static uint32_t check_add(uint32_t check, const void *bytes, size_t count)
{
    const uint8_t *byte = bytes;
    for (size_t i = 0; i < count; i++) {
        check = (check ^ byte[i]) * 16777619u;
    }
    return check;
}

static uint32_t check_start(void)
{
    return 2166136261u;
}

/* Days that can be: none before the first (0: no day yet). */
static bool plausible(const bond_t *bond)
{
    return bond->last_day >= 0 && bond->surprise_day >= 0;
}

void bond_init(bond_t *bond)
{
    memset(bond, 0, sizeof(*bond));
}

int64_t bond_local_seconds(int year, int month, int day, int hour, int minute, int second)
{
    if (year < FIRST_YEAR || month < 1 || month > 12 || day < 1 || day > 31 || hour < 0 ||
        hour > 23 || minute < 0 || minute > 59 || second < 0 || second > 60) {
        return BOND_TIME_UNKNOWN;
    }
    /* The days from 1970-01-01 to a date of the calendar, counting years from March so that the
     * leap day comes last (the usual closed form; no table, no loop). */
    const int64_t y = (int64_t)year - (month <= 2 ? 1 : 0);
    const int64_t era = y / 400;
    const int64_t year_of_era = y - era * 400;
    const int64_t day_of_year = (153 * (month + (month > 2 ? -3 : 9)) + 2) / 5 + day - 1;
    const int64_t day_of_era =
        year_of_era * 365 + year_of_era / 4 - year_of_era / 100 + day_of_year;
    const int64_t days = era * 146097 + day_of_era - 719468;
    return days * DAY_S + (int64_t)hour * 3600 + (int64_t)minute * 60 + second;
}

int32_t bond_day_of(int64_t local_s)
{
    const int64_t starts_s = (int64_t)BOND_DAY_STARTS_HOUR * 3600;
    if (local_s < starts_s) {
        return 0; /* a time nobody knows, or before any day began */
    }
    const int64_t day = (local_s - starts_s) / DAY_S;
    return day > INT32_MAX ? INT32_MAX : (int32_t)day;
}

bond_greeting_t bond_contact(bond_t *bond, int64_t local_s)
{
    const int32_t day = bond_day_of(local_s);
    if (day == 0 || day == bond->last_day) {
        return BOND_GREETING_NONE;
    }
    if (day < bond->last_day) {
        /* The clock was set back: the bond follows it, and claims nothing for it. */
        bond->last_day = day;
        return BOND_GREETING_NONE;
    }
    const bool back =
        bond->last_day != 0 && (int64_t)day - bond->last_day >= BOND_REUNION_DAYS;
    bond->last_day = day;
    if (bond->days < UINT16_MAX) {
        bond->days++;
    }
    return back ? BOND_GREETING_REUNION : BOND_GREETING_HELLO;
}

static float unit(float value)
{
    return value < 0.0f ? 0.0f : (value > 1.0f ? 1.0f : value);
}

float bond_warmth(const bond_t *bond, int64_t local_s)
{
    const float known = unit((float)bond->days / (float)BOND_DAYS_TO_KNOW);
    const int32_t day = bond_day_of(local_s);
    float missed = 0.0f;
    /* A day nobody knows is 0, before any other: nobody is missed then; nor is anybody by a
     * record that names no last day. */
    if (bond->last_day != 0 && day > bond->last_day) {
        const float away = (float)((int64_t)day - bond->last_day);
        missed = unit((away - (float)BOND_MISSED_FROM_DAYS) /
                      (float)(BOND_MISSED_FULL_DAYS - BOND_MISSED_FROM_DAYS));
    }
    /* Warm as it knows them; missing them takes that away, then as much again. */
    return known * (1.0f - 2.0f * missed);
}

bool bond_surprise(bond_t *bond, int64_t local_s, uint32_t draw)
{
    const int32_t day = bond_day_of(local_s);
    if (day == 0 || day != bond->last_day || day == bond->surprise_day ||
        bond->days < BOND_SURPRISE_FROM_DAYS || draw % BOND_SURPRISE_ODDS != 0) {
        return false;
    }
    bond->surprise_day = day;
    return true;
}

/* --- The flash's text ----------------------------------------------------------------------- */

static void put_hex(char *out, uint32_t value, int digits)
{
    for (int i = digits - 1; i >= 0; i--) {
        out[i] = "0123456789abcdef"[value & 0xFu];
        value >>= 4;
    }
}

/* `digits` hexadecimal figures, in this code's own writing (no capital, no sign, no space). */
static bool take_hex(const char *text, int digits, uint32_t *out)
{
    uint32_t value = 0;
    for (int i = 0; i < digits; i++) {
        const char c = text[i];
        const int figure = c >= '0' && c <= '9' ? c - '0' : (c >= 'a' && c <= 'f' ? c - 'a' + 10 : -1);
        if (figure < 0) {
            return false;
        }
        value = (value << 4) | (uint32_t)figure;
    }
    *out = value;
    return true;
}

void bond_write(const bond_t *bond, char out[BOND_TEXT_BYTES])
{
    char *at = out;
    memcpy(at, TEXT_LAYOUT ":", 3);
    at += 3;
    put_hex(at, bond->days, 4);
    at += 4;
    *at++ = ':';
    put_hex(at, (uint32_t)bond->last_day, 8);
    at += 8;
    *at++ = ':';
    put_hex(at, (uint32_t)bond->surprise_day, 8);
    at += 8;
    *at++ = ':';
    put_hex(at, check_add(check_start(), out, (size_t)(at - out)), 8);
    at += 8;
    *at = '\0';
}

/* Whether a text is exactly this long, reading no further than that. */
static bool is_long(const char *text, size_t length)
{
    for (size_t i = 0; i < length; i++) {
        if (text[i] == '\0') {
            return false;
        }
    }
    return text[length] == '\0';
}

bool bond_read(const char *text, bond_t *out)
{
    if (text == NULL || !is_long(text, TEXT_LENGTH) || memcmp(text, TEXT_LAYOUT ":", 3) != 0 ||
        text[7] != ':' || text[16] != ':' || text[25] != ':') {
        return false;
    }
    uint32_t days;
    uint32_t last_day;
    uint32_t surprise_day;
    uint32_t check;
    if (!take_hex(text + 3, 4, &days) || !take_hex(text + 8, 8, &last_day) ||
        !take_hex(text + 17, 8, &surprise_day) || !take_hex(text + 26, 8, &check) ||
        check != check_add(check_start(), text, 26)) {
        return false;
    }
    const bond_t read = {
        .days = (uint16_t)days,
        .last_day = (int32_t)last_day,
        .surprise_day = (int32_t)surprise_day,
    };
    if (!plausible(&read)) {
        return false;
    }
    *out = read;
    return true;
}

/* --- The memory a restart keeps ------------------------------------------------------------- */

void bond_mood_pack(const float mood[BOND_MOOD_AXES], int8_t out[BOND_MOOD_AXES])
{
    for (int axis = 0; axis < BOND_MOOD_AXES; axis++) {
        const float value = mood[axis];
        const float within =
            !isfinite(value) ? 0.0f : (value > 1.0f ? 1.0f : (value < -1.0f ? -1.0f : value));
        out[axis] = (int8_t)lroundf(100.0f * within);
    }
}

void bond_mood_unpack(const int8_t kept[BOND_MOOD_AXES], float mood[BOND_MOOD_AXES])
{
    for (int axis = 0; axis < BOND_MOOD_AXES; axis++) {
        mood[axis] = 0.01f * (float)kept[axis];
    }
}

/* Over the values, not over the layout: what lies between two fields holds nothing. */
static uint32_t memory_check(const bond_memory_t *memory)
{
    uint32_t check = check_start();
    check = check_add(check, &memory->bond.days, sizeof(memory->bond.days));
    check = check_add(check, &memory->bond.last_day, sizeof(memory->bond.last_day));
    check = check_add(check, &memory->bond.surprise_day, sizeof(memory->bond.surprise_day));
    check = check_add(check, memory->mood, sizeof(memory->mood));
    return check_add(check, &memory->mood_kept, sizeof(memory->mood_kept));
}

void bond_keep(bond_memory_t *memory, const bond_t *bond, const int8_t mood[BOND_MOOD_AXES])
{
    memory->bond = *bond;
    memory->mood_kept = mood != NULL ? 1 : 0;
    if (mood != NULL) {
        memcpy(memory->mood, mood, sizeof(memory->mood));
    } else {
        memset(memory->mood, 0, sizeof(memory->mood));
    }
    memory->check = memory_check(memory);
    memory->mark = MEMORY_MARK;
}

bool bond_recall(const bond_memory_t *memory, bond_t *bond, int8_t mood[BOND_MOOD_AXES],
                 bool *mood_kept)
{
    if (memory->mark != MEMORY_MARK || memory->check != memory_check(memory) ||
        memory->mood_kept > 1 || !plausible(&memory->bond)) {
        return false;
    }
    *bond = memory->bond;
    *mood_kept = memory->mood_kept == 1;
    if (*mood_kept) {
        memcpy(mood, memory->mood, sizeof(memory->mood));
    }
    return true;
}

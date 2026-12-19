/* net - times of day (see daytime.h). */
#include "net/daytime.h"

#include <stddef.h>

static bool is_digit(char c)
{
    return c >= '0' && c <= '9';
}

int daytime_parse(const char *hhmm)
{
    if (hhmm == NULL) {
        return -1;
    }
    int hours = 0;
    int digits = 0;
    const char *p = hhmm;
    while (is_digit(*p) && digits < 3) {
        hours = hours * 10 + (*p - '0');
        p++;
        digits++;
    }
    if (digits < 1 || digits > 2 || *p != ':' || !is_digit(p[1]) || !is_digit(p[2]) ||
        p[3] != '\0') {
        return -1;
    }
    const int minutes = (p[1] - '0') * 10 + (p[2] - '0');
    if (hours > 23 || minutes > 59) {
        return -1;
    }
    return hours * 60 + minutes;
}

/* Days from 1970-01-01 to a date of the proleptic Gregorian calendar (H. Hinnant's algorithm):
 * the year is counted from March, so that the leap day ends it. */
static int64_t days_from_civil(int64_t year, int month, int day)
{
    year -= month <= 2 ? 1 : 0;
    const int64_t era = (year >= 0 ? year : year - 399) / 400;
    const int64_t year_of_era = year - era * 400;
    const int64_t day_of_year = (153 * (month > 2 ? month - 3 : month + 9) + 2) / 5 + day - 1;
    const int64_t day_of_era =
        year_of_era * 365 + year_of_era / 4 - year_of_era / 100 + day_of_year;
    return era * 146097 + day_of_era - 719468;
}

int64_t daytime_epoch(int year, int month, int day, int hour, int minute, int second)
{
    return days_from_civil(year, month, day) * 86400 + (int64_t)hour * 3600 +
           (int64_t)minute * 60 + second;
}

static bool in_day(int minute)
{
    return minute >= 0 && minute < DAYTIME_MINUTES;
}

bool daytime_within(int start, int end, int minute)
{
    if (!in_day(start) || !in_day(end) || !in_day(minute) || start == end) {
        return false;
    }
    return start < end ? minute >= start && minute < end : minute >= start || minute < end;
}

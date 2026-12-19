/* sources: components/net/src */
/* Times of day and the night hours. */
#include "net/daytime.h"
#include "test.h"

static void a_time_of_day_is_read_or_refused(void)
{
    CHECK(daytime_parse("00:00") == 0);
    CHECK(daytime_parse("23:00") == 23 * 60);
    CHECK(daytime_parse("07:30") == 7 * 60 + 30);
    CHECK(daytime_parse("7:05") == 7 * 60 + 5);
    CHECK(daytime_parse("23:59") == 1439);
    CHECK(daytime_parse("24:00") == -1);
    CHECK(daytime_parse("12:60") == -1);
    CHECK(daytime_parse("12:5") == -1);
    CHECK(daytime_parse("123:00") == -1);
    CHECK(daytime_parse("12h30") == -1);
    CHECK(daytime_parse("12:30 ") == -1);
    CHECK(daytime_parse("") == -1);
    CHECK(daytime_parse(NULL) == -1);
}

static void the_night_wraps_past_midnight(void)
{
    const int start = daytime_parse("23:00");
    const int end = daytime_parse("07:00");
    CHECK(daytime_within(start, end, daytime_parse("23:00")));
    CHECK(daytime_within(start, end, daytime_parse("23:59")));
    CHECK(daytime_within(start, end, daytime_parse("00:00")));
    CHECK(daytime_within(start, end, daytime_parse("06:59")));
    CHECK(!daytime_within(start, end, daytime_parse("07:00")));
    CHECK(!daytime_within(start, end, daytime_parse("12:00")));
    CHECK(!daytime_within(start, end, daytime_parse("22:59")));
    /* Within one day. */
    CHECK(daytime_within(daytime_parse("13:00"), daytime_parse("15:00"), daytime_parse("14:00")));
    CHECK(!daytime_within(daytime_parse("13:00"), daytime_parse("15:00"), daytime_parse("15:00")));
    /* Starting where it ends, or with a bound that is not a time: nothing. */
    int held = 0;
    for (int minute = 0; minute < DAYTIME_MINUTES; minute++) {
        held += daytime_within(600, 600, minute) ? 1 : 0;
        held += daytime_within(-1, 420, minute) ? 1 : 0;
        held += daytime_within(1380, 2000, minute) ? 1 : 0;
    }
    CHECK(held == 0);
    CHECK(!daytime_within(start, end, -5));
    CHECK(!daytime_within(start, end, 5000));
    /* Over a whole day, the night holds exactly its eight hours. */
    int night = 0;
    for (int minute = 0; minute < DAYTIME_MINUTES; minute++) {
        night += daytime_within(start, end, minute) ? 1 : 0;
    }
    CHECK(night == 8 * 60);
}

static void a_utc_date_becomes_seconds_since_1970(void)
{
    CHECK(daytime_epoch(1970, 1, 1, 0, 0, 0) == 0);
    CHECK(daytime_epoch(1970, 1, 2, 0, 0, 1) == 86401);
    CHECK(daytime_epoch(2000, 1, 1, 0, 0, 0) == 946684800);
    CHECK(daytime_epoch(2025, 1, 1, 0, 0, 0) == 1735689600);
    CHECK(daytime_epoch(2026, 12, 16, 1, 30, 15) == 1797379200 + 5415);
    /* Leap days: 2028 has one, 2100 has none. */
    CHECK(daytime_epoch(2028, 2, 29, 0, 0, 0) == 1835395200);
    CHECK(daytime_epoch(2028, 3, 1, 0, 0, 0) - daytime_epoch(2028, 2, 28, 0, 0, 0) == 2 * 86400);
    CHECK(daytime_epoch(2100, 3, 1, 0, 0, 0) - daytime_epoch(2100, 2, 28, 0, 0, 0) == 86400);
    CHECK(daytime_epoch(2099, 12, 31, 23, 59, 59) + 1 == daytime_epoch(2100, 1, 1, 0, 0, 0));
}

int main(void)
{
    RUN(a_time_of_day_is_read_or_refused);
    RUN(the_night_wraps_past_midnight);
    RUN(a_utc_date_becomes_seconds_since_1970);
    return test_summary("test_daytime");
}

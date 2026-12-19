/* sources: components/companion_app/src components/display_out/src components/lia_client/src */
/* sources: components/json_lite/src components/eyes_core/src components/texts/src */
/* sources: components/voice_link/src */
/*
 * The status card's « Last session » (spec § 6.7): how the last press that opened ended and how
 * long the voice was there, in the device's language; one word shared between two tasks.
 */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

#include "companion_app/last_session.h"
#include "companion_app/refusals.h"
#include "display_out/layer_card.h"
#include "display_out/layer_clock.h"
#include "test.h"
#include "texts/texts.h"

static char line[64];

/* The line as the card gets it: the time written by the listening clock's own format. */
static size_t line_in(const last_session_t *last, texts_language_t language, char *out,
                      size_t size)
{
    char clock[LAYER_CLOCK_TEXT_BYTES];
    layer_clock_format(last->listened_s, clock, sizeof(clock));
    return last_session_line(last, clock, language, out, size);
}

static const char *line_of(last_session_t last, texts_language_t language)
{
    line_in(&last, language, line, sizeof(line));
    return line;
}

static void a_word_keeps_what_was_packed(void)
{
    const uint32_t seconds[] = {0u, 127u, 3725u, LAST_SESSION_LISTENED_MAX_S};
    for (int n = 0; n < NOTICE_COUNT; n++) {
        for (int live = 0; live < 2; live++) {
            for (size_t s = 0; s < sizeof(seconds) / sizeof(seconds[0]); s++) {
                const last_session_t in = {
                    .known = true, .notice = (notice_t)n, .was_live = live != 0,
                    .listened_s = seconds[s]};
                const last_session_t out = last_session_unpack(last_session_pack(&in));
                CHECK(out.known && out.notice == in.notice && out.was_live == in.was_live &&
                      out.listened_s == in.listened_s);
            }
        }
    }
    /* Longer than a word keeps: the longest it keeps. */
    const last_session_t long_one = {
        .known = true, .notice = NOTICE_CAP_REACHED, .was_live = true, .listened_s = UINT32_MAX};
    CHECK(last_session_unpack(last_session_pack(&long_one)).listened_s ==
          LAST_SESSION_LISTENED_MAX_S);
    /* None packs to 0, and 0 reads as none. */
    const last_session_t none = {.notice = NOTICE_NONE};
    CHECK(last_session_pack(&none) == 0u);
    CHECK(!last_session_unpack(0u).known);
}

static void a_word_no_pack_wrote_reads_as_none(void)
{
    /* A notice past the last one. */
    CHECK(!last_session_unpack(0xFFFFFFFFu).known);
}

static void a_session_that_listened_says_how_long_then_how_it_ended(void)
{
    const last_session_t off = {
        .known = true, .notice = NOTICE_LISTENING_OFF, .was_live = true, .listened_s = 127u};
    CHECK(strcmp(line_of(off, TEXTS_EN), "2:07 \xE2\x80\x94 Listening off") == 0);
    /* « 2:07 — Écoute désactivée », byte by byte (a hex escape would swallow the letters after). */
    CHECK(strcmp(line_of(off, TEXTS_FR),
                 "2:07 \xE2\x80\x94 \xC3\x89" "coute d\xC3\xA9" "sactiv\xC3\xA9" "e") == 0);
    const last_session_t long_one = {
        .known = true, .notice = NOTICE_CONNECTION_LOST, .was_live = true, .listened_s = 3725u};
    CHECK(strcmp(line_of(long_one, TEXTS_EN), "1:02:05 \xE2\x80\x94 Connection lost") == 0);
    /* Said by no notice: the time alone. */
    const last_session_t silent = {
        .known = true, .notice = NOTICE_NONE, .was_live = true, .listened_s = 59u};
    CHECK(strcmp(line_of(silent, TEXTS_EN), "0:59") == 0);
}

static void a_press_that_never_listened_says_how_it_ended_alone(void)
{
    const last_session_t refused = {.known = true, .notice = NOTICE_KEY_REFUSED};
    CHECK(strcmp(line_of(refused, TEXTS_EN), "Key refused") == 0);
    CHECK(strcmp(line_of(refused, TEXTS_FR), texts_get(TEXT_NOTICE_KEY_REFUSED, TEXTS_FR)) == 0);
    const last_session_t nothing_said = {.known = true, .notice = NOTICE_NONE};
    CHECK(line_in(&nothing_said, TEXTS_EN, line, sizeof(line)) == 0u && line[0] == '\0');
}

static void before_any_press_there_is_nothing(void)
{
    const last_session_t none = {.notice = NOTICE_NONE};
    memset(line, 'x', sizeof(line));
    CHECK(line_in(&none, TEXTS_EN, line, sizeof(line)) == 0u && line[0] == '\0');
}

/* Every notice, in every language, after the longest listening the clock says, fits a card row. */
static void every_line_fits_a_card_row(void)
{
    for (int n = 0; n < NOTICE_COUNT; n++) {
        for (int lang = 0; lang < TEXTS_LANGUAGE_COUNT; lang++) {
            const last_session_t last = {.known = true, .notice = (notice_t)n, .was_live = true,
                                         .listened_s = LAST_SESSION_LISTENED_MAX_S};
            char row[LAYER_CARD_MAX_BYTES];
            const size_t written = line_in(&last, (texts_language_t)lang, row, sizeof(row));
            char whole[128];
            const size_t wanted = line_in(&last, (texts_language_t)lang, whole, sizeof(whole));
            CHECK(written == wanted && strcmp(row, whole) == 0);
        }
    }
}

/* Too small a place cuts before a character, never inside one. */
static void a_line_cut_short_keeps_whole_characters(void)
{
    const last_session_t off = {
        .known = true, .notice = NOTICE_LISTENING_OFF, .was_live = true, .listened_s = 127u};
    char small[11]; /* « 2:07 — » and a space are 9 bytes; « É » would make 11 */
    CHECK(line_in(&off, TEXTS_FR, small, sizeof(small)) == 9u);
    CHECK(strcmp(small, "2:07 \xE2\x80\x94 ") == 0);
    char smaller[7]; /* the dash's three bytes do not fit after « 2:07 » */
    CHECK(line_in(&off, TEXTS_FR, smaller, sizeof(smaller)) == 5u);
    CHECK(strcmp(smaller, "2:07 ") == 0);
    char none[1];
    CHECK(line_in(&off, TEXTS_FR, none, sizeof(none)) == 0u && none[0] == '\0');
}

int main(void)
{
    RUN(a_word_keeps_what_was_packed);
    RUN(a_word_no_pack_wrote_reads_as_none);
    RUN(a_session_that_listened_says_how_long_then_how_it_ended);
    RUN(a_press_that_never_listened_says_how_it_ended_alone);
    RUN(before_any_press_there_is_nothing);
    RUN(every_line_fits_a_card_row);
    RUN(a_line_cut_short_keeps_whole_characters);
    return test_summary("test_last_session");
}

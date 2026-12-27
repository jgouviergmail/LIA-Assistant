/* sources: components/board/src */
/*
 * How the record device's frames are read (board/record_format.h): two plain channels with a
 * microphone first, or, where the speaker's own signal is asked for, the frame that carries it.
 */
#include <stdbool.h>
#include <stddef.h>
#include <string.h>

#include "board/record_format.h"
#include "test.h"

static int count(const char *layout, char letter)
{
    int found = 0;
    for (const char *at = layout; *at != '\0'; at++) {
        found += *at == letter ? 1 : 0;
    }
    return found;
}

static bool is_layout(const record_format_t *format, const char *wanted)
{
    return format->layout != NULL && strcmp(format->layout, wanted) == 0;
}

static void without_the_speaker_s_signal_a_frame_is_two_samples_a_microphone_first(void)
{
    const board_record_t converters[] = {BOARD_RECORD_ES8311, BOARD_RECORD_ES7210};
    for (size_t i = 0; i < sizeof(converters) / sizeof(converters[0]); i++) {
        record_format_t format;
        memset(&format, 0xA5, sizeof(format));
        record_format_for(converters[i], false, &format);
        CHECK(format.channels == 2 && format.bits == 16 && format.places == 2);
        CHECK(is_layout(&format, "MN"));
        CHECK(!format.reference);
    }
}

/* Measured on the 1.75C (2026-12-22): with its third input the ES7210 gives four samples a
 * frame, read as two 32-bit channels: the speaker's signal, the first microphone, an input left
 * unused, the second microphone. */
static void the_es7210_asked_for_the_speaker_s_signal_gives_four_samples_a_frame(void)
{
    record_format_t format;
    record_format_for(BOARD_RECORD_ES7210, true, &format);
    CHECK(format.channels == 2 && format.bits == 32 && format.places == 4);
    CHECK(is_layout(&format, "RMNN"));
    CHECK(format.reference);
}

/* The 1.8's ES8311 puts the speaker's own signal on its second channel whatever is asked: asked
 * for, the same frame is read with it. */
static void the_es8311_carries_the_speaker_s_signal_second(void)
{
    record_format_t format;
    record_format_for(BOARD_RECORD_ES8311, true, &format);
    CHECK(format.channels == 2 && format.bits == 16 && format.places == 2);
    CHECK(is_layout(&format, "MR"));
    CHECK(format.reference);
}

static void a_layout_names_every_place_one_microphone_and_the_signal_it_carries(void)
{
    const board_record_t converters[] = {BOARD_RECORD_ES8311, BOARD_RECORD_ES7210,
                                         (board_record_t)7};
    for (size_t i = 0; i < sizeof(converters) / sizeof(converters[0]); i++) {
        for (int with = 0; with <= 1; with++) {
            record_format_t format;
            record_format_for(converters[i], with != 0, &format);
            CHECK(format.layout != NULL);
            if (format.layout == NULL) {
                continue;
            }
            CHECK((int)strlen(format.layout) == format.places);
            CHECK(format.places == format.channels * format.bits / 16);
            CHECK(count(format.layout, 'M') == 1);
            CHECK(count(format.layout, 'R') == (format.reference ? 1 : 0));
            CHECK(count(format.layout, 'M') + count(format.layout, 'R') +
                      count(format.layout, 'N') ==
                  format.places);
        }
    }
}

static void a_converter_that_is_not_known_reads_as_two_plain_channels(void)
{
    record_format_t format;
    record_format_for((board_record_t)7, true, &format);
    CHECK(format.channels == 2 && format.bits == 16 && format.places == 2);
    CHECK(is_layout(&format, "MN"));
    CHECK(!format.reference);
    record_format_for((board_record_t)-1, false, &format);
    CHECK(is_layout(&format, "MN") && !format.reference);
}

int main(void)
{
    RUN(without_the_speaker_s_signal_a_frame_is_two_samples_a_microphone_first);
    RUN(the_es7210_asked_for_the_speaker_s_signal_gives_four_samples_a_frame);
    RUN(the_es8311_carries_the_speaker_s_signal_second);
    RUN(a_layout_names_every_place_one_microphone_and_the_signal_it_carries);
    RUN(a_converter_that_is_not_known_reads_as_two_plain_channels);
    return test_summary("record_format");
}

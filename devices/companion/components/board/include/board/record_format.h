/*
 * board - how the record device's frames are read (board_audio.h): what its opening asks for and
 * what each 16-bit sample of a frame is.
 *
 * The 1.8's ES8311 gives two 16-bit channels: its microphone, then the speaker's own signal (the
 * reference an echo canceller needs). The 1.75C's ES7210 gives its two microphones the same way;
 * asked for the speaker's own signal too (wired back to its third input), it changes to its
 * time-division mode: four 16-bit samples a frame, read as two 32-bit channels, in the order
 * measured on the board (2026-12-22, each input raised alone, COMPANION_QUALITY.md § I): the
 * speaker's signal, the first microphone, an input left unused, the second microphone.
 *
 * The front end listens to one microphone: the layout names the first, the second is left unused.
 * Portable C.
 */
#pragma once

#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

/** How the microphones reach the I2S port. */
typedef enum {
    BOARD_RECORD_ES8311 = 0, /**< The ES8311 records too: its one microphone, then the speaker's
                                  own signal (the record's second channel). */
    BOARD_RECORD_ES7210,     /**< An ES7210 records two microphones; the ES8311 only plays. */
} board_record_t;

typedef struct {
    int channels;       /**< What the record device is opened with ... */
    int bits;           /**< ... and how wide each channel is. */
    int places;         /**< 16-bit samples in a frame: channels * bits / 16. */
    const char *layout; /**< What each place holds, in the speech front end's letters: M the
                             microphone listened to, R the speaker's own signal, N a place left
                             unused. As many letters as places. */
    bool reference;     /**< The frame carries the speaker's own signal. */
} record_format_t;

/**
 * @brief The format of a converter's record device.
 *
 * @param record         The converter that records.
 * @param with_reference The speaker's own signal is asked for beside the microphone.
 * @param[out] out       The format; a converter that is not known reads as two plain channels.
 */
void record_format_for(board_record_t record, bool with_reference, record_format_t *out);

#ifdef __cplusplus
}
#endif

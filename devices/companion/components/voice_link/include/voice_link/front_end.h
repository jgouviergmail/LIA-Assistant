/*
 * voice_link - the microphone's front end, its stages called one by one.
 *
 * ESP-SR's all-in-one front end (its "AFE") is not used: it takes internal memory whatever is
 * asked of it, is made and undone by a task that needs 8 KB of internal stack of its own (a
 * session that left none could not undo it, and kept its 31 KB for good: measured 2026-12-22,
 * COMPANION_QUALITY.md § L), and works its echo canceller at every chunk. Here the stages the
 * companion uses are called directly, in the feeding task:
 *
 *  - shaped (the half duplex): the noise suppression, then the gain, as the all-in-one front end
 *    sets them (read in its code: the hardest suppression, a fixed digital gain with its
 *    limiter), then the fixed output gain;
 *  - cancelled (a microphone left open while the agent speaks): while the speaker sounds the
 *    agent's voice the echo canceller takes it out of the microphone; elsewhere there is no echo
 *    to take out, the canceller rests and keeps what it learnt of the room. The fixed output
 *    gain in both cases.
 *
 * Both give the same samples as the all-in-one front end did, one for one: the half duplex on
 * each board's frames, the canceller at work on the frames that carry the speaker's own signal
 * (2026-12-23, livekit_trial/src/front_end_compare_probe.c: none of 95 744 samples differs).
 *
 * One chunk in, as the record device gives it (board/record_format.h), one chunk of mono out.
 * Not thread-safe: one task feeds it.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "board/record_format.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct voice_front_end voice_front_end_t;

typedef enum {
    VOICE_FRONT_END_SHAPED = 0, /**< Noise suppression, then the gain. */
    VOICE_FRONT_END_CANCELLED,  /**< The speaker's own signal taken out of the microphone. */
} voice_front_end_kind_t;

/**
 * @brief Make a front end for frames of `format`.
 * @return NULL when it cannot be made (no room, or a canceller asked of frames that carry no
 *         speaker's signal); nothing is left taken.
 */
voice_front_end_t *voice_front_end_make(voice_front_end_kind_t kind, const record_format_t *format);

/** @brief Frames of the record device a chunk holds (as many mono samples come out). */
int voice_front_end_frames(const voice_front_end_t *front_end);

/**
 * @brief One chunk through the front end.
 * @param chunk voice_front_end_frames() frames as the record device gives them.
 * @param echo  Whether the speaker sounds the agent's voice during this chunk, its tail
 *              included: a cancelled front end works its canceller then, and only then. A
 *              shaped one does not read it.
 * @param out   Room for voice_front_end_frames() samples.
 */
void voice_front_end_process(voice_front_end_t *front_end, const int16_t *chunk, bool echo,
                             int16_t *out);

/** @brief Undo a front end (NULL: nothing). */
void voice_front_end_undo(voice_front_end_t *front_end);

#ifdef __cplusplus
}
#endif

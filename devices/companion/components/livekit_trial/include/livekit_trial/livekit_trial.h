/*
 * livekit_trial - the voice's measurements on the device (plan T9), behind compile-time switches
 * off by default (constants.h). Temporary: the voice's own component replaces it (T10).
 */
#pragma once

#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

/**
 * @brief Measure the codec: its two record channels in silence then under a quiet tone, then
 *        the volume from which the microphone saturates on the speaker.
 *
 * Free: nothing leaves the device. Runs in its own task, logs its figures, then ends; call it
 * once, after board_init.
 */
void livekit_trial_audio_probe(void);

/**
 * @brief Measure how the front end's echo cancelling leaves the person's voice when the speaker
 *        plays: silence, a speech-like signal at two volumes, the person alone, the person over
 *        the signal.
 *
 * Free: nothing leaves the device. Runs in its own task, logs its figures, then ends; call it
 * once, after board_init.
 *
 * @param cue Told true when the person should speak, false when they may stop; on the probe's
 *            task.
 */
void livekit_trial_aec_probe(void (*cue)(bool speak));

/**
 * @brief Find where the microphone is: whether the speaker reaches the record with its
 *        amplifier off (crosstalk), then each codec input while the person speaks and in
 *        silence.
 *
 * Free: nothing leaves the device. Runs in its own task, logs its figures, then ends.
 *
 * @param cue Told true when the person should speak, false when they may stop.
 */
void livekit_trial_mic_probe(void (*cue)(bool speak));

/**
 * @brief Measure the voice's capture source (voice_link) part by part: silence, the person at
 *        25 cm then 1 m, the echo of volume 70, the person over it.
 *
 * Free: nothing leaves the device. Runs in its own task, logs its figures, then ends.
 *
 * @param cue Told true when the person should speak, false when they may stop.
 */
void livekit_trial_capture_probe(void (*cue)(bool speak));

/**
 * @brief Measure the voice's load: a session's media (voice_media.h) run without a room, in four
 *        phases (at rest, the person speaking, both at once, the agent speaking), each core's
 *        largest tasks logged after each (load_probe.c).
 *
 * Silent (the codec muted, and checked, first) and free: nothing leaves the device. Runs in its own
 * task, then ends; the main task's own census stays off meanwhile (APP_T12_LOAD_PROBE).
 */
void livekit_trial_load_probe(void);

/**
 * @brief Open sessions on LIA's door and join the agent's room, as constants.h's APP_T9_JOIN_*
 *        say; logs the connection, the memory and the transcriptions' shape.
 *
 * BILLED: each joined session runs on the person's own key. Runs in its own task; call it once,
 * after LIA answered.
 *
 * @param on_joined Told true once a room is joined (the person may speak), false once it is
 *                  left; on the trial's task.
 */
void livekit_trial_join(void (*on_joined)(bool joined));

#ifdef __cplusplus
}
#endif

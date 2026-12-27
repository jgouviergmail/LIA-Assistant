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
 * @brief Measure what each mode of the echo canceller costs (aec_cost_probe.c): the time
 *        elapsed around a frame on each core, the frames late, the memory held, and each core's
 *        largest tasks after each mode, where the mode's share of a core is read.
 *
 * Silent (no codec is opened) and free: nothing leaves the device. Runs in its own task, then
 * ends; the main task's own census stays off meanwhile (APP_E0_AEC_COST_PROBE).
 */
void livekit_trial_aec_cost_probe(void);

/**
 * @brief Measure what the voice's Opus encoder costs, setting by setting (opus_cost_probe.c):
 *        the time elapsed around a frame of a voice, of a faint noise and of silence, on a
 *        stack in PSRAM then in internal memory, and how much of that stack is used.
 *
 * Silent (no codec is opened) and free: nothing leaves the device. Runs in its own tasks on
 * core 0, then ends (APP_E3_OPUS_COST_PROBE).
 */
void livekit_trial_opus_cost_probe(void);

/**
 * @brief Measure what the microphone's front end costs with its echo canceller, setting by
 *        setting (afe_cost_probe.c): the time elapsed around a feed on core 0 then on the
 *        face's core under the face held at its slow rate, the chunks late, the memory held,
 *        the level that comes out, and each core's largest tasks after each setting.
 *
 * Silent (no codec is opened) and free: nothing leaves the device. Runs in its own tasks, then
 * ends; the main task's own census stays off meanwhile (APP_E4_AFE_COST_PROBE).
 */
void livekit_trial_afe_cost_probe(void);

/**
 * @brief Start and stop the microphone's capture several times in a row, as as many sessions
 *        would, and count the memory around each (capture_cycle_probe.c): what a session takes
 *        must come back when it ends.
 *
 * Silent (the record device is opened, nothing plays) and free: nothing leaves the device. Its
 * last line is the verdict. Runs in its own task, then ends (APP_E7_CAPTURE_CYCLE_PROBE).
 */
void livekit_trial_capture_cycle_probe(void);

/**
 * @brief Compare, sample by sample, what the microphone's front end gives with its stages called
 *        one by one against ESP-SR's all-in-one front end, on the same synthetic frames
 *        (front_end_compare_probe.c): the half duplex on each board's frames, the microphone
 *        left open on the frames that carry the speaker's own signal.
 *
 * Silent (no codec is opened) and free: nothing leaves the device. One line a comparison. Runs
 * in its own task, then ends (APP_E6_FRONT_END_COMPARE_PROBE: defined in that build only).
 */
void livekit_trial_front_end_compare_probe(void);

/** What the sound bench asks of the person, for whoever shows it. Written out on the screen: a
 *  dot's colour alone was missed, and the listening's own notice said « listening » of a build
 *  that listens to nothing (2026-12-22). */
typedef enum {
    LIVEKIT_TRIAL_CUE_NONE = 0, /**< Nothing: the bench is not in its heard parts. */
    LIVEKIT_TRIAL_CUE_SILENCE,  /**< Say nothing. */
    LIVEKIT_TRIAL_CUE_SPEAK,    /**< Speak, and go on speaking. */
} livekit_trial_cue_t;

/**
 * @brief The sound bench of the full duplex study (step E1, echo_bench.c), on the 1.75C: which
 *        channel of its microphones' converter carries what, how loud the speaker comes back in
 *        the microphones at each volume, what each mode of the echo canceller leaves of it, the
 *        person over it, and what a voice detector makes of both.
 *
 * Its first part is silent (the amplifier held off; a microphone that follows the codec ends
 * the bench) and runs at once: it also finds which place of a frame is which input. Then it
 * waits for the person's go (livekit_trial_echo_bench_button): everything after it is HEARD,
 * from its first second. Free: nothing leaves
 * the device. Runs in its own task and logs its figures part by part; once ended (« bench
 * done »), it says them all again every minute until the device is restarted.
 *
 * With APP_E1_ECHO_PROBE 3 its heard parts are the short ones of step E1b: the person's voice
 * through the canceller that also suppresses what is left of the echo, then two minutes of echo
 * alone under it.
 *
 * @param cue Told what the bench asks of the person at each heard part, and that it asks
 *            nothing once they are over; on the bench's task.
 */
void livekit_trial_echo_bench(void (*cue)(livekit_trial_cue_t ask));

/**
 * @brief The person's button for the sound bench (BOOT): any press is their go for its heard
 *        parts; once gone, a hold ends them at once, the amplifier off, and another press
 *        changes nothing. Any task.
 *
 * @param held The button is held, not just pressed.
 */
void livekit_trial_echo_bench_button(bool held);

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

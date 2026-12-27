/*
 * voice_link - the microphone as the voice publishes it: an esp_capture audio source, 16 kHz
 * mono PCM. The codec's microphone channel goes through the front end's stages, called one by
 * one in the feeding task (front_end.h), and is raised to a speaking level.
 *
 * Half duplex (the owner's decision, 2026-12-17): noise suppression and gain, no echo
 * cancelling. While the agent speaks the caller's gate keeps the microphone closed and the front
 * end is fed silence: the agent never hears itself, and the gain never learns the echo.
 *
 * The microphone left open (VOICE_FULL_DUPLEX_TRIAL, the owner's direction of 2026-12-22): on a
 * board that gives the speaker's own signal beside its microphones (board_audio_record_format),
 * the gate no longer closes anything: while the agent's voice sounds the echo canceller takes
 * it out of the microphone, the provider hears the person over it and decides who speaks; while
 * it does not, the canceller rests and the microphone goes as it is. On any other board that
 * build stays half duplex.
 *
 * What a start makes (the record device opened, the front end, the feeding), a stop undoes in
 * the task that asks, without taking memory; a start that cannot be done, and a feeding the
 * record device gives nothing to, are said (voice_capture_failed).
 */
#pragma once

#include <stdbool.h>

#include "esp_capture_audio_src_if.h"
#include "voice_link/turn_gate.h"

#ifdef __cplusplus
extern "C" {
#endif

/**
 * @brief The source, made once (board_audio_init must have succeeded); NULL without memory.
 *
 * Started and stopped by the capture with each session: the record device is opened, its gains set
 * and the front end made at start; all of it undone at stop.
 *
 * @param gate Asked for every chunk the microphone gives (turn_gate_mic_open); NULL: always open.
 *             With the microphone left open it closes nothing: it says when the canceller
 *             works.
 */
esp_capture_audio_src_if_t *voice_capture_new(const turn_gate_t *gate);

/** @brief The level of what the microphone sends, in dBFS (-96 in silence or when stopped). */
float voice_capture_level_dbfs(void);

/**
 * @brief Whether the microphone failed its session: asked to start and could not (the record
 *        device, the front end or the feeding), or started and then given nothing by the record
 *        device, so that its feeding ended by itself. Either way the session hears nobody.
 *        Forgotten at the next start that succeeds, and once read as true (whoever reads it
 *        ends that session). From any task.
 */
bool voice_capture_failed(void);

/**
 * @brief Whether a session on this device leaves the microphone open while the agent speaks:
 *        the build's choice (VOICE_FULL_DUPLEX_TRIAL), on a board that gives the speaker's own
 *        signal beside its microphones. Known once the board's sound is made, whether a source
 *        is started or not: where the microphone's two works run follows it (VOICE_FEED_*,
 *        VOICE_SDK_ENCODER_*), so that one firmware serves both boards as each was measured.
 */
bool voice_capture_keeps_open(void);

/** @brief Whether a source is started with the microphone left open (voice_capture_keeps_open):
 *  false when stopped. */
bool voice_capture_full_duplex(void);

#ifdef __cplusplus
}
#endif

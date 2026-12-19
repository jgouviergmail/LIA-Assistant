/*
 * voice_link - the microphone as the voice publishes it: an esp_capture audio source, 16 kHz
 * mono PCM. The codec's microphone channel goes through ESP-SR's front end (noise suppression and
 * automatic gain, WebRTC) and is raised to a speaking level.
 *
 * Half duplex (the owner's decision, 2026-12-17): no echo cancelling, whose cost the device's
 * processor cannot carry beside the eyes (measured in four billed sessions). While the agent
 * speaks the caller's gate keeps the microphone closed and the front end is fed silence: the agent
 * never hears itself, and the automatic gain never learns the echo.
 */
#pragma once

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
 */
esp_capture_audio_src_if_t *voice_capture_new(const turn_gate_t *gate);

/** @brief The level of what the microphone sends, in dBFS (-96 in silence or when stopped). */
float voice_capture_level_dbfs(void);

#ifdef __cplusplus
}
#endif

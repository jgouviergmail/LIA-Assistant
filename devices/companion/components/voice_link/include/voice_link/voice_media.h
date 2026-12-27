/*
 * voice_link - the voice's media, made once: the SDK's audio threads placed on the cores, the
 * microphone's capture (voice_capture.h) and the speaker's renderer (voice_speaker.h), both
 * following the conversation's turns (turn_gate.h).
 *
 * The agent's voice is decoded at the speaker's rate when VOICE_DECODE_AT_SPEAKER_RATE says so:
 * the SDK opens the agent's Opus stream at its negotiated 48 kHz stereo, which the renderer then
 * converts to the speaker's 16 kHz; an Opus decoder gives any rate itself, at a fraction of the
 * work (the stream is opened through a linker wrap of av_render_add_audio_stream, the SDK's only
 * door to the renderer's decoder).
 *
 * The voice's session (voice_link.c) and the voice's load bench (livekit_trial) make the same.
 */
#pragma once

#include "av_render.h"
#include "board/board_audio.h"
#include "esp_capture.h"
#include "esp_err.h"
#include "voice_link/turn_gate.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    board_audio_t audio;          /**< The codec: its playback and record devices. */
    esp_capture_handle_t capture; /**< The microphone, Opus-encoded by the capture's sink. */
    esp_capture_audio_src_if_t *source; /**< That microphone itself (front end, half-duplex
                                             gate), read directly by a WebSocket wire. */
    av_render_handle_t render;    /**< The agent's voice: decoded, converted, played. */
} voice_media_t;

/**
 * @brief Make the media, once.
 *
 * @param gate The conversation's turns: the microphone asks it, the speaker tells it.
 * @return ESP_ERR_NOT_FOUND without a codec; ESP_ERR_NO_MEM; ESP_FAIL when the SDK refuses.
 */
esp_err_t voice_media_make(voice_media_t *media, turn_gate_t *gate);

/**
 * @brief A session is over, its microphone stopped: the renderer lets go of the session's stream
 *        (its decoder's thread, its converter, what it still held of the voice) and the speaker's
 *        device closes. The sound port is then as after a start: the next session's microphone
 *        finds its clock (voice_speaker.h), and nothing of a session is kept by the next one.
 *        At every session's end, whatever the wire; nothing when no stream was played.
 */
void voice_media_rest(voice_media_t *media);

#ifdef __cplusplus
}
#endif

/*
 * voice_link - the speaker as the agent's voice reaches it: an av_render audio renderer writing to
 * the codec. Each frame is measured BEFORE it is written: the turn gate learns the voice before it
 * sounds (the microphone closes ahead of it: the codec's DMA plays a frame up to 90 ms after it is
 * handed over), and a cut answer is written as silence (turn_gate.h).
 *
 * av_render's own I2S renderer observes a frame only after writing it, too late for both.
 */
#pragma once

#include "audio_render.h"
#include "esp_codec_dev.h"
#include "voice_link/turn_gate.h"

#ifdef __cplusplus
extern "C" {
#endif

/**
 * @brief The renderer, made once, for av_render_cfg_t.audio_render; NULL without memory.
 *
 * av_render opens it at each stream's first packet: the codec's playback device is then opened at
 * 16-bit (any other width is refused, said), unless it already is. av_render's close does NOT
 * close that device: the session's end does (voice_speaker_rest), once, because the port's
 * library loses the port's clock when a speaker is closed and opened again while the microphone
 * runs (voice_speaker.c).
 *
 * @param playback The codec's playback device.
 * @param gate     The conversation's turns, told of every frame and asked what to play.
 */
audio_render_handle_t voice_speaker_new(esp_codec_dev_handle_t playback, turn_gate_t *gate);

/**
 * @brief The level of what the speaker plays now, in dBFS: -96 when nothing was played for
 *        VOICE_LEVEL_FRESH_MS (a stream may stop sending in its pauses), or when it plays silence.
 */
float voice_speaker_level_dbfs(void);

/** @brief Silence at once (a session over): the level reads -96 until a frame is played again. */
void voice_speaker_quiet(void);

/**
 * @brief A session is over: the codec's playback device is closed, and what the renderer still
 *        holds of the session's voice is let go. The sound port is then as after a start, for
 *        the next session's microphone. From the link's task, at every session's end, whatever
 *        the wire; nothing when no device is open.
 */
void voice_speaker_rest(void);

#ifdef __cplusplus
}
#endif

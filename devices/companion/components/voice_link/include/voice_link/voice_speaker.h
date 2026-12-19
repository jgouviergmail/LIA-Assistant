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
 * Opened and closed by av_render with each stream: it opens the codec at 16-bit (any other width is
 * refused, said), and closes it.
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

#ifdef __cplusplus
}
#endif

/*
 * voice_link - the voice of a WebSocket wire (design 2026-12-17): PCM pieces queued in PSRAM as
 * they arrive, without ever blocking the socket's reading (its pings, a cut, a lookup), gathered
 * into whole blocks converted to the speaker's rate, and played at their own pace through the
 * renderer (av_render: spread on the speaker's two channels, then voice_speaker: the half-duplex
 * gate, the level the eyes read). Internal to the component.
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "av_render.h"
#include "esp_err.h"

/** @brief Take the queue and start the task (once). */
esp_err_t voice_player_init(av_render_handle_t render);

/** @brief A new voice: 16-bit mono PCM at `rate` Hz from now on (what was queued goes); false
 *  when a voice at that rate cannot be cut in whole blocks or converted (said in the log). */
bool voice_player_start(uint32_t rate);

/** @brief Whether the queue takes `bytes` more of the voice now (a voice that is not playing takes
 *  any: it goes nowhere): not once full, nor faster than read_ahead.h says. Asked by one task,
 *  before a message is read, it keeps the voice on the network. */
bool voice_player_has_room(size_t bytes);

/** @brief A piece of the voice, copied into the queue; dropped and counted when it is full. */
void voice_player_push(const uint8_t *pcm, size_t bytes);

/** @brief Drop what is queued at once (a cut): the voice stops where it is. */
void voice_player_flush(void);

/** @brief The voice is over: what is queued goes, the renderer's stream ends. */
void voice_player_stop(void);

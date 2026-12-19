/*
 * voice_link - the microphone of a WebSocket wire (design 2026-12-17): the source the media made
 * (the front end, then the half-duplex gate: silence while the voice is heard) read directly, 40
 * ms at a time, converted to the wire's rate, and handed to the wire to write and send, by a task
 * of its own. Internal to the component.
 *
 * The capture (esp_capture) is not used: LiveKit keeps its sink in Opus, always on, and a second
 * sink would start the Opus encoder for nothing. The pump alone starts, reads and stops the
 * source: a stop is asked of it, never done beside a read.
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "esp_capture.h"
#include "esp_err.h"

/** What the pump hands over, on its task: 16-bit mono PCM at the wire's rate. */
typedef void (*voice_pump_chunk_t)(const uint8_t *pcm, size_t bytes, void *ctx);

/** @brief Take the buffers and start the task (once); the source is the media's. */
esp_err_t voice_pump_init(esp_capture_audio_src_if_t *source);

/** @brief The microphone at `rate` Hz, each chunk to `chunk`; false when it cannot start. */
bool voice_pump_start(uint32_t rate, voice_pump_chunk_t chunk, void *ctx);

/** @brief Whether the microphone is under way: false once it stopped, or failed to start. */
bool voice_pump_running(void);

/** @brief The microphone stops; returns once the source is stopped (or VOICE_PUMP_STOP_WAIT_MS
 *  went by, which is said). */
void voice_pump_stop(void);

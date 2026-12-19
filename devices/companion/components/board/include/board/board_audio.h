/*
 * board - the audio path: the ES8311 codec over I2S, at the voice's rate (AUDIO_SAMPLE_RATE_HZ,
 * 16-bit). Two devices of the one codec: the speaker's (playback) and the microphone's (record,
 * two channels: the microphone, then the speaker's own signal, the reference an echo canceller
 * needs). The driver knows one codec, not two devices: it powers the amplifier at each opening
 * of either and cuts it at each closing.
 *
 * The devices are made once and opened by whoever uses them (the capture, the renderer): nothing
 * here starts the microphone or the speaker. The codec's control goes over the board's I2C bus,
 * through the driver's bus lock, at an opening or a volume change only.
 */
#pragma once

#include "esp_codec_dev.h"
#include "esp_err.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    esp_codec_dev_handle_t playback; /**< The speaker. */
    esp_codec_dev_handle_t record;   /**< The microphone, then the speaker's reference. */
} board_audio_t;

/**
 * @brief Make the I2S port and the codec's two devices, after board_init, from one task.
 *
 * One attempt per boot: a later call answers the first one's verdict (the same devices, or the
 * same error; a failed attempt has undone what it made). The amplifier is off on return.
 *
 * @return ESP_ERR_NOT_FOUND when the board has no codec answering (board_init's caps); another
 *         error when a driver refuses; ESP_OK with *out filled otherwise.
 */
esp_err_t board_audio_init(board_audio_t *out);

/**
 * @brief Set the microphone's analog preamplifier, in dB: 0 to 30, by 3.
 *
 * The codec's driver sets it to its maximum (30 dB) each time the codec starts: call it after
 * each opening of the record device. Measured (plan T9): the analog input clips 22 dB under
 * digital full scale, and at 30 dB the speaker's echo reaches it from volume 60.
 *
 * @return ESP_ERR_INVALID_ARG for a gain the codec does not have; ESP_ERR_INVALID_STATE before
 *         board_audio_init succeeded.
 */
esp_err_t board_audio_set_preamp(int db);

#ifdef __cplusplus
}
#endif

/*
 * board - the audio path, at the voice's rate (AUDIO_SAMPLE_RATE_HZ, 16-bit), as the board wires
 * it (its profile). Two devices over one I2S port: the speaker's (playback, an ES8311 on every
 * board) and the microphone's (record, two channels):
 * - on the 1.8, the same ES8311: its one microphone, then the speaker's own signal, the reference
 *   an echo canceller needs; that driver knows one codec, not two devices: it powers the
 *   amplifier at each opening of either and cuts it at each closing;
 * - on the 1.75C, an ES7210: its two microphones; the ES8311 only plays, and only the speaker's
 *   opening powers the amplifier.
 * Either way the record's first channel is a microphone, read the same way; in the builds that
 * ask the 1.75C for the speaker's own signal too (the full-duplex trial, the sound bench), its
 * frames change: board_audio_record_format() says how they are read.
 *
 * The devices are made once and opened by whoever uses them (the capture, the renderer): nothing
 * here starts the microphone or the speaker. The codecs' control goes over the board's I2C bus,
 * through the driver's bus lock, at an opening or a volume change only.
 */
#pragma once

#include "board/record_format.h"
#include "esp_codec_dev.h"
#include "esp_err.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    esp_codec_dev_handle_t playback; /**< The speaker. */
    esp_codec_dev_handle_t record;   /**< The microphones, read as board_audio_record_format()
                                          says: two channels, a microphone first, unless the
                                          speaker's own signal is asked for. */
} board_audio_t;

/**
 * @brief Make the I2S port and the codecs' two devices, after board_init, from one task.
 *
 * One attempt per boot: a later call answers the first one's verdict (the same devices, or the
 * same error; a failed attempt has undone what it made). The amplifier is off on return. The
 * microphone's gain is the board's (its profile) at the person's level (board_audio_set_mic_level),
 * applied at each opening.
 *
 * @return ESP_ERR_NOT_FOUND when the board is unknown or its codecs do not answer (board_init's
 *         caps); another error when a driver refuses; ESP_OK with *out filled otherwise.
 */
esp_err_t board_audio_init(board_audio_t *out);

/**
 * @brief Open one of the two devices, or close it, after board_audio_init, from any task: the
 *        product's only way to either.
 *
 * They share one I2S port, which the codecs' library sets at each opening from both formats, with
 * nothing that keeps two tasks apart (esp_codec_dev, platform/audio_codec_data_i2s.c). The two
 * openings may well fall together: a provider that speaks first does so while the session's
 * microphone starts. The port would then be set from one format or the other (the full-duplex
 * builds of the 1.75C hear wider frames than they play), or a channel be set again just as the
 * other task started it, which the library answers by crashing the device (set_drv_fs). Here, one
 * task at a time.
 *
 * @return ESP_CODEC_DEV_OK, or the library's refusal.
 */
int board_audio_open(esp_codec_dev_handle_t device, esp_codec_dev_sample_info_t *format);
void board_audio_close(esp_codec_dev_handle_t device);

/**
 * @brief How the record device's frames are read on this board, in this build: what to open it
 *        with, and what each 16-bit sample of a frame is (board/record_format.h). Two plain
 *        channels before board_audio_init succeeded.
 */
void board_audio_record_format(record_format_t *out);

/**
 * @brief Put back, after each opening of the record device, what the codec's driver set at it.
 *
 * On the 1.8 the ES8311's driver sets its analog preamplifier to its maximum (30 dB) each time the
 * codec starts: measured (plan T9), the analog input clips 22 dB under digital full scale, and at
 * 30 dB the speaker's echo reaches it from volume 60; the board's value at the person's level
 * goes back. The 1.75C's ES7210 keeps the gain it was given: nothing to do, unless the speaker's
 * own signal is read beside the microphones (the full-duplex trial): the opening gave that input
 * the microphones' gain, and its own goes back (AUDIO_REFERENCE_GAIN_DB).
 *
 * @return ESP_OK; ESP_ERR_INVALID_STATE before board_audio_init succeeded.
 */
esp_err_t board_audio_mic_opened(void);

/**
 * @brief The microphone's level the person set (0..100, 50: the board's own gain; board/mic_level.h)
 *        on the board's stage, at once: the 1.8's preamplifier (written again at each opening of
 *        the microphone, board_audio_mic_opened), the 1.75C's amplifier. Kept before
 *        board_audio_init, applied by it.
 *
 * @return ESP_OK, or the driver's refusal (the 1.8's then takes the level at its next opening).
 */
esp_err_t board_audio_set_mic_level(int level);

#ifdef __cplusplus
}
#endif

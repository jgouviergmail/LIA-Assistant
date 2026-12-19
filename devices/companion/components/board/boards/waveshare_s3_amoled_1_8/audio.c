/* board - the audio path of the Waveshare ESP32-S3-Touch-AMOLED-1.8 (see board_audio.h). */
#include "board/board_audio.h"

#include "board/board.h"
#include "board_pins.h"
#include "constants.h"
#include "driver/gpio.h"
#include "driver/i2s_std.h"
#include "esp_codec_dev_defaults.h"
#include "esp_log.h"

static const char *TAG = "board_audio";

/* ES8311 register 0x14: bits 5-4 the input (01: MIC1, where this board's microphone is wired,
 * differential), bits 3-0 the preamplifier's gain in 3 dB steps. */
#define ES8311_REG_PREAMP 0x14
#define ES8311_PREAMP_MIC1 0x10
#define ES8311_PREAMP_STEP_DB 3
#define ES8311_PREAMP_MAX_DB 30

/* What one attempt made, kept to undo a failed one. */
typedef struct {
    i2s_chan_handle_t tx;
    i2s_chan_handle_t rx;
    const audio_codec_ctrl_if_t *ctrl;
    const audio_codec_gpio_if_t *gpio;
    const audio_codec_if_t *codec;
    const audio_codec_data_if_t *data;
    board_audio_t devices;
} parts_t;

static board_audio_t s_audio;
static esp_err_t s_status;
static bool s_attempted;

/* One I2S port both ways: standard (Philips) slots, two channels, the codec's clock from MCLK. */
static esp_err_t make_i2s(parts_t *parts)
{
    i2s_chan_config_t channel = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_0, I2S_ROLE_MASTER);
    channel.auto_clear = true; /* nothing written: silence, never the last sound repeated */
    esp_err_t err = i2s_new_channel(&channel, &parts->tx, &parts->rx);
    const i2s_std_config_t slots = {
        .clk_cfg = I2S_STD_CLK_DEFAULT_CONFIG(AUDIO_SAMPLE_RATE_HZ),
        .slot_cfg = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(AUDIO_BITS_PER_SAMPLE,
                                                        I2S_SLOT_MODE_STEREO),
        .gpio_cfg =
            {
                .mclk = BOARD_I2S_PIN_MCLK,
                .bclk = BOARD_I2S_PIN_BCLK,
                .ws = BOARD_I2S_PIN_WS,
                .dout = BOARD_I2S_PIN_DOUT,
                .din = BOARD_I2S_PIN_DIN,
            },
    };
    err = err != ESP_OK ? err : i2s_channel_init_std_mode(parts->tx, &slots);
    err = err != ESP_OK ? err : i2s_channel_init_std_mode(parts->rx, &slots);
    /* The codec is configured with its clocks running. */
    err = err != ESP_OK ? err : i2s_channel_enable(parts->tx);
    return err != ESP_OK ? err : i2s_channel_enable(parts->rx);
}

/* The codec over the board's I2C bus, then its two devices over the I2S port. */
static esp_err_t make_codec(parts_t *parts, i2c_master_bus_handle_t bus)
{
    audio_codec_i2c_cfg_t control = {
        .port = I2C_NUM_0,
        .addr = ES8311_CODEC_DEFAULT_ADDR,
        .bus_handle = bus,
    };
    parts->ctrl = audio_codec_new_i2c_ctrl(&control);
    parts->gpio = audio_codec_new_gpio();
    if (parts->ctrl == NULL || parts->gpio == NULL) {
        return ESP_FAIL;
    }
    /* Both ways; the speaker's signal comes back on the record's second channel (no_dac_ref
     * false), the echo canceller's reference. */
    es8311_codec_cfg_t codec_config = {
        .codec_mode = ESP_CODEC_DEV_WORK_MODE_BOTH,
        .ctrl_if = parts->ctrl,
        .gpio_if = parts->gpio,
        .pa_pin = BOARD_AMP_PIN_ENABLE,
        .use_mclk = true,
        .no_dac_ref = false,
    };
    parts->codec = es8311_codec_new(&codec_config);
    if (parts->codec == NULL) {
        return ESP_FAIL;
    }
    /* The driver powers the amplifier as it configures the codec; the speaker is powered while
     * it is open only (the driver powers it again at each opening, off at each closing). */
    gpio_set_level(BOARD_AMP_PIN_ENABLE, 0);

    audio_codec_i2s_cfg_t data_config = {
        .port = I2S_NUM_0,
        .tx_handle = parts->tx,
        .rx_handle = parts->rx,
    };
    parts->data = audio_codec_new_i2s_data(&data_config);
    if (parts->data == NULL) {
        return ESP_FAIL;
    }
    esp_codec_dev_cfg_t playback = {
        .dev_type = ESP_CODEC_DEV_TYPE_OUT,
        .codec_if = parts->codec,
        .data_if = parts->data,
    };
    esp_codec_dev_cfg_t record = {
        .dev_type = ESP_CODEC_DEV_TYPE_IN,
        .codec_if = parts->codec,
        .data_if = parts->data,
    };
    parts->devices.playback = esp_codec_dev_new(&playback);
    parts->devices.record = esp_codec_dev_new(&record);
    if (parts->devices.playback == NULL || parts->devices.record == NULL) {
        return ESP_FAIL;
    }
    /* Kept by the device and applied at each opening. */
    return esp_codec_dev_set_in_gain(parts->devices.record, AUDIO_MIC_GAIN_DB) ==
                   ESP_CODEC_DEV_OK
               ? ESP_OK
               : ESP_FAIL;
}

/* Undoes a failed attempt, in the reverse order of the making. */
static void unmake(parts_t *parts)
{
    if (parts->devices.record != NULL) {
        esp_codec_dev_delete(parts->devices.record);
    }
    if (parts->devices.playback != NULL) {
        esp_codec_dev_delete(parts->devices.playback);
    }
    if (parts->data != NULL) {
        audio_codec_delete_data_if(parts->data);
    }
    if (parts->codec != NULL) {
        audio_codec_delete_codec_if(parts->codec); /* closes the codec: amplifier off */
    }
    if (parts->gpio != NULL) {
        audio_codec_delete_gpio_if(parts->gpio);
    }
    if (parts->ctrl != NULL) {
        audio_codec_delete_ctrl_if(parts->ctrl);
    }
    i2s_chan_handle_t channels[] = {parts->tx, parts->rx};
    for (size_t i = 0; i < sizeof channels / sizeof channels[0]; i++) {
        if (channels[i] != NULL) {
            i2s_channel_disable(channels[i]); /* refused when not enabled: nothing to undo */
            i2s_del_channel(channels[i]);
        }
    }
}

esp_err_t board_audio_init(board_audio_t *out)
{
    if (!s_attempted) {
        s_attempted = true;
        i2c_master_bus_handle_t bus = board_i2c();
        if (bus == NULL || !board_caps()->codec) {
            s_status = ESP_ERR_NOT_FOUND;
        } else {
            parts_t parts = {0};
            s_status = make_i2s(&parts);
            s_status = s_status != ESP_OK ? s_status : make_codec(&parts, bus);
            if (s_status == ESP_OK) {
                s_audio = parts.devices;
                /* The codec configured, the port rests until a device opens: the codec's library
                 * starts it at each opening and stops it at each closing (esp_codec_dev,
                 * audio_codec_data_i2s.c), as every session already ends. Left running, its DMA
                 * and the codec's clocks ran from the start to the first session for nothing
                 * (2026-12-19: both channels held their power lock 100 % of the time at rest). */
                i2s_channel_disable(parts.rx);
                i2s_channel_disable(parts.tx);
            } else {
                unmake(&parts);
            }
        }
        if (s_status == ESP_OK) {
            ESP_LOGI(TAG, "es8311 ready: %d Hz, %d bits, microphone +%.0f dB digital",
                     AUDIO_SAMPLE_RATE_HZ, AUDIO_BITS_PER_SAMPLE, (double)AUDIO_MIC_GAIN_DB);
        } else {
            ESP_LOGE(TAG, "no audio: %s", esp_err_to_name(s_status));
        }
    }
    if (s_status == ESP_OK) {
        *out = s_audio;
    }
    return s_status;
}

esp_err_t board_audio_set_preamp(int db)
{
    if (!s_attempted || s_status != ESP_OK) {
        return ESP_ERR_INVALID_STATE;
    }
    if (db < 0 || db > ES8311_PREAMP_MAX_DB || db % ES8311_PREAMP_STEP_DB != 0) {
        return ESP_ERR_INVALID_ARG;
    }
    const int value = ES8311_PREAMP_MIC1 | (db / ES8311_PREAMP_STEP_DB);
    return esp_codec_dev_write_reg(s_audio.record, ES8311_REG_PREAMP, value) == ESP_CODEC_DEV_OK
               ? ESP_OK
               : ESP_FAIL;
}

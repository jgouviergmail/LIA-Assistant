/* board - the audio path, as the board's profile wires it (see board_audio.h). */
#include "board/board_audio.h"

#include <math.h>
#include <stdatomic.h>

#include "board/board.h"
#include "board/mic_level.h"
#include "board_profile.h"
#include "constants.h"
#include "driver/gpio.h"
#include "driver/i2s_std.h"
#include "esp_codec_dev_defaults.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"

static const char *TAG = "board_audio";

/* ES8311 register 0x14: bits 5-4 the input (01: MIC1, where the 1.8's microphone is wired,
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
    const audio_codec_ctrl_if_t *mic_ctrl; /* the ES7210's, when the board has one */
    const audio_codec_if_t *mic_codec;
    const audio_codec_data_if_t *data;
    board_audio_t devices;
} parts_t;

static board_audio_t s_audio;
static esp_err_t s_status;
static bool s_attempted;
/** The I2S port the two devices share is set by one task at a time (board_audio_open). */
static StaticSemaphore_t s_port_memory;
static SemaphoreHandle_t s_port;
/** How the record device's frames are read, decided as the codecs are made. */
static record_format_t s_format;
/** The person's level (0..100): set by the main task, read where the microphone opens. */
static atomic_int s_mic_level = 50;

/* Whether the speaker's own signal is asked for beside the microphones: where the board wires it
 * back to a converter that can carry it (its profile), in the builds that read it: the
 * full-duplex trial, for its echo canceller, and the sound bench. */
static bool with_reference(const board_profile_t *profile)
{
    return profile->echo_reference && (VOICE_FULL_DUPLEX_TRIAL != 0 || APP_E1_ECHO_PROBE != 0);
}

/* The record device's gain: the ES8311's digital gain is the board's own; the ES7210's amplifier
 * takes the person's level. */
static float record_gain_db(const board_profile_t *profile)
{
    if (profile->record != BOARD_RECORD_ES7210) {
        return profile->mic_gain_db;
    }
    return mic_level_db(profile->mic_gain_db, atomic_load(&s_mic_level), 0.0f,
                        AUDIO_ES7210_GAIN_MAX_DB, MIC_LEVEL_STEP_DB);
}

/* One I2S port both ways: standard (Philips) slots, two channels, the codecs' clock from MCLK. */
static esp_err_t make_i2s(parts_t *parts, const board_profile_t *profile)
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
                .mclk = profile->i2s_mclk,
                .bclk = profile->i2s_bclk,
                .ws = profile->i2s_ws,
                .dout = profile->i2s_dout,
                .din = profile->i2s_din,
            },
    };
    err = err != ESP_OK ? err : i2s_channel_init_std_mode(parts->tx, &slots);
    err = err != ESP_OK ? err : i2s_channel_init_std_mode(parts->rx, &slots);
    /* The codecs are configured with their clocks running. */
    err = err != ESP_OK ? err : i2s_channel_enable(parts->tx);
    return err != ESP_OK ? err : i2s_channel_enable(parts->rx);
}

/* The ES7210 records the 1.75C's two microphones, in standard I2S (its driver's choice for two):
 * the same two channels the ES8311 gives the 1.8's voice, read the same way. Asked for the
 * speaker's own signal too, wired back to its third input, the chip changes to its time-division
 * mode: four sixteen-bit samples a frame where two were (board/record_format.h). */
static esp_err_t make_microphones(parts_t *parts, i2c_master_bus_handle_t bus, bool reference)
{
    audio_codec_i2c_cfg_t control = {
        .port = I2C_NUM_0,
        .addr = ES7210_CODEC_DEFAULT_ADDR,
        .bus_handle = bus,
    };
    parts->mic_ctrl = audio_codec_new_i2c_ctrl(&control);
    if (parts->mic_ctrl == NULL) {
        return ESP_FAIL;
    }
    es7210_codec_cfg_t config = {
        .ctrl_if = parts->mic_ctrl,
        .mic_selected = (uint8_t)(ES7210_SEL_MIC1 | ES7210_SEL_MIC2 |
                                  (reference ? ES7210_SEL_MIC3 : 0)),
    };
    parts->mic_codec = es7210_codec_new(&config);
    return parts->mic_codec != NULL ? ESP_OK : ESP_FAIL;
}

/* The codecs over the board's I2C bus, then their two devices over the I2S port. */
static esp_err_t make_codec(parts_t *parts, i2c_master_bus_handle_t bus,
                            const board_profile_t *profile)
{
    const bool es7210 = profile->record == BOARD_RECORD_ES7210;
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
    /* With its own microphone, both ways: the speaker's signal comes back on the record's second
     * channel (no_dac_ref false), the echo canceller's reference. Beside an ES7210, it only
     * plays. */
    es8311_codec_cfg_t codec_config = {
        .codec_mode = es7210 ? ESP_CODEC_DEV_WORK_MODE_DAC : ESP_CODEC_DEV_WORK_MODE_BOTH,
        .ctrl_if = parts->ctrl,
        .gpio_if = parts->gpio,
        .pa_pin = profile->amp_enable,
        .use_mclk = true,
        .no_dac_ref = false,
    };
    parts->codec = es8311_codec_new(&codec_config);
    if (parts->codec == NULL) {
        return ESP_FAIL;
    }
    /* The driver powers the amplifier as it configures the codec; the speaker is powered while
     * it is open only (the driver powers it again at each opening, off at each closing). */
    gpio_set_level(profile->amp_enable, 0);
    if (es7210 && make_microphones(parts, bus, with_reference(profile)) != ESP_OK) {
        return ESP_FAIL;
    }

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
        .codec_if = es7210 ? parts->mic_codec : parts->codec,
        .data_if = parts->data,
    };
    parts->devices.playback = esp_codec_dev_new(&playback);
    parts->devices.record = esp_codec_dev_new(&record);
    if (parts->devices.playback == NULL || parts->devices.record == NULL) {
        return ESP_FAIL;
    }
    /* Kept by the device and applied at each opening. */
    return esp_codec_dev_set_in_gain(parts->devices.record, record_gain_db(profile)) ==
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
    if (parts->mic_codec != NULL) {
        audio_codec_delete_codec_if(parts->mic_codec);
    }
    if (parts->mic_ctrl != NULL) {
        audio_codec_delete_ctrl_if(parts->mic_ctrl);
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
        s_port = xSemaphoreCreateMutexStatic(&s_port_memory);
        i2c_master_bus_handle_t bus = board_i2c();
        const board_profile_t *profile = board_active_profile();
        if (bus == NULL || profile == NULL || !board_caps()->codec) {
            s_status = ESP_ERR_NOT_FOUND;
        } else {
            parts_t parts = {0};
            s_status = make_i2s(&parts, profile);
            s_status = s_status != ESP_OK ? s_status : make_codec(&parts, bus, profile);
            if (s_status == ESP_OK) {
                s_audio = parts.devices;
                record_format_for(profile->record, with_reference(profile), &s_format);
                /* The codecs configured, the port rests until a device opens: the codec's library
                 * starts it at each opening and stops it at each closing (esp_codec_dev,
                 * audio_codec_data_i2s.c), as every session already ends. Left running, its DMA
                 * and the codecs' clocks ran from the start to the first session for nothing
                 * (2026-12-19: both channels held their power lock 100 % of the time at rest). */
                i2s_channel_disable(parts.rx);
                i2s_channel_disable(parts.tx);
            } else {
                unmake(&parts);
            }
        }
        if (s_status == ESP_OK) {
            ESP_LOGI(TAG, "%s ready: %d Hz, %d bits, microphone +%.1f dB (level %d), frames %s%s",
                     profile->record == BOARD_RECORD_ES7210 ? "es8311 and es7210" : "es8311",
                     AUDIO_SAMPLE_RATE_HZ, AUDIO_BITS_PER_SAMPLE, (double)record_gain_db(profile),
                     atomic_load(&s_mic_level), s_format.layout,
                     s_format.reference ? " (with the speaker's own signal)" : "");
        } else {
            ESP_LOGE(TAG, "no audio: %s", esp_err_to_name(s_status));
        }
    }
    if (s_status == ESP_OK) {
        *out = s_audio;
    }
    return s_status;
}

int board_audio_open(esp_codec_dev_handle_t device, esp_codec_dev_sample_info_t *format)
{
    xSemaphoreTake(s_port, portMAX_DELAY);
    const int opened = esp_codec_dev_open(device, format);
    xSemaphoreGive(s_port);
    return opened;
}

void board_audio_close(esp_codec_dev_handle_t device)
{
    xSemaphoreTake(s_port, portMAX_DELAY);
    esp_codec_dev_close(device);
    xSemaphoreGive(s_port);
}

void board_audio_record_format(record_format_t *out)
{
    if (s_attempted && s_status == ESP_OK) {
        *out = s_format;
    } else {
        record_format_for(BOARD_RECORD_ES8311, false, out); /* two plain channels: nothing read */
    }
}

/* The speaker's own signal on the ES7210's third input takes a gain of its own: each opening, and
 * each change of the microphones' level, gives every input the microphones'. The sound bench
 * sets its inputs itself, part by part. */
static esp_err_t write_reference_gain(const board_profile_t *profile)
{
    if (VOICE_FULL_DUPLEX_TRIAL == 0 || !s_format.reference ||
        profile->record != BOARD_RECORD_ES7210) {
        return ESP_OK;
    }
    return esp_codec_dev_set_in_channel_gain(s_audio.record,
                                             ESP_CODEC_DEV_MAKE_CHANNEL_MASK(AUDIO_REFERENCE_INPUT),
                                             AUDIO_REFERENCE_GAIN_DB) == ESP_CODEC_DEV_OK
               ? ESP_OK
               : ESP_FAIL;
}

/* The ES8311's preamplifier at the person's level, written. */
static esp_err_t write_preamp(const board_profile_t *profile)
{
    const int db = (int)lroundf(mic_level_db((float)profile->mic_preamp_db,
                                             atomic_load(&s_mic_level), 0.0f,
                                             AUDIO_1_8_PREAMP_MAX_DB, MIC_LEVEL_STEP_DB));
    if (db > ES8311_PREAMP_MAX_DB || db % ES8311_PREAMP_STEP_DB != 0) {
        return ESP_ERR_INVALID_ARG;
    }
    const int value = ES8311_PREAMP_MIC1 | (db / ES8311_PREAMP_STEP_DB);
    return esp_codec_dev_write_reg(s_audio.record, ES8311_REG_PREAMP, value) == ESP_CODEC_DEV_OK
               ? ESP_OK
               : ESP_FAIL;
}

esp_err_t board_audio_mic_opened(void)
{
    if (!s_attempted || s_status != ESP_OK) {
        return ESP_ERR_INVALID_STATE;
    }
    const board_profile_t *profile = board_active_profile();
    const esp_err_t reference = write_reference_gain(profile);
    if (profile->mic_preamp_db < 0) {
        return reference; /* nothing else the driver set at the opening needs putting back */
    }
    const esp_err_t preamp = write_preamp(profile);
    return preamp != ESP_OK ? preamp : reference;
}

esp_err_t board_audio_set_mic_level(int level)
{
    atomic_store(&s_mic_level, level < 0 ? 0 : level > 100 ? 100 : level);
    if (!s_attempted || s_status != ESP_OK) {
        return ESP_OK; /* board_audio_init applies it */
    }
    const board_profile_t *profile = board_active_profile();
    if (profile->record == BOARD_RECORD_ES7210) {
        if (esp_codec_dev_set_in_gain(s_audio.record, record_gain_db(profile)) !=
            ESP_CODEC_DEV_OK) {
            return ESP_FAIL;
        }
        return write_reference_gain(profile); /* the level went to every input */
    }
    if (profile->mic_preamp_db < 0) {
        return ESP_OK;
    }
    /* The 1.8's preamplifier, at once; written again at the microphone's next opening, where the
     * driver sets its own. */
    return write_preamp(profile);
}

/*
 * livekit_trial - the voice's load, measured on the device (plan T12): a session's media, made as a
 * session makes them (voice_media.h: the same threads on the same cores, the same capture, gate and
 * speaker, the agent's voice decoded the same way), run without a room. Silent: the codec is muted
 * (and checked) before anything plays. Free: nothing leaves the device. The eyes play a session's
 * states meanwhile; each phase ends with the census of each core (cpu_census_log).
 *
 *   0. at rest: the eyes alone;
 *   1. the person speaks: the microphone captured as in a session (its source, front end and gate)
 *      and ONE encoder, as a session runs, on the encoder's core and priority: it encodes a
 *      synthetic voice as the person's would be, where the session's own would encode the room;
 *   2. both at once (the most a half-duplex session meets: the person speaking over an answer just
 *      cut, its rest still decoded): phase 1, and the agent's voice: Opus packets of a synthetic
 *      voice, 48 kHz stereo at 64 kbit/s (heavier than speech needs: an upper bound), decoded and
 *      played at their real pace;
 *   3. the agent speaks: its voice alone, the microphone closed by the session's own gate, the
 *      encoder on the silence a closed microphone gives.
 *
 * One encoder, never two: the capture is given a PCM sink, so that its pipeline encodes nothing
 * itself (its `aenc_0` thread stays, at 1 % of its core, measured). With both (until 2026-12-18)
 * a room that is not quiet took the whole of core 1 at phase 1, and the task watchdog restarted
 * the device whatever the eyes cost.
 *
 * The console loses lines (measured: a census swallowed whole, a header alone; the first and the
 * last phases' most of all): a census missing is a line lost, not a measure; each one says its
 * window's length. Why is not known (2026-12-18: neither how the host reads the port nor a burst,
 * a census alone on the console is lost as often): the probe is run twice.
 */
#include <math.h>
#include <stdatomic.h>
#include <string.h>

#include "constants.h"
#include "display_out/display_out.h"
#include "encoder/esp_audio_enc.h"
#include "encoder/impl/esp_opus_enc.h"
#include "esp_capture_sink.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "livekit_trial/livekit_trial.h"
#include "sys/cpu_census_log.h"
#include "voice_link/turn_gate.h"
#include "voice_link/voice_capture.h"
#include "voice_link/voice_media.h"
#include "voice_link/voice_speaker.h"

static const char *TAG = "t12_load";

#define PHASE_MS 30000
#define FRAME_MS 20
#define AGENT_RATE 48000
#define AGENT_CHANNELS 2
#define AGENT_BITRATE 64000
#define AGENT_PACKETS 50 /* one second of the agent's voice, played in a loop */
#define AGENT_PACKET_MAX 400
#define PERSON_FRAMES (AUDIO_SAMPLE_RATE_HZ * FRAME_MS / 1000)
#define PERSON_SECOND (AUDIO_SAMPLE_RATE_HZ) /* one second of the person's voice, in a loop */
#define HARMONICS 30
#define VOICE_AMPLITUDE 3000.0f /* about -20 dBFS while voiced */
#define TASK_STACK (8 * 1024)
/* Opus encodes on its caller's stack: the SDK gives its encoder 40 KB (voice_media.c). */
#define ENCODING_STACK (40 * 1024)
#define SYLLABLE_US 250000 /* the person's synthetic syllables: four a second */
#define CONSOLE_DRAIN_MS 300

typedef struct {
    uint8_t bytes[AGENT_PACKET_MAX];
    uint32_t size;
} packet_t;

typedef struct {
    float phase;
    uint32_t n;
} voice_t;

static voice_media_t s_media;
static turn_gate_t s_gate;
static packet_t *s_packets;
static int16_t *s_person;  /* PERSON_SECOND samples */
static int16_t *s_silence; /* PERSON_FRAMES samples of a closed microphone */
static esp_capture_sink_handle_t s_sink;
static atomic_bool s_person_speaks;
static atomic_bool s_agent_speaks;
static atomic_bool s_capturing;
static atomic_uint s_frames_pulled;
static atomic_uint s_person_encoded;
static atomic_uint s_person_longest_us;
static atomic_uint s_agent_late;
static atomic_uint s_agent_refused;
static atomic_uint s_agent_longest_us;

/* A voice-like signal: harmonics of a pitch drifting between 110 and 190 Hz, falling 6 dB per
 * octave, in syllables four a second with a pause every fifth; written to every channel. */
static void say(voice_t *voice, int16_t *out, int frames, int rate, int channels)
{
    for (int i = 0; i < frames; i++, voice->n++) {
        const float t = (float)voice->n / (float)rate;
        const float pitch = 150.0f + 40.0f * sinf(2.0f * (float)M_PI * 0.7f * t);
        voice->phase += 2.0f * (float)M_PI * pitch / (float)rate;
        if (voice->phase > 2.0f * (float)M_PI) {
            voice->phase -= 2.0f * (float)M_PI;
        }
        /* sin(h x) by recurrence: sin((h+1) x) = 2 cos(x) sin(h x) - sin((h-1) x). */
        const float twice_cos = 2.0f * cosf(voice->phase);
        float before = 0.0f;
        float now = sinf(voice->phase);
        float sum = 0.0f;
        for (int h = 1; h <= HARMONICS && (float)h * pitch < (float)rate / 2.0f - 500.0f; h++) {
            sum += now / (float)h;
            const float next = twice_cos * now - before;
            before = now;
            now = next;
        }
        const float beat = fmodf(t * 4.0f, 5.0f);
        const float syllable = beat < 4.0f ? fabsf(sinf((float)M_PI * fmodf(beat, 1.0f))) : 0.0f;
        const int16_t value = (int16_t)(sum * syllable * VOICE_AMPLITUDE);
        for (int c = 0; c < channels; c++) {
            out[i * channels + c] = value;
        }
    }
}

static esp_audio_enc_handle_t open_opus(int rate, int channels, int bitrate,
                                        esp_opus_enc_application_t application)
{
    esp_opus_enc_config_t opus = ESP_OPUS_ENC_CONFIG_DEFAULT();
    opus.sample_rate = rate;
    opus.channel = channels;
    opus.bitrate = bitrate;
    opus.application_mode = application;
    esp_audio_enc_config_t config = {.type = ESP_AUDIO_TYPE_OPUS, .cfg = &opus,
                                     .cfg_sz = sizeof(opus)};
    esp_audio_enc_handle_t encoder = NULL;
    return esp_audio_enc_open(&config, &encoder) == ESP_AUDIO_ERR_OK ? encoder : NULL;
}

/* The encoder's own frame sizes: what it takes in, the room its output may need. */
static uint8_t *output_room(esp_audio_enc_handle_t encoder, int expected_in, int *room)
{
    int in_size = 0;
    if (esp_audio_enc_get_frame_size(encoder, &in_size, room) != ESP_AUDIO_ERR_OK ||
        in_size != expected_in || *room <= 0) {
        ESP_LOGE(TAG, "encoder frame: %d bytes in (%d expected), %d out", in_size, expected_in,
                 *room);
        return NULL;
    }
    return heap_caps_malloc((size_t)*room, MALLOC_CAP_SPIRAM);
}

/* One second of the agent's voice, encoded once, before anything is measured. */
static bool make_agent_voice(void)
{
    const int frames = AGENT_RATE * FRAME_MS / 1000;
    const int in_bytes = frames * AGENT_CHANNELS * (int)sizeof(int16_t);
    int16_t *pcm = heap_caps_malloc((size_t)in_bytes, MALLOC_CAP_SPIRAM);
    s_packets = heap_caps_calloc(AGENT_PACKETS, sizeof(packet_t), MALLOC_CAP_SPIRAM);
    esp_audio_enc_handle_t encoder =
        open_opus(AGENT_RATE, AGENT_CHANNELS, AGENT_BITRATE, ESP_OPUS_ENC_APPLICATION_AUDIO);
    int room = 0;
    uint8_t *packet = encoder != NULL ? output_room(encoder, in_bytes, &room) : NULL;
    bool made = pcm != NULL && s_packets != NULL && packet != NULL;
    voice_t voice = {0};
    for (int p = 0; made && p < AGENT_PACKETS; p++) {
        say(&voice, pcm, frames, AGENT_RATE, AGENT_CHANNELS);
        esp_audio_enc_in_frame_t in = {.buffer = (uint8_t *)pcm, .len = (uint32_t)in_bytes};
        esp_audio_enc_out_frame_t out = {.buffer = packet, .len = (uint32_t)room};
        made = esp_audio_enc_process(encoder, &in, &out) == ESP_AUDIO_ERR_OK &&
               out.encoded_bytes > 0 && out.encoded_bytes <= AGENT_PACKET_MAX;
        if (made) {
            memcpy(s_packets[p].bytes, packet, out.encoded_bytes);
            s_packets[p].size = out.encoded_bytes;
        }
    }
    if (encoder != NULL) {
        esp_audio_enc_close(encoder);
    }
    heap_caps_free(packet);
    heap_caps_free(pcm);
    return made;
}

/* The agent's voice, at its real pace, as the SDK's receiving thread hands it to the renderer. */
static void agent_task(void *arg)
{
    (void)arg;
    TickType_t wake = xTaskGetTickCount();
    uint32_t packet = 0;
    int64_t due_us = esp_timer_get_time();
    for (;;) {
        vTaskDelayUntil(&wake, pdMS_TO_TICKS(FRAME_MS));
        due_us += FRAME_MS * 1000;
        if (!atomic_load(&s_agent_speaks)) {
            due_us = esp_timer_get_time();
            continue;
        }
        const packet_t *next = &s_packets[packet++ % AGENT_PACKETS];
        av_render_audio_data_t data = {.pts = packet * FRAME_MS, .data = (uint8_t *)next->bytes,
                                       .size = next->size};
        const int64_t from_us = esp_timer_get_time();
        if (av_render_add_audio_data(s_media.render, &data) != 0) {
            atomic_fetch_add(&s_agent_refused, 1);
        }
        const int64_t now_us = esp_timer_get_time();
        const unsigned took_us = (unsigned)(now_us - from_us);
        if (took_us > atomic_load(&s_agent_longest_us)) {
            atomic_store(&s_agent_longest_us, took_us);
        }
        if (now_us - due_us > FRAME_MS * 1000) {
            atomic_fetch_add(&s_agent_late, 1);
            due_us = now_us; /* late once, counted once */
        }
    }
}

/* The session's one encoder, on its core and priority: while the microphone is captured it encodes
 * the person's synthetic voice when they speak, the silence of a closed microphone otherwise. */
static void person_task(void *arg)
{
    esp_audio_enc_handle_t encoder = arg;
    int room = 0;
    uint8_t *packet = output_room(encoder, PERSON_FRAMES * (int)sizeof(int16_t), &room);
    if (packet == NULL) {
        ESP_LOGE(TAG, "the person's encoder has no room: not measured");
        vTaskDeleteWithCaps(NULL);
        return;
    }
    TickType_t wake = xTaskGetTickCount();
    uint32_t at = 0;
    for (;;) {
        vTaskDelayUntil(&wake, pdMS_TO_TICKS(FRAME_MS));
        if (!atomic_load(&s_capturing)) {
            continue;
        }
        const bool speaks = atomic_load(&s_person_speaks);
        esp_audio_enc_in_frame_t in = {.buffer = (uint8_t *)(speaks ? &s_person[at] : s_silence),
                                       .len = PERSON_FRAMES * sizeof(int16_t)};
        esp_audio_enc_out_frame_t out = {.buffer = packet, .len = (uint32_t)room};
        at = speaks ? (at + PERSON_FRAMES) % PERSON_SECOND : at;
        const int64_t from_us = esp_timer_get_time();
        if (esp_audio_enc_process(encoder, &in, &out) == ESP_AUDIO_ERR_OK) {
            atomic_fetch_add(&s_person_encoded, 1);
        }
        const unsigned took_us = (unsigned)(esp_timer_get_time() - from_us);
        if (took_us > atomic_load(&s_person_longest_us)) {
            atomic_store(&s_person_longest_us, took_us);
        }
    }
}

/* The microphone's frames taken as the SDK's streaming thread takes them (and dropped). */
static void pull_task(void *arg)
{
    (void)arg;
    for (;;) {
        vTaskDelay(pdMS_TO_TICKS(FRAME_MS));
        if (!atomic_load(&s_capturing)) {
            continue;
        }
        esp_capture_stream_frame_t frame = {.stream_type = ESP_CAPTURE_STREAM_TYPE_AUDIO};
        while (esp_capture_sink_acquire_frame(s_sink, &frame, true) == ESP_CAPTURE_ERR_OK) {
            atomic_fetch_add(&s_frames_pulled, 1);
            esp_capture_sink_release_frame(s_sink, &frame);
        }
    }
}

static float eye_level(float dbfs)
{
    const float level =
        (dbfs - EYES_LEVEL_FLOOR_DBFS) / (EYES_LEVEL_TOP_DBFS - EYES_LEVEL_FLOOR_DBFS);
    return level < 0.0f ? 0.0f : level > 1.0f ? 1.0f : level;
}

/* What the face hears during the phases, asked by the drawing task at every frame as in a session
 * (display_out.h): the person's level follows their synthetic syllables, the agent's is what is
 * played. */
static void hear(float *mic, float *voice)
{
    const float syllable = (float)(esp_timer_get_time() % SYLLABLE_US) / (float)SYLLABLE_US;
    const float person_dbfs = atomic_load(&s_person_speaks)
                                  ? -30.0f + 15.0f * sinf(2.0f * (float)M_PI * syllable)
                                  : -96.0f;
    *mic = eye_level(person_dbfs);
    *voice = eye_level(voice_speaker_level_dbfs());
}

/* A phase: the eyes in `state`, hearing as hear() says, for PHASE_MS. */
static void run_phase(const char *name, eyes_state_t state, bool person, bool agent)
{
    atomic_store(&s_frames_pulled, 0);
    atomic_store(&s_person_encoded, 0);
    atomic_store(&s_person_longest_us, 0);
    atomic_store(&s_agent_late, 0);
    atomic_store(&s_agent_refused, 0);
    atomic_store(&s_agent_longest_us, 0);
    ESP_LOGI(TAG, "phase: %s", name);
    display_out_set_state(state);
    atomic_store(&s_person_speaks, person);
    atomic_store(&s_agent_speaks, agent);
    /* As the application does at each of its ticks (companion_app.c): while the canceller
     * works, the face is held at its slow rate. */
    for (int waited = 0; waited < PHASE_MS; waited += COMPANION_APP_TICK_MS) {
        display_out_hold_slow_rate(
            voice_capture_full_duplex() &&
            !turn_gate_mic_open(&s_gate, (uint32_t)(esp_timer_get_time() / 1000)));
        vTaskDelay(pdMS_TO_TICKS(COMPANION_APP_TICK_MS));
    }
    display_out_hold_slow_rate(false);
    atomic_store(&s_person_speaks, false);
    atomic_store(&s_agent_speaks, false);
    ESP_LOGI(TAG,
             "%s: %u microphone frames taken, %u frames encoded (%u us at most), "
             "%u agent packets late, %u refused (%u us at most to hand one over); free: %u "
             "internal, %u PSRAM",
             name, (unsigned)atomic_load(&s_frames_pulled), (unsigned)atomic_load(&s_person_encoded),
             (unsigned)atomic_load(&s_person_longest_us), (unsigned)atomic_load(&s_agent_late),
             (unsigned)atomic_load(&s_agent_refused), (unsigned)atomic_load(&s_agent_longest_us),
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
    ESP_LOGI(TAG, "census of %s:", name);
    cpu_census_log();
    /* The console (USB Serial/JTAG, no driver) drops what a burst puts beyond the host's reading:
     * measured, the next phase's first logs swallowed this census. It drains first. */
    vTaskDelay(pdMS_TO_TICKS(CONSOLE_DRAIN_MS));
}

static bool silenced(void)
{
    esp_codec_dev_handle_t speaker = s_media.audio.playback;
    bool muted = false;
    return esp_codec_dev_set_out_vol(speaker, 0) == ESP_CODEC_DEV_OK &&
           esp_codec_dev_set_out_mute(speaker, true) == ESP_CODEC_DEV_OK &&
           esp_codec_dev_get_out_mute(speaker, &muted) == ESP_CODEC_DEV_OK && muted;
}

static void load_probe(void *arg)
{
    (void)arg;
    turn_gate_init(&s_gate, (uint32_t)(esp_timer_get_time() / 1000));
    const esp_err_t made = voice_media_make(&s_media, &s_gate);
    s_person = heap_caps_malloc(PERSON_SECOND * sizeof(int16_t), MALLOC_CAP_SPIRAM);
    s_silence = heap_caps_calloc(PERSON_FRAMES, sizeof(int16_t), MALLOC_CAP_SPIRAM);
    /* VoIP at 32 kbit/s, 16 kHz: SILK, as the session's encoder (its watchdog trace, 2026-12-16,
     * showed silk_Encode). */
    esp_audio_enc_handle_t person = open_opus(AUDIO_SAMPLE_RATE_HZ, 1, 32000,
                                              ESP_OPUS_ENC_APPLICATION_VOIP);
    if (made != ESP_OK || !silenced() || s_person == NULL || s_silence == NULL ||
        person == NULL || !make_agent_voice()) {
        ESP_LOGE(TAG, "not started (media %s; the speaker must be muted first)",
                 esp_err_to_name(made));
        vTaskDeleteWithCaps(NULL);
        return;
    }
    voice_t voice = {0};
    say(&voice, s_person, PERSON_SECOND, AUDIO_SAMPLE_RATE_HZ, 1);
    /* PCM: the capture's pipeline runs without an encoder of its own (see the top of the file). */
    esp_capture_sink_cfg_t sink = {
        .audio_info = {.format_id = ESP_CAPTURE_FMT_ID_PCM, .sample_rate = AUDIO_SAMPLE_RATE_HZ,
                       .channel = 1, .bits_per_sample = 16},
    };
    av_render_audio_info_t stream = {.codec = AV_RENDER_AUDIO_CODEC_OPUS,
                                     .sample_rate = AGENT_RATE, .channel = AGENT_CHANNELS,
                                     .bits_per_sample = 16};
    if (esp_capture_sink_setup(s_media.capture, 0, &sink, &s_sink) != ESP_CAPTURE_ERR_OK ||
        esp_capture_sink_enable(s_sink, ESP_CAPTURE_RUN_MODE_ALWAYS) != ESP_CAPTURE_ERR_OK ||
        av_render_add_audio_stream(s_media.render, &stream) != 0 ||
        xTaskCreatePinnedToCoreWithCaps(agent_task, "t12_agent", TASK_STACK, NULL, 18, NULL,
                                        VOICE_SDK_AUDIO_CORE, MALLOC_CAP_SPIRAM) != pdPASS ||
        xTaskCreatePinnedToCoreWithCaps(person_task, "t12_person", ENCODING_STACK, person,
                                        VOICE_SDK_ENCODER_PRIORITY, NULL,
                                        voice_capture_keeps_open() ? VOICE_SDK_ENCODER_OPEN_CORE
                                                                   : VOICE_SDK_ENCODER_CORE,
                                        MALLOC_CAP_SPIRAM) != pdPASS ||
        xTaskCreatePinnedToCoreWithCaps(pull_task, "t12_pull", TASK_STACK, NULL, 15, NULL,
                                        VOICE_SDK_AUDIO_CORE, MALLOC_CAP_SPIRAM) != pdPASS) {
        ESP_LOGE(TAG, "not started: the sink, the stream or a task refused");
        vTaskDeleteWithCaps(NULL);
        return;
    }
    ESP_LOGI(TAG, "the agent's voice decoded %s; %d s a phase",
             VOICE_DECODE_AT_SPEAKER_RATE ? "at the speaker's rate, in mono" : "at 48 kHz stereo",
             PHASE_MS / 1000);
    const display_out_levels_fn ears = display_out_set_level_source(hear);
    ESP_LOGI(TAG, "census: the first reading");
    cpu_census_log(); /* the reading each phase is measured from */
    run_phase("at rest", EYES_IDLE, false, false);
    if (esp_capture_start(s_media.capture) != ESP_CAPTURE_ERR_OK) {
        ESP_LOGE(TAG, "the capture did not start");
        (void)display_out_set_level_source(ears);
        vTaskDeleteWithCaps(NULL);
        return;
    }
    atomic_store(&s_capturing, true);
    run_phase("the person speaks", EYES_HEARING, true, false);
    run_phase("both at once", EYES_SPEAKING, true, true);
    run_phase("the agent speaks", EYES_SPEAKING, false, true);
    atomic_store(&s_capturing, false);
    esp_capture_stop(s_media.capture); /* the feeding logs its own share as it ends */
    voice_media_rest(&s_media);        /* as the link does when a session is over */
    display_out_set_state(EYES_IDLE);
    (void)display_out_set_level_source(ears);
    ESP_LOGI(TAG, "done");
    vTaskDeleteWithCaps(NULL);
}

void livekit_trial_load_probe(void)
{
    if (xTaskCreatePinnedToCoreWithCaps(load_probe, "t12_load", ENCODING_STACK, NULL, 4, NULL, 0,
                                        MALLOC_CAP_SPIRAM) != pdPASS) {
        ESP_LOGW(TAG, "load probe not started");
    }
}

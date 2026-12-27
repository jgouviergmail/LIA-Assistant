/*
 * livekit_trial - the microphone's capture started and stopped, several times in a row: what a
 * session takes of the memory must come back when it ends, and the next one must start as the
 * first did. Silent and free: the record device is opened, nothing plays, nothing leaves the
 * device. The face lives meanwhile.
 *
 * Why (2026-12-22): a session whose microphone stayed open through ESP-SR's all-in-one front end
 * left no 8 KB piece of internal memory for the task that undoes it; the undoing never ran, its
 * failure was read by nobody, and 31 KB stayed taken. The session after it could not make its own
 * front end: a green dot, and a device that heard nothing. No bench had ever started a capture
 * twice.
 *
 * Each cycle starts the capture source as a session does, reads what it gives for a few seconds
 * (the middle of them under a voice the gate is told of, as the speaker's task tells it: the
 * microphone is then silenced in half duplex, sent through the canceller when it stays open),
 * stops it, and counts the memory before the start, at its lowest and after the stop. The verdict
 * is the last line: what the first cycle kept for good (a driver's buffers, a library's tables,
 * taken once), what those after it kept, and whether the last one gave back all it took.
 *
 * And each cycle does to the sound port what a session does (2026-12-23): the speaker shares it
 * with the microphone, and the renderer closes then opens the speaker when a stream's first
 * packet comes, the microphone already running. From the third session after a start the
 * microphone found the port without its clock: its first read gave up after a second, the
 * feeding ended, and the session stayed open before someone it could not hear. Here the
 * speaker, muted, is closed and opened through the firmware's own renderer at the moment a
 * session's first packet would come, and let go where a session lets it go.
 *
 * Last, a microphone that fails under its session: the record device is closed under a feeding
 * that runs. The failure must be there for whoever holds the session to read
 * (voice_capture_failed), and the cycle after it must hear.
 */
#include <stdbool.h>
#include <stdint.h>

#include "av_render.h"
#include "constants.h"
#include "esp_codec_dev.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "livekit_trial/livekit_trial.h"
#include "voice_link/turn_gate.h"
#include "voice_link/voice_capture.h"
#include "voice_link/voice_media.h"

static const char *TAG = "e7_cycles";

#define START_AFTER_MS 20000
#define CYCLES 5
#define CYCLE_MS 6000
/* Within a cycle: the agent's first packet reaches the renderer, later than the second a read
 * of the record device waits for its data. */
#define FIRST_PACKET_MS 1500
/* The failing cycle: when the record device is closed under the feeding, and how long the read
 * may take to fail (a read of the record device waits a second at most). */
#define FAILURE_AFTER_MS 500
#define FAILURE_WITHIN_MS 4000
#define CONSOLE_DRAIN_MS 300
#define VOICE_FROM_MS 2000 /* within a cycle: the agent's voice sounds from here ... */
#define VOICE_TO_MS 4000   /* ... to here */
#define VOICE_DBFS (-20.0f)
#define FRAME_MS 20 /* what the encoder asks of the source in a session */
#define BETWEEN_MS 500
#define TASK_STACK (8 * 1024)
#define TASK_PRIORITY 4
/* What may differ between two counts of a memory the capture took nothing from: the network
 * looks for its access point meanwhile, and its own small pieces come and go (140 bytes at the
 * instant of a failed join, 2026-12-23; none in a run where it stayed quiet). */
#define SAME_WITHIN_BYTES 256

typedef struct {
    size_t internal;
    size_t largest;
    size_t psram;
} room_t;

static room_t room_now(void)
{
    return (room_t){
        .internal = heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
        .largest = heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL),
        .psram = heap_caps_get_free_size(MALLOC_CAP_SPIRAM),
    };
}

static uint32_t now_ms(void)
{
    return (uint32_t)(esp_timer_get_time() / 1000);
}

/* The voice's media, made as the firmware makes them (voice_media.c): the microphone's source,
 * the renderer and its speaker on the port they share. */
static voice_media_t s_media;

/* Nothing is to be heard: the speaker's codec at no volume, muted, and read back so. */
static bool silenced(void)
{
    esp_codec_dev_handle_t speaker = s_media.audio.playback;
    bool muted = false;
    return esp_codec_dev_set_out_vol(speaker, 0) == ESP_CODEC_DEV_OK &&
           esp_codec_dev_set_out_mute(speaker, true) == ESP_CODEC_DEV_OK &&
           esp_codec_dev_get_out_mute(speaker, &muted) == ESP_CODEC_DEV_OK && muted;
}

/* A stream and its first packet reach the renderer, by the two calls the SDK's engine makes when
 * the agent's track is subscribed and its voice begins: the renderer then closes and opens the
 * speaker (av_render.c). A packet of silence. */
static bool first_packet(void)
{
    static int16_t silence[AUDIO_SAMPLE_RATE_HZ / 1000 * FRAME_MS];
    av_render_audio_info_t stream = {
        .codec = AV_RENDER_AUDIO_CODEC_PCM,
        .sample_rate = AUDIO_SAMPLE_RATE_HZ,
        .channel = 1,
        .bits_per_sample = AUDIO_BITS_PER_SAMPLE,
    };
    av_render_audio_data_t packet = {.data = (uint8_t *)silence, .size = sizeof(silence)};
    return av_render_add_audio_stream(s_media.render, &stream) == 0 &&
           av_render_add_audio_data(s_media.render, &packet) == 0;
}

/* One cycle; false when the source could not be started, read or stopped. */
static bool cycle(esp_capture_audio_src_if_t *src, turn_gate_t *gate, int number, int16_t *frame,
                  size_t frame_bytes)
{
    const room_t before = room_now();
    turn_gate_init(gate, now_ms());
    if (src->start(src) != ESP_CAPTURE_ERR_OK) {
        ESP_LOGE(TAG, "cycle %d: the capture did not start", number);
        return false;
    }
    room_t lowest = room_now();
    uint32_t frames = 0;
    uint32_t under_voice = 0;
    int64_t squares = 0;
    const uint32_t from = now_ms();
    bool read = true;
    bool packet_come = false;
    bool speaker_opened = true;
    while (read && now_ms() - from < CYCLE_MS) {
        const uint32_t at = now_ms() - from;
        if (!packet_come && at >= FIRST_PACKET_MS) {
            packet_come = true;
            speaker_opened = first_packet();
        }
        if (at >= VOICE_FROM_MS && at < VOICE_TO_MS) {
            (void)turn_gate_play(gate, VOICE_DBFS, now_ms());
            under_voice++;
        }
        esp_capture_stream_frame_t asked = {.data = (uint8_t *)frame, .size = (int)frame_bytes};
        read = src->read_frame(src, &asked) == ESP_CAPTURE_ERR_OK;
        for (size_t i = 0; read && i < frame_bytes / sizeof(int16_t); i++) {
            squares += (int64_t)frame[i] * frame[i];
        }
        frames += read ? 1u : 0u;
        const room_t at_this = room_now();
        lowest.internal = at_this.internal < lowest.internal ? at_this.internal : lowest.internal;
        lowest.largest = at_this.largest < lowest.largest ? at_this.largest : lowest.largest;
    }
    const bool duplex = voice_capture_full_duplex();
    const bool stopped = src->stop(src) == ESP_CAPTURE_ERR_OK;
    voice_media_rest(&s_media); /* what the link does when a session is over (voice_core_ended) */
    vTaskDelay(pdMS_TO_TICKS(BETWEEN_MS)); /* the feeding's own task is freed by the idle one */
    const room_t after = room_now();
    ESP_LOGI(TAG,
             "cycle %d (%s): %u frames read (%u under the voice), mean square %d; internal "
             "before=%u lowest=%u (largest piece %u) after=%u (largest piece %u); PSRAM "
             "before=%u after=%u%s%s%s",
             number, duplex ? "microphone left open" : "half duplex", (unsigned)frames,
             (unsigned)under_voice,
             frames > 0 ? (int)(squares / ((int64_t)frames * (frame_bytes / sizeof(int16_t)))) : 0,
             (unsigned)before.internal, (unsigned)lowest.internal, (unsigned)lowest.largest,
             (unsigned)after.internal, (unsigned)after.largest, (unsigned)before.psram,
             (unsigned)after.psram, read ? "" : "; A READ FAILED", stopped ? "" : "; NOT STOPPED",
             speaker_opened ? "" : "; THE RENDERER REFUSED ITS STREAM");
    return read && stopped && speaker_opened && frames > 0;
}

/* A microphone the record device stops giving anything to says so (voice_capture_failed: whoever
 * holds the session ends it), where it once stayed open and deaf. The record device is closed
 * under a feeding that runs; the read must fail, and the failure must be there to read. */
static bool failure_is_said(esp_capture_audio_src_if_t *src, turn_gate_t *gate, int16_t *frame,
                            size_t frame_bytes)
{
    turn_gate_init(gate, now_ms());
    if (src->start(src) != ESP_CAPTURE_ERR_OK) {
        ESP_LOGE(TAG, "the failing cycle: the capture did not start");
        return false;
    }
    uint32_t frames = 0;
    const uint32_t from = now_ms();
    bool read = true;
    bool closed = false;
    while (read && now_ms() - from < FAILURE_WITHIN_MS) {
        if (!closed && now_ms() - from >= FAILURE_AFTER_MS) {
            closed = true;
            esp_codec_dev_close(s_media.audio.record);
        }
        esp_capture_stream_frame_t asked = {.data = (uint8_t *)frame, .size = (int)frame_bytes};
        read = src->read_frame(src, &asked) == ESP_CAPTURE_ERR_OK;
        frames += read ? 1u : 0u;
    }
    const bool said = voice_capture_failed();
    const bool stopped = src->stop(src) == ESP_CAPTURE_ERR_OK;
    voice_media_rest(&s_media);
    vTaskDelay(pdMS_TO_TICKS(BETWEEN_MS));
    ESP_LOGI(TAG,
             "the record device closed under the feeding: %u frames read before, the read %s, "
             "the microphone %s%s",
             (unsigned)frames, read ? "WENT ON" : "failed", said ? "said so" : "SAID NOTHING",
             stopped ? "" : "; NOT STOPPED");
    return !read && said && stopped;
}

static void probe(void *arg)
{
    (void)arg;
    vTaskDelay(pdMS_TO_TICKS(START_AFTER_MS));
    static turn_gate_t gate;
    turn_gate_init(&gate, now_ms());
    const size_t frame_bytes = (size_t)AUDIO_SAMPLE_RATE_HZ / 1000 * FRAME_MS * sizeof(int16_t);
    int16_t *frame = heap_caps_malloc(frame_bytes, MALLOC_CAP_SPIRAM);
    /* The speaker muted before anything can sound: a bench that could not mute it runs nothing. */
    const bool made = voice_media_make(&s_media, &gate) == ESP_OK && silenced();
    esp_capture_audio_src_if_t *src = made ? s_media.source : NULL;
    esp_capture_audio_info_t wanted = {
        .format_id = ESP_CAPTURE_FMT_ID_PCM,
        .sample_rate = AUDIO_SAMPLE_RATE_HZ,
        .channel = 1,
        .bits_per_sample = AUDIO_BITS_PER_SAMPLE,
    };
    esp_capture_audio_info_t given = {0};
    bool ok = frame != NULL && src != NULL && src->open(src) == ESP_CAPTURE_ERR_OK &&
              src->negotiate_caps(src, &wanted, &given) == ESP_CAPTURE_ERR_OK;
    if (!ok) {
        ESP_LOGE(TAG, "the media could not be made, or the speaker not muted: nothing is run");
    }
    /* Counted once the source is made: it stays for the device's life, as in the firmware. What
     * a first start takes for good (a driver's buffers, a library's tables) is told apart from
     * what a session keeps: the verdict is on the last cycle, which must give back all it took. */
    const room_t first = room_now();
    room_t before_last = first;
    room_t after_first = first;
    int done = 0;
    for (int number = 1; ok && number <= CYCLES; number++) {
        before_last = room_now();
        ok = cycle(src, &gate, number, frame, frame_bytes);
        done += ok ? 1 : 0;
        if (number == 1) {
            after_first = room_now();
        }
    }
    const room_t last = room_now();
    const long last_kept = (long)before_last.internal - (long)last.internal;
    const long last_kept_psram = (long)before_last.psram - (long)last.psram;
    const bool every_one = ok && done == CYCLES;
    const bool returned = last_kept <= SAME_WITHIN_BYTES && last_kept_psram <= SAME_WITHIN_BYTES;
    /* Then a microphone that fails under its session, and the session after it. */
    const bool said = every_one && failure_is_said(src, &gate, frame, frame_bytes);
    const bool heard_after = said && cycle(src, &gate, CYCLES + 1, frame, frame_bytes);
    /* The console (USB Serial/JTAG, no driver) drops what a burst puts beyond the host's
     * reading: the verdict, straight after a cycle's long line, was lost twice (2026-12-23). */
    vTaskDelay(pdMS_TO_TICKS(CONSOLE_DRAIN_MS));
    ESP_LOGI(TAG,
             "done: %d cycles of %d; the first one kept %ld bytes of internal memory for good "
             "(%ld of PSRAM), those after it %ld (%ld), the last one %ld (%ld): %s",
             done, CYCLES, (long)first.internal - (long)after_first.internal,
             (long)first.psram - (long)after_first.psram,
             (long)after_first.internal - (long)last.internal,
             (long)after_first.psram - (long)last.psram, last_kept, last_kept_psram,
             !every_one     ? "A SESSION IN A ROW DID NOT HEAR"
             : !said        ? "A MICROPHONE THAT FAILED SAID NOTHING"
             : !heard_after ? "THE SESSION AFTER A FAILURE DID NOT HEAR"
             : returned     ? "EVERY SESSION HEARD, A FAILURE IS SAID, THE MEMORY COMES BACK"
                            : "A SESSION KEEPS MEMORY");
    heap_caps_free(frame);
    vTaskDelete(NULL);
}

void livekit_trial_capture_cycle_probe(void)
{
    if (xTaskCreatePinnedToCore(probe, "e7_cycles", TASK_STACK, NULL, TASK_PRIORITY, NULL, 0) !=
        pdPASS) {
        ESP_LOGE(TAG, "not started");
    }
}

/*
 * livekit_trial - the sound bench of the full duplex study on the 1.75C (2026-12-22, step E1).
 * Free: nothing leaves the device.
 *
 * Can the person cut the assistant by speaking over it? The speaker's echo must be taken out of
 * the microphone well enough for a detector to tell the person from what is left. The 1.75C wires
 * the speaker's own signal back to the third input of its microphones' converter (ES7210): with
 * APP_E1_ECHO_PROBE the converter reads it beside the two microphones (board/port/audio.c), four
 * sixteen-bit samples a frame, read here as the converter's driver means them to be, two
 * thirty-two-bit channels.
 *
 * A first part runs at once and in silence, the amplifier held off. Which place of a frame is
 * which input is told by the converter itself: each input raised alone, the place whose level
 * follows is its own (frame_places.h). Then the codec plays, louder and louder: the speaker's
 * signal is read at each volume (when it is taken before the amplifier), and a microphone that
 * follows it says the part was not silent, which ends the bench. Then the bench waits for the
 * person's go (BOOT, pressed): what follows is heard, from the first second (a press that
 * nothing answers is pressed again); BOOT held ends it at once. The bench's voice
 * (voice_like.h) plays at the person's volumes: how loud it comes back in each microphone, then
 * for each mode of the echo canceller what is left of the echo, the person over it, and what two
 * settings of the library's voice detector make of both, frame by frame. A last part plays the
 * echo alone for two minutes under the first mode: a detector must stay silent on it. Ended, the
 * bench says every part's figures again each minute until the device is restarted.
 *
 * With APP_E1_ECHO_PROBE 3 the heard parts are step E1b's, three and a half minutes: the person's
 * voice through the mode that also suppresses what is left of the echo (alone, and over the echo
 * at the volume in use), then the two minutes of echo alone under that mode. E1 had played them
 * under the linear one, and held no clear voice in its « person » parts.
 *
 * The screen says when to speak and when to keep silent (the cue): written out, since a dot's
 * colour alone was missed.
 */
#include <math.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>

#include "board/board_audio.h"
#include "constants.h"
#include "driver/gpio.h"
#include "esp_aec.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "esp_vad.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "livekit_trial/frame_places.h"
#include "livekit_trial/livekit_trial.h"
#include "livekit_trial/sound_meter.h"
#include "livekit_trial/voice_like.h"
#include "trial_board.h"

static const char *TAG = "e1";

/* The record device, read as two 32-bit channels: four 16-bit samples a frame. */
#define RECORD_CHANNELS 2
#define RECORD_BITS 32
/* The speaker amplifier's enable (the 1.75C's profile's amp_enable, private to the board
 * component): low, the speaker is silent whatever the codec plays. */
#define AMP_PIN GPIO_NUM_46
/* The converter's inputs by their number, as its driver's channel mask counts them. */
#define INPUT_FIRST_MIC 0
#define INPUT_SECOND_MIC 1
#define INPUT_REFERENCE 2
/* How the inputs are raised during a part: as in use (the microphones at the person's level,
 * the speaker's signal at none), none of them, or one alone (its number) at the converter's
 * most. */
#define GAINS_IN_USE (-2)
#define GAINS_NONE (-1)
/* The bench's voice: eight seconds, played in a loop, its loudest sample 3 dB under full scale,
 * as a voice made for a speaker comes. */
#define VOICE_SAMPLES (8 * AUDIO_SAMPLE_RATE_HZ)
#define VOICE_PEAK 23197
#define VOICE_SEED 20261222u
#define PLAY_FRAMES 320 /* 20 ms */
/* The canceller's frames when none runs, and the most a mode asks. */
#define PLAIN_CHUNK 512
#define CHUNK_MAX 1024
#define FILTER_LENGTH 4 /* as the cost was measured (aec_cost_probe.c) */
/* The detector's frames. */
#define DETECT_MS 30
#define DETECT_FRAMES (DETECT_MS * AUDIO_SAMPLE_RATE_HZ / 1000)
#define LISTENER_STACK (16 * 1024)
#define PLAYER_STACK 4096
#define BENCH_STACK 8192
#define PLAYER_PRIORITY 6
#define BENCH_PRIORITY 4
#define BETWEEN_PARTS_MS 1500 /* the room and the canceller quiet down */
/* The console (USB Serial/JTAG, no driver) drops what a burst puts beyond the host's reading: a
 * line was cut at 120 ms (the bench's first run). */
#define CONSOLE_DRAIN_MS 250
/* Once ended, the bench says every part's figures again this often, until the device is
 * restarted: a reading of the console that was cut short (it happened on 2026-12-22, the
 * workstation short of memory) loses nothing of a part the person gave their voice to. */
#define SAID_AGAIN_EVERY_MS 60000
/* A place is an input's when it rises this much with it (frame_places.h). */
#define PLACE_RISE_DB 10.0f
/* The amplifier off, the place of the speaker's signal follows the codec by this much at least
 * when that signal is taken before the amplifier. */
#define REFERENCE_RISE_DB 20.0f
/* ... and a microphone that rises this much while being this much alike to it (sound_meter.h)
 * hears the speaker: the part is not silent. The room's own noise is alike to nothing played:
 * measured on the bench's second run, a noise in the room raised both microphones by 12 dB
 * through a whole step, alike to the speaker's signal by 0.01 (0.06 at most over a second). */
#define HEARD_RISE_DB 6.0f
#define HEARD_ALIKE 0.2f
/* The rehearsal (APP_E1_ECHO_PROBE 2): the heard parts run at once with the amplifier held off,
 * every part's code and no sound. The speaker's signal is taken before the amplifier, so the
 * cancellers have their reference all the same. */
#define REHEARSAL (APP_E1_ECHO_PROBE == 2)
/* The speaker's signal comes to its input some 30 dB under the codec's output (the bench's first
 * run: -54 dBFS at the loudest volume, 40 dB over its input's noise): it is raised, once heard
 * with the amplifier on, until its loudest sample at the loudest volume reaches this ceiling.
 * The bench's voice peaks 3 dB under full scale where another may reach it, and 3 dB are kept
 * clear. By the converter's whole steps, as far as they are even. */
#define REFERENCE_CEILING_DBFS (-6.0f)
#define REFERENCE_STEP_DB 3.0f
#define REFERENCE_MOST_DB 30.0f
/* Under this at the loudest volume the speaker's signal is not read at all: no canceller can
 * run, and the bench ends. */
#define REFERENCE_LEAST_DBFS (-70.0f)

typedef struct {
    aec_mode_t mode;
    const char *name;
} canceller_t;

static const canceller_t k_cancellers[] = {
    {AEC_MODE_SR_LOW_COST, "recognition low cost"},
    {AEC_MODE_SR_HIGH_PERF, "recognition high performance"},
    {AEC_MODE_VOIP_LOW_COST, "communication low cost"},
};
#define NO_CANCELLER (-1)

static const vad_mode_t k_detectors[] = {VAD_MODE_1, VAD_MODE_3};
#define DETECTORS (int)(sizeof k_detectors / sizeof k_detectors[0])

typedef struct {
    const char *name;
    int canceller; /* k_cancellers' index, or NO_CANCELLER */
    int volume;    /* the person's, 0..100; 0: nothing played; -N: the codec's own N */
    bool speak;    /* the person is asked to speak; to keep silent otherwise */
    int gains;     /* GAINS_IN_USE, GAINS_NONE, or the input raised alone */
    int length_ms;
    int settle_ms; /* not measured: a gain or the canceller settling, the person starting */
} part_t;

/* The silent part, the amplifier off: the floors, each input raised alone, then the codec louder
 * and louder (a faint step first: were the amplifier on, that is what would be heard). */
enum {
    SILENT_NOTHING,
    SILENT_NONE_RAISED,
    SILENT_RAISED, /* FRAME_INPUTS of them, in the inputs' order */
    SILENT_PLAYED = SILENT_RAISED + FRAME_INPUTS,
    SILENT_LOUDEST = SILENT_PLAYED + 4, /* a whole turn of the bench's voice */
    SILENT_PARTS,
};

static const part_t k_silent[SILENT_PARTS] = {
    /* The converter just opened: its microphones settle for a second or so (the bench's first
     * run read them 14 dB over their floor 0.5 s in). */
    [SILENT_NOTHING] = {"nothing played", NO_CANCELLER, 0, false, GAINS_IN_USE, 3500, 2200},
    [SILENT_NONE_RAISED] = {"no input raised", NO_CANCELLER, 0, false, GAINS_NONE, 1300, 500},
    [SILENT_RAISED + INPUT_FIRST_MIC] = {"the first input raised", NO_CANCELLER, 0, false,
                                         INPUT_FIRST_MIC, 1300, 500},
    [SILENT_RAISED + INPUT_SECOND_MIC] = {"the second input raised", NO_CANCELLER, 0, false,
                                          INPUT_SECOND_MIC, 1300, 500},
    [SILENT_RAISED + INPUT_REFERENCE] = {"the third input raised", NO_CANCELLER, 0, false,
                                         INPUT_REFERENCE, 1300, 500},
    [SILENT_PLAYED + 0] = {"codec volume 10", NO_CANCELLER, -10, false, GAINS_IN_USE, 1200, 400},
    [SILENT_PLAYED + 1] = {"volume 40 %", NO_CANCELLER, 40, false, GAINS_IN_USE, 1500, 400},
    [SILENT_PLAYED + 2] = {"volume 70 %", NO_CANCELLER, 70, false, GAINS_IN_USE, 1500, 400},
    [SILENT_PLAYED + 3] = {"volume 90 %", NO_CANCELLER, 90, false, GAINS_IN_USE, 1500, 400},
    [SILENT_LOUDEST] = {"volume 100 %", NO_CANCELLER, 100, false, GAINS_IN_USE, 9500, 1000},
};

#if APP_E1_ECHO_PROBE == 3
/* Step E1b's heard parts: the person's voice through the canceller that also suppresses what is
 * left of the echo, at the volume in use. They speak from the first « speak » to the last
 * without a stop (thirty-two seconds): over the echo, alone, and over it again. Then the echo
 * alone for two minutes under that mode. A quiet voice first answers the press, and the loudest
 * echo sets the speaker's signal's gain, as in the long bench. */
static const part_t k_heard[] = {
    {"echo at 40 %", NO_CANCELLER, 40, false, GAINS_IN_USE, 2500, 500},
    {"echo at 100 %", NO_CANCELLER, 100, false, GAINS_IN_USE, 9500, 1000},
    {"echo at 90 %, the canceller's first seconds", 2, 90, false, GAINS_IN_USE, 3000, 200},
    {"echo at 90 %", 2, 90, false, GAINS_IN_USE, 8000, 1000},
    {"the person over 90 %", 2, 90, true, GAINS_IN_USE, 12000, 2500},
    {"the person alone", 2, 0, true, GAINS_IN_USE, 8000, 1000},
    {"the person over 90 %, again", 2, 90, true, GAINS_IN_USE, 12000, 1000},
    {"echo at 90 %, after the person", 2, 90, false, GAINS_IN_USE, 6000, 500},
    {"echo at 90 %, two minutes", 2, 90, false, GAINS_IN_USE, 123000, 3000},
};
#define HEARD_LOUDEST 1
#define HEARD_LASTS "three and a half minutes"
#else
/* The heard parts, in the order the person lives them. Under the first canceller, the echo is
 * also measured where a detector has it hardest: while the canceller, just made, has learnt
 * nothing of the room yet, and right after the person spoke over it. */
static const part_t k_heard[] = {
    /* The voice at once, quiet: the person's press is answered within the second (2026-12-22: a
     * first part of silence had the owner press again, which then ended the bench). */
    {"echo at 40 %", NO_CANCELLER, 40, false, GAINS_IN_USE, 4000, 1000},
    {"echo at 70 %", NO_CANCELLER, 70, false, GAINS_IN_USE, 4000, 1000},
    {"echo at 90 %", NO_CANCELLER, 90, false, GAINS_IN_USE, 4000, 1000},
    {"echo at 100 %", NO_CANCELLER, 100, false, GAINS_IN_USE, 9500, 1000},
    {"silence", NO_CANCELLER, 0, false, GAINS_IN_USE, 3000, 500},
    {"the person alone", 0, 0, true, GAINS_IN_USE, 7000, 1500},
    {"echo at 90 %, the canceller's first seconds", 0, 90, false, GAINS_IN_USE, 3000, 200},
    {"echo at 90 %", 0, 90, false, GAINS_IN_USE, 6000, 1000},
    {"the person over 90 %", 0, 90, true, GAINS_IN_USE, 9000, 2000},
    {"the person over 100 %", 0, 100, true, GAINS_IN_USE, 9000, 2000},
    {"echo at 90 %, after the person", 0, 90, false, GAINS_IN_USE, 6000, 500},
    {"echo at 90 %", 1, 90, false, GAINS_IN_USE, 8000, 3000},
    {"the person over 90 %", 1, 90, true, GAINS_IN_USE, 9000, 2000},
    {"echo at 90 %", 2, 90, false, GAINS_IN_USE, 8000, 3000},
    {"the person over 90 %", 2, 90, true, GAINS_IN_USE, 9000, 2000},
    {"echo at 90 %, two minutes", 0, 90, false, GAINS_IN_USE, 123000, 3000},
};
#define HEARD_LOUDEST 3
#define HEARD_LASTS "four and a half minutes"
#endif
#define HEARD_PARTS (int)(sizeof k_heard / sizeof k_heard[0])
#define PARTS (SILENT_PARTS + HEARD_PARTS)
/* HEARD_LOUDEST: k_heard's echo at the loudest volume, a whole turn of the bench's voice: the
 * speaker's signal at its most, which its gain is drawn from. */

typedef struct {
    sound_level_t place[FRAME_PLACES]; /* each place of a frame, as read */
    sound_alike_t like[FRAME_PLACES];  /* ... and how alike it is to the speaker's signal's */
    sound_level_t out;         /* after the canceller; the microphone itself when none runs */
    sound_spread_t out_frames; /* the levels of its detector frames */
    sound_runs_t voiced[DETECTORS];
    uint32_t chunks;
    uint32_t cancel_us; /* the time elapsed around the canceller, summed */
    uint32_t cancel_longest_us;
    uint32_t cancel_late; /* chunks it took longer than their own length */
} part_stats_t;

static void (*s_cue)(livekit_trial_cue_t ask);
static board_audio_t s_audio;
static part_stats_t *s_stats;  /* PARTS of them */
static int16_t *s_voice;       /* VOICE_SAMPLES */
static float s_microphone_db;  /* the microphones' gain in use */
static float s_reference_db;   /* the speaker's signal's: none until it is heard at its most */
static int s_gains = GAINS_IN_USE;
static atomic_int s_part = -1; /* the part being measured; -1: none */
static atomic_int s_canceller = NO_CANCELLER;      /* the canceller wanted */
static atomic_int s_canceller_made = NO_CANCELLER; /* ... and the one the listener runs */
/* The places of a frame, as the converter sends its inputs read two samples a word, until the
 * silent part has measured them. */
static atomic_int s_reference_at = 0;
static atomic_int s_microphone_at = 1;
static atomic_bool s_playing;
static atomic_bool s_stop;
static atomic_bool s_go;            /* the person's go for the heard parts */
static atomic_bool s_ended_by_hand; /* ... and their end of them */
static atomic_int s_tasks_running;
static atomic_bool s_listener_failed;

void livekit_trial_echo_bench_button(bool held)
{
    /* Any press is the go; once gone, only a hold ends the bench: a second press, of someone who
     * wonders whether the first was felt, changes nothing. */
    if (!atomic_exchange(&s_go, true)) {
        return;
    }
    if (held) {
        atomic_store(&s_ended_by_hand, true);
    }
}

/* The codec's volume for the person's (voice_link_set_volume's own rule). */
static int codec_volume(int volume)
{
    if (volume < 0) {
        return -volume;
    }
    const int range = VOICE_VOLUME_CODEC_MAX - VOICE_VOLUME_CODEC_MIN;
    return VOICE_VOLUME_CODEC_MIN + (range * volume + 50) / 100;
}

/* Each input's gain, written. The driver's answer says nothing of the chip's (it does not read
 * it): the levels that follow are the proof. */
static void apply_gains(int gains)
{
    for (int input = 0; input < FRAME_INPUTS; input++) {
        float db = 0.0f;
        if (gains == GAINS_IN_USE) {
            db = input == INPUT_REFERENCE ? s_reference_db : s_microphone_db;
        } else if (gains == input) {
            db = AUDIO_ES7210_GAIN_MAX_DB;
        }
        esp_codec_dev_set_in_channel_gain(s_audio.record, ESP_CODEC_DEV_MAKE_CHANNEL_MASK(input),
                                          db);
    }
    s_gains = gains;
}

/* The gains a part wants, written when they are not the ones in place. */
static void set_gains(int gains)
{
    if (gains != s_gains) {
        apply_gains(gains);
    }
}

static void log_memory(const char *moment)
{
    ESP_LOGI(TAG, "%s: internal free %u (largest %u, lowest %u), PSRAM free %u", moment,
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
             (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL),
             (unsigned)heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL),
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
}

/* The bench's voice, in a loop, while a part plays. */
static void player(void *arg)
{
    (void)arg;
    static int16_t chunk[PLAY_FRAMES * 2];
    int at = 0;
    while (!atomic_load(&s_stop)) {
        if (!atomic_load(&s_playing)) {
            vTaskDelay(pdMS_TO_TICKS(20));
            continue;
        }
        for (int i = 0; i < PLAY_FRAMES; i++, at = (at + 1) % VOICE_SAMPLES) {
            chunk[i * 2] = s_voice[at];
            chunk[i * 2 + 1] = s_voice[at];
        }
        if (esp_codec_dev_write(s_audio.playback, chunk, sizeof chunk) != ESP_CODEC_DEV_OK) {
            ESP_LOGW(TAG, "the speaker refused a chunk");
            vTaskDelay(pdMS_TO_TICKS(20));
        }
    }
    atomic_fetch_sub(&s_tasks_running, 1);
    vTaskDeleteWithCaps(NULL);
}

/* What the listener holds: the canceller wanted, the detectors, its frames. */
typedef struct {
    aec_handle_t *canceller;
    int made; /* k_cancellers' index, or NO_CANCELLER */
    vad_handle_t detector[DETECTORS];
    int16_t *frames;     /* CHUNK_MAX frames as read: FRAME_PLACES samples each */
    int16_t *microphone; /* CHUNK_MAX samples each */
    int16_t *reference;
    int16_t *out;
    int16_t detect[DETECT_FRAMES];
    int detect_held;
} listening_t;

/* The canceller the bench wants, made in place of the one that ran. */
static void follow_the_canceller(listening_t *listening)
{
    const int wanted = atomic_load(&s_canceller);
    if (wanted == listening->made) {
        return;
    }
    if (listening->canceller != NULL) {
        aec_destroy(listening->canceller);
        listening->canceller = NULL;
    }
    listening->made = wanted;
    if (wanted != NO_CANCELLER) {
        const size_t internal_before = heap_caps_get_free_size(MALLOC_CAP_INTERNAL);
        listening->canceller =
            aec_create(AUDIO_SAMPLE_RATE_HZ, FILTER_LENGTH, 1, k_cancellers[wanted].mode);
        const int chunk =
            listening->canceller != NULL ? aec_get_chunksize(listening->canceller) : 0;
        if (chunk <= 0 || chunk > CHUNK_MAX) {
            ESP_LOGE(TAG, "%s: not made (chunk %d)", k_cancellers[wanted].name, chunk);
            if (listening->canceller != NULL) {
                aec_destroy(listening->canceller);
                listening->canceller = NULL;
            }
        } else {
            ESP_LOGI(TAG, "%s: made, frames of %d ms, %d B of internal memory",
                     k_cancellers[wanted].name, chunk * 1000 / AUDIO_SAMPLE_RATE_HZ,
                     (int)internal_before - (int)heap_caps_get_free_size(MALLOC_CAP_INTERNAL));
        }
    }
    atomic_store(&s_canceller_made, wanted);
}

/* The canceller's output, cut into the detector's frames: their levels, the detectors' word. */
static void detect(listening_t *listening, const int16_t *out, int count, part_stats_t *stats)
{
    for (int i = 0; i < count; i++) {
        listening->detect[listening->detect_held++] = out[i];
        if (listening->detect_held < DETECT_FRAMES) {
            continue;
        }
        listening->detect_held = 0;
        sound_level_t frame = {0};
        sound_level_add(&frame, listening->detect, DETECT_FRAMES, 1);
        for (int d = 0; d < DETECTORS; d++) {
            /* Every frame goes through each detector, measured or not: they keep their own
             * memory of the sound. */
            const bool voiced =
                listening->detector[d] != NULL &&
                vad_process(listening->detector[d], listening->detect, AUDIO_SAMPLE_RATE_HZ,
                            DETECT_MS) == VAD_SPEECH;
            if (stats != NULL) {
                sound_runs_add(&stats->voiced[d], voiced);
            }
        }
        if (stats != NULL) {
            sound_spread_add(&stats->out_frames, sound_level_dbfs(&frame));
        }
    }
}

/* The record device read without a pause: each place of its frames measured, the first
 * microphone through the canceller wanted with the speaker's signal as its reference, and what
 * comes out through the detectors. */
static void listener(void *arg)
{
    (void)arg;
    static listening_t listening = {.made = NO_CANCELLER};
    const size_t samples = (size_t)CHUNK_MAX * sizeof(int16_t);
    listening.frames = heap_caps_malloc(samples * FRAME_PLACES, MALLOC_CAP_SPIRAM);
    listening.microphone = heap_caps_aligned_alloc(16, samples, MALLOC_CAP_INTERNAL);
    listening.reference = heap_caps_aligned_alloc(16, samples, MALLOC_CAP_INTERNAL);
    listening.out = heap_caps_aligned_alloc(16, samples, MALLOC_CAP_INTERNAL);
    for (int d = 0; d < DETECTORS; d++) {
        listening.detector[d] = vad_create(k_detectors[d]);
    }
    const bool ready = listening.frames != NULL && listening.microphone != NULL &&
                       listening.reference != NULL && listening.out != NULL;
    if (!ready) {
        ESP_LOGE(TAG, "listener: no room for its frames");
    }
    while (ready && !atomic_load(&s_stop)) {
        follow_the_canceller(&listening);
        const int chunk =
            listening.canceller != NULL ? aec_get_chunksize(listening.canceller) : PLAIN_CHUNK;
        if (esp_codec_dev_read(s_audio.record, listening.frames,
                               chunk * FRAME_PLACES * (int)sizeof(int16_t)) != ESP_CODEC_DEV_OK) {
            ESP_LOGE(TAG, "the microphones refused a chunk");
            break;
        }
        const int reference_at = atomic_load(&s_reference_at);
        const int microphone_at = atomic_load(&s_microphone_at);
        for (int i = 0; i < chunk; i++) {
            listening.microphone[i] = listening.frames[i * FRAME_PLACES + microphone_at];
            listening.reference[i] = listening.frames[i * FRAME_PLACES + reference_at];
        }
        uint32_t took_us = 0;
        if (listening.canceller != NULL) {
            const int64_t from_us = esp_timer_get_time();
            aec_process(listening.canceller, listening.microphone, listening.reference,
                        listening.out);
            took_us = (uint32_t)(esp_timer_get_time() - from_us);
        } else {
            memcpy(listening.out, listening.microphone, (size_t)chunk * sizeof(int16_t));
        }
        const int part = atomic_load(&s_part);
        part_stats_t *stats = part >= 0 ? &s_stats[part] : NULL;
        if (stats != NULL) {
            for (int place = 0; place < FRAME_PLACES; place++) {
                sound_level_add(&stats->place[place], listening.frames + place, chunk,
                                FRAME_PLACES);
                if (place != reference_at) {
                    sound_alike_add(&stats->like[place], listening.frames + reference_at,
                                    listening.frames + place, chunk, FRAME_PLACES);
                }
            }
            sound_level_add(&stats->out, listening.out, chunk, 1);
            stats->chunks++;
            stats->cancel_us += took_us;
            stats->cancel_longest_us =
                took_us > stats->cancel_longest_us ? took_us : stats->cancel_longest_us;
            const uint32_t length_us = (uint32_t)((int64_t)chunk * 1000000 / AUDIO_SAMPLE_RATE_HZ);
            stats->cancel_late += took_us > length_us ? 1u : 0u;
        }
        detect(&listening, listening.out, chunk, stats);
    }
    if (!atomic_load(&s_stop)) {
        atomic_store(&s_listener_failed, true);
    }
    if (listening.canceller != NULL) {
        aec_destroy(listening.canceller);
    }
    for (int d = 0; d < DETECTORS; d++) {
        if (listening.detector[d] != NULL) {
            vad_destroy(listening.detector[d]);
        }
    }
    heap_caps_free(listening.frames);
    heap_caps_free(listening.microphone);
    heap_caps_free(listening.reference);
    heap_caps_free(listening.out);
    atomic_fetch_sub(&s_tasks_running, 1);
    vTaskDeleteWithCaps(NULL);
}

/* A part's figures: each place of the frame, how alike each is to the speaker's signal's, what
 * came out, what the detectors made of it and what the canceller took, then how its frames'
 * levels spread, ten decibels at a time. Five lines, the console given time between them. */
static void say(const part_t *part, const part_stats_t *stats)
{
    const char *canceller =
        part->canceller == NO_CANCELLER ? "no canceller" : k_cancellers[part->canceller].name;
    ESP_LOGI(TAG,
             "[%s] %s: places %.1f / %.1f / %.1f / %.1f dBFS, peaks %.1f / %.1f / %.1f / %.1f, "
             "at an end %u / %u / %u / %u",
             canceller, part->name, (double)sound_level_dbfs(&stats->place[0]),
             (double)sound_level_dbfs(&stats->place[1]), (double)sound_level_dbfs(&stats->place[2]),
             (double)sound_level_dbfs(&stats->place[3]),
             (double)sound_level_peak_dbfs(&stats->place[0]),
             (double)sound_level_peak_dbfs(&stats->place[1]),
             (double)sound_level_peak_dbfs(&stats->place[2]),
             (double)sound_level_peak_dbfs(&stats->place[3]), (unsigned)stats->place[0].clipped,
             (unsigned)stats->place[1].clipped, (unsigned)stats->place[2].clipped,
             (unsigned)stats->place[3].clipped);
    vTaskDelay(pdMS_TO_TICKS(CONSOLE_DRAIN_MS));
    int late[FRAME_PLACES] = {0};
    float alike[FRAME_PLACES];
    for (int place = 0; place < FRAME_PLACES; place++) {
        alike[place] = sound_alike_most(&stats->like[place], &late[place]);
    }
    ESP_LOGI(TAG,
             "[%s] %s: alike to the speaker's signal %.2f / %.2f / %.2f / %.2f (its own place "
             "reads 0), %d / %d / %d / %d samples later",
             canceller, part->name, (double)alike[0], (double)alike[1], (double)alike[2],
             (double)alike[3], late[0], late[1], late[2], late[3]);
    vTaskDelay(pdMS_TO_TICKS(CONSOLE_DRAIN_MS));
    ESP_LOGI(TAG,
             "[%s] %s: out %.1f dBFS (peak %.1f); its frames: half under %.0f, nine in ten under "
             "%.0f, 99 in 100 under %.0f, loudest %.0f",
             canceller, part->name, (double)sound_level_dbfs(&stats->out),
             (double)sound_level_peak_dbfs(&stats->out),
             (double)sound_spread_at(&stats->out_frames, 0.5f),
             (double)sound_spread_at(&stats->out_frames, 0.9f),
             (double)sound_spread_at(&stats->out_frames, 0.99f),
             (double)sound_spread_at(&stats->out_frames, 1.0f));
    vTaskDelay(pdMS_TO_TICKS(CONSOLE_DRAIN_MS));
    ESP_LOGI(TAG,
             "[%s] %s: detector 1: voice in %u of %u frames (longest %u ms); detector 3: in %u "
             "(longest %u ms); canceller %u us a chunk, %u at most, %u of %u late",
             canceller, part->name, (unsigned)stats->voiced[0].voiced,
             (unsigned)stats->voiced[0].frames, (unsigned)stats->voiced[0].longest * DETECT_MS,
             (unsigned)stats->voiced[1].voiced, (unsigned)stats->voiced[1].longest * DETECT_MS,
             stats->chunks > 0 ? (unsigned)(stats->cancel_us / stats->chunks) : 0u,
             (unsigned)stats->cancel_longest_us, (unsigned)stats->cancel_late,
             (unsigned)stats->chunks);
    vTaskDelay(pdMS_TO_TICKS(CONSOLE_DRAIN_MS));
    const sound_spread_t *frames = &stats->out_frames;
    ESP_LOGI(TAG,
             "[%s] %s: out frames by level, dBFS: 0..-9: %u, -10..-19: %u, -20..-29: %u, "
             "-30..-39: %u, -40..-49: %u, -50..-59: %u, -60..-69: %u, -70..-79: %u, under: %u",
             canceller, part->name, (unsigned)sound_spread_count(frames, 0.0f, -9.0f),
             (unsigned)sound_spread_count(frames, -10.0f, -19.0f),
             (unsigned)sound_spread_count(frames, -20.0f, -29.0f),
             (unsigned)sound_spread_count(frames, -30.0f, -39.0f),
             (unsigned)sound_spread_count(frames, -40.0f, -49.0f),
             (unsigned)sound_spread_count(frames, -50.0f, -59.0f),
             (unsigned)sound_spread_count(frames, -60.0f, -69.0f),
             (unsigned)sound_spread_count(frames, -70.0f, -79.0f),
             (unsigned)sound_spread_count(frames, -80.0f, SOUND_FLOOR_DBFS));
    vTaskDelay(pdMS_TO_TICKS(CONSOLE_DRAIN_MS));
}

/* Whether the bench goes on: the listener reads, and the person has not ended it. */
static bool going(bool heard)
{
    return !atomic_load(&s_listener_failed) && (!heard || !atomic_load(&s_ended_by_hand));
}

/* Waits `ms`, or less when the bench must end. */
static bool wait_ms(int ms, bool heard)
{
    for (int waited = 0; waited < ms && going(heard); waited += 50) {
        vTaskDelay(pdMS_TO_TICKS(50));
    }
    return going(heard);
}

/* One part played and measured into its figures; false when the bench cannot go on. */
static bool play_part(const part_t *part, int index, bool heard)
{
    if (atomic_load(&s_canceller) != part->canceller) {
        atomic_store(&s_canceller, part->canceller);
        while (atomic_load(&s_canceller_made) != part->canceller) {
            if (!wait_ms(50, heard)) {
                return false;
            }
        }
        if (!wait_ms(1000, heard)) { /* a canceller just made settles */
            return false;
        }
    }
    set_gains(part->gains);
    if (part->volume != 0) {
        esp_codec_dev_set_out_vol(s_audio.playback, codec_volume(part->volume));
    }
    atomic_store(&s_playing, part->volume != 0);
    if (heard) {
        /* Said at every heard part, as a state: two parts in a row that ask the same leave the
         * screen as it is. */
        s_cue(part->speak ? LIVEKIT_TRIAL_CUE_SPEAK : LIVEKIT_TRIAL_CUE_SILENCE);
    }
    bool whole = wait_ms(part->settle_ms, heard);
    if (whole) {
        atomic_store(&s_part, index);
        whole = wait_ms(part->length_ms - part->settle_ms, heard);
        atomic_store(&s_part, -1);
    }
    atomic_store(&s_playing, false);
    vTaskDelay(pdMS_TO_TICKS(100)); /* the listener is done with the part */
    say(part, &s_stats[index]);
    return whole;
}

/* Which place of a frame each input is, from the three parts that raised one alone. The two
 * microphones must be found. The speaker's signal, nothing played, may have no noise of its own
 * to follow its input: its place is then looked for among the played parts. */
static bool find_the_places(int *reference)
{
    float floors[FRAME_PLACES];
    float raised[FRAME_INPUTS][FRAME_PLACES];
    for (int place = 0; place < FRAME_PLACES; place++) {
        floors[place] = sound_level_dbfs(&s_stats[SILENT_NONE_RAISED].place[place]);
        for (int input = 0; input < FRAME_INPUTS; input++) {
            raised[input][place] = sound_level_dbfs(&s_stats[SILENT_RAISED + input].place[place]);
        }
    }
    frame_places_t found;
    frame_places_find(floors, raised, PLACE_RISE_DB, &found);
    ESP_LOGI(TAG,
             "places of a frame (-1: not found): the first microphone %d (rose %.1f dB), the "
             "second %d (%.1f dB), the speaker's signal %d (%.1f dB)",
             found.place[INPUT_FIRST_MIC], (double)found.rise_db[INPUT_FIRST_MIC],
             found.place[INPUT_SECOND_MIC], (double)found.rise_db[INPUT_SECOND_MIC],
             found.place[INPUT_REFERENCE], (double)found.rise_db[INPUT_REFERENCE]);
    if (found.place[INPUT_FIRST_MIC] == FRAME_NO_PLACE ||
        found.place[INPUT_SECOND_MIC] == FRAME_NO_PLACE) {
        ESP_LOGE(TAG, "a microphone's place was not found: the bench cannot tell what it reads");
        return false;
    }
    atomic_store(&s_microphone_at, found.place[INPUT_FIRST_MIC]);
    *reference = found.place[INPUT_REFERENCE];
    if (*reference != FRAME_NO_PLACE) {
        atomic_store(&s_reference_at, *reference);
    }
    return true;
}

/* The place that followed the codec in a played part of the silent one, the amplifier off: the
 * one that rose most over its floor, when it rose enough; FRAME_NO_PLACE otherwise. */
static int followed_the_codec(int step)
{
    int most = 0;
    float most_db = -1000.0f;
    for (int place = 0; place < FRAME_PLACES; place++) {
        const float rise = sound_level_dbfs(&s_stats[step].place[place]) -
                           sound_level_dbfs(&s_stats[SILENT_NOTHING].place[place]);
        if (rise > most_db) {
            most_db = rise;
            most = place;
        }
    }
    return most_db >= REFERENCE_RISE_DB ? most : FRAME_NO_PLACE;
}

/* A microphone that follows the speaker's signal while the amplifier is held off: the part is
 * not silent (or the signal leaks into the microphone's wire). */
static bool a_microphone_heard(int step, int reference)
{
    for (int place = 0; place < FRAME_PLACES; place++) {
        const float rise = sound_level_dbfs(&s_stats[step].place[place]) -
                           sound_level_dbfs(&s_stats[SILENT_NOTHING].place[place]);
        const float alike = sound_alike_most(&s_stats[step].like[place], NULL);
        if (place != reference && rise > HEARD_RISE_DB && alike > HEARD_ALIKE) {
            ESP_LOGE(TAG,
                     "silent part stopped at %s: place %d rose %.1f dB and is alike to the "
                     "speaker's signal by %.2f: the speaker is heard, or its signal leaks",
                     k_silent[step].name, place, (double)rise, (double)alike);
            return true;
        }
    }
    return false;
}

/* The silent part: the amplifier held off throughout. True when the places are known and no
 * microphone heard the codec play. */
static bool silent_part(void)
{
    int reference = FRAME_NO_PLACE; /* by its input's gain, then by the codec it follows */
    bool before_the_amplifier = false;
    for (int step = 0; step < SILENT_PARTS; step++) {
        gpio_set_level(AMP_PIN, 0); /* held off: the codec's driver raised it at the opening */
        if (!play_part(&k_silent[step], step, false)) {
            return false;
        }
        if (step == SILENT_RAISED + FRAME_INPUTS - 1 && !find_the_places(&reference)) {
            return false;
        }
        if (step < SILENT_PLAYED) {
            continue;
        }
        const int followed = followed_the_codec(step);
        if (followed != FRAME_NO_PLACE) {
            if (reference != FRAME_NO_PLACE && followed != reference) {
                ESP_LOGE(TAG,
                         "at %s place %d follows the codec, and the speaker's signal was found at "
                         "place %d: not understood, the bench stops",
                         k_silent[step].name, followed, reference);
                return false;
            }
            if (followed == atomic_load(&s_microphone_at)) {
                ESP_LOGE(TAG, "at %s the first microphone's place follows the codec: stopped",
                         k_silent[step].name);
                return false;
            }
            reference = followed;
            before_the_amplifier = true;
            atomic_store(&s_reference_at, reference);
        }
        if (reference != FRAME_NO_PLACE && a_microphone_heard(step, reference)) {
            return false;
        }
    }
    if (reference == FRAME_NO_PLACE) {
        /* Neither its input's gain nor the codec moved a place: the converter sends the third
         * input in the first one's word, and the heard parts will show whether that holds. */
        reference = frame_place_of_the_same_word(atomic_load(&s_microphone_at));
        atomic_store(&s_reference_at, reference);
        ESP_LOGW(TAG,
                 "the speaker's signal was not seen in silence: taken at place %d, the first "
                 "microphone's word, to be checked on the first heard echo",
                 reference);
    }
    ESP_LOGI(TAG,
             "silent part done: the first microphone at place %d, the speaker's signal at place "
             "%d, %s; no microphone heard the codec",
             atomic_load(&s_microphone_at), reference,
             before_the_amplifier ? "taken before the amplifier (it follows the codec, the "
                                    "amplifier off)"
                                  : "not seen with the amplifier off (taken after it, or absent)");
    return true;
}

/* The speaker's signal, heard at its most with the amplifier on, is raised as far as its loudest
 * sample allows: a canceller takes no more of the echo out than its reference stands clear of
 * its own noise. False when there is no such signal to cancel with. */
static bool raise_the_reference(void)
{
    const int reference = atomic_load(&s_reference_at);
    const sound_level_t *on = &s_stats[SILENT_PARTS + HEARD_LOUDEST].place[reference];
    const sound_level_t *off = &s_stats[SILENT_LOUDEST].place[reference];
    const float peak = sound_level_peak_dbfs(on);
    const float change = sound_level_dbfs(on) - sound_level_dbfs(off);
    ESP_LOGI(TAG,
             "the speaker's signal at 100 %%: %.1f dBFS the amplifier off, %.1f dBFS on (peak "
             "%.1f, %u samples at an end): %s",
             (double)sound_level_dbfs(off), (double)sound_level_dbfs(on), (double)peak,
             (unsigned)on->clipped,
             fabsf(change) < 3.0f ? "the same, it is taken before the amplifier"
                                  : "it changes with the amplifier");
    if (peak < REFERENCE_LEAST_DBFS) {
        ESP_LOGE(TAG, "the speaker's signal is not read (under %.0f dBFS at the loudest volume): "
                      "no canceller can run",
                 (double)REFERENCE_LEAST_DBFS);
        return false;
    }
    s_reference_db =
        sound_gain_under(peak, REFERENCE_CEILING_DBFS, REFERENCE_STEP_DB, REFERENCE_MOST_DB);
    apply_gains(GAINS_IN_USE);
    ESP_LOGI(TAG, "the speaker's signal is raised by %.0f dB from here on (its peak then: %.1f "
                  "dBFS at the loudest volume)",
             (double)s_reference_db, (double)(peak + s_reference_db));
    return true;
}

static void bench(void *arg)
{
    (void)arg;
    s_stats = heap_caps_calloc(PARTS, sizeof(part_stats_t), MALLOC_CAP_SPIRAM);
    s_voice = heap_caps_malloc(VOICE_SAMPLES * sizeof(int16_t), MALLOC_CAP_SPIRAM);
    if (s_stats == NULL || s_voice == NULL || board_audio_init(&s_audio) != ESP_OK) {
        ESP_LOGE(TAG, "bench not started: no room, or no audio");
        vTaskDeleteWithCaps(NULL);
        return;
    }
    voice_like_make(s_voice, VOICE_SAMPLES, VOICE_SEED, VOICE_PEAK);
    log_memory("before the bench");
    esp_codec_dev_sample_info_t heard = {
        .sample_rate = AUDIO_SAMPLE_RATE_HZ,
        .channel = RECORD_CHANNELS,
        .bits_per_sample = RECORD_BITS,
    };
    esp_codec_dev_sample_info_t played = {
        .sample_rate = AUDIO_SAMPLE_RATE_HZ,
        .channel = 2,
        .bits_per_sample = AUDIO_BITS_PER_SAMPLE,
    };
    if (esp_codec_dev_open(s_audio.record, &heard) != ESP_CODEC_DEV_OK ||
        esp_codec_dev_open(s_audio.playback, &played) != ESP_CODEC_DEV_OK) {
        ESP_LOGE(TAG, "bench not started: the codecs refused");
        vTaskDeleteWithCaps(NULL);
        return;
    }
    gpio_set_level(AMP_PIN, 0); /* silent until the person's go */
    esp_codec_dev_get_in_gain(s_audio.record, &s_microphone_db);
    /* The opening gave every input the microphones' gain: the speaker's signal takes none until
     * it is heard at its most (raise_the_reference). */
    apply_gains(GAINS_IN_USE);
    ESP_LOGI(TAG,
             "microphones at +%.1f dB, the speaker's signal at 0 dB; the bench's voice peaks at "
             "%.1f dBFS",
             (double)s_microphone_db, 20.0 * log10((double)VOICE_PEAK / 32768.0));
    if (k_heard[HEARD_LOUDEST].volume != 100 || k_heard[HEARD_LOUDEST].canceller != NO_CANCELLER) {
        ESP_LOGE(TAG, "bench not started: its loudest echo is not where the gain looks for it");
        esp_codec_dev_close(s_audio.playback);
        esp_codec_dev_close(s_audio.record);
        vTaskDeleteWithCaps(NULL);
        return;
    }

    atomic_store(&s_tasks_running, 2);
    xTaskCreatePinnedToCoreWithCaps(listener, "e1_listen", LISTENER_STACK, NULL,
                                    VOICE_FEED_PRIORITY, NULL, VOICE_FEED_CORE, MALLOC_CAP_SPIRAM);
    xTaskCreatePinnedToCoreWithCaps(player, "e1_play", PLAYER_STACK, NULL, PLAYER_PRIORITY, NULL,
                                    VOICE_FEED_CORE, MALLOC_CAP_SPIRAM);

    ESP_LOGI(TAG, "silent part: the amplifier off, %d steps", (int)SILENT_PARTS);
    bool whole = silent_part();
    if (whole && !REHEARSAL) {
        ESP_LOGI(TAG, "ready: press BOOT to start the heard parts (" HEARD_LASTS ", a quiet "
                      "voice at once; the screen says when to speak); hold BOOT to end them");
        for (int waited = 0; whole && !atomic_load(&s_go); waited += 50) {
            whole = wait_ms(50, false);
            if (waited > 0 && waited % 30000 == 0) {
                ESP_LOGI(TAG, "ready: waiting for BOOT");
            }
        }
    }
    if (whole) {
        ESP_LOGI(TAG, "%s, %d parts",
                 REHEARSAL ? "rehearsal: the heard parts with the amplifier held off, no sound"
                           : "heard parts: the amplifier on",
                 HEARD_PARTS);
        gpio_set_level(AMP_PIN, REHEARSAL ? 0 : 1);
    }
    for (int i = 0; whole && i < HEARD_PARTS; i++) {
        ESP_LOGI(TAG, "part %d of %d: %s", i + 1, HEARD_PARTS, k_heard[i].name);
        whole = play_part(&k_heard[i], SILENT_PARTS + i, true);
        if (whole && i == HEARD_LOUDEST) {
            whole = raise_the_reference();
        }
        if (whole && (i + 1 == HEARD_PARTS || k_heard[i + 1].canceller != k_heard[i].canceller)) {
            log_memory(k_heard[i].canceller == NO_CANCELLER
                           ? "no canceller"
                           : k_cancellers[k_heard[i].canceller].name);
        }
        vTaskDelay(pdMS_TO_TICKS(BETWEEN_PARTS_MS));
    }
    gpio_set_level(AMP_PIN, 0);
    s_cue(LIVEKIT_TRIAL_CUE_NONE);
    atomic_store(&s_stop, true);
    while (atomic_load(&s_tasks_running) > 0) {
        vTaskDelay(pdMS_TO_TICKS(50));
    }
    esp_codec_dev_close(s_audio.playback);
    esp_codec_dev_close(s_audio.record);
    heap_caps_free(s_voice);
    log_memory("after the bench");
    /* Every part that was measured, said again and again (SAID_AGAIN_EVERY_MS): the figures stay
     * with the device for whoever reads its console, now or later. */
    for (;;) {
        ESP_LOGI(TAG, "every part again:");
        for (int i = 0; i < PARTS; i++) {
            if (s_stats[i].chunks > 0) {
                say(i < SILENT_PARTS ? &k_silent[i] : &k_heard[i - SILENT_PARTS], &s_stats[i]);
            }
        }
        ESP_LOGI(TAG, "%s done%s", REHEARSAL ? "rehearsal" : "bench",
                 whole                                  ? ""
                 : atomic_load(&s_listener_failed)      ? ": STOPPED, the microphones failed"
                 : atomic_load(&s_ended_by_hand)        ? ": STOPPED by BOOT held"
                                                        : ": STOPPED before its end");
        vTaskDelay(pdMS_TO_TICKS(SAID_AGAIN_EVERY_MS));
    }
}

void livekit_trial_echo_bench(void (*cue)(livekit_trial_cue_t ask))
{
    if (!trial_on_the_1_75c(TAG)) {
        return;
    }
    s_cue = cue;
    if (xTaskCreatePinnedToCoreWithCaps(bench, "e1_bench", BENCH_STACK, NULL, BENCH_PRIORITY, NULL,
                                        VOICE_FEED_CORE, MALLOC_CAP_SPIRAM) != pdPASS) {
        ESP_LOGW(TAG, "bench not started");
    }
}

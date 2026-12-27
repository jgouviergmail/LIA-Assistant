/* voice_link - the voice of a WebSocket wire (see voice_player.h).
 *
 * One task alone calls the renderer: a start, a flush and a stop are asked of it and answered,
 * so that no call of the renderer ever runs beside another (a piece being added while the stream
 * is reset). It gathers the voice into whole blocks of VOICE_PLAY_BLOCK_MS, converts each to the
 * speaker's rate itself and hands the renderer that frame once it has room for it, so it never
 * blocks there: what is asked is done within a wait (PLAY_WAIT_MS). The renderer then only
 * spreads the voice on the speaker's two channels, as it does LiveKit's 20 ms frames.
 *
 * The voice plays in runs, as the page's player does: a run starts once VOICE_PLAY_PREFILL_MS is
 * queued ahead (or the voice paused: a short answer) and fades in. What a run handed over is
 * played at the speaker's exact rate, so its lead is what it handed less the time since it began
 * (the renderer's queue says nothing of it: the I2S DMA still plays once it is empty). A part block
 * is completed with silence, its end faded out, only once the lead is down to a block (the
 * speaker would otherwise fall silent mid-waveform); a lead spent ends the run.
 */
#include "voice_player.h"

#include <stdatomic.h>
#include <string.h>

#include "constants.h"
#include "esp_ae_rate_cvt.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/ringbuf.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "voice_link/read_ahead.h"

static const char *TAG = "voice_player";

_Static_assert(VOICE_PLAY_CORE != DISPLAY_RENDER_TASK_CORE ||
                   VOICE_PLAY_PRIORITY < DISPLAY_RENDER_TASK_PRIORITY,
               "beside the display, the voice's feeding runs below it");

/** How long the task waits for a piece, or for room in the renderer, before it looks again. */
#define PLAY_WAIT_MS 20
/** How long an ask waits for the task's answer. */
#define PLAY_ASK_WAIT_MS 500
/** The speaker's rate: what every frame handed to the renderer is at. */
#define SPEAKER_RATE AUDIO_SAMPLE_RATE_HZ
/** The largest block (at the fastest rate). */
#define BLOCK_MAX_SAMPLES (VOICE_PLAY_RATE_MAX * VOICE_PLAY_BLOCK_MS / 1000)

typedef enum { ASK_NONE = 0, ASK_START, ASK_FLUSH, ASK_STOP } ask_t;

static struct {
    av_render_handle_t render;
    RingbufHandle_t queue;
    SemaphoreHandle_t answered;
    atomic_int ask;        /* what the task is asked, ASK_NONE once done */
    atomic_uint ask_rate;  /* a start's rate */
    atomic_bool playing;   /* a stream is open on the renderer: pieces are taken */
    atomic_uint dropped;   /* pieces the queue had no room for, this voice */
    /* The task's own. */
    esp_ae_rate_cvt_handle_t cvt; /* NULL when the voice comes at the speaker's rate */
    uint32_t rate;
    uint8_t *block;               /* the voice gathered, at its own rate */
    size_t block_bytes;           /* a whole block at the voice's rate */
    size_t block_fill;
    int16_t *frame;               /* a block at the speaker's rate, not handed over yet */
    size_t frame_bytes;           /* 0: none */
    uint32_t announced;           /* the room the converter announces for a block (samples) */
    size_t prefill_bytes;         /* a run's lead, at the voice's rate */
    size_t queued_seen;           /* what was queued at the last look, to see the voice come */
    int64_t last_piece_us;        /* when the voice last came */
    bool in_run;                  /* frames are handed and the speaker still has some */
    int64_t run_start_us;         /* when the run's first frame was handed */
    uint32_t run_handed_ms;       /* what the run handed since */
    bool fade_in;                 /* the next frame starts after silence */
    uint32_t runs;                /* this voice's: runs started */
    uint32_t tails;               /* and part blocks completed with silence */
    uint32_t pts_ms;
    bool made;
    /* The task's that asks for room. */
    read_ahead_t ahead;
    configRUN_TIME_COUNTER_TYPE idle_seen; /* how long its core had been idle, last asked */
} s_player;

static int64_t now_us(void)
{
    return esp_timer_get_time();
}

static size_t in_queue(void)
{
    return VOICE_PLAY_RING_BYTES - xRingbufferGetCurFreeSize(s_player.queue);
}

/* Everything queued goes, with the part block and the frame not handed over: what plays next
 * starts a run of its own. */
static void drain(void)
{
    size_t size = 0;
    void *item;
    while ((item = xRingbufferReceiveUpTo(s_player.queue, &size, 0, VOICE_PLAY_RING_BYTES)) !=
           NULL) {
        vRingbufferReturnItem(s_player.queue, item);
    }
    s_player.block_fill = 0;
    s_player.frame_bytes = 0;
    s_player.queued_seen = 0;
    s_player.in_run = false;
}

static void end_stream(void)
{
    if (atomic_exchange(&s_player.playing, false)) {
        av_render_reset(s_player.render);
        const unsigned dropped = atomic_load(&s_player.dropped);
        ESP_LOGI(TAG, "voice over: %u runs, %u ends completed with silence, %u pieces dropped",
                 (unsigned)s_player.runs, (unsigned)s_player.tails, dropped);
    }
    if (s_player.cvt != NULL) {
        esp_ae_rate_cvt_close(s_player.cvt);
        s_player.cvt = NULL;
    }
    drain();
}

/* The rate converter for whole blocks of `samples`, and the room it announces for one. */
static bool open_rate_converter(uint32_t rate, uint32_t samples)
{
    esp_ae_rate_cvt_cfg_t cfg = {
        .src_rate = rate,
        .dest_rate = SPEAKER_RATE,
        .channel = 1,
        .bits_per_sample = 16,
        .complexity = 2,
        .perf_type = ESP_AE_RATE_CVT_PERF_TYPE_SPEED,
    };
    if (esp_ae_rate_cvt_open(&cfg, &s_player.cvt) != ESP_AE_ERR_OK ||
        esp_ae_rate_cvt_get_max_out_sample_num(s_player.cvt, samples, &s_player.announced) !=
            ESP_AE_ERR_OK ||
        s_player.announced == 0) {
        ESP_LOGW(TAG, "no converter from %u Hz", (unsigned)rate);
        if (s_player.cvt != NULL) {
            esp_ae_rate_cvt_close(s_player.cvt);
            s_player.cvt = NULL;
        }
        return false;
    }
    return true;
}

/* The converter from `rate` to the speaker's, and the frame's room: what the converter announces
 * for a whole block (all it is ever offered), plus VOICE_PLAY_OUT_MARGIN_SAMPLES; false when the
 * voice cannot be converted in whole blocks (said). */
static bool open_converter(uint32_t rate)
{
    const uint32_t samples = (uint32_t)(s_player.block_bytes / sizeof(int16_t));
    s_player.announced = samples; /* at the speaker's rate, a block is passed on as it is */
    if (rate != SPEAKER_RATE && !open_rate_converter(rate, samples)) {
        return false;
    }
    int16_t *frame = heap_caps_realloc(
        s_player.frame, (s_player.announced + VOICE_PLAY_OUT_MARGIN_SAMPLES) * sizeof(int16_t),
        MALLOC_CAP_SPIRAM);
    if (frame == NULL) {
        ESP_LOGW(TAG, "no room for a frame of %u samples", (unsigned)s_player.announced);
        return false;
    }
    s_player.frame = frame;
    return true;
}

static void start_stream(uint32_t rate)
{
    end_stream();
    if (rate == 0 || rate > VOICE_PLAY_RATE_MAX || rate * VOICE_PLAY_BLOCK_MS % 1000 != 0) {
        ESP_LOGW(TAG, "a voice at %u Hz cannot be cut in whole blocks", (unsigned)rate);
        return;
    }
    s_player.rate = rate;
    s_player.block_bytes = (size_t)(rate * VOICE_PLAY_BLOCK_MS / 1000) * sizeof(int16_t);
    s_player.prefill_bytes = (size_t)(rate * VOICE_PLAY_PREFILL_MS / 1000) * sizeof(int16_t);
    if (!open_converter(rate)) {
        return;
    }
    av_render_audio_info_t info = {
        .codec = AV_RENDER_AUDIO_CODEC_PCM,
        .channel = 1,
        .bits_per_sample = 16,
        .sample_rate = SPEAKER_RATE,
    };
    if (av_render_add_audio_stream(s_player.render, &info) != 0) {
        ESP_LOGW(TAG, "the renderer refused the voice");
        end_stream();
        return;
    }
    s_player.pts_ms = 0;
    s_player.runs = 0;
    s_player.tails = 0;
    atomic_store(&s_player.dropped, 0);
    atomic_store(&s_player.playing, true);
    ESP_LOGI(TAG, "voice at %u Hz, played at %u Hz in %d ms blocks", (unsigned)rate,
             (unsigned)SPEAKER_RATE, VOICE_PLAY_BLOCK_MS);
}

/* What the renderer still holds of the voice goes. Until a session's first frame it holds nothing
 * and has no task yet: its own flush would then wait for nobody, which ESP-IDF answers by
 * restarting the device (2026-12-26: the person heard before the first answer was). */
static void flush_renderer(void)
{
    av_render_fifo_stat_t held = {0};
    if (av_render_get_audio_fifo_level(s_player.render, &held) == 0 && held.render_q_num > 0) {
        av_render_flush(s_player.render);
    }
}

/* What the task was asked, done; the asker answered. */
static void serve_ask(void)
{
    const ask_t ask = (ask_t)atomic_load(&s_player.ask);
    if (ask == ASK_NONE) {
        return;
    }
    if (ask == ASK_START) {
        start_stream(atomic_load(&s_player.ask_rate));
    } else if (ask == ASK_FLUSH) {
        drain();
        if (atomic_load(&s_player.playing)) {
            flush_renderer();
        }
    } else {
        end_stream();
    }
    atomic_store(&s_player.ask, ASK_NONE);
    xSemaphoreGive(s_player.answered);
}

/* `samples` 16-bit samples ramp from silence up (`up`) or down to it over the first (or last)
 * `fade` of them. */
static void fade(int16_t *samples, size_t count, size_t fade, bool up)
{
    const size_t n = fade < count ? fade : count;
    for (size_t i = 0; i < n; i++) {
        int16_t *sample = up ? &samples[i] : &samples[count - 1 - i];
        *sample = (int16_t)((int32_t)*sample * (int32_t)i / (int32_t)n);
    }
}

/* The whole block becomes a frame at the speaker's rate (dropped, said, if the converter fails
 * or claims more than the room it was given). */
static void convert_block(void)
{
    const uint32_t samples = (uint32_t)(s_player.block_bytes / sizeof(int16_t));
    s_player.block_fill = 0;
    if (s_player.cvt == NULL) {
        memcpy(s_player.frame, s_player.block, s_player.block_bytes);
        s_player.frame_bytes = s_player.block_bytes;
        return;
    }
    uint32_t produced = s_player.announced;
    if (esp_ae_rate_cvt_process(s_player.cvt, (esp_ae_sample_t)s_player.block, samples,
                                (esp_ae_sample_t)s_player.frame, &produced) != ESP_AE_ERR_OK ||
        produced > s_player.announced) {
        ESP_LOGW(TAG, "a block of the voice could not be converted (%u)", (unsigned)produced);
        s_player.frame_bytes = 0;
        return;
    }
    s_player.frame_bytes = produced * sizeof(int16_t);
}

/* What is queued ahead, at the voice's rate: the queue, the part block, the frame waiting. Seen
 * to grow, the voice came. */
static size_t queued_ahead(void)
{
    const size_t queued = in_queue() + s_player.block_fill +
                          (s_player.frame_bytes > 0 ? s_player.block_bytes : 0);
    if (queued > s_player.queued_seen) {
        s_player.last_piece_us = now_us();
    }
    s_player.queued_seen = queued;
    return queued;
}

/* Whether the voice paused: nothing came for VOICE_PLAY_TAIL_MS. */
static bool paused(void)
{
    return now_us() - s_player.last_piece_us > (int64_t)VOICE_PLAY_TAIL_MS * 1000;
}

/* What the run still has to play, in ms: handed, less what the speaker played since it began. */
static int32_t lead_ms(void)
{
    return (int32_t)s_player.run_handed_ms - (int32_t)((now_us() - s_player.run_start_us) / 1000);
}

/* The frame goes to the renderer once it has room; false while it has none. A run starts with
 * its lead queued (or the voice paused), its first frame faded in; a run whose lead is spent is
 * over, whatever came meanwhile (the next waits for its lead again). */
static bool hand_frame(void)
{
    if (s_player.in_run && lead_ms() < 0) {
        s_player.in_run = false;
    }
    if (!s_player.in_run && queued_ahead() < s_player.prefill_bytes && !paused()) {
        return false; /* the run's lead is gathering */
    }
    av_render_audio_data_t data = {
        .pts = s_player.pts_ms, .data = (uint8_t *)s_player.frame,
        .size = (uint32_t)s_player.frame_bytes};
    if (!av_render_audio_fifo_enough(s_player.render, &data)) {
        return false;
    }
    if (!s_player.in_run || s_player.fade_in) {
        fade(s_player.frame, s_player.frame_bytes / sizeof(int16_t),
             (size_t)SPEAKER_RATE * VOICE_PLAY_FADE_MS / 1000, true);
        if (!s_player.in_run) {
            s_player.runs++;
            s_player.run_start_us = now_us();
            s_player.run_handed_ms = 0;
        }
        s_player.in_run = true;
        s_player.fade_in = false;
    }
    if (av_render_add_audio_data(s_player.render, &data) != 0) {
        ESP_LOGW(TAG, "a frame of the voice was refused by the renderer");
    }
    s_player.run_handed_ms += VOICE_PLAY_BLOCK_MS;
    s_player.pts_ms += VOICE_PLAY_BLOCK_MS;
    s_player.frame_bytes = 0;
    return true;
}

/* The block grows with what is queued. A part block is completed with silence, its end faded out,
 * once the speaker would otherwise run out (a run's lead down to a block; out of a run, a voice
 * that paused): heard now rather than at the start of the next answer, what follows fading in. */
static void gather(void)
{
    size_t size = 0;
    uint8_t *piece = xRingbufferReceiveUpTo(s_player.queue, &size, pdMS_TO_TICKS(PLAY_WAIT_MS),
                                            s_player.block_bytes - s_player.block_fill);
    if (piece != NULL) {
        memcpy(s_player.block + s_player.block_fill, piece, size);
        s_player.block_fill += size;
        vRingbufferReturnItem(s_player.queue, piece);
        s_player.last_piece_us = now_us();
    } else if (s_player.block_fill > 0 &&
               (s_player.in_run ? lead_ms() <= VOICE_PLAY_BLOCK_MS : paused())) {
        fade((int16_t *)s_player.block, s_player.block_fill / sizeof(int16_t),
             (size_t)s_player.rate * VOICE_PLAY_FADE_MS / 1000, false);
        memset(s_player.block + s_player.block_fill, 0, s_player.block_bytes - s_player.block_fill);
        s_player.block_fill = s_player.block_bytes;
        s_player.tails++;
        s_player.fade_in = true;
    }
    if (s_player.block_fill == s_player.block_bytes) {
        convert_block();
    }
}

static void player_task(void *arg)
{
    (void)arg;
    for (;;) {
        serve_ask();
        if (!atomic_load(&s_player.playing)) {
            vTaskDelay(pdMS_TO_TICKS(PLAY_WAIT_MS));
        } else if (s_player.frame_bytes == 0) {
            gather(); /* waits for a piece at most PLAY_WAIT_MS: an ask is served after */
        } else if (!hand_frame()) {
            vTaskDelay(pdMS_TO_TICKS(PLAY_WAIT_MS)); /* a lead gathering, or the renderer full */
        }
    }
}

/* Ask the task, and wait for it to have done it. */
static bool ask(ask_t what)
{
    if (!s_player.made) {
        return false;
    }
    xSemaphoreTake(s_player.answered, 0); /* an answer left over from a wait given up */
    atomic_store(&s_player.ask, what);
    if (xSemaphoreTake(s_player.answered, pdMS_TO_TICKS(PLAY_ASK_WAIT_MS)) != pdTRUE) {
        ESP_LOGW(TAG, "the voice's task did not answer (%d)", (int)what);
        return false;
    }
    return true;
}

esp_err_t voice_player_init(av_render_handle_t render)
{
    if (s_player.made) {
        return ESP_ERR_INVALID_STATE;
    }
    s_player.render = render;
    s_player.answered = xSemaphoreCreateBinary();
    s_player.queue =
        xRingbufferCreateWithCaps(VOICE_PLAY_RING_BYTES, RINGBUF_TYPE_BYTEBUF, MALLOC_CAP_SPIRAM);
    s_player.block = heap_caps_malloc(BLOCK_MAX_SAMPLES * sizeof(int16_t), MALLOC_CAP_SPIRAM);
    if (s_player.answered == NULL || s_player.queue == NULL || s_player.block == NULL) {
        return ESP_ERR_NO_MEM;
    }
    if (xTaskCreatePinnedToCoreWithCaps(player_task, "voice_play", VOICE_PLAY_STACK_BYTES, NULL,
                                        VOICE_PLAY_PRIORITY, NULL, VOICE_PLAY_CORE,
                                        MALLOC_CAP_SPIRAM) != pdPASS) {
        return ESP_ERR_NO_MEM;
    }
    s_player.made = true;
    return ESP_OK;
}

bool voice_player_start(uint32_t rate)
{
    if (rate == 0) {
        return false;
    }
    atomic_store(&s_player.ask_rate, rate);
    return ask(ASK_START) && atomic_load(&s_player.playing);
}

/* Whether the core that takes the voice in ran out of work since this was last asked: every other
 * task of it had its turn. */
static bool core_rested(void)
{
    const configRUN_TIME_COUNTER_TYPE idle = ulTaskGetIdleRunTimeCounterForCore(VOICE_WS_TASK_CORE);
    const bool rested = idle != s_player.idle_seen;
    s_player.idle_seen = idle;
    return rested;
}

bool voice_player_has_room(size_t bytes)
{
    if (!atomic_load(&s_player.playing)) {
        s_player.ahead = READ_AHEAD_START;
        return true;
    }
    const size_t step = atomic_load(&s_player.ask_rate) / 1000 * sizeof(int16_t) * VOICE_AHEAD_MS;
    return xRingbufferGetCurFreeSize(s_player.queue) >= bytes &&
           read_ahead_takes(&s_player.ahead, in_queue() + bytes, step, core_rested());
}

void voice_player_push(const uint8_t *pcm, size_t bytes)
{
    if (!atomic_load(&s_player.playing) || bytes == 0) {
        return;
    }
    if (xRingbufferSend(s_player.queue, pcm, bytes, 0) != pdTRUE &&
        atomic_fetch_add(&s_player.dropped, 1) == 0) {
        ESP_LOGW(TAG, "the voice came faster than the queue holds: a piece dropped");
    }
}

void voice_player_flush(void)
{
    (void)ask(ASK_FLUSH);
}

void voice_player_stop(void)
{
    (void)ask(ASK_STOP);
}

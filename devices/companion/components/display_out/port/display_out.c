/*
 * display_out - the task that owns the face and the panel (ESP-IDF side).
 *
 * Each frame: take what the other tasks said and what the face hears, advance the eyes, ask them
 * which rectangles changed, render those band by band and send them. Nothing is sent when nothing
 * moved, and a change of the face too small to see waits for the next (present.h). The frames
 * come at the full rate; short of time, larger changes wait, then the rate slows (cadence.h).
 * Over the face: a notice (text, drawn as coverage like the eyes), the listening dot (drawn in
 * the panel's pixels, in colour); in its place for a few seconds: the status card.
 *
 * Two buffers take turns: while one is on its way to the panel, the next band is rendered into
 * the other. The task is watched: if it stalls, the device restarts rather than leave an image
 * that no longer moves on a panel that would keep its mark.
 */
#include "display_out/display_out.h"

#include <string.h>

#include "board/board.h"
#include "constants.h"
#include "display_out/brightness.h"
#include "display_out/cadence.h"
#include "display_out/frame_plan.h"
#include "display_out/layer_clock.h"
#include "display_out/layer_colour.h"
#include "display_out/layer_dot.h"
#include "display_out/layer_notice.h"
#include "display_out/present.h"
#include "esp_attr.h"
#include "esp_heap_caps.h"
#include "esp_lcd_panel_io.h"
#include "esp_lcd_panel_ops.h"
#include "esp_log.h"
#include "esp_random.h"
#include "esp_task_wdt.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "user_settings.h"

static const char *TAG = "display";

/** A task that fell this many frames behind starts a new schedule instead of catching up. */
#define RESYNC_AFTER_FRAMES 4

#if !defined(CONFIG_FREERTOS_RUN_TIME_STATS_USING_ESP_TIMER)
#error "the cadence reads the run-time counters as esp_timer microseconds"
#endif

typedef enum {
    COMMAND_STATE,
    COMMAND_EVENT,
    COMMAND_SCENE,
} command_kind_t;

typedef struct {
    command_kind_t kind;
    union {
        eyes_state_t state;
        eyes_event_t event;
        eyes_scene_id_t scene;
    } as;
} command_t;

static eyes_t s_eyes;
static layer_dot_t s_dot;
static layer_clock_t s_clock;
static layer_notice_t s_notice;
static layer_card_t s_card;
static brightness_config_t s_brightness;
static int s_screen_w;
static int s_screen_h;
static eyes_sprites_t *s_sprites;
static esp_lcd_panel_handle_t s_panel;
static uint16_t s_palette[FRAME_PLAN_PALETTE_SIZE];
static layer_colour_t s_colour;
static uint8_t *s_coverage;   /* one band of coverage */
static uint16_t *s_pixels[2]; /* two bands of panel pixels, sent in turn */
static int s_buffer;          /* which of the two the next band goes into */
static int s_band_pixels;     /* pixels one transfer holds */
static bool s_in_flight;      /* a transfer has been queued and not yet seen finished */

/* Where this frame's time went, and in how many transfers. */
static struct {
    uint32_t moved_us;
    uint32_t prepared_us;
    uint32_t drawn_us;
    uint32_t converted_us;
    uint32_t handed_us;
    uint32_t waited_us;
    uint32_t transfers;
} s_spent;
static SemaphoreHandle_t s_transfer_done;
static QueueHandle_t s_commands;
static TaskHandle_t s_task;

/* Shared between the task that draws and the others: copied under a short lock. */
static portMUX_TYPE s_shared_lock = portMUX_INITIALIZER_UNLOCKED;
static display_out_stats_t s_stats;
static eyes_status_t s_face;
static eyes_inputs_t s_sensed;    /* what the other tasks sensed, each its own part */
static bool s_sensed_changed;     /* since the face last took it */
static bool s_posture_given;      /* the gravity has been given at least once */
static display_out_levels_fn s_level_source; /* what the face hears; none: silence */
static float s_hour = -1.0f;      /* the local hour told; negative: the clock is not set */
static bool s_hour_told;          /* and not taken yet */
static float s_bond;              /* how warm the face is to the person, as told */
static bool s_bond_told;          /* and not taken yet */
static eyes_mood_t s_mood_given;  /* a mood to give the face (the one a restart kept) */
static bool s_mood_told;          /* and not taken yet */
static eyes_mood_t s_mood;        /* the face's mood on its last frame */
static bool s_mood_known;         /* a frame has been drawn: there is one to read */
static bool s_fading_out;         /* asked to go dark for good */
static bool s_dark;               /* and gone dark */
static bool s_listening;          /* the dot is green */
static char s_notice_text[LAYER_NOTICE_MAX_BYTES]; /* the line asked for */
static bool s_notice_asked;       /* and not taken yet */
static char s_clock_note[LAYER_CLOCK_NOTE_BYTES]; /* the line under the clock asked for */
static bool s_clock_note_asked;   /* and not taken yet */
static layer_card_row_t s_card_rows[LAYER_CARD_MAX_ROWS]; /* the card asked for */
static int s_card_count;
static layer_card_volume_t s_card_volume;
static bool s_card_has_volume;
static bool s_card_asked;         /* and not taken yet */
static bool s_card_shown;         /* the card is in place of the face */
static int s_volume_set;          /* the volume set on the card */
static bool s_volume_ready;       /* and not taken yet */
static bool s_motion_sensor;      /* the board has one: the face waits for the first posture */

static bool IRAM_ATTR on_transfer_done(esp_lcd_panel_io_handle_t io,
                                       esp_lcd_panel_io_event_data_t *event, void *user_ctx)
{
    (void)io;
    (void)event;
    (void)user_ctx;
    BaseType_t woken = pdFALSE;
    xSemaphoreGiveFromISR(s_transfer_done, &woken);
    return woken == pdTRUE;
}

/* Add the time since `from_us` to a figure, and return the time it is now. */
static int64_t spend(uint32_t *spent_us, int64_t from_us)
{
    const int64_t now_us = esp_timer_get_time();
    *spent_us += (uint32_t)(now_us - from_us);
    return now_us;
}

/* Wait for the transfer on its way, if any. Returns false when it never finished. */
static bool wait_transfer(void)
{
    if (!s_in_flight) {
        return true;
    }
    s_in_flight = false;
    const int64_t from_us = esp_timer_get_time();
    const bool done =
        xSemaphoreTake(s_transfer_done, pdMS_TO_TICKS(DISPLAY_TRANSFER_TIMEOUT_MS)) == pdTRUE;
    spend(&s_spent.waited_us, from_us);
    return done;
}

/* Send pixels already in a buffer. Returns the bytes queued, 0 on failure. */
static uint32_t send_band(const eyes_rect_t *band, const uint16_t *pixels, uint32_t *errors)
{
    if (!wait_transfer()) {
        (*errors)++;
    }
    const int64_t from_us = esp_timer_get_time();
    const esp_err_t err = esp_lcd_panel_draw_bitmap(s_panel, band->x, band->y, band->x + band->w,
                                                    band->y + band->h, pixels);
    spend(&s_spent.handed_us, from_us);
    if (err != ESP_OK) {
        (*errors)++;
        return 0;
    }
    s_in_flight = true;
    s_spent.transfers++;
    return (uint32_t)(band->w * band->h) * sizeof(uint16_t);
}

/* Render one rectangle and send it, band by band: the face, or the card in its place, then the
 * notice; turned into pixels, what has a colour of its own (over the face only: the hearts' red,
 * the highlights), then the dot. Returns the bytes sent. */
static uint32_t send_rect(const eyes_rect_t *rect, bool hide_face, uint32_t *errors)
{
    uint32_t bytes = 0;
    for (int done = 0; done < rect->h;) {
        const int lines = frame_plan_band_lines(rect->w, rect->h - done, s_band_pixels);
        const eyes_rect_t band = {rect->x, (int16_t)(rect->y + done), rect->w, (int16_t)lines};
        int64_t from_us = esp_timer_get_time();
        if (hide_face) {
            memset(s_coverage, 0, (size_t)band.w * (size_t)band.h);
            layer_card_draw(&s_card, &band, s_coverage, band.w);
        } else {
            eyes_render_band(&s_eyes, &band, s_coverage, band.w);
        }
        layer_notice_draw(&s_notice, &band, s_coverage, band.w);
        if (!hide_face) {
            layer_clock_draw(&s_clock, &band, s_coverage, band.w); /* the card has its rows */
        }
        from_us = spend(&s_spent.drawn_us, from_us);
        uint16_t *pixels = s_pixels[s_buffer];
        frame_plan_convert(s_coverage, pixels, band.w * band.h, s_palette);
        if (!hide_face) {
            /* From the pose and the shapes the band was drawn from: the face's own, held or not. */
            layer_colour_hearts(&s_colour, eyes_shapes(&s_eyes), EYES_MAX_SPRITES, s_sprites,
                                &band, s_coverage, pixels, band.w);
            layer_colour_eyes(&s_colour, eyes_pose(&s_eyes), &band, s_coverage, pixels, band.w);
        }
        layer_dot_draw(&s_dot, &band, pixels, band.w);
        spend(&s_spent.converted_us, from_us);
        bytes += send_band(&band, pixels, errors);
        s_buffer ^= 1;
        done += lines;
    }
    return bytes;
}

/* The panel's memory holds anything after a reset: black everywhere before it is lit. */
static esp_err_t clear_panel(int width, int height)
{
    uint32_t errors = 0;
    memset(s_pixels[0], 0, (size_t)s_band_pixels * sizeof(uint16_t));
    for (int y = 0; y < height; y += DISPLAY_BAND_LINES) {
        const int lines = height - y < DISPLAY_BAND_LINES ? height - y : DISPLAY_BAND_LINES;
        const eyes_rect_t band = {0, (int16_t)y, (int16_t)width, (int16_t)lines};
        send_band(&band, s_pixels[0], &errors);
    }
    if (!wait_transfer()) {
        errors++;
    }
    return errors == 0 ? ESP_OK : ESP_FAIL;
}

/* What the other tasks said since the last frame. */
static void apply_commands(void)
{
    command_t command;
    while (xQueueReceive(s_commands, &command, 0) == pdTRUE) {
        switch (command.kind) {
        case COMMAND_STATE:
            eyes_set_state(&s_eyes, command.as.state);
            break;
        case COMMAND_EVENT:
            eyes_post_event(&s_eyes, &command.as.event);
            break;
        case COMMAND_SCENE:
            eyes_play_scene(&s_eyes, command.as.scene);
            break;
        }
    }
    static eyes_inputs_t given; /* what the face was last given: this task's own */
    eyes_inputs_t inputs;
    taskENTER_CRITICAL(&s_shared_lock);
    const bool ready = s_posture_given || !s_motion_sensor;
    const bool fresh = s_sensed_changed && ready;
    if (fresh) {
        inputs = s_sensed;
        s_sensed_changed = false;
    }
    const display_out_levels_fn hear = s_level_source;
    const bool hour_told = s_hour_told;
    const float hour = s_hour;
    s_hour_told = false;
    const bool bond_told = s_bond_told;
    const float bond = s_bond;
    s_bond_told = false;
    const bool mood_told = s_mood_told;
    const eyes_mood_t mood = s_mood_given;
    s_mood_told = false;
    const bool listening = s_listening;
    char notice[LAYER_NOTICE_MAX_BYTES];
    const bool notice_asked = s_notice_asked;
    if (notice_asked) {
        memcpy(notice, s_notice_text, sizeof(notice));
        s_notice_asked = false;
    }
    char clock_note[LAYER_CLOCK_NOTE_BYTES];
    const bool clock_note_asked = s_clock_note_asked;
    if (clock_note_asked) {
        memcpy(clock_note, s_clock_note, sizeof(clock_note));
        s_clock_note_asked = false;
    }
    layer_card_row_t card[LAYER_CARD_MAX_ROWS];
    layer_card_volume_t volume = {0};
    const bool card_asked = s_card_asked;
    const int card_count = s_card_count;
    const bool card_has_volume = s_card_has_volume;
    if (card_asked) {
        memcpy(card, s_card_rows, sizeof(card));
        volume = s_card_volume;
        s_card_asked = false;
    }
    taskEXIT_CRITICAL(&s_shared_lock);
    if (card_asked) {
        layer_card_show(&s_card, card, card_count, card_has_volume ? &volume : NULL);
    }
    if (hour_told) {
        eyes_set_hour(&s_eyes, hour);
    }
    if (bond_told) {
        eyes_set_bond(&s_eyes, bond);
    }
    if (mood_told) {
        eyes_set_mood(&s_eyes, &mood);
    }
    if (fresh) {
        /* While the card is in place of the face, the finger is the card's: the eyes see none. */
        if (layer_card_finger(&s_card, inputs.finger_down, inputs.finger_x, inputs.finger_y)) {
            inputs.finger_down = false;
        }
        given = inputs;
    }
    if (ready) {
        /* What it hears is read at every frame, not when a task tells: a voice moves the face
         * frame by frame. */
        given.mic_level = 0.0f;
        given.voice_level = 0.0f;
        if (hear != NULL) {
            hear(&given.mic_level, &given.voice_level);
        }
        eyes_feed(&s_eyes, &given);
    }
    layer_dot_set(&s_dot, true, listening);
    layer_clock_set(&s_clock, listening);
    if (clock_note_asked) {
        layer_clock_set_note(&s_clock, clock_note);
    }
    if (notice_asked) {
        layer_notice_show(&s_notice, notice);
    }
}

/* Why the panel is as bright as it is, for the log. */
static const char *brightness_reason(const brightness_moment_t *moment)
{
    if (!moment->lit) {
        return "before the first frame";
    }
    if (moment->fading_out) {
        return "restarting";
    }
    if (moment->want_dark) {
        return "status card";
    }
    return moment->asleep ? "asleep" : moment->listening ? "listening" : "at rest";
}

static display_out_time_bin_t time_bin(uint32_t frame_us, uint32_t period_us)
{
    if (frame_us < 1000) {
        return DISPLAY_OUT_UNDER_1_MS;
    }
    if (frame_us < 2000) {
        return DISPLAY_OUT_UNDER_2_MS;
    }
    if (frame_us < 4000) {
        return DISPLAY_OUT_UNDER_4_MS;
    }
    if (frame_us < 8000) {
        return DISPLAY_OUT_UNDER_8_MS;
    }
    return frame_us <= period_us ? DISPLAY_OUT_ON_TIME : DISPLAY_OUT_LATE;
}

/* What the drawing's core has done so far, by the run-time counters' clock (esp_timer
 * microseconds on 32 bits: their differences wrap well): its idle task's time, the drawing's. */
typedef struct {
    int64_t at_us;
    uint32_t idle_us;
    uint32_t drawing_us;
} core_time_t;

static core_time_t core_time_now(void)
{
    TaskStatus_t self;
    vTaskGetInfo(NULL, &self, pdFALSE, eRunning); /* its own: no state to find, no stack to scan */
    return (core_time_t){
        .at_us = esp_timer_get_time(),
        .idle_us = (uint32_t)ulTaskGetIdleRunTimeCounterForCore(DISPLAY_RENDER_TASK_CORE),
        .drawing_us = (uint32_t)self.ulRunTimeCounter,
    };
}

static void render_task(void *arg)
{
    (void)arg;
    esp_task_wdt_add(NULL);
    bool lit = false;
    int brightness = 0;
    const char *brightness_reason_before = NULL;
    cadence_config_t cadence_cfg;
    cadence_config_default(&cadence_cfg);
    cadence_t cadence;
    cadence_init(&cadence, &cadence_cfg);
    present_config_t present_cfg;
    present_config_default(&present_cfg);
    present_t present;
    present_init(&present, &present_cfg);
    uint32_t changes_counted = 0;
    uint32_t outlines_counted = 0;
    core_time_t window = core_time_now();
    int64_t schedule_us = esp_timer_get_time();
    int64_t last_us = schedule_us;
    for (;;) {
        /* Sleep to the next frame time, at the rate the core has room for; a task that fell far
         * behind starts a new schedule. */
        const uint32_t period_us = cadence_period_us(&cadence);
        const bool slow = cadence.slow;
        const bool tight = cadence.tight;
        schedule_us += period_us;
        const int64_t wait_us = schedule_us - esp_timer_get_time();
        if (wait_us < -(int64_t)RESYNC_AFTER_FRAMES * period_us) {
            schedule_us = esp_timer_get_time();
        } else if (wait_us > 0) {
            vTaskDelay(pdMS_TO_TICKS((wait_us + 999) / 1000));
        }

        const int64_t start_us = esp_timer_get_time();
        memset(&s_spent, 0, sizeof(s_spent));
        apply_commands();
        eyes_update(&s_eyes, (uint32_t)(start_us - last_us));
        const float elapsed_ms = (float)(start_us - last_us) / 1000.0f;
        layer_dot_update(&s_dot, elapsed_ms);
        layer_clock_update(&s_clock, elapsed_ms, layer_dot_look(&s_dot));
        layer_notice_update(&s_notice, elapsed_ms);
        layer_card_update(&s_card, elapsed_ms, brightness == 0);
        /* What else is on the screen now: the face keeps out of it from its next frame on. */
        const present_occupied_t occupied =
            present_occupied(&s_dot, &s_clock, &s_notice, s_screen_h);
        eyes_set_occupied(&s_eyes, occupied.top_px, occupied.bottom_px);
        spend(&s_spent.moved_us, start_us);
        last_us = start_us;

        /* What changed over or in place of the face: the card, the notice and the clock drawn
         * with the face, the dot over all (two rectangles each at most); when the card comes or
         * goes, the whole screen, while the panel is dark. The face's own change goes with them
         * or waits (present.h), and the face is told there what is on screen. */
        const bool hide_face = layer_card_hides_face(&s_card);
        eyes_rect_t layers[2 + 2 + 2 + 2];
        int layer_rects = 0;
        if (layer_card_redraw_all(&s_card)) {
            layers[layer_rects++] = (eyes_rect_t){0, 0, (int16_t)s_screen_w, (int16_t)s_screen_h};
        } else {
            layer_rects += layer_card_dirty(&s_card, layers + layer_rects);
            layer_rects += layer_notice_dirty(&s_notice, layers + layer_rects);
            layer_rects += layer_clock_dirty(&s_clock, layers + layer_rects);
            layer_rects += layer_dot_dirty(&s_dot, layers + layer_rects);
        }
        eyes_rect_t rects[EYES_MAX_FRAME_RECTS + 2 + 2 + 2 + 2];
        const present_frame_t planned = present_frame(&present, &s_eyes, hide_face, layers,
                                                      layer_rects, elapsed_ms, tight, rects);
        if (planned.face_sent) {
            const int64_t from_us = esp_timer_get_time();
            eyes_prepare(&s_eyes);
            spend(&s_spent.prepared_us, from_us);
        }
        uint32_t bytes = 0;
        uint32_t errors = 0;
        for (int i = 0; i < planned.count; i++) {
            bytes += send_rect(&rects[i], hide_face, &errors);
        }
        layer_card_presented(&s_card);
        layer_notice_presented(&s_notice);
        layer_clock_presented(&s_clock);
        layer_dot_presented(&s_dot);
        /* The last band goes on its way while the task sleeps: the next frame writes into the
         * other buffer first, and waits for this transfer only before sending. */
        const uint32_t frame_us = (uint32_t)(esp_timer_get_time() - start_us);
        const bool unseen = brightness == 0; /* what this frame sent, the dark panel hid */
        eyes_status_t face;
        eyes_get_status(&s_eyes, &face);
        eyes_mood_t felt;
        eyes_get_mood(&s_eyes, &felt);

        /* The panel is lit only once the first frame is on it, and it fades: to the level of
         * the moment (listening, at rest, asleep), through dark for the status card, to dark
         * for good before a restart. */
        lit = lit || bytes > 0;
        taskENTER_CRITICAL(&s_shared_lock);
        const bool fading_out = s_fading_out;
        taskEXIT_CRITICAL(&s_shared_lock);
        brightness_moment_t moment = {
            .lit = lit,
            .fading_out = fading_out,
            .want_dark = layer_card_wants_dark(&s_card),
            .listening = layer_dot_look(&s_dot)->listening,
            .asleep = face.asleep,
        };
        brightness_face(&moment, &face, &felt, hide_face);
        const int wanted = brightness_wanted(&s_brightness, &moment);
        /* Said when the moment changes, not at each point the mood moves the level by. */
        const char *const reason = brightness_reason(&moment);
        if (reason != brightness_reason_before) {
            ESP_LOGI(TAG, "brightness to %d %% (%s)", wanted, reason);
            brightness_reason_before = reason;
        }
        if (brightness != wanted) {
            brightness = brightness_step(&s_brightness, brightness, wanted,
                                         layer_card_phase(&s_card) != LAYER_CARD_OFF);
            board_display_set_brightness((uint8_t)brightness);
        }
        taskENTER_CRITICAL(&s_shared_lock);
        s_stats.frames++;
        s_stats.frames_sent += bytes > 0 ? 1 : 0;
        s_stats.frames_held += planned.face_held ? 1 : 0;
        s_stats.time_bins[time_bin(frame_us, period_us)]++;
        s_stats.late_unseen += unseen && time_bin(frame_us, period_us) == DISPLAY_OUT_LATE ? 1 : 0;
        s_stats.slow_frames += slow ? 1 : 0;
        s_stats.tight_frames += tight ? 1 : 0;
        s_stats.rate_changes += cadence.changes - changes_counted;
        changes_counted = cadence.changes;
        s_stats.outlines += eyes_outlines_built(&s_eyes) - outlines_counted;
        outlines_counted = eyes_outlines_built(&s_eyes);
        s_stats.transfers += s_spent.transfers;
        s_stats.longest_us = frame_us > s_stats.longest_us ? frame_us : s_stats.longest_us;
        s_stats.total_us += frame_us;
        s_stats.moved_us += s_spent.moved_us;
        s_stats.prepared_us += s_spent.prepared_us;
        s_stats.drawn_us += s_spent.drawn_us;
        s_stats.converted_us += s_spent.converted_us;
        s_stats.handed_us += s_spent.handed_us;
        s_stats.waited_us += s_spent.waited_us;
        s_stats.bytes += bytes;
        s_stats.transfer_errors += errors;
        s_face = face;
        s_mood = felt;
        s_mood_known = true;
        s_dark = fading_out && brightness == 0;
        s_card_shown = layer_card_hides_face(&s_card);
        int volume_set = 0;
        if (layer_card_take_volume(&s_card, &volume_set)) {
            s_volume_set = volume_set;
            s_volume_ready = true;
        }
        taskEXIT_CRITICAL(&s_shared_lock);

        /* How busy the core was over the last window sets the rate of the next frames. */
        if (esp_timer_get_time() - window.at_us >= (int64_t)DISPLAY_CADENCE_WINDOW_MS * 1000) {
            const core_time_t now = core_time_now();
            const float span_us = (float)(now.at_us - window.at_us);
            const float idle = (float)(now.idle_us - window.idle_us) / span_us;
            const float drawing = (float)(now.drawing_us - window.drawing_us) / span_us;
            const bool was_slow = cadence.slow;
            cadence_update(&cadence, (uint32_t)((now.at_us - window.at_us) / 1000), idle, drawing);
            if (cadence.slow != was_slow) {
                /* Said at each change, with what the core had left and what the face was doing
                 * (an eyes_state_t, a scene of eyes.h): which moment costs the face its rate. */
                ESP_LOGI(TAG, "rate to %d Hz: the core %d %% idle, the drawing %d %%, state %d, "
                              "reaction %d",
                         cadence.slow ? cadence_cfg.slow_rate_hz : cadence_cfg.full_rate_hz,
                         (int)(idle * 100.0f + 0.5f), (int)(drawing * 100.0f + 0.5f),
                         (int)face.state, face.reaction_scene);
            }
            window = now;
        }
        esp_task_wdt_reset();
    }
}

/* Give back everything a failed start had taken. */
static void release_all(void)
{
    heap_caps_free(s_coverage);
    heap_caps_free(s_pixels[0]);
    heap_caps_free(s_pixels[1]);
    heap_caps_free(s_sprites);
    s_coverage = NULL;
    s_pixels[0] = NULL;
    s_pixels[1] = NULL;
    s_sprites = NULL;
    if (s_transfer_done != NULL) {
        vSemaphoreDelete(s_transfer_done);
        s_transfer_done = NULL;
    }
    if (s_commands != NULL) {
        vQueueDelete(s_commands);
        s_commands = NULL;
    }
}

esp_err_t display_out_start(void)
{
    const esp_lcd_panel_io_handle_t io = board_panel_io();
    s_panel = board_panel();
    const int width = board_display_width();
    const int height = board_display_height();
    if (s_task != NULL || s_panel == NULL || io == NULL || width > EYES_MAX_BAND_WIDTH) {
        return ESP_ERR_INVALID_STATE;
    }
    s_band_pixels = width * DISPLAY_BAND_LINES;
    const size_t band_bytes = (size_t)s_band_pixels * sizeof(uint16_t);
    s_coverage = heap_caps_malloc((size_t)s_band_pixels, MALLOC_CAP_INTERNAL);
    s_pixels[0] = heap_caps_malloc(band_bytes, MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL);
    s_pixels[1] = heap_caps_malloc(band_bytes, MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL);
    /* The shapes of the gags: external memory is fine for them (measured: a minute of gags
     * draws as fast with the masks in internal memory). */
    s_sprites = heap_caps_malloc_prefer(sizeof(*s_sprites), 2, MALLOC_CAP_SPIRAM,
                                        MALLOC_CAP_INTERNAL);
    s_transfer_done = xSemaphoreCreateBinary();
    s_commands = xQueueCreate(DISPLAY_COMMAND_QUEUE_LENGTH, sizeof(command_t));
    if (s_coverage == NULL || s_pixels[0] == NULL || s_pixels[1] == NULL || s_sprites == NULL ||
        s_transfer_done == NULL || s_commands == NULL) {
        release_all();
        return ESP_ERR_NO_MEM;
    }
    const esp_lcd_panel_io_callbacks_t callbacks = {.on_color_trans_done = on_transfer_done};
    esp_err_t err = esp_lcd_panel_io_register_event_callbacks(io, &callbacks, NULL);
    if (err == ESP_OK) {
        err = clear_panel(width, height);
    }
    if (err != ESP_OK) {
        release_all();
        return err;
    }

    const frame_plan_ink_t ink = {DISPLAY_INK_RED, DISPLAY_INK_GREEN, DISPLAY_INK_BLUE};
    frame_plan_build_palette(s_palette, DISPLAY_GAMMA, ink);
    layer_colour_config_t colour_config;
    layer_colour_config_default(&colour_config);
    layer_colour_init(&s_colour, &colour_config, DISPLAY_GAMMA);
    const int64_t baked_from_us = esp_timer_get_time();
    eyes_sprites_bake(s_sprites, EYES_EDGE_SOFTNESS_PX);
    ESP_LOGI(TAG, "shapes generated in %d ms",
             (int)((esp_timer_get_time() - baked_from_us) / 1000));
    eyes_config_t config;
    eyes_config_default(&config, width, height);
    config.sprites = s_sprites;
    eyes_init(&s_eyes, &config, esp_random());
    layer_dot_config_t dot_config;
    layer_dot_config_default(&dot_config);
    layer_dot_init(&s_dot, &dot_config, width, height, DISPLAY_GAMMA);
    layer_clock_config_t clock_config;
    layer_clock_config_default(&clock_config);
    layer_clock_init(&s_clock, &clock_config, &text_font_small, width, height);
    layer_notice_config_t notice_config;
    layer_notice_config_default(&notice_config);
    layer_notice_init(&s_notice, &notice_config, &text_font, width, height);
    layer_card_config_t card_config;
    layer_card_config_default(&card_config);
    layer_card_init(&s_card, &card_config, &text_font_small, width, height);
    brightness_config_default(&s_brightness);
    s_brightness.ceiling_percent = COMPANION_BRIGHTNESS_CEILING_PERCENT;
    s_screen_w = width;
    s_screen_h = height;
    s_motion_sensor = board_caps()->imu;

    if (xTaskCreatePinnedToCore(render_task, "render", DISPLAY_RENDER_TASK_STACK_BYTES, NULL,
                                DISPLAY_RENDER_TASK_PRIORITY, &s_task,
                                DISPLAY_RENDER_TASK_CORE) != pdPASS) {
        s_task = NULL;
        release_all();
        return ESP_ERR_NO_MEM;
    }
    return ESP_OK;
}

static bool post(const command_t *command)
{
    if (s_commands != NULL && xQueueSend(s_commands, command, 0) == pdTRUE) {
        return true;
    }
    taskENTER_CRITICAL(&s_shared_lock);
    s_stats.dropped_commands++;
    taskEXIT_CRITICAL(&s_shared_lock);
    return false;
}

bool display_out_set_state(eyes_state_t state)
{
    const command_t command = {.kind = COMMAND_STATE, .as.state = state};
    return post(&command);
}

bool display_out_post_event(const eyes_event_t *event)
{
    const command_t command = {.kind = COMMAND_EVENT, .as.event = *event};
    return post(&command);
}

bool display_out_play_scene(eyes_scene_id_t scene)
{
    const command_t command = {.kind = COMMAND_SCENE, .as.scene = scene};
    return post(&command);
}

void display_out_set_finger(bool down, float x, float y)
{
    taskENTER_CRITICAL(&s_shared_lock);
    s_sensed.finger_down = down;
    s_sensed.finger_x = x;
    s_sensed.finger_y = y;
    s_sensed_changed = true;
    taskEXIT_CRITICAL(&s_shared_lock);
}

void display_out_set_gravity(float x, float y)
{
    taskENTER_CRITICAL(&s_shared_lock);
    s_sensed.gravity_x = x;
    s_sensed.gravity_y = y;
    s_sensed_changed = true;
    s_posture_given = true;
    taskEXIT_CRITICAL(&s_shared_lock);
}

void display_out_set_turning(float tip_dps, float turn_dps, float spin_dps)
{
    taskENTER_CRITICAL(&s_shared_lock);
    s_sensed.tip_dps = tip_dps;
    s_sensed.turn_dps = turn_dps;
    s_sensed.spin_dps = spin_dps;
    s_sensed_changed = true;
    taskEXIT_CRITICAL(&s_shared_lock);
}

display_out_levels_fn display_out_set_level_source(display_out_levels_fn source)
{
    taskENTER_CRITICAL(&s_shared_lock);
    const display_out_levels_fn before = s_level_source;
    s_level_source = source;
    taskEXIT_CRITICAL(&s_shared_lock);
    return before;
}

void display_out_set_hour(float hour)
{
    taskENTER_CRITICAL(&s_shared_lock);
    s_hour = hour;
    s_hour_told = true;
    taskEXIT_CRITICAL(&s_shared_lock);
}

void display_out_set_bond(float warmth)
{
    taskENTER_CRITICAL(&s_shared_lock);
    s_bond = warmth;
    s_bond_told = true;
    taskEXIT_CRITICAL(&s_shared_lock);
}

void display_out_set_mood(const eyes_mood_t *mood)
{
    if (mood == NULL) {
        return;
    }
    taskENTER_CRITICAL(&s_shared_lock);
    s_mood_given = *mood;
    s_mood_told = true;
    taskEXIT_CRITICAL(&s_shared_lock);
}

bool display_out_get_mood(eyes_mood_t *out)
{
    taskENTER_CRITICAL(&s_shared_lock);
    /* A mood given and not taken yet: the face's own is about to be replaced by it. */
    const bool known = s_mood_known && !s_mood_told;
    if (known) {
        *out = s_mood;
    }
    taskEXIT_CRITICAL(&s_shared_lock);
    return known;
}

void display_out_set_listening(bool listening)
{
    taskENTER_CRITICAL(&s_shared_lock);
    s_listening = listening;
    taskEXIT_CRITICAL(&s_shared_lock);
}

void display_out_show_notice(const char *utf8)
{
    if (utf8 == NULL) {
        return;
    }
    taskENTER_CRITICAL(&s_shared_lock);
    size_t length = 0;
    while (length + 1 < sizeof(s_notice_text) && utf8[length] != '\0') {
        s_notice_text[length] = utf8[length];
        length++;
    }
    s_notice_text[length] = '\0';
    s_notice_asked = true;
    taskEXIT_CRITICAL(&s_shared_lock);
}

void display_out_set_clock_note(const char *utf8)
{
    utf8 = utf8 != NULL ? utf8 : "";
    taskENTER_CRITICAL(&s_shared_lock);
    /* Unchanged: nothing asked (the app sets it at each of its ticks). */
    if (strncmp(s_clock_note, utf8, sizeof(s_clock_note)) != 0) {
        size_t length = 0;
        while (length + 1 < sizeof(s_clock_note) && utf8[length] != '\0') {
            s_clock_note[length] = utf8[length];
            length++;
        }
        s_clock_note[length] = '\0';
        s_clock_note_asked = true;
    }
    taskEXIT_CRITICAL(&s_shared_lock);
}

void display_out_show_card(const layer_card_row_t *rows, int count,
                           const layer_card_volume_t *volume)
{
    if (rows == NULL || count <= 0) {
        return;
    }
    count = count < LAYER_CARD_MAX_ROWS ? count : LAYER_CARD_MAX_ROWS;
    taskENTER_CRITICAL(&s_shared_lock);
    memcpy(s_card_rows, rows, (size_t)count * sizeof(rows[0]));
    s_card_count = count;
    s_card_has_volume = volume != NULL;
    if (volume != NULL) {
        s_card_volume = *volume;
    }
    s_card_asked = true;
    taskEXIT_CRITICAL(&s_shared_lock);
}

bool display_out_card_shown(void)
{
    taskENTER_CRITICAL(&s_shared_lock);
    const bool shown = s_card_shown;
    taskEXIT_CRITICAL(&s_shared_lock);
    return shown;
}

bool display_out_take_volume(int *volume)
{
    taskENTER_CRITICAL(&s_shared_lock);
    const bool ready = s_volume_ready;
    if (ready) {
        *volume = s_volume_set;
        s_volume_ready = false;
    }
    taskEXIT_CRITICAL(&s_shared_lock);
    return ready;
}

void display_out_fade_out(void)
{
    taskENTER_CRITICAL(&s_shared_lock);
    s_fading_out = true;
    taskEXIT_CRITICAL(&s_shared_lock);
}

bool display_out_is_dark(void)
{
    taskENTER_CRITICAL(&s_shared_lock);
    const bool dark = s_dark;
    taskEXIT_CRITICAL(&s_shared_lock);
    return dark;
}

void display_out_take_stats(display_out_stats_t *out)
{
    taskENTER_CRITICAL(&s_shared_lock);
    *out = s_stats;
    s_stats = (display_out_stats_t){0};
    taskEXIT_CRITICAL(&s_shared_lock);
    /* In bytes on this port: what the deepest frame so far left of the drawing task's stack. */
    out->stack_left = s_task != NULL ? (uint32_t)uxTaskGetStackHighWaterMark(s_task) : 0u;
}

void display_out_get_face(eyes_status_t *out)
{
    taskENTER_CRITICAL(&s_shared_lock);
    *out = s_face;
    taskEXIT_CRITICAL(&s_shared_lock);
}

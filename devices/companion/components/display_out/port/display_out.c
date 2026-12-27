/*
 * display_out - the task that owns the face and the panel (ESP-IDF side).
 *
 * Each frame: take what the other tasks said and what the face hears, advance the eyes, ask them
 * which rectangles changed, render those band by band and send them. Nothing is sent when nothing
 * moved, and a change of the face too small to see waits for the next (present.h). The frames
 * come at the full rate; short of time, larger changes wait, then the rate slows (cadence.h).
 * Over the face: a notice (text, drawn as coverage like the eyes), the listening dot (drawn in
 * the panel's pixels, in colour); in its place for a few seconds: the status card. Before its
 * first frame, on a start someone made: a picture (layer_splash.h).
 *
 * Two buffers take turns: while one is on its way to the panel, the next band is rendered into
 * the other. The task is watched: if it stalls, the device restarts rather than leave an image
 * that no longer moves on a panel that would keep its mark.
 *
 * The panel redraws itself from its own memory, row after row; what is sent while that scan
 * crosses it shows torn for one redraw. The scan is followed from the panel's tearing signal
 * (scan_clock.h): the frames come at the panel's own rhythm, each timed so that it is ready as
 * the scan leaves its rows, and its rectangles go then, in the order the scan will meet them.
 * Without the signal the frames come by the clock and go as soon as they are ready.
 */
#include "display_out/display_out.h"

#include <stdatomic.h>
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
#include "display_out/layer_splash.h"
#include "display_out/present.h"
#include "display_out/scan_clock.h"
#include "display_out/screen_layout.h"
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
/** How often the panel's light is stepped through a start's picture: a frame's time. */
#define SPLASH_STEP_MS 16

#if EYES_PROFILE_SECTIONS
#include <math.h>
#include <stdio.h>

#include "esp_cpu.h"
#include "esp_private/esp_clk.h"
#include "eyes/eyes_profile.h"

/* A measurement build: where « moved » goes (constants.h). The clock is the processor's cycle
 * counter: the task runs at the processor's full speed. */
typedef struct {
    uint32_t commands; /* what the other tasks said, what is sensed */
    uint32_t update;   /* eyes_update, whose sections the engine times itself */
    uint32_t layers;   /* the dot, the clock, the notice, the card; what they occupy */
    uint32_t planning; /* what changed, what waits (present.h) */
    uint32_t frames;
} profile_t;

static uint32_t profile_clock(void)
{
    return (uint32_t)esp_cpu_get_cycle_count();
}

/* Tenths of a microsecond a frame, from cycles summed over frames. */
static int profile_tenths(uint32_t cycles, uint32_t frames, uint32_t mhz)
{
    return frames > 0 && mhz > 0 ? (int)((uint64_t)cycles * 10u / mhz / frames) : 0;
}

/* What this processor's arithmetic costs, once at start: the face's code is weighed in these.
 * Operands the compiler cannot see through, a thousand of each; the loop alone taken off. */
static void profile_arithmetic(void)
{
    enum { ROUNDS = 1000 };
    volatile float a = 37.25f;
    volatile float b = 11.5f;
    volatile float sink = 0.0f;
    volatile int32_t m = 123456789;
    volatile int32_t n = 4321;
    volatile int32_t whole = 0;
    uint32_t from = profile_clock();
    for (int i = 0; i < ROUNDS; i++) {
        sink = a + b;
    }
    const uint32_t loop = profile_clock() - from;
    from = profile_clock();
    for (int i = 0; i < ROUNDS; i++) {
        sink = a / b;
    }
    const uint32_t divided = profile_clock() - from;
    from = profile_clock();
    for (int i = 0; i < ROUNDS; i++) {
        sink = sqrtf(a);
    }
    const uint32_t rooted = profile_clock() - from;
    from = profile_clock();
    for (int i = 0; i < ROUNDS; i++) {
        sink = expf(-a / (b * 100.0f));
    }
    const uint32_t raised = profile_clock() - from;
    from = profile_clock();
    for (int i = 0; i < ROUNDS; i++) {
        sink = fmaxf(a, b);
    }
    const uint32_t larger = profile_clock() - from;
    from = profile_clock();
    for (int i = 0; i < ROUNDS; i++) {
        whole = m / n;
    }
    const uint32_t whole_divided = profile_clock() - from;
    (void)sink;
    (void)whole;
    ESP_LOGI(TAG,
             "profile, arithmetic, cycles each (a float sum and its loop %u): float division "
             "%d, sqrtf %d, expf with its division %d, fmaxf %d, whole division %d",
             (unsigned)(loop / ROUNDS), (int)(divided - loop) / ROUNDS,
             (int)(rooted - loop) / ROUNDS, (int)(raised - loop) / ROUNDS,
             (int)(larger - loop) / ROUNDS, (int)(whole_divided - loop) / ROUNDS);
}

static void profile_log(profile_t *port, const eyes_status_t *face)
{
    eyes_profile_t engine;
    eyes_profile_take(&engine);
    const uint32_t mhz = (uint32_t)(esp_clk_cpu_freq() / 1000000);
    char sections[200];
    int used = 0;
    for (int s = 0; s < EYES_SECTION_COUNT && used < (int)sizeof(sections); s++) {
        const int tenths = profile_tenths(engine.ticks[s], engine.updates, mhz);
        used += snprintf(sections + used, sizeof(sections) - (size_t)used, "%s%s %d.%d",
                         s > 0 ? ", " : "", eyes_profile_name((eyes_section_t)s), tenths / 10,
                         tenths % 10);
    }
    const int commands = profile_tenths(port->commands, port->frames, mhz);
    const int update = profile_tenths(port->update, port->frames, mhz);
    const int layers = profile_tenths(port->layers, port->frames, mhz);
    const int planning = profile_tenths(port->planning, port->frames, mhz);
    ESP_LOGI(TAG,
             "profile, us a frame over %u at %u MHz: commands %d.%d, update %d.%d (%s), layers "
             "%d.%d, planning %d.%d; state %d, asleep %d, drowsy %d",
             (unsigned)port->frames, (unsigned)mhz, commands / 10, commands % 10, update / 10,
             update % 10, sections, layers / 10, layers % 10, planning / 10, planning % 10,
             (int)face->state, (int)face->asleep, (int)face->drowsy);
    /* Preparing and drawing the eyes, part by part (raster.c). */
    used = 0;
    for (int part = 0; part < EYES_DRAWN_COUNT && used < (int)sizeof(sections); part++) {
        const int tenths = profile_tenths(engine.drawn[part], port->frames, mhz);
        used += snprintf(sections + used, sizeof(sections) - (size_t)used, "%s%s %d.%d",
                         part > 0 ? ", " : "", eyes_profile_drawn_name((eyes_drawn_t)part),
                         tenths / 10, tenths % 10);
    }
    ESP_LOGI(TAG, "profile, drawn, us a frame: %s; %u eyes prepared", sections,
             (unsigned)engine.eyes_prepared);
    memset(port, 0, sizeof(*port));
}
#endif

#if !defined(CONFIG_FREERTOS_RUN_TIME_STATS_USING_ESP_TIMER)
#error "the cadence reads the run-time counters as esp_timer microseconds"
#endif
/* The drawing task is woken on a tick, so a frame comes up to a tick off its time: the slack of
 * a whole step (cadence_step_us) must hold one, or the face would work its steps out anew at
 * every frame. */
_Static_assert((int64_t)DISPLAY_CADENCE_STEP_SLACK_US * configTICK_RATE_HZ >= 1000000,
               "DISPLAY_CADENCE_STEP_SLACK_US holds one tick of the scheduler");
_Static_assert(COMPANION_BRIGHTNESS_CEILING_PERCENT >= DISPLAY_BRIGHTNESS_LEVEL_MIN_PERCENT,
               "the person's ceiling is no lower than the least the light bar goes down to");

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
static bool s_greets; /* this start shows its picture before the face (display_out_start) */
static eyes_sprites_t *s_sprites;
static esp_lcd_panel_handle_t s_panel;
static uint16_t s_palette[FRAME_PLAN_PALETTE_SIZE];
static layer_colour_t s_colour;
static uint8_t *s_coverage;   /* one band of coverage */
static uint16_t *s_pixels[2]; /* two bands of panel pixels, sent in turn */
static int s_buffer;          /* which of the two the next band goes into */
static int s_band_pixels;     /* pixels one transfer holds */
static bool s_in_flight;      /* a transfer has been queued and not yet seen finished */

/* The panel's scan, followed from its tearing signal. */
static scan_clock_t s_scan;
static esp_timer_handle_t s_gate_timer; /* wakes the task at the instant a frame may go */
static SemaphoreHandle_t s_gate;
/* The frame being sent, against the scan: how many scans had drawn its first band's first row as
 * it went, and whether a later band found another count (the scan crossed what was sent). */
static struct {
    bool judged;  /* the scan is followed: the bands are counted */
    bool counted; /* a first band went */
    bool crossed;
    int32_t passes;
} s_frame_scan;

/* Where this frame's time went, and in how many transfers. */
static struct {
    uint32_t moved_us;
    uint32_t prepared_us;
    uint32_t drawn_us;
    uint32_t converted_us;
    uint32_t handed_us;
    uint32_t waited_us;
    uint32_t gated_us; /* waiting for the scan to leave its rows: not the frame's own time */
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
static bool s_network_weak;       /* and while it is red, it blinks */
static atomic_bool s_rate_held;   /* the slow rate is held (display_out_hold_slow_rate) */
static atomic_bool s_rate_rests;  /* ... and held while the eyes sleep (display_out_rest_slowly) */
static char s_notice_text[LAYER_NOTICE_MAX_BYTES]; /* the line asked for */
static bool s_notice_asked;       /* and not taken yet */
static char s_clock_note[LAYER_CLOCK_NOTE_BYTES]; /* the line under the clock asked for */
static bool s_clock_note_asked;   /* and not taken yet */
static char s_wall_hour[LAYER_CLOCK_TEXT_BYTES]; /* the hour of the day asked for, its date */
static char s_wall_date[LAYER_CLOCK_DATE_BYTES];
static bool s_wall_asked;         /* and not taken yet */
static layer_card_row_t s_card_rows[LAYER_CARD_MAX_ROWS]; /* the card asked for */
static int s_card_count;
static layer_card_bar_t s_card_bars[LAYER_CARD_MAX_BARS];
static int s_card_bar_count;
static int s_card_light_bar = -1; /* the bar of the card the panel's light follows; -1: none */
static bool s_card_asked;         /* and not taken yet */
static bool s_card_next_asked;    /* the card asked to go on, and not taken yet */
static bool s_card_shown;         /* the card is in place of the face */
static int s_bar_set[LAYER_CARD_MAX_BARS];   /* the values set on the card's bars */
static bool s_bar_ready[LAYER_CARD_MAX_BARS]; /* and not taken yet */
static int s_light_given;         /* the person's level of light, as the device kept it */
static bool s_light_told;         /* and not taken yet */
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
    if (s_frame_scan.judged) {
        const int32_t passes = scan_clock_passes(&s_scan, band->y, from_us);
        s_frame_scan.crossed =
            s_frame_scan.crossed || (s_frame_scan.counted && passes != s_frame_scan.passes);
        s_frame_scan.passes = s_frame_scan.counted ? s_frame_scan.passes : passes;
        s_frame_scan.counted = true;
    }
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
    for (int y = 0; y < height;) {
        const int lines = frame_plan_band_lines(width, height - y, s_band_pixels);
        const eyes_rect_t band = {0, (int16_t)y, (int16_t)width, (int16_t)lines};
        send_band(&band, s_pixels[0], &errors);
        y += lines;
    }
    if (!wait_transfer()) {
        errors++;
    }
    return errors == 0 ? ESP_OK : ESP_FAIL;
}

/* The pictures a start may show (layer_splash.h), baked by tools/splash/bake.ps1 and carried in
 * the binary as they are (CMakeLists.txt): square, two bytes a pixel as the panel reads them. */
extern const uint8_t splash_466_start[] asm("_binary_splash_466_rgb565_start");
extern const uint8_t splash_466_end[] asm("_binary_splash_466_rgb565_end");
extern const uint8_t splash_368_start[] asm("_binary_splash_368_rgb565_start");
extern const uint8_t splash_368_end[] asm("_binary_splash_368_rgb565_end");

/* A carried picture of `side` pixels a side; none (no pixels) when its file is not that size. */
static layer_splash_picture_t carried_picture(const uint8_t *start, const uint8_t *end, int side)
{
    const bool whole = (size_t)(end - start) == 2u * (size_t)side * (size_t)side;
    return (layer_splash_picture_t){whole ? start : NULL, (int16_t)side, (int16_t)side};
}

/* The picture of a start on the dark panel, whole; false when the panel refused a band of it. */
static bool draw_the_picture(const layer_splash_t *splash)
{
    uint32_t errors = 0;
    for (int y = 0; y < s_screen_h;) {
        const int lines = frame_plan_band_lines(s_screen_w, s_screen_h - y, s_band_pixels);
        const eyes_rect_t band = {0, (int16_t)y, (int16_t)s_screen_w, (int16_t)lines};
        uint16_t *pixels = s_pixels[s_buffer];
        layer_splash_draw(splash, &band, pixels, band.w);
        send_band(&band, pixels, &errors);
        s_buffer ^= 1;
        y += lines;
    }
    return wait_transfer() && errors == 0;
}

/* Hand the scan's clock the edges of the panel's tearing signal seen since the last frame. */
static void follow_scan(void)
{
    board_display_sync_edge_t edges[BOARD_SYNC_EDGES_KEPT];
    const int count = board_display_sync_take(edges, BOARD_SYNC_EDGES_KEPT);
    for (int i = 0; i < count; i++) {
        scan_clock_edge(&s_scan, edges[i].at_us, edges[i].high);
    }
}

static void on_gate(void *arg)
{
    (void)arg;
    xSemaphoreGive(s_gate);
}

/* Sleep to an instant, to a few tens of microseconds: a timer wakes the task (a delay counted in
 * ticks would be a millisecond off, when a row of the panel lasts 36 µs). A wait that cannot be
 * made is not: the frame goes at once, as it would without the scan. */
static void wait_until(int64_t at_us)
{
    const int64_t left_us = at_us - esp_timer_get_time();
    if (left_us < DISPLAY_SCAN_WAIT_MIN_US) {
        return;
    }
    xSemaphoreTake(s_gate, 0); /* a wake-up left by a wait that had given up */
    if (esp_timer_start_once(s_gate_timer, (uint64_t)left_us) != ESP_OK) {
        return;
    }
    if (xSemaphoreTake(s_gate, pdMS_TO_TICKS(left_us / 1000 + 2)) != pdTRUE) {
        esp_timer_stop(s_gate_timer);
    }
}

/* How bright the panel is, as the person has it: what the device kept of it, when it is told;
 * then what the card's light bar is moved to, at once, frame by frame while a finger moves it
 * (its value is taken and kept once the finger lifts, like any bar's). */
static void follow_the_light(bool told, int level, int bar)
{
    if (told) {
        brightness_config_set_level(&s_brightness, level);
    }
    int moving = 0;
    if (layer_card_bar_moving(&s_card, bar, &moving)) {
        brightness_config_set_level(&s_brightness, moving);
    }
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
    const bool network_weak = s_network_weak;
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
    char wall_hour[LAYER_CLOCK_TEXT_BYTES];
    char wall_date[LAYER_CLOCK_DATE_BYTES];
    const bool wall_asked = s_wall_asked;
    if (wall_asked) {
        memcpy(wall_hour, s_wall_hour, sizeof(wall_hour));
        memcpy(wall_date, s_wall_date, sizeof(wall_date));
        s_wall_asked = false;
    }
    layer_card_row_t card[LAYER_CARD_MAX_ROWS];
    layer_card_bar_t bars[LAYER_CARD_MAX_BARS];
    const bool card_asked = s_card_asked;
    const int card_count = s_card_count;
    const int bar_count = s_card_bar_count;
    if (card_asked) {
        memcpy(card, s_card_rows, sizeof(card));
        memcpy(bars, s_card_bars, sizeof(bars));
        s_card_asked = false;
    }
    const bool card_next_asked = s_card_next_asked;
    s_card_next_asked = false;
    const int light_bar = s_card_light_bar;
    const bool light_told = s_light_told;
    const int light = s_light_given;
    s_light_told = false;
    taskEXIT_CRITICAL(&s_shared_lock);
    if (card_asked) {
        layer_card_show(&s_card, card, card_count, bars, bar_count);
    }
    if (card_next_asked) {
        layer_card_next(&s_card);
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
    follow_the_light(light_told, light, light_bar);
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
    layer_dot_blink(&s_dot, network_weak);
    layer_clock_set(&s_clock, listening);
    if (clock_note_asked) {
        layer_clock_set_note(&s_clock, clock_note);
    }
    if (wall_asked) {
        layer_clock_set_wall(&s_clock, wall_hour, wall_date);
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

/* Whether the panel was asked to go dark for good: a restart, or the device turning off. */
static bool going_dark(void)
{
    taskENTER_CRITICAL(&s_shared_lock);
    const bool asked = s_fading_out;
    taskEXIT_CRITICAL(&s_shared_lock);
    return asked;
}

/*
 * The picture of a start, before the face (layer_splash.h): drawn on the dark panel, lit through
 * its fade in, its stay and its fade out, then wiped, so that the face's first frame finds the
 * panel black and dark as at any start. The drawing task's own, before its first frame. The
 * other tasks go on meanwhile (the network is joined as the picture shows), and what they say is
 * taken as at any frame, their queue being short: the person's level of light is among it, and
 * the face meets the rest at its first frame. Asked to go dark for good, it stops there.
 */
static NOINLINE_ATTR void show_the_picture(void)
{
    const layer_splash_picture_t pictures[] = {
        carried_picture(splash_466_start, splash_466_end, 466),
        carried_picture(splash_368_start, splash_368_end, 368),
    };
    const layer_splash_picture_t *picture = layer_splash_pick(
        pictures, sizeof(pictures) / sizeof(pictures[0]), s_screen_w, s_screen_h);
    if (picture == NULL) {
        ESP_LOGW(TAG, "splash: no picture for a screen of %d x %d", s_screen_w, s_screen_h);
        return;
    }
    layer_splash_config_t config;
    layer_splash_config_default(&config);
    layer_splash_t splash;
    layer_splash_init(&splash, &config, picture, s_screen_w, s_screen_h, board_display_round());
    const bool drawn = draw_the_picture(&splash);
    const brightness_moment_t at_rest = {.lit = true};
    int level = 0;
    int light = 0;
    int elapsed_ms = 0;
    const int64_t from_us = esp_timer_get_time();
    while (drawn && !layer_splash_over(&splash, elapsed_ms) && !going_dark()) {
        apply_commands();
        level = brightness_wanted(&s_brightness, &at_rest); /* as bright as a face at rest */
        const int wanted = level * layer_splash_light(&splash, elapsed_ms) / 100;
        if (wanted != light) {
            light = wanted;
            board_display_set_brightness((uint8_t)light);
        }
        esp_task_wdt_reset();
        vTaskDelay(pdMS_TO_TICKS(SPLASH_STEP_MS));
        elapsed_ms = (int)((esp_timer_get_time() - from_us) / 1000);
    }
    board_display_set_brightness(0);
    if (clear_panel(s_screen_w, s_screen_h) == ESP_OK && drawn) {
        ESP_LOGI(TAG, "splash: %d x %d at %d %% for %d ms", picture->width, picture->height, level,
                 elapsed_ms);
    } else {
        ESP_LOGW(TAG, "splash: the panel refused a band, shown for %d ms", elapsed_ms);
    }
}

/* The scene the face plays, said when it changes, for whoever wonders what it shows: at rest only
 * (in a conversation the log says the states), and whether something called for it. */
static void say_scene(const eyes_status_t *face)
{
    static int s_scene_said = EYES_SCENE_NONE;
    const bool answers = face->reaction_scene != EYES_SCENE_NONE;
    const int scene = face->state != EYES_IDLE ? EYES_SCENE_NONE
                      : answers                ? face->reaction_scene
                                               : face->rest_scene;
    if (scene == s_scene_said) {
        return;
    }
    s_scene_said = scene;
    if (scene != EYES_SCENE_NONE) {
        ESP_LOGI(TAG, "scene: %s%s", eyes_scene_name(scene), answers ? " (an answer)" : "");
    }
}

static void render_task(void *arg)
{
    (void)arg;
    esp_task_wdt_add(NULL);
    if (s_greets) {
        show_the_picture();
    }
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
    /* The frames by the panel's scan, once it is followed. */
    const uint32_t full_period_us = 1000000u / (uint32_t)cadence_cfg.full_rate_hz;
    bool scan_timed = false;   /* the frame to come is timed by the scan ... */
    int64_t scan_gate_us = 0;  /* ... to be ready at this instant: the scan leaves its rows */
    int scan_bottom = s_screen_h / 2; /* the last row of the last frame that sent the face:
                                         where the next one is expected to end */
    int32_t scan_went = SCAN_CLOCK_NO_FRAME; /* the redraw the last frame sent went for
                                                (scan_clock_passes) */
    uint32_t scan_lead_us = 0; /* what comes before a frame's sending, at its longest of late */
    uint32_t send_us_per_1024_px = DISPLAY_SCAN_SEND_US_PER_1024_PX;
    bool scan_said = false;    /* whether the scan is followed has been said ... */
    bool scan_was_known = false; /* ... and what was said */
#if EYES_PROFILE_SECTIONS
    profile_t profile = {0};
    eyes_profile_set_clock(profile_clock);
    profile_arithmetic();
#endif
    core_time_t window = core_time_now();
    const int64_t started_us = esp_timer_get_time();
    int64_t schedule_us = started_us;
    int64_t last_us = schedule_us;
    for (;;) {
        /* Sleep to the next frame time, at the rate the core has room for: by the panel's scan
         * when it is followed (what comes before the frame's sending is then done as the scan
         * leaves its rows), by the clock otherwise; a task that fell far behind starts a new
         * schedule. */
        const uint32_t clock_period_us = cadence_period_us(&cadence);
        const bool slow = cadence_slowed(&cadence);
        const bool tight = cadence.tight;
        schedule_us = scan_timed
                          ? scan_gate_us - (int64_t)(scan_lead_us + DISPLAY_SCAN_LEAD_MARGIN_US)
                          : schedule_us + clock_period_us;
        const int64_t wait_us = schedule_us - esp_timer_get_time();
        if (wait_us < -(int64_t)RESYNC_AFTER_FRAMES * clock_period_us) {
            schedule_us = esp_timer_get_time();
        } else if (wait_us > 0) {
            vTaskDelay(pdMS_TO_TICKS((wait_us + 999) / 1000));
        }

        const int64_t start_us = esp_timer_get_time();
        memset(&s_spent, 0, sizeof(s_spent));
        /* Where the panel's scan is. Timed by it, a frame lasts whole redraws of the panel: one
         * at the full rate, as many as the slow rate takes. */
        follow_scan();
        const bool scan_known = scan_clock_locked(&s_scan, start_us);
        const bool timed = DISPLAY_SCAN_GATE && scan_known;
        const uint32_t scan_us = scan_clock_period_us(&s_scan);
        const uint32_t redraws = (clock_period_us + full_period_us / 2u) / full_period_us;
        const uint32_t period_us = timed ? redraws * scan_us : clock_period_us;
        if (scan_known != scan_was_known || !scan_said) {
            if (scan_known) {
                ESP_LOGI(TAG, "panel scan followed: a redraw every %u us, %u us between two scans",
                         (unsigned)scan_us, (unsigned)scan_clock_blank_us(&s_scan));
                scan_said = true;
            } else if (scan_was_known) {
                ESP_LOGW(TAG, "panel scan no longer followed: frames go as they are ready");
            } else if (start_us - started_us > (int64_t)DISPLAY_SCAN_ABSENT_AFTER_MS * 1000) {
                ESP_LOGW(TAG, "no tearing signal from the panel: frames go as they are ready");
                scan_said = true;
            }
            scan_was_known = scan_known;
        }
#if EYES_PROFILE_SECTIONS
        const uint32_t profile_0 = profile_clock();
#endif
        apply_commands();
#if EYES_PROFILE_SECTIONS
        const uint32_t profile_1 = profile_clock();
#endif
        /* A whole step for a frame on its time: the face keeps what it worked out for it. */
        eyes_update(&s_eyes,
                    cadence_step_us(&cadence, (uint32_t)(start_us - last_us), period_us));
#if EYES_PROFILE_SECTIONS
        const uint32_t profile_2 = profile_clock();
#endif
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
#if EYES_PROFILE_SECTIONS
        const uint32_t profile_3 = profile_clock();
#endif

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
#if EYES_PROFILE_SECTIONS
        profile.commands += profile_1 - profile_0;
        profile.update += profile_2 - profile_1;
        profile.layers += profile_3 - profile_2;
        profile.planning += profile_clock() - profile_3;
        profile.frames++;
#endif
        if (planned.face_sent) {
            const int64_t from_us = esp_timer_get_time();
            eyes_prepare(&s_eyes);
            spend(&s_spent.prepared_us, from_us);
        }
        /* The rectangles go in the order the scan meets them, once it has left the lowest of
         * their rows: each is then started before the scan is back at it, and all show at the
         * same redraw. */
        const frame_plan_span_t span = frame_plan_order(rects, planned.count);
        memset(&s_frame_scan, 0, sizeof(s_frame_scan));
        s_frame_scan.judged = scan_known && planned.count > 0;
        const int64_t ready_us = esp_timer_get_time();
        const uint32_t before_us = (uint32_t)(ready_us - start_us);
        scan_lead_us = before_us > scan_lead_us
                           ? before_us
                           : scan_lead_us - scan_lead_us / DISPLAY_SCAN_LEAD_EASES;
        if (timed && planned.count > 0) {
            const uint32_t send_us =
                (uint32_t)(((uint64_t)span.pixels * send_us_per_1024_px) >> 10) +
                DISPLAY_SCAN_SEND_MARGIN_US;
            const int64_t gate_us = scan_clock_gate_us(&s_scan, ready_us, span.top, span.bottom,
                                                       send_us, scan_went);
            wait_until(gate_us);
            s_spent.gated_us = (uint32_t)(esp_timer_get_time() - ready_us);
            scan_went = scan_clock_passes(&s_scan, span.bottom, gate_us);
            if (planned.face_sent) {
                /* When the scan left the face's rows (the gate itself for a frame that waited
                 * for it): what the next frame is timed from. Read from the gate, not from the
                 * time it is: a frame that goes a hair before or after its gate is still that
                 * redraw's. A frame of the other layers alone (the dot that breathes, high on
                 * the screen) goes by its own rows and leaves the rhythm to the face. */
                scan_gate_us = scan_clock_left_us(&s_scan, span.bottom, gate_us);
                scan_bottom = span.bottom;
            }
        }
        const int64_t sending_us = esp_timer_get_time();
        uint32_t bytes = 0;
        uint32_t errors = 0;
        for (int i = 0; i < planned.count; i++) {
            bytes += send_rect(&rects[i], hide_face, &errors);
        }
        if (span.pixels >= s_band_pixels) {
            /* What a pixel takes to draw and send, of late: a frame of a band at least, where
             * the time is the pixels' and not the transfer's own. */
            const uint32_t took_us = (uint32_t)(esp_timer_get_time() - sending_us);
            const int32_t per_1024_px =
                (int32_t)(((uint64_t)took_us << 10) / (uint32_t)span.pixels);
            send_us_per_1024_px =
                (uint32_t)((int32_t)send_us_per_1024_px +
                           (per_1024_px - (int32_t)send_us_per_1024_px) / 8);
        }
        layer_card_presented(&s_card);
        layer_notice_presented(&s_notice);
        layer_clock_presented(&s_clock);
        layer_dot_presented(&s_dot);
        /* The last band goes on its way while the task sleeps: the next frame writes into the
         * other buffer first, and waits for this transfer only before sending. The wait for the
         * scan is not the frame's own time: the task slept. */
        const uint32_t frame_us = (uint32_t)(esp_timer_get_time() - start_us) - s_spent.gated_us;
        const bool unseen = brightness == 0; /* what this frame sent, the dark panel hid */
        eyes_status_t face;
        eyes_get_status(&s_eyes, &face);
        say_scene(&face);
        eyes_mood_t felt;
        eyes_get_mood(&s_eyes, &felt);
#if EYES_PROFILE_SECTIONS
        if (profile.frames >= DISPLAY_PROFILE_EVERY_FRAMES) {
            profile_log(&profile, &face);
        }
#endif

        /* The panel is lit only once the first frame is on it, and it fades: to the level of
         * the moment (listening, at rest, asleep), through dark for the status card, to dark
         * for good before a restart. */
        lit = lit || bytes > 0;
        const bool fading_out = going_dark();
        brightness_moment_t moment = {
            .lit = lit,
            .fading_out = fading_out,
            .want_dark = layer_card_wants_dark(&s_card),
            .listening = layer_dot_look(&s_dot)->listening,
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
        s_stats.scan_period_us = scan_known ? scan_us : 0u;
        s_stats.scan_blank_us = scan_clock_blank_us(&s_scan);
        s_stats.scan_frames += s_frame_scan.counted ? 1 : 0;
        s_stats.scan_crossed += s_frame_scan.crossed ? 1 : 0;
        s_stats.scan_waited_us += s_spent.gated_us;
        s_face = face;
        s_mood = felt;
        s_mood_known = true;
        s_dark = fading_out && brightness == 0;
        s_card_shown = layer_card_hides_face(&s_card);
        for (int b = 0; b < LAYER_CARD_MAX_BARS; b++) {
            int value = 0;
            if (layer_card_take_bar(&s_card, b, &value)) {
                s_bar_set[b] = value;
                s_bar_ready[b] = true;
            }
        }
        taskEXIT_CRITICAL(&s_shared_lock);

        /* How busy the core was over the last window sets the rate of the next frames. */
        if (esp_timer_get_time() - window.at_us >= (int64_t)DISPLAY_CADENCE_WINDOW_MS * 1000) {
            const core_time_t now = core_time_now();
            const float span_us = (float)(now.at_us - window.at_us);
            const float idle = (float)(now.idle_us - window.idle_us) / span_us;
            const float drawing = (float)(now.drawing_us - window.drawing_us) / span_us;
            const bool was_slowed = cadence_slowed(&cadence);
            cadence_update(&cadence, (uint32_t)((now.at_us - window.at_us) / 1000), idle, drawing);
            if (cadence_slowed(&cadence) != was_slowed) {
                /* Said at each change, with what the core had left and what the face was doing
                 * (an eyes_state_t, a scene of eyes.h): which moment costs the face its rate. */
                ESP_LOGI(TAG, "rate to %d Hz: the core %d %% idle, the drawing %d %%, state %d, "
                              "reaction %d",
                         cadence_slowed(&cadence) ? cadence_cfg.slow_rate_hz
                                                  : cadence_cfg.full_rate_hz,
                         (int)(idle * 100.0f + 0.5f), (int)(drawing * 100.0f + 0.5f),
                         (int)face.state, face.reaction_scene);
            }
            window = now;
        }
        /* The slow rate held for a moment that needs the core (display_out_hold_slow_rate) or
         * while the eyes sleep with no card over them (display_out_rest_slowly), or let go: from
         * the next frame. */
        const bool held = atomic_load(&s_rate_held) ||
                          (atomic_load(&s_rate_rests) && face.asleep && !hide_face);
        if (held != cadence.held) {
            const bool was_slowed = cadence_slowed(&cadence);
            cadence_hold(&cadence, held);
            ESP_LOGI(TAG, "rate %s%s", held ? "held at the slow one" : "let go",
                     cadence_slowed(&cadence) != was_slowed
                         ? (held ? "" : ": back to the full one")
                         : (held ? " (slow already)" : ": the core keeps it slow"));
        }
        /* When the next frame's rows will be left by the scan: a frame's worth of redraws after
         * this one's, at the rate just decided. A frame that sent no face keeps the rhythm of
         * the last that did; a first one, or one that fell far behind, takes it from the scan
         * as it is now. */
        const int64_t ended_us = esp_timer_get_time();
        scan_timed = DISPLAY_SCAN_GATE && scan_clock_locked(&s_scan, ended_us);
        if (scan_timed) {
            const int64_t next_redraws =
                (cadence_period_us(&cadence) + full_period_us / 2u) / full_period_us;
            if (!timed || scan_gate_us < ended_us - (int64_t)RESYNC_AFTER_FRAMES * scan_us) {
                scan_gate_us = scan_clock_left_us(&s_scan, scan_bottom, ended_us);
            }
            scan_gate_us = scan_clock_leaves_us(
                &s_scan, scan_bottom, scan_gate_us + next_redraws * scan_us - scan_us / 2u);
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
    if (s_gate_timer != NULL) {
        esp_timer_delete(s_gate_timer);
        s_gate_timer = NULL;
    }
    if (s_gate != NULL) {
        vSemaphoreDelete(s_gate);
        s_gate = NULL;
    }
    if (s_commands != NULL) {
        vQueueDelete(s_commands);
        s_commands = NULL;
    }
}

esp_err_t display_out_start(bool greet)
{
    s_greets = greet;
    const esp_lcd_panel_io_handle_t io = board_panel_io();
    s_panel = board_panel();
    const int width = board_display_width();
    const int height = board_display_height();
    if (s_task != NULL || s_panel == NULL || io == NULL || width > EYES_MAX_BAND_WIDTH) {
        return ESP_ERR_INVALID_STATE;
    }
    s_band_pixels = DISPLAY_BAND_PIXELS;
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
    s_gate = xSemaphoreCreateBinary();
    const esp_timer_create_args_t gate_timer = {.callback = on_gate, .name = "frame gate"};
    if (s_coverage == NULL || s_pixels[0] == NULL || s_pixels[1] == NULL || s_sprites == NULL ||
        s_transfer_done == NULL || s_commands == NULL || s_gate == NULL ||
        esp_timer_create(&gate_timer, &s_gate_timer) != ESP_OK) {
        release_all();
        return ESP_ERR_NO_MEM;
    }
    scan_clock_config_t scan_config;
    scan_clock_config_default(&scan_config);
    scan_clock_init(&s_scan, &scan_config, height);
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
    layer_dot_config_t dot_config;
    layer_dot_config_default(&dot_config);
    layer_notice_config_t notice_config;
    layer_notice_config_default(&notice_config);
    layer_card_config_t card_config;
    layer_card_config_default(&card_config);
    /* A round screen (the 1.75C's) has no corner for the dot, and its edge is an arc. */
    screen_layout_for(board_display_round(), &config, &dot_config, &notice_config, &card_config);
    config.sprites = s_sprites;
#if EYES_PROFILE_SECTIONS
    /* A measurement build plays the same face at every start: two builds are compared on it. */
    eyes_init(&s_eyes, &config, 20261222u);
#else
    eyes_init(&s_eyes, &config, esp_random());
#endif
    layer_dot_init(&s_dot, &dot_config, width, height, DISPLAY_GAMMA);
    layer_clock_config_t clock_config;
    layer_clock_config_default(&clock_config);
    layer_clock_init(&s_clock, &clock_config, &text_font_small, width, height);
    layer_notice_init(&s_notice, &notice_config, &text_font, width, height);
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

void display_out_set_turning(float turn_dps, float spin_dps)
{
    taskENTER_CRITICAL(&s_shared_lock);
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

void display_out_set_network_weak(bool weak)
{
    taskENTER_CRITICAL(&s_shared_lock);
    s_network_weak = weak;
    taskEXIT_CRITICAL(&s_shared_lock);
}

void display_out_hold_slow_rate(bool held)
{
    atomic_store(&s_rate_held, held);
}

void display_out_rest_slowly(bool allowed)
{
    atomic_store(&s_rate_rests, allowed);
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

void display_out_set_wall(const char *hour_utf8, const char *date_utf8)
{
    hour_utf8 = hour_utf8 != NULL ? hour_utf8 : "";
    date_utf8 = date_utf8 != NULL ? date_utf8 : "";
    taskENTER_CRITICAL(&s_shared_lock);
    /* Unchanged: nothing asked (the app tells it when it likes, a new minute or not). */
    if (strncmp(s_wall_hour, hour_utf8, sizeof(s_wall_hour)) != 0 ||
        strncmp(s_wall_date, date_utf8, sizeof(s_wall_date)) != 0) {
        strlcpy(s_wall_hour, hour_utf8, sizeof(s_wall_hour));
        strlcpy(s_wall_date, date_utf8, sizeof(s_wall_date));
        s_wall_asked = true;
    }
    taskEXIT_CRITICAL(&s_shared_lock);
}

void display_out_show_card(const layer_card_row_t *rows, int count, const layer_card_bar_t *bars,
                           int bar_count, int light_bar)
{
    if (rows == NULL || count <= 0) {
        return;
    }
    count = count < LAYER_CARD_MAX_ROWS ? count : LAYER_CARD_MAX_ROWS;
    bar_count = bars == NULL || bar_count < 0 ? 0
                : bar_count > LAYER_CARD_MAX_BARS ? LAYER_CARD_MAX_BARS
                                                  : bar_count;
    taskENTER_CRITICAL(&s_shared_lock);
    memcpy(s_card_rows, rows, (size_t)count * sizeof(rows[0]));
    s_card_count = count;
    if (bar_count > 0) {
        memcpy(s_card_bars, bars, (size_t)bar_count * sizeof(bars[0]));
    }
    s_card_bar_count = bar_count;
    s_card_light_bar = light_bar >= 0 && light_bar < bar_count ? light_bar : -1;
    s_card_asked = true;
    taskEXIT_CRITICAL(&s_shared_lock);
}

void display_out_set_light(int level_percent)
{
    taskENTER_CRITICAL(&s_shared_lock);
    s_light_given = level_percent;
    s_light_told = true;
    taskEXIT_CRITICAL(&s_shared_lock);
}

void display_out_next_card(void)
{
    taskENTER_CRITICAL(&s_shared_lock);
    s_card_next_asked = true;
    taskEXIT_CRITICAL(&s_shared_lock);
}

bool display_out_card_shown(void)
{
    taskENTER_CRITICAL(&s_shared_lock);
    const bool shown = s_card_shown;
    taskEXIT_CRITICAL(&s_shared_lock);
    return shown;
}

bool display_out_take_bar(int index, int *value)
{
    if (index < 0 || index >= LAYER_CARD_MAX_BARS) {
        return false;
    }
    taskENTER_CRITICAL(&s_shared_lock);
    const bool ready = s_bar_ready[index];
    if (ready) {
        *value = s_bar_set[index];
        s_bar_ready[index] = false;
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

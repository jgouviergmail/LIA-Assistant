/*
 * display_out - the task that owns the face and the panel.
 *
 * One task draws: it advances the eyes, asks them what changed and sends only that. Every other
 * task talks to it through the functions below, which never block and never touch the face
 * themselves.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "display_out/layer_card.h"
#include "esp_err.h"
#include "eyes/eyes.h"

#ifdef __cplusplus
extern "C" {
#endif

/** How long a frame took, from waking to its last band handed to the link (which sends it while
 *  the task sleeps): the bins of the histogram. */
typedef enum {
    DISPLAY_OUT_UNDER_1_MS = 0,
    DISPLAY_OUT_UNDER_2_MS,
    DISPLAY_OUT_UNDER_4_MS,
    DISPLAY_OUT_UNDER_8_MS,
    DISPLAY_OUT_ON_TIME, /* longer, but within its frame period */
    DISPLAY_OUT_LATE,    /* longer than a frame period */
    DISPLAY_OUT_TIME_BINS,
} display_out_time_bin_t;

/** Figures since the last call to display_out_take_stats(). */
typedef struct {
    uint32_t frames;                           /**< Frames played. */
    uint32_t frames_sent;                      /**< Of which something was sent to the panel. */
    uint32_t frames_held;                      /**< Of which the face's change waited: too small
                                                    to see yet (present.h). */
    uint32_t tight_frames;                     /**< Frames where larger changes waited: the core
                                                    was short of time (cadence.h). */
    uint32_t outlines;                         /**< Eyes worked out: two for a frame that sends
                                                    both. */
    uint32_t transfers;                        /**< Bands handed to the panel's link. */
    uint32_t time_bins[DISPLAY_OUT_TIME_BINS]; /**< Frames by how long they took. */
    uint32_t late_unseen;                      /**< Of the late ones, those sent to a dark panel
                                                    (the status card coming or going redraws
                                                    the whole screen then): nobody saw them. */
    uint32_t slow_frames;                      /**< Frames drawn at the slow rate: the core was
                                                    short of time (cadence.h). */
    uint32_t rate_changes;                     /**< Changes of rate. */
    uint32_t longest_us;                       /**< The longest frame. */
    uint32_t total_us;                         /**< Time spent in all the frames together. */
    uint32_t moved_us;                         /**< Of which spent moving the eyes. */
    uint32_t prepared_us;                      /**< Of which spent working out their outlines. */
    uint32_t drawn_us;                         /**< Of which spent drawing them. */
    uint32_t converted_us;                     /**< Of which spent turning light into pixels. */
    uint32_t handed_us;                        /**< Of which spent handing bands to the panel's
                                                    link: its window commands, sent one by one. */
    uint32_t waited_us;                        /**< Of which spent waiting for the panel's link. */
    uint32_t bytes;                            /**< Bytes sent to the panel. */
    uint32_t dropped_commands;                 /**< States and events lost to a full queue. */
    uint32_t transfer_errors;                  /**< Transfers refused or never finished. */
    uint32_t stack_left;                       /**< Least stack the drawing task ever had left,
                                                    in bytes, since it started. */
} display_out_stats_t;

/**
 * @brief Allocate the buffers, clear the panel, start the face and the task that draws it.
 *
 * The board must be initialised. The panel is lit only once the first frame is on it.
 *
 * @return ESP_OK, ESP_ERR_INVALID_STATE without a display or when already started,
 *         ESP_ERR_NO_MEM when a buffer could not be allocated.
 */
esp_err_t display_out_start(void);

/** @brief Say what the companion is doing. Returns false when the queue was full. */
bool display_out_set_state(eyes_state_t state);

/** @brief Say what just happened. Returns false when the queue was full. */
bool display_out_post_event(const eyes_event_t *event);

/** @brief Play a scene now, as a reaction. Returns false when the queue was full. */
bool display_out_play_scene(eyes_scene_id_t scene);

/*
 * What is sensed comes from several tasks: each gives its own part, which replaces the previous
 * value of that part only. With a motion sensor on the board, the face takes nothing sensed
 * before the first posture: the posture it is found in is its upright.
 */

/** @brief Where the finger is, in screen pixels, or that none is on the screen. */
void display_out_set_finger(bool down, float x, float y);

/** @brief Which way things fall along the screen's axes, -1..1 (x: right side low; y: bottom
 *  low). */
void display_out_set_gravity(float x, float y);

/** @brief How the device turns, degrees a second (eyes.h, eyes_inputs_t: tip_dps, turn_dps,
 *  spin_dps): twirled, the eyes are flung outwards. */
void display_out_set_turning(float tip_dps, float turn_dps, float spin_dps);

/**
 * What the face hears: how loud the person and the assistant's voice are, 0..1 each. The drawing
 * task calls it at every frame, so that the face follows a voice frame by frame and not at a
 * task's own pace: it reads what is already measured, and never waits.
 */
typedef void (*display_out_levels_fn)(float *mic, float *voice);

/**
 * @brief Say where the face hears from; NULL, as before the first call: silence.
 *
 * @return The source it replaces, for a caller that takes the face's ears for a while and gives
 *         them back.
 */
display_out_levels_fn display_out_set_level_source(display_out_levels_fn source);

/**
 * @brief Say what time it is, as a local hour from 0 to 24: the face is not as lively at three
 * in the morning as at eleven. Any other value: the clock is not set, and the hour moves nothing.
 */
void display_out_set_hour(float hour);

/**
 * @brief Say how warm the face is to the person, -1 to 1 (eyes_set_bond; sys/bond.h computes
 * it): it knows them better with the days, and misses them when they stay away.
 */
void display_out_set_bond(float warmth);

/**
 * @brief Give the face a mood: the one a restart kept. Taken at the next frame; NULL changes
 * nothing.
 */
void display_out_set_mood(const eyes_mood_t *mood);

/**
 * @brief The face's mood on its last frame, for a restart to keep.
 * @return false, and *out untouched, before the first frame is drawn or while a mood given is
 *         not taken yet (nothing to keep: what was kept before must not be replaced by a mood
 *         nobody had).
 */
bool display_out_get_mood(eyes_mood_t *out);

/** @brief Whether the companion listens: the dot in the corner is green, red otherwise. */
void display_out_set_listening(bool listening);

/** @brief A short line under the listening clock (the person's meter, « 0,0450 € / 2,00 € »);
 *  "" for none. It moves and fades with the clock: nothing stays still on the panel. */
void display_out_set_clock_note(const char *utf8);

/**
 * @brief Show one short line under the eyes for a moment (UTF-8, cut if too long for the
 * screen). The latest one wins.
 */
void display_out_show_notice(const char *utf8);

/**
 * @brief Show the status card in place of the face for a few seconds (LAYER_CARD_MAX_ROWS rows
 * at most), with its volume bar when `volume` is given. Shown again while it is there, it stays
 * longer with its new rows.
 */
void display_out_show_card(const layer_card_row_t *rows, int count,
                           const layer_card_volume_t *volume);

/** @brief Whether the status card is in place of the face: a touch is then the card's. */
bool display_out_card_shown(void);

/** @brief The volume set on the card, once, after the finger that set it lifted. */
bool display_out_take_volume(int *volume);

/** @brief Fade the panel to dark while the face keeps moving, for good: before a restart. */
void display_out_fade_out(void);

/** @brief Whether the panel has faded to dark after display_out_fade_out(). */
bool display_out_is_dark(void);

/** @brief The figures gathered since the last call, which starts a new count. */
void display_out_take_stats(display_out_stats_t *out);

/** @brief What the face was doing on its last frame. */
void display_out_get_face(eyes_status_t *out);

#ifdef __cplusplus
}
#endif

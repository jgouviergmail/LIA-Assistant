/*
 * display_out - presenting: what a frame sends to the panel, and when the face's change goes.
 *
 * Drawing and sending the eyes is what a frame costs, and most frames move them by a fraction of
 * a pixel nobody could see. So a change of the face waits until it is worth sending: what is on
 * screen is never further than a threshold from the face of the moment, nor older than a bound
 * while a change waits. Fast motion goes out at every frame; slow motion goes out as often as it
 * can be seen to move. Short of time, the threshold rises (cadence.h) before the frame rate
 * falls.
 *
 * The other layers (the listening dot, the clock, a notice) go at the frame they change. One
 * drawn over an eye whose change waits takes the face's change with it: a band never shows two
 * faces at once, and what is on screen stays exactly a face the engine drew.
 *
 * The measure of a change is the face's own (eyes_pending_px). Portable C: it runs unchanged in
 * the host tests and in the simulator.
 */
#pragma once

#include <stdbool.h>

#include "display_out/layer_clock.h"
#include "display_out/layer_dot.h"
#include "display_out/layer_notice.h"
#include "eyes/eyes.h"

#ifdef __cplusplus
extern "C" {
#endif

/** The bands of the screen the other layers occupy: rows from its top, rows from its bottom. */
typedef struct {
    float top_px;
    float bottom_px;
} present_occupied_t;

/**
 * @brief What else is on the screen, for the face to keep out of (eyes_set_occupied()).
 *
 * The dot, the clock and a notice are drawn « the lighter wins »: an eye over one would erase
 * it, the listening dot first (what says that nothing is being listened to must always be
 * seen). Each counts, with a gap that holds an eye's soft edge: the dot wherever its walk takes
 * it, the clock and the line under it while they show, a notice while it shows; in the top band
 * when it stands in the upper half of the screen, in the bottom one otherwise.
 *
 * The one door of a display (the firmware's task, the simulator, the tests' panel). A layer
 * that is not there: NULL.
 */
present_occupied_t present_occupied(const layer_dot_t *dot, const layer_clock_t *clock,
                                    const layer_notice_t *notice, int screen_h);

typedef struct {
    float threshold_px;       /**< A change this large goes out at once. */
    float tight_threshold_px; /**< The same while the core is short of time. */
    float hold_max_ms;        /**< A smaller change waits no longer than this. */
} present_config_t;

typedef struct {
    present_config_t cfg;
    float waited_ms; /**< How long the change that waits has waited. */
} present_t;

/** @brief Fill a configuration with the values of config/constants.h. */
void present_config_default(present_config_t *cfg);

void present_init(present_t *present, const present_config_t *cfg);

/** What a frame sends. */
typedef struct {
    int count;      /**< Rectangles to send, none overlapping another. */
    bool face_sent; /**< The face's change is among them: its outlines will be needed. */
    bool face_held; /**< A change of the face waits for a later frame. */
} present_frame_t;

/**
 * @brief Plan a frame of a display: what it sends, and the face told what is on screen.
 *
 * The one door of a display (the firmware's task, the simulator, the tests' panel): the face is
 * told its frame is shown exactly when its change is sent, when it had none, or while it is
 * hidden, and never while a change waits. Told at any other time, the pixels of a change never
 * sent would stay on the panel. The caller renders and sends `out` after the call: drawing reads
 * the frame to draw, never the one on screen.
 *
 * @param eyes The face.
 * @param face_hidden Something stands in its place (the status card): nothing of it is sent, and
 *        its frame counts as shown (when it comes back, the caller redraws the whole screen).
 * @param layers The other layers' rectangles to redraw, `layer_count` of them; none: NULL.
 * @param dt_ms The time since the last frame; one that makes no sense holds nothing back.
 * @param tight The core is short of time: the tight threshold applies.
 * @param[out] out The rectangles to send; room for EYES_MAX_FRAME_RECTS + `layer_count`.
 */
present_frame_t present_frame(present_t *present, eyes_t *eyes, bool face_hidden,
                              const eyes_rect_t *layers, int layer_count, float dt_ms, bool tight,
                              eyes_rect_t *out);

/**
 * @brief The rule of present_frame() on rectangles alone, for its tests: which go, and whether
 * the face's change is among them.
 *
 * @param[in,out] rects In: the face's rectangles to redraw (`face_count` of them), then the
 *        other layers' (`layer_count`). Out: the rectangles to send, none overlapping another.
 * @param face_count The face's rectangles; none: what is on screen is the face of the moment.
 * @param layer_count The other layers' rectangles.
 * @param pending_px How far the screen is from the face of the moment (eyes_pending_px()).
 *        Rectangles with no measure of their change (zero, not a number) are not held back.
 * @param[out] face_current Whether, once this frame is sent, the screen shows the face of the
 *        moment.
 * @return How many rectangles to send.
 */
int present_plan(present_t *present, eyes_rect_t *rects, int face_count, int layer_count,
                 float pending_px, float dt_ms, bool tight, bool *face_current);

#ifdef __cplusplus
}
#endif

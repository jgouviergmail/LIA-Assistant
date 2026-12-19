/* display_out - presenting: what a frame sends, and when the face's change goes (present.h). */
#include "display_out/present.h"

#include <string.h>

#include "constants.h"
#include "display_out/frame_plan.h"

void present_config_default(present_config_t *cfg)
{
    *cfg = (present_config_t){
        .threshold_px = DISPLAY_PRESENT_THRESHOLD_PX,
        .tight_threshold_px = DISPLAY_PRESENT_TIGHT_THRESHOLD_PX,
        .hold_max_ms = (float)DISPLAY_PRESENT_HOLD_MAX_MS,
    };
}

void present_init(present_t *present, const present_config_t *cfg)
{
    *present = (present_t){.cfg = *cfg};
}

/* One layer's box, counted in the band of its half of the screen. */
static void occupy(present_occupied_t *bands, const eyes_rect_t *box, int screen_h)
{
    const float gap = (float)DISPLAY_KEEP_OUT_GAP_PX;
    if (2 * box->y + box->h < screen_h) {
        const float rows = (float)(box->y + box->h) + gap;
        bands->top_px = rows > bands->top_px ? rows : bands->top_px;
    } else {
        const float rows = (float)(screen_h - box->y) + gap;
        bands->bottom_px = rows > bands->bottom_px ? rows : bands->bottom_px;
    }
}

present_occupied_t present_occupied(const layer_dot_t *dot, const layer_clock_t *clock,
                                    const layer_notice_t *notice, int screen_h)
{
    present_occupied_t bands = {0.0f, 0.0f};
    eyes_rect_t box;
    if (dot != NULL && layer_dot_reach(dot, &box)) {
        occupy(&bands, &box, screen_h);
    }
    if (clock != NULL && layer_clock_look(clock)->shown) {
        occupy(&bands, &layer_clock_look(clock)->box, screen_h);
    }
    if (notice != NULL && layer_notice_box(notice, &box)) {
        occupy(&bands, &box, screen_h);
    }
    return bands;
}

/* Whether a change of the face goes at this frame; once it goes, the wait starts over. */
static bool due(present_t *present, float pending_px, float dt_ms, bool tight, bool forced)
{
    const float threshold_px =
        tight ? present->cfg.tight_threshold_px : present->cfg.threshold_px;
    /* A change is held back only on readings that say it may be: a measure above zero and under
     * the threshold, a time that counts. Each test is written so that a value that is not a
     * number answers « it goes ». */
    bool goes = forced || !(pending_px > 0.0f) || !(pending_px < threshold_px) || !(dt_ms > 0.0f);
    if (!goes) {
        present->waited_ms += dt_ms;
        goes = !(present->waited_ms < present->cfg.hold_max_ms);
    }
    if (goes) {
        present->waited_ms = 0.0f;
    }
    return goes;
}

int present_plan(present_t *present, eyes_rect_t *rects, int face_count, int layer_count,
                 float pending_px, float dt_ms, bool tight, bool *face_current)
{
    eyes_rect_t *layers = rects + face_count;
    layer_count = frame_plan_merge(layers, layer_count);
    if (face_count <= 0) {
        present->waited_ms = 0.0f;
        *face_current = true;
        return layer_count;
    }
    /* A layer is drawn with the face of the moment under it. Sent over an eye whose change
     * waits, it would show that eye anew in its own rectangle alone: the face goes with it. */
    const bool over = frame_plan_overlap_any(rects, face_count, layers, layer_count);
    *face_current = due(present, pending_px, dt_ms, tight, over);
    if (*face_current) {
        return frame_plan_merge(rects, face_count + layer_count);
    }
    memmove(rects, layers, (size_t)layer_count * sizeof(rects[0]));
    return layer_count;
}

present_frame_t present_frame(present_t *present, eyes_t *eyes, bool face_hidden,
                              const eyes_rect_t *layers, int layer_count, float dt_ms, bool tight,
                              eyes_rect_t *out)
{
    const int face_count = face_hidden ? 0 : eyes_dirty_rects(eyes, out);
    if (layer_count > 0) {
        memcpy(out + face_count, layers, (size_t)layer_count * sizeof(out[0]));
    }
    bool current = true;
    const int count =
        present_plan(present, out, face_count, layer_count,
                     face_count > 0 ? eyes_pending_px(eyes) : 0.0f, dt_ms, tight, &current);
    if (current) {
        eyes_presented(eyes);
    }
    return (present_frame_t){
        .count = count,
        .face_sent = current && face_count > 0,
        .face_held = !current,
    };
}

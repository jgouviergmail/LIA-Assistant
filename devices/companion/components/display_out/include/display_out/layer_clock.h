/*
 * display_out - the listening clock: how long the companion has been listening, beside the dot.
 *
 * While a session listens, a short count of minutes and seconds (« 2:07 », « 1:02:05 » past an
 * hour) stands at the dot's left, dim, in the small font, its figures in fixed places so that it
 * never shifts; it moves with the dot (which moves every minute: nothing marks the panel), and
 * comes and goes with a fade. Drawn into the face's coverage, white like the eyes. Portable C:
 * it runs unchanged in the host tests.
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "display_out/layer_dot.h"
#include "display_out/text.h"
#include "eyes/eyes_types.h"

#ifdef __cplusplus
extern "C" {
#endif

/** Room for the longest text, « 99:59:59 », and its terminator. */
#define LAYER_CLOCK_TEXT_BYTES 12
/** Room for a note under the clock (the person's meter: « 0,0450 € / 2,00 € »), terminated. */
#define LAYER_CLOCK_NOTE_BYTES 48

typedef struct {
    float dot_radius_px; /**< The dot's radius: the clock stands clear of it ... */
    int gap_px;          /**< ... by this much, between the text's right end and the dot's edge. */
    uint8_t light;       /**< Its light, 0..255 of the white. */
    float fade_ms;       /**< To come, to go. */
} layer_clock_config_t;

/** What the clock looks like on one frame. */
typedef struct {
    bool shown;
    uint8_t alpha;                     /**< Its light now, fades included. */
    char text[LAYER_CLOCK_TEXT_BYTES]; /**< « m:ss », or « h:mm:ss » past an hour. */
    int16_t x;                         /**< Where its first figure's cell starts. */
    int16_t baseline;
    char note[LAYER_CLOCK_NOTE_BYTES]; /**< The line under it; "" for none. */
    int16_t note_x;                    /**< Where the note's first cell starts ... */
    int16_t note_baseline;             /**< ... its right end on the clock's. */
    eyes_rect_t box;                   /**< The pixels it may light: even, inside the screen. */
} layer_clock_look_t;

/* --- Private state: the caller allocates it, only layer_clock.c reads or writes it. -------- */
typedef struct {
    layer_clock_config_t cfg;
    const text_font_t *font;
    int screen_w;
    int screen_h;
    int figure_px;       /* the widest figure's advance: every figure's cell */
    bool on;             /* listening: counting */
    uint32_t elapsed_ms; /* since the listening began, whole milliseconds ... */
    float carry_ms;      /* ... and what is left of a millisecond */
    float fade;          /* 0 gone .. 1 there */
    char note[LAYER_CLOCK_NOTE_BYTES]; /* the line under the clock, "" for none */
    layer_clock_look_t next;
    layer_clock_look_t presented;
} layer_clock_t;

/** @brief Fill a configuration with the values of config/constants.h. */
void layer_clock_config_default(layer_clock_config_t *cfg);

/** @brief Start a clock, hidden, for a font and a screen size. */
void layer_clock_init(layer_clock_t *clock, const layer_clock_config_t *cfg,
                      const text_font_t *font, int screen_w, int screen_h);

/** @brief Start counting from nothing (the listening begins), or stop and fade away. */
void layer_clock_set(layer_clock_t *clock, bool on);

/** @brief A line under the clock, its figures in the clock's cells (the person's meter); ""
 *  for none. A text longer than LAYER_CLOCK_NOTE_BYTES is cut where no character is split. */
void layer_clock_set_note(layer_clock_t *clock, const char *utf8);

/** @brief Advance by the time elapsed, standing at the left of the dot as it is now. */
void layer_clock_update(layer_clock_t *clock, float dt_ms, const layer_dot_look_t *dot);

/** @brief What the next frame shows. */
const layer_clock_look_t *layer_clock_look(const layer_clock_t *clock);

/**
 * @brief The rectangles to redraw for the clock: where it was and where it is, when anything
 * about it changed since what is on screen.
 *
 * @param[out] out Room for 2 rectangles.
 * @return How many were written: 0 when nothing changed.
 */
int layer_clock_dirty(const layer_clock_t *clock, eyes_rect_t out[2]);

/** @brief Say the frame was sent: what it showed is on screen. */
void layer_clock_presented(layer_clock_t *clock);

/** @brief Draw the clock into a band of coverage, over what is there (never darker). */
void layer_clock_draw(const layer_clock_t *clock, const eyes_rect_t *band, uint8_t *coverage,
                      int stride);

/** @brief The text shown after so many seconds of listening. */
void layer_clock_format(uint32_t seconds, char *out, size_t size);

#ifdef __cplusplus
}
#endif

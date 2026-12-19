/*
 * display_out - the status card: a few rows of « label  value » in the middle of the screen,
 * for a few seconds, in place of the face (the only diagnostic surface of the device).
 *
 * It comes and goes through dark: the panel dims, the whole screen is redrawn with the card
 * instead of the face, the panel comes back; then the same the other way. Labels are dimmer
 * than values; a row too wide is cut and ends with an ellipsis. Portable C: it runs unchanged
 * in the host tests.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "display_out/text.h"
#include "eyes/eyes_types.h"

#ifdef __cplusplus
extern "C" {
#endif

#define LAYER_CARD_MAX_ROWS 6
/** The longest label or value kept, its terminator included. */
#define LAYER_CARD_MAX_BYTES 48

typedef struct {
    char label[LAYER_CARD_MAX_BYTES];
    char value[LAYER_CARD_MAX_BYTES];
} layer_card_row_t;

/** The volume bar under the rows: its value, its name, and how its value is written. */
typedef struct {
    int value;                          /**< 0..100. */
    char label[LAYER_CARD_MAX_BYTES];   /**< "Volume", in the person's language. */
    char pattern[LAYER_CARD_MAX_BYTES]; /**< Its value with "{}" for the number: "{} %". */
} layer_card_volume_t;

typedef struct {
    float hold_ms;
    float dark_wait_ms; /**< The longest it waits for a dark panel before going on anyway. */
    int row_px;         /**< From one row's baseline to the next. */
    int gap_px;         /**< Between the labels and the values. */
    int margin_px;      /**< Left free on each side. */
    uint8_t label_light;
    int volume_step;    /**< The volume moves by this much. */
    int bar_margin_px;  /**< The bar's margin on each side. */
    int bar_gap_px;     /**< Between the rows and the bar's line. */
    int track_px;       /**< The track's height. */
    int knob_px;        /**< The knob's radius. */
    uint8_t track_light;
} layer_card_config_t;

typedef enum {
    LAYER_CARD_OFF,
    LAYER_CARD_DARKENING, /* the face is still there, the panel goes dark */
    LAYER_CARD_ON,        /* the card is there */
    LAYER_CARD_LEAVING,   /* the card is still there, the panel goes dark */
} layer_card_phase_t;

/* --- Private state: the caller allocates it, only layer_card.c reads or writes it. --------- */
typedef struct {
    layer_card_config_t cfg;
    const text_font_t *font;
    int screen_w;
    int screen_h;
    layer_card_row_t rows[LAYER_CARD_MAX_ROWS];
    int label_x[LAYER_CARD_MAX_ROWS]; /* where each label starts: they end together */
    int count;
    int value_x;                      /* where the values start */
    int first_baseline;
    eyes_rect_t box;
    layer_card_phase_t phase;
    float phase_ms;
    bool redraw_all;    /* the next frame redraws the whole screen */
    bool rows_changed;  /* the next frame redraws the card */
    /* The volume bar. */
    bool has_volume;
    int volume;
    char volume_label[LAYER_CARD_MAX_BYTES];
    char volume_pattern[LAYER_CARD_MAX_BYTES];
    int volume_baseline;  /* its line: the label left, the value right */
    int track_x0;
    int track_x1;
    int track_y;          /* the track's middle */
    eyes_rect_t volume_box;
    bool touching;        /* a finger is on the card */
    bool slide_known;     /* ... and where it was last is known */
    float slide_x;        /* where: the volume follows how far it goes from there */
    float slide_volume;   /* the volume it has slid to, between two steps too */
    bool volume_moved;    /* the volume changed during the touch */
    bool volume_to_take;  /* changed, the finger lifted, not taken yet */
    bool volume_redraw;   /* the next frame redraws the bar */
} layer_card_t;

/** @brief Fill a configuration with the values of config/constants.h. */
void layer_card_config_default(layer_card_config_t *cfg);

/** @brief Start with no card. */
void layer_card_init(layer_card_t *card, const layer_card_config_t *cfg, const text_font_t *font,
                     int screen_w, int screen_h);

/**
 * @brief Show these rows (LAYER_CARD_MAX_ROWS at most) and, with `volume`, the volume bar under
 * them; shown again, it stays longer.
 */
void layer_card_show(layer_card_t *card, const layer_card_row_t *rows, int count,
                     const layer_card_volume_t *volume);

/**
 * @brief Where the finger is, while the card is in place of the face. Anywhere on it, it keeps
 * the card there; sliding sideways, anywhere too, it moves the volume (by steps): the bar's
 * length is the whole range, and the bar is not aimed at (a small screen, a wide finger). A
 * finger that does not move changes nothing.
 *
 * @return Whether the card took the finger (it is in place of the face): the eyes then must not
 *         have it.
 */
bool layer_card_finger(layer_card_t *card, bool down, float x, float y);

/**
 * @brief The volume the person set, once, after the finger that set it lifted.
 *
 * @return Whether there is one to take.
 */
bool layer_card_take_volume(layer_card_t *card, int *volume);

/** @brief Advance by the time elapsed; `panel_dark` says the panel has gone dark. */
void layer_card_update(layer_card_t *card, float dt_ms, bool panel_dark);

layer_card_phase_t layer_card_phase(const layer_card_t *card);

/** @brief Whether the panel must go dark: the card is coming or going. */
bool layer_card_wants_dark(const layer_card_t *card);

/** @brief Whether the card is in place of the face: the face must not be drawn. */
bool layer_card_hides_face(const layer_card_t *card);

/** @brief Whether the next frame must redraw the whole screen (the card came, or went). */
bool layer_card_redraw_all(const layer_card_t *card);

/**
 * @brief The rectangles to redraw while it is shown: its rows when they changed, its volume bar
 * when the volume moved. Even, inside the screen.
 *
 * @param[out] out Room for 2 rectangles.
 * @return How many were written.
 */
int layer_card_dirty(const layer_card_t *card, eyes_rect_t out[2]);

/** @brief Say the frame was sent. */
void layer_card_presented(layer_card_t *card);

/** @brief Draw its rows into a band of coverage, while it is in place of the face. */
void layer_card_draw(const layer_card_t *card, const eyes_rect_t *band, uint8_t *coverage,
                     int stride);

#ifdef __cplusplus
}
#endif

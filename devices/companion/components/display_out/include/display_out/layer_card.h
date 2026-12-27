/*
 * display_out - the status card: for a few seconds, in place of the face, two pages. The first
 * holds a few rows of « label  value » in the middle of the screen (the only diagnostic surface
 * of the device). Asked to go on (a press of PWR), it turns to the second: the bars the person
 * sets with a finger (the loudspeaker's volume, the microphone's level, the panel's light);
 * asked again, it goes away. Two dots at the bottom say which of the two is shown.
 *
 * It comes and goes through dark, and turns its page the same way: the panel dims, the whole
 * screen is redrawn, the panel comes back. Labels are dimmer than values; a row too wide is cut
 * and ends with an ellipsis. On a round screen every row and every bar keeps to the disc.
 * Portable C: it runs unchanged in the host tests.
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
/** The most bars on the second page. */
#define LAYER_CARD_MAX_BARS 3
/** The longest label or value kept, its terminator included. */
#define LAYER_CARD_MAX_BYTES 48

typedef struct {
    char label[LAYER_CARD_MAX_BYTES];
    char value[LAYER_CARD_MAX_BYTES];
} layer_card_row_t;

/** A bar: its value, the bounds it keeps within, its name, and how its value is written. */
typedef struct {
    int value;                          /**< Within its bounds. */
    int lowest;                         /**< The least it goes down to, from 0. */
    int highest;                        /**< The most it goes up to, 100 at most; 0 is 100: a
                                             bar left at zeroes has the whole range. */
    char label[LAYER_CARD_MAX_BYTES];   /**< "Volume", in the person's language. */
    char pattern[LAYER_CARD_MAX_BYTES]; /**< Its value with "{}" for the number: "{} %". */
} layer_card_bar_t;

typedef struct {
    float hold_ms;
    float dark_wait_ms; /**< The longest it waits for a dark panel before going on anyway. */
    int row_px;         /**< From one row's baseline to the next. */
    int gap_px;         /**< Between the labels and the values. */
    int margin_px;      /**< Left free on each side (of the disc's chord, on a round screen). */
    uint8_t label_light;
    int bar_step;       /**< A bar moves by this much. */
    int bar_margin_px;  /**< A bar's margin on each side (of the disc's chord, when round). */
    int bar_gap_px;     /**< Between one bar and the next. */
    int track_px;       /**< The track's height. */
    int knob_px;        /**< The knob's radius. */
    uint8_t track_light;
    int page_dot_px;        /**< The radius of each of the two dots that say the page. */
    int page_dot_gap_px;    /**< From one dot's middle to the other's. */
    int page_dot_bottom_px; /**< From the dots' middle to the bottom of the screen. */
    bool round;         /**< The screen is the disc inscribed in it. */
} layer_card_config_t;

/* --- Private: one bar's state, layer_card.c's alone. --------------------------------------- */
typedef struct {
    int value;
    int lowest;
    int highest;
    char label[LAYER_CARD_MAX_BYTES];
    char pattern[LAYER_CARD_MAX_BYTES];
    int baseline; /* its line: the label left, the value right */
    int track_x0;
    int track_x1;
    int track_y;  /* the track's middle */
    eyes_rect_t box;
    bool moved;   /* changed during the touch */
    bool to_take; /* changed, the finger lifted, not taken yet */
    bool redraw;  /* the next frame redraws it */
} layer_card_bar_state_t;

typedef enum {
    LAYER_CARD_OFF,
    LAYER_CARD_DARKENING, /* the face is still there, the panel goes dark */
    LAYER_CARD_ON,        /* the card is there */
    LAYER_CARD_TURNING,   /* its rows are still there, the panel goes dark for its bars */
    LAYER_CARD_LEAVING,   /* the card is still there, the panel goes dark */
} layer_card_phase_t;

typedef enum {
    LAYER_CARD_ROWS, /* what the device is connected to and runs on */
    LAYER_CARD_BARS, /* what the person sets with a finger */
} layer_card_page_t;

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
    layer_card_page_t page;
    eyes_rect_t rows_box; /* what each page lights, its dots included */
    eyes_rect_t bars_box;
    eyes_rect_t box;      /* the page shown, and what it took the place of while it was there */
    layer_card_phase_t phase;
    float phase_ms;
    bool closing;       /* closed while there: it leaves whatever a finger does */
    bool redraw_all;    /* the next frame redraws the whole screen */
    bool changed;       /* the next frame redraws the card */
    layer_card_bar_state_t bars[LAYER_CARD_MAX_BARS];
    int bar_count;
    bool touching;      /* a finger is on the card */
    int touch_bar;      /* ... the bar it moves: the nearest where it landed on the bars; -1:
                           none, and so for a finger that landed before the bars were there */
    bool slide_known;   /* ... and where it was last is known */
    float slide_x;      /* where: its bar follows how far it goes from there */
    float slide_value;  /* the value it has slid a bar to, between two steps too */
} layer_card_t;

/** @brief Fill a configuration with the values of config/constants.h. */
void layer_card_config_default(layer_card_config_t *cfg);

/** @brief The card on a round screen: its rows and its bars kept to the disc. */
void layer_card_config_round(layer_card_config_t *cfg);

/** @brief Start with no card. */
void layer_card_init(layer_card_t *card, const layer_card_config_t *cfg, const text_font_t *font,
                     int screen_w, int screen_h);

/**
 * @brief Show these rows (LAYER_CARD_MAX_ROWS at most) and, on the page after them, these bars
 * (LAYER_CARD_MAX_BARS at most; none: `bars` NULL or `bar_count` 0, and then no second page). It
 * comes on its rows; shown again while it is there, it stays longer on the page it is on, with
 * what it is given.
 */
void layer_card_show(layer_card_t *card, const layer_card_row_t *rows, int count,
                     const layer_card_bar_t *bars, int bar_count);

/**
 * @brief Where the finger is, while the card is in place of the face. Anywhere on it, on either
 * page, it keeps the card there. On the bars, sliding sideways moves the bar nearest where the
 * finger landed (the first from anywhere above them, the last from anywhere below), by steps: the
 * bar's length is its whole range, and the bar is not aimed at (a small screen, a wide finger). A
 * finger that does not move changes nothing; nor does one that landed before the bars were
 * there, however far it goes on.
 *
 * @return Whether the card took the finger (it is in place of the face): the eyes then must not
 *         have it.
 */
bool layer_card_finger(layer_card_t *card, bool down, float x, float y);

/**
 * @brief The value a finger is moving bar `index` to, while it does: what follows the bar at once
 * (the panel's light) reads it at each frame, before the finger lifts and the value is taken.
 *
 * @return Whether a finger has moved that bar and is still on it.
 */
bool layer_card_bar_moving(const layer_card_t *card, int index, int *value);

/**
 * @brief The value the person set on bar `index`, once, after the finger that set it lifted.
 *
 * @return Whether there is one to take.
 */
bool layer_card_take_bar(layer_card_t *card, int index, int *value);

/**
 * @brief Go on to what comes after what it shows (a press of PWR while it is there; the owner,
 * 2026-12-23: « clic 1 page state, clic 2 les barres, clic 3 écran »). From its rows, to its
 * bars, through dark. From its bars, or from its rows when it has no bar, away: it leaves through
 * dark as when its time is up, and a finger still on it no longer holds it. Asked while its page
 * turns, it goes away all the same; while it is only on its way in, it does not come.
 */
void layer_card_next(layer_card_t *card);

/** @brief Advance by the time elapsed; `panel_dark` says the panel has gone dark. */
void layer_card_update(layer_card_t *card, float dt_ms, bool panel_dark);

layer_card_phase_t layer_card_phase(const layer_card_t *card);

/** @brief Whether the panel must go dark: the card is coming, going, or turning its page. */
bool layer_card_wants_dark(const layer_card_t *card);

/** @brief Whether the card is in place of the face: the face must not be drawn. */
bool layer_card_hides_face(const layer_card_t *card);

/** @brief Whether the next frame must redraw the whole screen (the card came, went, or turned
 *  its page). */
bool layer_card_redraw_all(const layer_card_t *card);

/**
 * @brief The rectangles to redraw while it is shown: its page when what it shows changed, else
 * each bar that moved. Even, inside the screen.
 *
 * @param[out] out Room for 2 rectangles.
 * @return How many were written.
 */
int layer_card_dirty(const layer_card_t *card, eyes_rect_t out[2]);

/** @brief Say the frame was sent. */
void layer_card_presented(layer_card_t *card);

/** @brief Draw the page shown into a band of coverage, while it is in place of the face. */
void layer_card_draw(const layer_card_t *card, const eyes_rect_t *band, uint8_t *coverage,
                     int stride);

#ifdef __cplusplus
}
#endif

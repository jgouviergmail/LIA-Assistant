/*
 * display_out - the picture shown as the device starts, before the face: it fades in, stays a
 * moment, fades out. The picture sits in the middle of the screen, whole where it fits, black
 * around it; on a round screen it is cut round, as the screen is: nothing of it is lit off the
 * disc.
 *
 * A picture is its pixels as the panel reads them (RGB565, two bytes each, the high byte first),
 * row by row: the bytes of a band are copied as they are. The one shown is the largest of those
 * the firmware carries that the screen holds whole.
 *
 * Pure: the port draws the bands and sets the panel's light.
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "eyes/eyes_types.h"

#ifdef __cplusplus
extern "C" {
#endif

/** A picture: `width` x `height` pixels, two bytes each in the order the panel reads. */
typedef struct {
    const uint8_t *bytes;
    int16_t width;
    int16_t height;
} layer_splash_picture_t;

typedef struct {
    int fade_in_ms;  /**< From dark to its light. */
    int hold_ms;     /**< At its light. */
    int fade_out_ms; /**< Back to dark. */
} layer_splash_config_t;

typedef struct {
    layer_splash_config_t cfg;
    layer_splash_picture_t picture;
    int16_t screen_w;
    int16_t screen_h;
    int16_t left; /* the screen's column of the picture's first; negative: cut on both sides */
    int16_t top;  /* the same, down */
    bool round;   /* the screen is the disc inscribed in it */
} layer_splash_t;

/** @brief Fill a configuration with the values of config/constants.h. */
void layer_splash_config_default(layer_splash_config_t *cfg);

/**
 * @brief The picture a screen shows: the largest of `pictures` it holds whole.
 * @return NULL when none fits (or none is given): nothing is shown.
 */
const layer_splash_picture_t *layer_splash_pick(const layer_splash_picture_t *pictures,
                                                size_t count, int screen_w, int screen_h);

void layer_splash_init(layer_splash_t *splash, const layer_splash_config_t *cfg,
                       const layer_splash_picture_t *picture, int screen_w, int screen_h,
                       bool round);

/**
 * @brief Write every pixel of a band of the screen: the picture's where it lies, black elsewhere,
 *        and black off the disc of a round screen (a pixel is lit when the whole of it is on
 *        the disc).
 *
 * @param pixels The band's pixels, `stride` a row, in the order the panel reads.
 */
void layer_splash_draw(const layer_splash_t *splash, const eyes_rect_t *band, uint16_t *pixels,
                       int stride);

/**
 * @brief The share of its light the picture is shown at, `elapsed_ms` after it came: 0 to 100,
 *        rising through the fade in, whole while it stays, falling through the fade out, 0
 *        after.
 */
int layer_splash_light(const layer_splash_t *splash, int elapsed_ms);

/** @brief Whether the picture has had its time: the face may come. */
bool layer_splash_over(const layer_splash_t *splash, int elapsed_ms);

#ifdef __cplusplus
}
#endif

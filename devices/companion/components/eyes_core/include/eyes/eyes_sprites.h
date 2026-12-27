/*
 * eyes_core - shapes an eye cannot morph into (a heart, a spiral, a drop, a cross, a star).
 *
 * Each shape is an 8-bit mask generated once, then drawn scaled and rotated. The masks are
 * memory the caller owns: eyes_core never allocates.
 */
#pragma once

#include "eyes/eyes_types.h"

#ifdef __cplusplus
extern "C" {
#endif

/** Side of a square mask, in pixels. */
#define EYES_SPRITE_SIZE 96

typedef enum {
    EYES_SPRITE_NONE = 0,
    EYES_SPRITE_HEART,
    EYES_SPRITE_SPIRAL,
    EYES_SPRITE_DROP,
    EYES_SPRITE_CROSS,
    EYES_SPRITE_STAR, /**< Three of them going round over the eyes, which stay. */
    EYES_SPRITE_KIND_COUNT,
} eyes_sprite_kind_t;

/** The masks of every shape: 0 is transparent, 255 fully lit. About 46 KB. */
typedef struct {
    uint8_t mask[EYES_SPRITE_KIND_COUNT - 1][EYES_SPRITE_SIZE * EYES_SPRITE_SIZE];
    /** How far from its centre each mask is lit, in mask points: turned any way, a shape stays
     *  in that disc. 0 if not known (the whole square is then assumed). */
    float reach[EYES_SPRITE_KIND_COUNT - 1];
} eyes_sprites_t;

/** @brief The mask of a shape, EYES_SPRITE_SIZE rows of as many points; `kind` is a real shape. */
static inline uint8_t *eyes_sprite_mask(eyes_sprites_t *sprites, eyes_sprite_kind_t kind)
{
    return sprites->mask[kind - 1];
}

/** One shape on screen for one frame. */
typedef struct {
    uint8_t kind;  /**< eyes_sprite_kind_t; EYES_SPRITE_NONE draws nothing. */
    float x;       /**< Centre, x, in screen pixels. */
    float y;       /**< Centre, y. */
    float scale;   /**< 1 draws the mask at its own size; 0 draws nothing. */
    float angle;   /**< Rotation, in radians. */
} eyes_sprite_instance_t;

/**
 * @brief Generate every mask. Called once; takes a fraction of a second on the device.
 *
 * @param sprites The masks to fill.
 * @param softness Pixels over which their edges fade, as for the eyes; 1 is a crisp edge.
 */
void eyes_sprites_bake(eyes_sprites_t *sprites, float softness);

/**
 * @brief Add one shape to a band of coverage (saturating).
 *
 * @param sprites The baked masks.
 * @param instance The shape to draw.
 * @param band The band's rectangle, in screen pixels.
 * @param[in,out] coverage The band's coverage, as written by eyes_raster_band().
 * @param stride Bytes between the starts of two rows of `coverage`.
 */
void eyes_sprite_draw(const eyes_sprites_t *sprites, const eyes_sprite_instance_t *instance,
                      const eyes_rect_t *band, uint8_t *coverage, int stride);

/**
 * @brief The rectangle a shape may light: even coordinates, inside the screen.
 *
 * @param sprites The baked masks (their reach); NULL assumes each mask lit to its corners.
 * @return false when the shape draws nothing (no kind, no scale, or off screen).
 */
bool eyes_sprite_bounds(const eyes_sprites_t *sprites, const eyes_sprite_instance_t *instance,
                        int screen_w, int screen_h, eyes_rect_t *out);

/**
 * @brief How far a shape on screen is from the next one, in pixels: how far it moved, plus how
 * far its rim went by turning or growing. Zero for two shapes drawn alike; one that comes, goes
 * or becomes another is a whole change (its size).
 *
 * @param sprites The baked masks (their reach); NULL assumes each mask lit to its corners.
 */
float eyes_sprite_change_px(const eyes_sprites_t *sprites, const eyes_sprite_instance_t *presented,
                            const eyes_sprite_instance_t *next);

#ifdef __cplusplus
}
#endif

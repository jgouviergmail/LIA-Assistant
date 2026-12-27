/*
 * eyes_core - the expressions.
 *
 * An expression says where each animated value of an eye goes; springs take it there. Left and
 * right are as the viewer sees the screen. A scene can play any of them mirrored.
 *
 * Reading a row: width, height, roundness, upper lid, its tilt towards the nose, lower lid, its
 * arch (0 flat, 1 down to the eye's lower corners, -1 the other way), vertical offset, bend.
 *
 * Expressions are told apart by the size and the outline of the eyes before anything else: a
 * difference of a few percent is not seen on a small screen.
 *
 * The register (the owner's choice, 15/12): squares and rectangles, more or less rounded,
 * squashed or stretched, bent a little, cut straight by their lids. The upper lid is a straight
 * edge, level or slanted, never down to the eye's other corner (a triangle); the lower lid rises
 * flat (a squint, a cheek). Never an almond: no lower lid curved down in its middle. Joy bends
 * the whole eye upwards instead of carving it from below. Every row is checked by a test.
 */
#include "eyes_internal.h"

#include "constants.h"

/** The roundness of an eye at rest. */
#define R EYES_RADIUS_RATIO
#define BOTH(...) {{{__VA_ARGS__}, {__VA_ARGS__}}}

static const eyes_expr_t k_expressions[] = {
    [EYES_EXPR_NEUTRAL] = BOTH(1.00f, 1.00f, R, 0.00f, 0.00f, 0.00f, 0.00f, 0.00f, 0.00f),
    /* Squinting with pleasure: shorter, wider and rounder, the cheeks up flat, bent up a little
     * in the middle. */
    [EYES_EXPR_HAPPY] = BOTH(1.14f, 0.62f, 0.70f, 0.00f, 0.00f, 0.16f, 0.00f, -0.10f, -0.20f),
    /* Eyes closed by a laugh: two thin bars bent upwards. */
    [EYES_EXPR_JOY] = BOTH(1.12f, 0.34f, 1.00f, 0.00f, 0.00f, 0.00f, 0.00f, -0.04f, -0.16f),
    /* One eye wide and round, the other smaller under a lowered lid: a raised eyebrow. */
    [EYES_EXPR_CURIOUS] = {{{0.86f, 0.86f, R, 0.14f, 0.00f, 0.00f, 0.00f, 0.04f, 0.00f},
                            {1.20f, 1.30f, 0.75f, 0.00f, 0.00f, 0.00f, 0.00f, -0.08f, 0.00f}}},
    /* Two slits, cut straight above and below, one narrower: they slant a little to the nose. */
    [EYES_EXPR_SUSPICIOUS] = {{{1.06f, 0.70f, 0.55f, 0.30f, 0.10f, 0.20f, 0.00f, 0.00f, 0.00f},
                               {1.06f, 0.78f, 0.55f, 0.22f, 0.10f, 0.16f, 0.00f, 0.00f, 0.00f}}},
    /* The upper half hidden by flat lids: not impressed. */
    [EYES_EXPR_UNIMPRESSED] = BOTH(1.04f, 0.90f, R, 0.50f, 0.00f, 0.04f, 0.00f, 0.03f, 0.00f),
    /* Squarer eyes cut by a lid slanting to the nose: a trapezoid, not a triangle. */
    [EYES_EXPR_ANGRY] = BOTH(1.06f, 0.82f, 0.40f, 0.16f, 0.36f, 0.10f, 0.00f, 0.05f, 0.00f),
    /* A lid slanting to the temples; smaller eyes, lower. */
    [EYES_EXPR_SAD] = BOTH(0.88f, 0.78f, 0.65f, 0.22f, -0.36f, 0.00f, 0.00f, 0.14f, 0.00f),
    /* Big, nearly square, very round corners. */
    [EYES_EXPR_SURPRISED] = BOTH(1.24f, 1.34f, 0.85f, 0.00f, 0.00f, 0.00f, 0.00f, -0.08f, 0.00f),
    /* Heavy lids. */
    [EYES_EXPR_SLEEPY] = BOTH(1.02f, 0.84f, R, 0.62f, 0.00f, 0.04f, 0.00f, 0.06f, 0.00f),
    /* Clearly wider open and rounder than at rest: all ears. */
    [EYES_EXPR_ATTENTIVE] = BOTH(1.14f, 1.24f, 0.75f, 0.00f, 0.00f, 0.00f, 0.00f, -0.03f, 0.00f),
    /* Leaning in (bigger still), the cheeks up: someone is being listened to, gladly. It must be
     * told from the attentive face at a glance: the person sees that they are heard. */
    [EYES_EXPR_LISTENING] = BOTH(1.18f, 1.30f, 0.76f, 0.00f, 0.00f, 0.30f, 0.00f, -0.06f, 0.00f),
    /* One eye squinting between two straight lids, the other wide and a little higher: looking
     * for an answer. */
    [EYES_EXPR_THINKING] = {{{1.00f, 0.94f, 0.60f, 0.30f, -0.06f, 0.20f, 0.00f, 0.03f, 0.00f},
                             {1.08f, 1.12f, 0.70f, 0.00f, 0.00f, 0.00f, 0.00f, -0.05f, 0.00f}}},
    /* Two flat, wide rectangles, their upper lid slanting a little to the nose: concentration. */
    [EYES_EXPR_FOCUSED] = BOTH(1.12f, 0.76f, 0.55f, 0.32f, 0.08f, 0.22f, 0.00f, 0.02f, 0.00f),
    /* The cheeks a little up under round eyes: the ease of someone talking. */
    [EYES_EXPR_SPEAKING] = BOTH(1.04f, 1.00f, 0.70f, 0.00f, 0.00f, 0.12f, 0.00f, -0.03f, 0.00f),
    /* One eye big, the other small; played mirrored in turn, it is a see-saw: waiting. */
    [EYES_EXPR_WAITING] = {{{1.20f, 1.24f, 0.75f, 0.00f, 0.00f, 0.00f, 0.00f, -0.04f, 0.00f},
                            {0.74f, 0.70f, 0.75f, 0.00f, 0.00f, 0.00f, 0.00f, 0.05f, 0.00f}}},
    /* Two thin straight bars, lower: asleep. */
    [EYES_EXPR_CLOSED] = BOTH(1.10f, 0.075f, 1.00f, 0.00f, 0.00f, 0.00f, 0.00f, 0.28f, 0.00f),
    /* Two small rounded squares: fear. */
    [EYES_EXPR_TINY] = BOTH(0.40f, 0.30f, 0.55f, 0.00f, 0.00f, 0.00f, 0.00f, 0.00f, 0.00f),
    /* Nothing: a shape takes the place of each eye. */
    [EYES_EXPR_HIDDEN] = BOTH(0.00f, 0.00f, R, 0.00f, 0.00f, 0.00f, 0.00f, 0.00f, 0.00f),
    /* The faces a mood gives the eyes at rest, each told from the plain one by its outline.
     * Glad: a little wider and shorter, the cheeks up flat, bent up a little: half way to the
     * happy face, which is a moment's. */
    [EYES_EXPR_CONTENT] = BOTH(1.06f, 0.86f, 0.66f, 0.00f, 0.00f, 0.12f, 0.00f, -0.04f, -0.10f),
    /* Sour: squarer, shorter and lower, under a lid that slants a little to the nose: a frown
     * that is not anger (a lid twice as slanted) nor the flat lid of one who is not impressed. */
    [EYES_EXPR_SULKY] = BOTH(1.00f, 0.84f, 0.50f, 0.38f, 0.14f, 0.06f, 0.00f, 0.08f, 0.00f),
    /* Tired: a lid a third of the way down that droops to the temples, the eyes a little lower:
     * not yet the heavy lids of sleep coming. */
    [EYES_EXPR_WEARY] = BOTH(1.02f, 0.92f, R, 0.32f, -0.08f, 0.02f, 0.00f, 0.05f, 0.00f),
    /* The gags' faces: far past the sizes of the others, on purpose. The wind-up: flat, wide and
     * low, a spring pressed down. */
    [EYES_EXPR_SQUASHED] = BOTH(1.36f, 0.40f, 0.85f, 0.00f, 0.00f, 0.00f, 0.00f, 0.26f, 0.00f),
    /* The take: nearly twice as tall, lifted. */
    [EYES_EXPR_TAKE] = BOTH(1.04f, 1.92f, 0.90f, 0.00f, 0.00f, 0.00f, 0.00f, -0.18f, 0.00f),
    /* Leaping at the viewer: both huge (they part as they grow: eyes_acting_depth). */
    [EYES_EXPR_BULGING] = BOTH(1.62f, 1.84f, 0.85f, 0.00f, 0.00f, 0.00f, 0.00f, -0.04f, 0.00f),
    /* Melting: wide, short and sagging in its middle, under a heavy lid, low. */
    [EYES_EXPR_MELTING] = BOTH(1.24f, 0.56f, 0.95f, 0.34f, 0.00f, 0.00f, 0.00f, 0.44f, 0.26f),
    /* Melted: two flat pools, as low as the stage lets them go (its edge holds them). */
    [EYES_EXPR_PUDDLE] = BOTH(1.52f, 0.15f, 1.00f, 0.00f, 0.00f, 0.00f, 0.00f, 3.60f, 0.06f),
};

_Static_assert(sizeof(k_expressions) / sizeof(k_expressions[0]) == EYES_EXPR_COUNT,
               "every expression has its row");

const eyes_expr_t *eyes_expr_get(uint8_t id)
{
    return &k_expressions[id < EYES_EXPR_COUNT ? id : EYES_EXPR_NEUTRAL];
}

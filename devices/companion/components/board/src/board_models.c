/* board - the boards the firmware knows (see board_models.h). */
#include "board/board_models.h"

#include <stddef.h>

/* The size of a pixel, from each panel's diagonal: 1.8 inch over the 368 x 448 pixels' diagonal,
 * 1.75 inch over the 466 of a round panel's diameter. */
#define PITCH_1_8_MM (45.72f / 579.77f)
#define PITCH_1_75C_MM (44.45f / 466.0f)

/*
 * The 1.8, measured on it (plan T5): the sensor's +x to the top of the screen, +y to its right,
 * +z out of the back of the board. Its turns follow the right hand: tipping the face up turns it
 * about the axis pointing left, the sensor's -y; turning towards its right edge, about the axis
 * pointing up, its +x; clockwise as seen, about the axis pointing behind the screen, its +z.
 */
#define AXES_1_8                                                                                \
    {                                                                                           \
        .accel = {{1, 1}, {0, -1}, {2, -1}}, .tip = {1, -1}, .turn = {0, 1}, .spin = {2, 1}, \
    }

/*
 * The 1.75C, measured on its bench (2026-12-21) and as its board's printing says: +x to the top
 * of the screen, +y to its left, +z out of the screen. The same turns: about the axis pointing
 * left, its +y; up, its +x; behind the screen, its -z (turned anticlockwise as seen, its z read a
 * positive rate).
 */
#define AXES_1_75C                                                                               \
    {                                                                                            \
        .accel = {{1, -1}, {0, -1}, {2, 1}}, .tip = {1, 1}, .turn = {0, 1}, .spin = {2, -1}, \
    }

static const board_model_facts_t k_facts[BOARD_MODEL_COUNT] = {
    [BOARD_MODEL_AMOLED_1_8_V1] =
        {
            .name = "1.8 v1",
            .width = 368,
            .height = 448,
            .round = false,
            .x_gap = 0,
            .touch_scale = 1.0f, /* the gestures were tuned on this panel */
            .touch_kind = BOARD_TOUCH_CST8XX,
            .touch_address = 0x38, /* FT3168 */
            .axes = AXES_1_8,
        },
    [BOARD_MODEL_AMOLED_1_8_V2] =
        {
            .name = "1.8 v2",
            .width = 368,
            .height = 448,
            .round = false,
            .x_gap = 16,
            .touch_scale = 1.0f,
            .touch_kind = BOARD_TOUCH_CST8XX,
            .touch_address = 0x15, /* CST820 */
            .axes = AXES_1_8,
        },
    [BOARD_MODEL_AMOLED_1_75C] =
        {
            .name = "1.75C",
            .width = 466,
            .height = 466,
            .round = true,
            .x_gap = 6,
            .touch_scale = PITCH_1_8_MM / PITCH_1_75C_MM,
            .touch_kind = BOARD_TOUCH_CST9217,
            .touch_address = 0x5A,
            /* Waveshare's board support package, and seen on the bench: the dot under the finger. */
            .touch_mirror_x = true,
            .touch_mirror_y = true,
            .axes = AXES_1_75C,
        },
};

board_family_t board_family_of(const board_signature_t *seen)
{
    if (seen == NULL) {
        return BOARD_FAMILY_UNKNOWN;
    }
    const bool any_of_the_1_75c = seen->es7210 || seen->cst9217;
    if (seen->expander) {
        /* The 1.8's expander beside a chip of the 1.75C is no board the firmware knows. */
        return any_of_the_1_75c ? BOARD_FAMILY_UNKNOWN : BOARD_FAMILY_AMOLED_1_8;
    }
    return any_of_the_1_75c ? BOARD_FAMILY_AMOLED_1_75C : BOARD_FAMILY_UNKNOWN;
}

board_model_t board_model_of(board_family_t family, bool cst820, bool ft3168)
{
    switch (family) {
    case BOARD_FAMILY_AMOLED_1_8:
        return !cst820 && ft3168 ? BOARD_MODEL_AMOLED_1_8_V1 : BOARD_MODEL_AMOLED_1_8_V2;
    case BOARD_FAMILY_AMOLED_1_75C:
        return BOARD_MODEL_AMOLED_1_75C;
    default:
        return BOARD_MODEL_UNKNOWN;
    }
}

const board_model_facts_t *board_model_facts(board_model_t model)
{
    if ((unsigned)model >= (unsigned)BOARD_MODEL_COUNT || k_facts[model].name == NULL) {
        return NULL;
    }
    return &k_facts[model];
}

const char *board_model_name(board_model_t model)
{
    const board_model_facts_t *facts = board_model_facts(model);
    return facts != NULL ? facts->name : "unknown";
}

static float read_axis(const board_axis_t *axis, const float values[3])
{
    return axis->axis < 3 ? (float)axis->sign * values[axis->axis] : 0.0f;
}

void board_axes_apply(const board_axes_t *axes, const float accel_g[3], const float gyro_dps[3],
                      board_motion_t *out)
{
    for (int i = 0; i < 3; i++) {
        out->accel_g[i] = read_axis(&axes->accel[i], accel_g);
    }
    out->tip_dps = read_axis(&axes->tip, gyro_dps);
    out->turn_dps = read_axis(&axes->turn, gyro_dps);
    out->spin_dps = read_axis(&axes->spin, gyro_dps);
}

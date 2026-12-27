/* sources: components/board/src */
/* The boards the firmware knows: which one answered, what it is made of, and its motion sensor
 * read in the screen's words, held against what was measured on each (the 1.8 in the firmware's
 * plan, T5; the 1.75C on the bench of 2026-12-21, its log in the owner's backups). */
#include <stdbool.h>
#include <string.h>

#include "board/board_models.h"
#include "test.h"

/* Every combination of what may answer, and the family it tells. */
static void every_signature_tells_one_family_or_none(void)
{
    static const struct {
        bool expander, es7210, cst9217;
        board_family_t family;
    } k_cases[] = {
        {false, false, false, BOARD_FAMILY_UNKNOWN},
        {true, false, false, BOARD_FAMILY_AMOLED_1_8},
        {false, true, false, BOARD_FAMILY_AMOLED_1_75C},
        {false, false, true, BOARD_FAMILY_AMOLED_1_75C},
        {false, true, true, BOARD_FAMILY_AMOLED_1_75C},
        /* A 1.8 has neither chip of the 1.75C: both at once is no board the firmware knows. */
        {true, true, false, BOARD_FAMILY_UNKNOWN},
        {true, false, true, BOARD_FAMILY_UNKNOWN},
        {true, true, true, BOARD_FAMILY_UNKNOWN},
    };
    for (size_t i = 0; i < sizeof k_cases / sizeof k_cases[0]; i++) {
        const board_signature_t seen = {k_cases[i].expander, k_cases[i].es7210, k_cases[i].cst9217};
        CHECK(board_family_of(&seen) == k_cases[i].family);
    }
    CHECK(board_family_of(NULL) == BOARD_FAMILY_UNKNOWN);
}

static void the_1_8s_revision_is_its_touch_controller(void)
{
    CHECK(board_model_of(BOARD_FAMILY_AMOLED_1_8, true, false) == BOARD_MODEL_AMOLED_1_8_V2);
    CHECK(board_model_of(BOARD_FAMILY_AMOLED_1_8, false, true) == BOARD_MODEL_AMOLED_1_8_V1);
    CHECK(board_model_of(BOARD_FAMILY_AMOLED_1_8, true, true) == BOARD_MODEL_AMOLED_1_8_V2);
    /* As before: an unknown revision is taken as the one in production. */
    CHECK(board_model_of(BOARD_FAMILY_AMOLED_1_8, false, false) == BOARD_MODEL_AMOLED_1_8_V2);
    for (int touch = 0; touch < 4; touch++) {
        const bool cst820 = (touch & 1) != 0;
        const bool ft3168 = (touch & 2) != 0;
        CHECK(board_model_of(BOARD_FAMILY_AMOLED_1_75C, cst820, ft3168) == BOARD_MODEL_AMOLED_1_75C);
        CHECK(board_model_of(BOARD_FAMILY_UNKNOWN, cst820, ft3168) == BOARD_MODEL_UNKNOWN);
    }
    CHECK(board_model_of((board_family_t)99, true, false) == BOARD_MODEL_UNKNOWN);
}

/* Each sensor axis read once, each with a sign. */
static bool is_permutation(const board_axis_t axes[3])
{
    bool seen[3] = {false, false, false};
    for (int i = 0; i < 3; i++) {
        if (axes[i].axis > 2 || (axes[i].sign != 1 && axes[i].sign != -1) || seen[axes[i].axis]) {
            return false;
        }
        seen[axes[i].axis] = true;
    }
    return true;
}

static void every_model_has_its_facts_and_no_other_does(void)
{
    const char *names[BOARD_MODEL_COUNT] = {0};
    for (int model = BOARD_MODEL_UNKNOWN + 1; model < BOARD_MODEL_COUNT; model++) {
        const board_model_facts_t *facts = board_model_facts((board_model_t)model);
        CHECK(facts != NULL);
        if (facts == NULL) {
            continue;
        }
        CHECK(facts->name != NULL && strcmp(facts->name, board_model_name((board_model_t)model)) == 0);
        CHECK(facts->width > 0 && facts->height > 0);
        CHECK(!facts->round || facts->width == facts->height);
        CHECK(facts->touch_scale > 0.5f && facts->touch_scale <= 1.0f);
        CHECK(is_permutation(facts->axes.accel));
        const board_axis_t turns[3] = {facts->axes.tip, facts->axes.turn, facts->axes.spin};
        CHECK(is_permutation(turns));
        names[model] = facts->name;
        for (int other = BOARD_MODEL_UNKNOWN + 1; other < model; other++) {
            CHECK(names[other] == NULL || strcmp(names[other], facts->name) != 0);
        }
    }
    CHECK(board_model_facts(BOARD_MODEL_UNKNOWN) == NULL);
    CHECK(board_model_facts(BOARD_MODEL_COUNT) == NULL);
    CHECK(board_model_facts((board_model_t)-1) == NULL);
    CHECK(board_model_name(BOARD_MODEL_UNKNOWN) != NULL);
    CHECK(board_model_name((board_model_t)99) != NULL);
    CHECK(strcmp(board_model_name(BOARD_MODEL_UNKNOWN), board_model_name((board_model_t)99)) == 0);
}

/* The 1.8 reads as it did before there were two boards. */
static void the_1_8_is_as_it_was(void)
{
    const board_model_facts_t *v2 = board_model_facts(BOARD_MODEL_AMOLED_1_8_V2);
    const board_model_facts_t *v1 = board_model_facts(BOARD_MODEL_AMOLED_1_8_V1);
    CHECK(v2->width == 368 && v2->height == 448 && !v2->round);
    CHECK(v2->x_gap == 16 && v1->x_gap == 0);
    CHECK(v2->touch_scale == 1.0f && v1->touch_scale == 1.0f); /* the gestures' own panel */
    CHECK(v2->touch_kind == BOARD_TOUCH_CST8XX && v2->touch_address == 0x15);
    CHECK(v1->touch_kind == BOARD_TOUCH_CST8XX && v1->touch_address == 0x38);
    CHECK(!v2->touch_mirror_x && !v2->touch_mirror_y && !v1->touch_mirror_x && !v1->touch_mirror_y);
    CHECK(memcmp(&v1->axes, &v2->axes, sizeof v1->axes) == 0);
}

static void the_1_75c_is_round_and_its_touch_runs_against_it(void)
{
    const board_model_facts_t *c = board_model_facts(BOARD_MODEL_AMOLED_1_75C);
    CHECK(c->width == 466 && c->height == 466 && c->round);
    CHECK(c->x_gap == 6);
    CHECK(c->touch_kind == BOARD_TOUCH_CST9217 && c->touch_address == 0x5A);
    CHECK(c->touch_mirror_x && c->touch_mirror_y);
    /* 0.0789 mm a pixel on the 1.8, 0.0954 on the 1.75C. */
    CHECK_NEAR(c->touch_scale, 0.827f, 0.002f);
}

static void reading(board_model_t model, float ax, float ay, float az, board_motion_t *out)
{
    const float accel[3] = {ax, ay, az};
    const float gyro[3] = {0.0f, 0.0f, 0.0f};
    board_axes_apply(&board_model_facts(model)->axes, accel, gyro, out);
}

/* The 1.75C held as the bench had the owner hold it; the samples are its log's. */
static void the_1_75cs_axes_read_what_its_bench_measured(void)
{
    board_motion_t m;
    reading(BOARD_MODEL_AMOLED_1_75C, -0.03f, -0.02f, 0.98f, &m); /* flat, face up */
    CHECK_NEAR(m.accel_g[2], 0.98f, 0.001f);
    CHECK(fabsf(m.accel_g[0]) < 0.05f && fabsf(m.accel_g[1]) < 0.05f);
    reading(BOARD_MODEL_AMOLED_1_75C, 0.96f, -0.01f, 0.15f, &m); /* upright, buttons right */
    CHECK_NEAR(m.accel_g[1], -0.96f, 0.001f); /* pointing up: towards the screen's top */
    CHECK(fabsf(m.accel_g[0]) < 0.05f);
    CHECK_NEAR(m.accel_g[2], 0.15f, 0.001f); /* leaning back a little: the face towards the sky */
    reading(BOARD_MODEL_AMOLED_1_75C, -0.01f, -1.00f, 0.21f, &m); /* its left side down */
    CHECK_NEAR(m.accel_g[0], 1.00f, 0.001f);                       /* up is its right */
    reading(BOARD_MODEL_AMOLED_1_75C, 0.00f, 1.00f, 0.09f, &m);   /* its right side down */
    CHECK_NEAR(m.accel_g[0], -1.00f, 0.001f);
    reading(BOARD_MODEL_AMOLED_1_75C, -1.01f, 0.05f, 0.19f, &m);  /* upside down */
    CHECK_NEAR(m.accel_g[1], 1.01f, 0.001f);
    /* Tipped from upright onto its left side, it turned anticlockwise as seen: the gyroscope's z
     * read +76; back up through its right side, clockwise: -107. Clockwise is a positive spin. */
    const float accel[3] = {0.0f, 0.0f, 1.0f};
    const float anticlockwise[3] = {-29.0f, 23.0f, 76.0f};
    board_axes_apply(&board_model_facts(BOARD_MODEL_AMOLED_1_75C)->axes, accel, anticlockwise, &m);
    CHECK_NEAR(m.spin_dps, -76.0f, 0.001f);
    const float clockwise[3] = {35.0f, -28.0f, -107.0f};
    board_axes_apply(&board_model_facts(BOARD_MODEL_AMOLED_1_75C)->axes, accel, clockwise, &m);
    CHECK_NEAR(m.spin_dps, 107.0f, 0.001f);
}

/* The 1.8 as measured on it (plan T5): +x to the top of the screen, +y to its right, +z out of
 * the back of the board. */
static void the_1_8s_axes_read_what_was_measured_on_it(void)
{
    board_motion_t m;
    reading(BOARD_MODEL_AMOLED_1_8_V2, 1.0f, 0.0f, 0.0f, &m); /* upright */
    CHECK_NEAR(m.accel_g[1], -1.0f, 0.001f);
    reading(BOARD_MODEL_AMOLED_1_8_V2, 0.0f, 0.0f, -1.0f, &m); /* flat, face up */
    CHECK_NEAR(m.accel_g[2], 1.0f, 0.001f);
    reading(BOARD_MODEL_AMOLED_1_8_V2, 0.0f, 1.0f, 0.0f, &m); /* its right side up */
    CHECK_NEAR(m.accel_g[0], 1.0f, 0.001f);
    /* Its turns as the firmware read them before there were two boards: tip -y, turn +x,
     * spin +z. */
    const float accel[3] = {0.0f, 0.0f, 0.0f};
    const float gyro[3] = {3.0f, 5.0f, 7.0f};
    board_axes_apply(&board_model_facts(BOARD_MODEL_AMOLED_1_8_V2)->axes, accel, gyro, &m);
    CHECK_NEAR(m.tip_dps, -5.0f, 0.001f);
    CHECK_NEAR(m.turn_dps, 3.0f, 0.001f);
    CHECK_NEAR(m.spin_dps, 7.0f, 0.001f);
}

/* A table that reads each axis elsewhere, with its own sign, maps exactly that. */
static void each_axis_is_read_where_and_how_the_table_says(void)
{
    const board_axes_t axes = {
        .accel = {{2, -1}, {0, 1}, {1, -1}},
        .tip = {1, 1},
        .turn = {2, -1},
        .spin = {0, -1},
    };
    const float accel[3] = {0.25f, -0.5f, 0.75f};
    const float gyro[3] = {10.0f, 20.0f, 30.0f};
    board_motion_t m;
    board_axes_apply(&axes, accel, gyro, &m);
    CHECK(m.accel_g[0] == -0.75f && m.accel_g[1] == 0.25f && m.accel_g[2] == 0.5f);
    CHECK(m.tip_dps == 20.0f && m.turn_dps == -30.0f && m.spin_dps == -10.0f);
}

int main(void)
{
    RUN(every_signature_tells_one_family_or_none);
    RUN(the_1_8s_revision_is_its_touch_controller);
    RUN(every_model_has_its_facts_and_no_other_does);
    RUN(the_1_8_is_as_it_was);
    RUN(the_1_75c_is_round_and_its_touch_runs_against_it);
    RUN(the_1_75cs_axes_read_what_its_bench_measured);
    RUN(the_1_8s_axes_read_what_was_measured_on_it);
    RUN(each_axis_is_read_where_and_how_the_table_says);
    return test_summary("test_board_models");
}

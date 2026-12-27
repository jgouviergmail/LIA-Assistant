/* sources: components/board/src */
/* What a touch controller's bytes say, in the screen's pixels: the 1.8's (CST820, FT3168) as the
 * firmware always read them, the 1.75C's (CST9217) held against its bench of 2026-12-21: its idle
 * frames, and the points drawn under the owner's finger. */
#include <stdbool.h>
#include <stdint.h>

#include "board/board_models.h"
#include "board/touch_report.h"
#include "test.h"

static const touch_geometry_t k_1_8 = {.width = 368, .height = 448};

static touch_geometry_t geometry_of(board_model_t model)
{
    const board_model_facts_t *facts = board_model_facts(model);
    return (touch_geometry_t){facts->width, facts->height, facts->touch_mirror_x,
                              facts->touch_mirror_y};
}

static void a_cst8xx_finger_is_read_as_it_always_was(void)
{
    board_touch_t t;
    const uint8_t one[5] = {0x01, 0x00, 100, 0x00, 200};
    CHECK(touch_report_cst8xx(one, &k_1_8, &t) == TOUCH_REPORT_READ);
    CHECK(t.down && t.x == 100 && t.y == 200);
    /* The high bytes' upper bits carry an event flag: masked away. */
    const uint8_t flagged[5] = {0x01, 0x81, 0x2C, 0x41, 0x90};
    CHECK(touch_report_cst8xx(flagged, &k_1_8, &t) == TOUCH_REPORT_READ);
    CHECK(t.down && t.x == 300 && t.y == 400);
    const uint8_t none[5] = {0x00, 0x00, 50, 0x00, 60};
    CHECK(touch_report_cst8xx(none, &k_1_8, &t) == TOUCH_REPORT_READ);
    CHECK(!t.down && t.x == 50 && t.y == 60);
}

static void a_cst8xx_misread_is_said(void)
{
    board_touch_t t = {.down = true, .x = 7, .y = 9};
    const uint8_t six[5] = {0x06, 0x00, 10, 0x00, 10};
    CHECK(touch_report_cst8xx(six, &k_1_8, &t) == TOUCH_REPORT_INVALID);
    CHECK(t.down && t.x == 7 && t.y == 9); /* left as it was */
    const uint8_t five[5] = {0x05, 0x00, 10, 0x00, 10};
    CHECK(touch_report_cst8xx(five, &k_1_8, &t) == TOUCH_REPORT_READ);
}

static void a_finger_on_the_very_edge_stays_on_the_screen(void)
{
    board_touch_t t;
    const uint8_t beyond[5] = {0x01, 0x01, 0x70, 0x01, 0xC0}; /* 368, 448: one step past */
    CHECK(touch_report_cst8xx(beyond, &k_1_8, &t) == TOUCH_REPORT_READ);
    CHECK(t.x == 367 && t.y == 447);
    const touch_geometry_t round = geometry_of(BOARD_MODEL_AMOLED_1_75C);
    const uint8_t far[10] = {0x06, 0x1F, 0x1F, 0xFF, 0, 0x01, 0xAB, 0, 0, 0}; /* 511, 511 */
    CHECK(touch_report_cst9217(far, &round, &t) == TOUCH_REPORT_READ);
    CHECK(t.x == 0 && t.y == 0); /* the last column and row, mirrored */
}

/* Seen on the bench while no finger was on: none carries 0xAB in byte 6. */
static void the_cst9217s_idle_frames_are_no_report(void)
{
    static const uint8_t k_idle[][10] = {
        {0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff},
        {0x01, 0x89, 0x49, 0x1c, 0x01, 0x81, 0x01, 0x89, 0x00, 0x29},
        {0xf9, 0xd3, 0x00, 0x47, 0x00, 0x10, 0x00, 0x40, 0x78, 0x08},
        {0x00, 0x10, 0x0c, 0x4a, 0x00, 0x01, 0x07, 0x48, 0x01, 0x89},
        {0x07, 0x4a, 0x09, 0x07, 0x09, 0x0f, 0x11, 0x43, 0x06, 0x4a},
        {0x11, 0x60, 0x02, 0xe0, 0x01, 0x89, 0x49, 0x1c, 0x01, 0x81},
        {0x01, 0x89, 0x00, 0x29, 0xf9, 0xd3, 0x00, 0x47, 0x00, 0x10},
    };
    const touch_geometry_t round = geometry_of(BOARD_MODEL_AMOLED_1_75C);
    for (size_t i = 0; i < sizeof k_idle / sizeof k_idle[0]; i++) {
        board_touch_t t = {.down = true, .x = 1, .y = 2};
        CHECK(touch_report_cst9217(k_idle[i], &round, &t) == TOUCH_REPORT_NONE);
        CHECK(t.down && t.x == 1 && t.y == 2); /* left as it was */
    }
}

/* A report of a finger at (x, y) as the CST9217 lays it out. */
static void cst9217_frame(int x, int y, uint8_t status, uint8_t fingers, uint8_t out[10])
{
    const uint8_t frame[10] = {
        status, (uint8_t)(x >> 4), (uint8_t)(y >> 4), (uint8_t)(((x & 0xF) << 4) | (y & 0xF)), 0x22,
        fingers, 0xAB, 0, 0, 0,
    };
    for (int i = 0; i < 10; i++) {
        out[i] = frame[i];
    }
}

/* The bench's log: raw from the controller, then where the dot was drawn, under the finger. */
static void the_cst9217s_points_land_where_the_owner_saw_them(void)
{
    static const struct {
        int raw_x, raw_y, x, y;
    } k_seen[] = {
        {205, 449, 260, 16},
        {434, 229, 31, 236},
        {10, 213, 455, 252},
        {246, 239, 219, 226},
    };
    const touch_geometry_t round = geometry_of(BOARD_MODEL_AMOLED_1_75C);
    for (size_t i = 0; i < sizeof k_seen / sizeof k_seen[0]; i++) {
        uint8_t frame[10];
        cst9217_frame(k_seen[i].raw_x, k_seen[i].raw_y, 0x06, 0x01, frame);
        board_touch_t t;
        CHECK(touch_report_cst9217(frame, &round, &t) == TOUCH_REPORT_READ);
        CHECK(t.down && t.x == k_seen[i].x && t.y == k_seen[i].y);
    }
}

static void a_cst9217_lift_or_other_status_is_no_finger(void)
{
    const touch_geometry_t round = geometry_of(BOARD_MODEL_AMOLED_1_75C);
    uint8_t frame[10];
    board_touch_t t;
    cst9217_frame(258, 452, 0x00, 0x00, frame); /* the last report of a contact */
    CHECK(touch_report_cst9217(frame, &round, &t) == TOUCH_REPORT_READ);
    CHECK(!t.down && t.x == 465 - 258 && t.y == 465 - 452);
    cst9217_frame(100, 100, 0x01, 0x01, frame); /* a finger, not touching yet */
    CHECK(touch_report_cst9217(frame, &round, &t) == TOUCH_REPORT_READ);
    CHECK(!t.down);
    cst9217_frame(100, 100, 0x16, 0x81, frame); /* the second finger's id, a flag on the count */
    CHECK(touch_report_cst9217(frame, &round, &t) == TOUCH_REPORT_READ);
    CHECK(t.down);
}

static void each_axis_turns_round_only_if_it_runs_against_the_screen(void)
{
    uint8_t frame[10];
    cst9217_frame(100, 300, 0x06, 0x01, frame);
    board_touch_t t;
    const touch_geometry_t straight = {.width = 466, .height = 466};
    CHECK(touch_report_cst9217(frame, &straight, &t) == TOUCH_REPORT_READ);
    CHECK(t.x == 100 && t.y == 300);
    const touch_geometry_t across = {.width = 466, .height = 466, .mirror_x = true};
    CHECK(touch_report_cst9217(frame, &across, &t) == TOUCH_REPORT_READ);
    CHECK(t.x == 365 && t.y == 300);
    const touch_geometry_t down = {.width = 466, .height = 466, .mirror_y = true};
    CHECK(touch_report_cst9217(frame, &down, &t) == TOUCH_REPORT_READ);
    CHECK(t.x == 100 && t.y == 165);
    const uint8_t cst8xx[5] = {0x01, 0x00, 100, 0x01, 0x2C};
    CHECK(touch_report_cst8xx(cst8xx, &across, &t) == TOUCH_REPORT_READ);
    CHECK(t.x == 365 && t.y == 300);
}

int main(void)
{
    RUN(a_cst8xx_finger_is_read_as_it_always_was);
    RUN(a_cst8xx_misread_is_said);
    RUN(a_finger_on_the_very_edge_stays_on_the_screen);
    RUN(the_cst9217s_idle_frames_are_no_report);
    RUN(the_cst9217s_points_land_where_the_owner_saw_them);
    RUN(a_cst9217_lift_or_other_status_is_no_finger);
    RUN(each_axis_turns_round_only_if_it_runs_against_the_screen);
    return test_summary("test_touch_report");
}

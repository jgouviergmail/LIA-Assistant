/* sources: components/board/src */
/* The microphone's level the person sets on the status card (0..100), as a gain around the
 * board's own: 50 is the gain the board was calibrated at, each point MIC_LEVEL_DB_PER_POINT more
 * or less, within the stage's range, on its steps. */
#include <math.h>

#include "board/mic_level.h"
#include "constants.h"
#include "test.h"

static void fifty_is_the_boards_own_gain(void)
{
    CHECK_NEAR(mic_level_db(15.0f, 50, 0.0f, 30.0f, 3.0f), 15.0f, 1e-4f); /* the 1.8's preamp */
    CHECK_NEAR(mic_level_db(12.0f, 50, 0.0f, 37.5f, 3.0f), 12.0f, 1e-4f); /* the 1.75C's ES7210 */
}

static void each_point_moves_it_by_its_share_on_the_stages_steps(void)
{
    /* +10 points: +3 dB; -10: -3 dB; on 3 dB steps, the nearest. */
    CHECK_NEAR(mic_level_db(15.0f, 60, 0.0f, 30.0f, 3.0f), 15.0f + 10.0f * MIC_LEVEL_DB_PER_POINT,
               1e-4f);
    CHECK_NEAR(mic_level_db(15.0f, 40, 0.0f, 30.0f, 3.0f), 12.0f, 1e-4f);
    CHECK_NEAR(mic_level_db(15.0f, 54, 0.0f, 30.0f, 3.0f), 15.0f, 1e-4f); /* +1.2: not a step */
    CHECK_NEAR(mic_level_db(15.0f, 56, 0.0f, 30.0f, 3.0f), 18.0f, 1e-4f); /* +1.8: the next */
    /* The louder, never the quieter. */
    float last = -1.0f;
    for (int level = 0; level <= 100; level++) {
        const float db = mic_level_db(12.0f, level, 0.0f, 37.5f, 3.0f);
        CHECK(db >= last);
        last = db;
    }
}

static void it_stays_within_the_stage(void)
{
    CHECK_NEAR(mic_level_db(15.0f, 0, 0.0f, 30.0f, 3.0f), 0.0f, 1e-4f);
    CHECK_NEAR(mic_level_db(15.0f, 100, 0.0f, 30.0f, 3.0f), 30.0f, 1e-4f);
    CHECK_NEAR(mic_level_db(12.0f, 0, 0.0f, 37.5f, 3.0f), 0.0f, 1e-4f);
    CHECK(mic_level_db(12.0f, 100, 0.0f, 37.5f, 3.0f) <= 37.5f);
    /* A level off the range is the nearest end: 100, never more, on a stage with room above. */
    CHECK_NEAR(mic_level_db(15.0f, -20, 0.0f, 30.0f, 3.0f), 0.0f, 1e-4f);
    CHECK_NEAR(mic_level_db(15.0f, 400, 0.0f, 30.0f, 3.0f), 30.0f, 1e-4f);
    CHECK_NEAR(mic_level_db(12.0f, 150, 0.0f, 37.5f, 3.0f),
               mic_level_db(12.0f, 100, 0.0f, 37.5f, 3.0f), 1e-4f);
    CHECK_NEAR(mic_level_db(12.0f, 100, 0.0f, 37.5f, 3.0f), 27.0f, 1e-4f);
    CHECK_NEAR(mic_level_db(30.0f, -50, 0.0f, 37.5f, 3.0f), 15.0f, 1e-4f);
}

int main(void)
{
    RUN(fifty_is_the_boards_own_gain);
    RUN(each_point_moves_it_by_its_share_on_the_stages_steps);
    RUN(it_stays_within_the_stage);
    return test_summary("test_mic_level");
}

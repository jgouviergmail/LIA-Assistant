/* sources: components/livekit_trial/portable */
/* What the sound bench reads its figures off (livekit_trial/sound_meter.h), held against sounds
 * whose level is known by construction. */
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>

#include "livekit_trial/sound_meter.h"
#include "test.h"

#define RATE 16000
#define PI_F 3.14159265f

static int16_t s_sound[RATE];

static void sine(int16_t *out, int count, int stride, float amplitude, float hertz)
{
    for (int i = 0; i < count; i++) {
        out[i * stride] = (int16_t)lroundf(amplitude * sinf(2.0f * PI_F * hertz * (float)i / RATE));
    }
}

/* A square at full scale is the loudest a sound can be: 0 dBFS, every sample at an end. */
static void a_full_scale_square_is_zero_dbfs(void)
{
    for (int i = 0; i < RATE; i++) {
        s_sound[i] = (i / 8) % 2 == 0 ? INT16_MAX : INT16_MIN;
    }
    sound_level_t level = {0};
    sound_level_add(&level, s_sound, RATE, 1);
    CHECK_NEAR(sound_level_dbfs(&level), 0.0f, 0.01f);
    CHECK_NEAR(sound_level_peak_dbfs(&level), 0.0f, 0.01f);
    CHECK(level.clipped == RATE);
    CHECK(level.samples == RATE);
}

/* A sine's level is 3 dB under its peak; one at half scale peaks 6 dB under full scale. */
static void a_sine_is_three_decibels_under_its_peak(void)
{
    sine(s_sound, RATE, 1, 16384.0f, 440.0f);
    sound_level_t level = {0};
    sound_level_add(&level, s_sound, RATE, 1);
    CHECK_NEAR(sound_level_peak_dbfs(&level), -6.02f, 0.02f);
    CHECK_NEAR(sound_level_dbfs(&level), -9.03f, 0.03f);
    CHECK(level.clipped == 0);
    /* A tenth of it: 20 dB lower. */
    sine(s_sound, RATE, 1, 1638.4f, 440.0f);
    sound_level_t quiet = {0};
    sound_level_add(&quiet, s_sound, RATE, 1);
    CHECK_NEAR(sound_level_dbfs(&quiet), -29.03f, 0.05f);
}

static void nothing_and_silence_are_the_floor(void)
{
    sound_level_t level = {0};
    CHECK(sound_level_dbfs(&level) == SOUND_FLOOR_DBFS);
    CHECK(sound_level_peak_dbfs(&level) == SOUND_FLOOR_DBFS);
    memset(s_sound, 0, sizeof s_sound);
    sound_level_add(&level, s_sound, RATE, 1);
    CHECK(level.samples == RATE);
    CHECK(sound_level_dbfs(&level) == SOUND_FLOOR_DBFS);
    CHECK(sound_level_peak_dbfs(&level) == SOUND_FLOOR_DBFS);
    /* Nothing to add adds nothing. */
    sound_level_add(&level, s_sound, 0, 1);
    sound_level_add(&level, s_sound, -3, 1);
    CHECK(level.samples == RATE);
    /* The faintest sound there is, one step of the sixteen bits: on the floor, not under it. */
    sound_level_t faint = {0};
    const int16_t one[4] = {1, -1, 1, -1};
    sound_level_add(&faint, one, 4, 1);
    CHECK(sound_level_dbfs(&faint) >= SOUND_FLOOR_DBFS);
    CHECK_NEAR(sound_level_dbfs(&faint), -90.31f, 0.05f);
    /* One such step in a second of silence is fainter than anything reported: the floor, while
     * its one sample is still its peak. */
    memset(s_sound, 0, sizeof s_sound);
    s_sound[100] = 1;
    sound_level_t one_step = {0};
    sound_level_add(&one_step, s_sound, RATE, 1);
    CHECK(sound_level_dbfs(&one_step) == SOUND_FLOOR_DBFS);
    CHECK_NEAR(sound_level_peak_dbfs(&one_step), -90.31f, 0.05f);
}

/* One channel of interleaved frames is read by its stride, from its first sample. */
static void a_stride_reads_one_channel_of_several(void)
{
    static int16_t frames[4 * 4000];
    memset(frames, 0, sizeof frames);
    sine(frames + 0, 4000, 4, 20000.0f, 300.0f);
    sine(frames + 1, 4000, 4, 2000.0f, 300.0f);
    sine(frames + 3, 4000, 4, 200.0f, 300.0f);
    float found[4];
    for (int channel = 0; channel < 4; channel++) {
        sound_level_t level = {0};
        sound_level_add(&level, frames + channel, 4000, 4);
        CHECK(level.samples == 4000);
        found[channel] = sound_level_dbfs(&level);
    }
    CHECK_NEAR(found[0], -7.30f, 0.05f);
    CHECK_NEAR(found[1], -27.30f, 0.05f);
    CHECK(found[2] == SOUND_FLOOR_DBFS);
    CHECK_NEAR(found[3], -47.30f, 0.1f);
}

/* Added in pieces or at once, the same sound has the same level. */
static void a_sound_added_in_pieces_is_the_same_sound(void)
{
    sine(s_sound, RATE, 1, 9000.0f, 180.0f);
    s_sound[77] = INT16_MIN;
    sound_level_t whole = {0};
    sound_level_add(&whole, s_sound, RATE, 1);
    sound_level_t pieces = {0};
    for (int at = 0; at < RATE; at += 320) {
        sound_level_add(&pieces, s_sound + at, 320, 1);
    }
    CHECK(memcmp(&whole, &pieces, sizeof whole) == 0);
    CHECK(whole.clipped == 1);
    CHECK_NEAR(sound_level_peak_dbfs(&whole), 0.0f, 0.001f);
}

/* Where the levels of frames lie: the level a share of them stay at or under. */
static void the_spread_says_where_the_frames_levels_lie(void)
{
    sound_spread_t spread = {0};
    CHECK(sound_spread_at(&spread, 0.5f) == SOUND_FLOOR_DBFS);
    for (int i = 0; i < 90; i++) {
        sound_spread_add(&spread, -60.2f);
    }
    for (int i = 0; i < 9; i++) {
        sound_spread_add(&spread, -39.6f);
    }
    sound_spread_add(&spread, -20.0f);
    CHECK(spread.frames == 100);
    CHECK(sound_spread_at(&spread, 0.0f) == -60.0f);
    CHECK(sound_spread_at(&spread, 0.5f) == -60.0f);
    CHECK(sound_spread_at(&spread, 0.9f) == -60.0f);
    CHECK(sound_spread_at(&spread, 0.91f) == -40.0f);
    CHECK(sound_spread_at(&spread, 0.99f) == -40.0f);
    CHECK(sound_spread_at(&spread, 0.995f) == -20.0f);
    CHECK(sound_spread_at(&spread, 1.0f) == -20.0f);
    /* A share past either end is that end. */
    CHECK(sound_spread_at(&spread, -1.0f) == -60.0f);
    CHECK(sound_spread_at(&spread, 2.0f) == -20.0f);
}

/* How many frames lie between two levels, both counted in: what a threshold between a residue
 * and a voice is read off. */
static void the_spread_counts_the_frames_between_two_levels(void)
{
    sound_spread_t spread = {0};
    CHECK(sound_spread_count(&spread, 0.0f, SOUND_FLOOR_DBFS) == 0);
    static const float k_levels[] = {-12.0f, -20.0f, -29.4f, -29.6f,
                                     -30.0f, -55.0f, -96.0f, -120.0f};
    for (size_t i = 0; i < sizeof k_levels / sizeof k_levels[0]; i++) {
        sound_spread_add(&spread, k_levels[i]);
    }
    CHECK(sound_spread_count(&spread, 0.0f, SOUND_FLOOR_DBFS) == 8);
    CHECK(sound_spread_count(&spread, -20.0f, -29.0f) == 2);  /* -20 and -29.4, read as -29 */
    CHECK(sound_spread_count(&spread, -30.0f, -39.0f) == 2);  /* -29.6, read as -30, and -30 */
    CHECK(sound_spread_count(&spread, -10.0f, -19.0f) == 1);
    CHECK(sound_spread_count(&spread, -90.0f, SOUND_FLOOR_DBFS) == 2);
    CHECK(sound_spread_count(&spread, -56.0f, -56.0f) == 0);
    CHECK(sound_spread_count(&spread, -55.0f, -55.0f) == 1);
    /* The two levels given the other way round are the same range; past the scale is its end. */
    CHECK(sound_spread_count(&spread, -29.0f, -20.0f) == 2);
    CHECK(sound_spread_count(&spread, 40.0f, -200.0f) == 8);
    CHECK(sound_spread_count(&spread, NAN, -20.0f) == 0);
}

/* The gain an input takes for its loudest sample to come up to a ceiling and no further: whole
 * steps, never over the most the input has, never under none. */
static void a_gain_brings_a_peak_up_to_its_ceiling_and_no_further(void)
{
    /* A peak at -38.5 dBFS under a ceiling of -6: 30 dB (33 would pass it by half a decibel). */
    CHECK(sound_gain_under(-38.5f, -6.0f, 3.0f, 36.0f) == 30.0f);
    /* Just at the ceiling with a whole number of steps: all of them. */
    CHECK(sound_gain_under(-36.0f, -6.0f, 3.0f, 36.0f) == 30.0f);
    CHECK(sound_gain_under(-35.9f, -6.0f, 3.0f, 36.0f) == 27.0f);
    /* Never over the most the input has. */
    CHECK(sound_gain_under(-80.0f, -6.0f, 3.0f, 36.0f) == 36.0f);
    CHECK(sound_gain_under(-80.0f, -6.0f, 3.0f, 37.5f) == 36.0f); /* whole steps of it */
    /* A peak already at or over its ceiling takes none. */
    CHECK(sound_gain_under(-6.0f, -6.0f, 3.0f, 36.0f) == 0.0f);
    CHECK(sound_gain_under(-2.0f, -6.0f, 3.0f, 36.0f) == 0.0f);
    CHECK(sound_gain_under(0.0f, -6.0f, 3.0f, 36.0f) == 0.0f);
    /* Other steps. */
    CHECK(sound_gain_under(-20.0f, -6.0f, 6.0f, 36.0f) == 12.0f);
    CHECK(sound_gain_under(-20.0f, 0.0f, 1.5f, 36.0f) == 19.5f);
    /* What is no number, or no step, takes none. */
    CHECK(sound_gain_under(NAN, -6.0f, 3.0f, 36.0f) == 0.0f);
    CHECK(sound_gain_under(-38.5f, NAN, 3.0f, 36.0f) == 0.0f);
    CHECK(sound_gain_under(-38.5f, -6.0f, 0.0f, 36.0f) == 0.0f);
    CHECK(sound_gain_under(-38.5f, -6.0f, -3.0f, 36.0f) == 0.0f);
    CHECK(sound_gain_under(-38.5f, -6.0f, 3.0f, -1.0f) == 0.0f);
    CHECK(sound_gain_under(-38.5f, -6.0f, 3.0f, NAN) == 0.0f);
}

/* A level off the scale is kept at its end; one that is no number is the floor. */
static void a_level_off_the_scale_is_kept_at_its_end(void)
{
    sound_spread_t spread = {0};
    sound_spread_add(&spread, 3.0f);
    sound_spread_add(&spread, -200.0f);
    sound_spread_add(&spread, NAN);
    CHECK(spread.frames == 3);
    CHECK(sound_spread_at(&spread, 1.0f) == 0.0f);
    CHECK(sound_spread_at(&spread, 0.0f) == SOUND_FLOOR_DBFS);
    CHECK(sound_spread_at(&spread, 0.5f) == SOUND_FLOOR_DBFS);
}

/* How long a detector stays on: its longest run of voiced frames. */
static void the_longest_run_of_voiced_frames_is_kept(void)
{
    sound_runs_t runs = {0};
    const bool verdicts[] = {true, true, false, true, true, true, false, false, true};
    for (size_t i = 0; i < sizeof verdicts / sizeof verdicts[0]; i++) {
        sound_runs_add(&runs, verdicts[i]);
    }
    CHECK(runs.frames == 9);
    CHECK(runs.voiced == 6);
    CHECK(runs.longest == 3);
    CHECK(runs.run == 1);
    sound_runs_add(&runs, true);
    sound_runs_add(&runs, true);
    sound_runs_add(&runs, true);
    CHECK(runs.longest == 4);
    sound_runs_t none = {0};
    sound_runs_add(&none, false);
    CHECK(none.longest == 0 && none.voiced == 0 && none.frames == 1);
}

static uint32_t s_random = 0x2026C0DEu;

static int16_t noise(float amplitude)
{
    s_random ^= s_random << 13;
    s_random ^= s_random >> 17;
    s_random ^= s_random << 5;
    const float unit = (float)(s_random >> 8) * (1.0f / 8388608.0f) - 1.0f;
    return (int16_t)lroundf(amplitude * unit);
}

static int16_t s_first[RATE];
static int16_t s_second[RATE];

/* A sound is like itself heard a few samples later, turned over or not, and says how late. */
static void a_sound_is_like_itself_later(void)
{
    for (int i = 0; i < RATE; i++) {
        s_first[i] = noise(9000.0f);
    }
    for (int late = 0; late < SOUND_ALIKE_LAGS; late += 7) {
        for (int i = 0; i < RATE; i++) {
            s_second[i] = i >= late ? (int16_t)(s_first[i - late] / 3) : 0;
        }
        sound_alike_t alike = {0};
        sound_alike_add(&alike, s_first, s_second, RATE, 1);
        int lag = -1;
        CHECK(sound_alike_most(&alike, &lag) > 0.98f);
        CHECK(lag == late);
        CHECK(sound_alike_most(&alike, NULL) <= 1.0f);
    }
    for (int i = 0; i < RATE; i++) {
        s_second[i] = i >= 4 ? (int16_t)-s_first[i - 4] : 0;
    }
    sound_alike_t turned_over = {0};
    sound_alike_add(&turned_over, s_first, s_second, RATE, 1);
    int lag = -1;
    CHECK(sound_alike_most(&turned_over, &lag) > 0.98f);
    CHECK(lag == 4);
}

/* Under a noise of its own as loud as it, a sound is alike by seven tenths; two sounds that
 * share nothing are not alike. */
static void what_is_shared_is_what_is_alike(void)
{
    for (int i = 0; i < RATE; i++) {
        s_first[i] = noise(9000.0f);
    }
    for (int i = 0; i < RATE; i++) {
        s_second[i] = (int16_t)((i >= 9 ? s_first[i - 9] : 0) + noise(9000.0f));
    }
    sound_alike_t half = {0};
    sound_alike_add(&half, s_first, s_second, RATE, 1);
    int lag = -1;
    CHECK_NEAR(sound_alike_most(&half, &lag), 0.707f, 0.03f);
    CHECK(lag == 9);
    for (int i = 0; i < RATE; i++) {
        s_second[i] = noise(3000.0f);
    }
    sound_alike_t apart = {0};
    sound_alike_add(&apart, s_first, s_second, RATE, 1);
    CHECK(sound_alike_most(&apart, NULL) < 0.06f);
}

static void nothing_is_like_nothing(void)
{
    sound_alike_t alike = {0};
    int lag = -1;
    CHECK(sound_alike_most(&alike, &lag) == 0.0f);
    CHECK(lag == 0);
    memset(s_first, 0, sizeof s_first);
    for (int i = 0; i < RATE; i++) {
        s_second[i] = noise(5000.0f);
    }
    sound_alike_add(&alike, s_first, s_second, RATE, 1);
    CHECK(sound_alike_most(&alike, NULL) == 0.0f);
    /* A call too short for one sample to be read at the longest lag adds nothing. */
    sound_alike_t brief = {0};
    sound_alike_add(&brief, s_second, s_second, SOUND_ALIKE_LAGS - 1, 1);
    sound_alike_add(&brief, s_second, s_second, 0, 1);
    CHECK(sound_alike_most(&brief, NULL) == 0.0f);
    /* One sample more, and that sample is like itself. */
    sound_alike_add(&brief, s_second, s_second, SOUND_ALIKE_LAGS, 1);
    CHECK(sound_alike_most(&brief, &lag) == 1.0f);
    CHECK(lag == 0);
}

/* Two channels of interleaved frames, added a chunk at a time as a bench reads them. */
static void two_channels_of_the_same_frames_are_compared(void)
{
    static int16_t frames[4 * RATE];
    for (int i = 0; i < RATE; i++) {
        frames[i * 4 + 0] = noise(9000.0f);
        frames[i * 4 + 1] = noise(2000.0f);
        frames[i * 4 + 2] = 0;
        frames[i * 4 + 3] = (int16_t)(i >= 6 ? frames[(i - 6) * 4] / 4 : 0);
    }
    sound_alike_t later = {0};
    sound_alike_t apart = {0};
    for (int at = 0; at + 512 <= RATE; at += 512) {
        sound_alike_add(&later, frames + at * 4 + 0, frames + at * 4 + 3, 512, 4);
        sound_alike_add(&apart, frames + at * 4 + 0, frames + at * 4 + 1, 512, 4);
    }
    int lag = -1;
    CHECK(sound_alike_most(&later, &lag) > 0.97f);
    CHECK(lag == 6);
    CHECK(sound_alike_most(&apart, NULL) < 0.06f);
}

int main(void)
{
    RUN(a_sound_is_like_itself_later);
    RUN(what_is_shared_is_what_is_alike);
    RUN(nothing_is_like_nothing);
    RUN(two_channels_of_the_same_frames_are_compared);
    RUN(a_full_scale_square_is_zero_dbfs);
    RUN(a_sine_is_three_decibels_under_its_peak);
    RUN(nothing_and_silence_are_the_floor);
    RUN(a_stride_reads_one_channel_of_several);
    RUN(a_sound_added_in_pieces_is_the_same_sound);
    RUN(the_spread_says_where_the_frames_levels_lie);
    RUN(the_spread_counts_the_frames_between_two_levels);
    RUN(a_gain_brings_a_peak_up_to_its_ceiling_and_no_further);
    RUN(a_level_off_the_scale_is_kept_at_its_end);
    RUN(the_longest_run_of_voiced_frames_is_kept);
    return test_summary("test_sound_meter");
}

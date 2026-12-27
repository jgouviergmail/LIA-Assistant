/* board - the AXP2101's registers, read and written (see axp2101.h). */
#include "board/axp2101.h"

#include <math.h>
#include <stddef.h>

/* REG62H: 25 mA a step up to 200 mA (code 8), then 100 mA a step. */
#define CHARGE_FINE_STEP_MA 25
#define CHARGE_FINE_TOP_MA 200
#define CHARGE_FINE_TOP_CODE 8
#define CHARGE_COARSE_STEP_MA 100

/* REG01H: the battery current's way (bits 6-5: 01 in), the charger's phase (bits 2-0). */
#define STATUS2_DIRECTION_SHIFT 5
#define STATUS2_DIRECTION_MASK 0x03
#define STATUS2_DIRECTION_IN 0x01
#define STATUS2_PHASE_MASK 0x07
#define STATUS2_PHASE_PRE 0x01
#define STATUS2_PHASE_CC 0x02
#define STATUS2_PHASE_CV 0x03
#define STATUS2_PHASE_DONE 0x04

/* The datasheet's Table 6-5: the NTC TH11-3H103F at 50 µA, -20 to 60 °C by 5. */
static const struct {
    float celsius;
    float mv;
} k_ts[] = {
    {-20.0f, 3150.0f}, {-15.0f, 2508.0f}, {-10.0f, 2013.0f}, {-5.0f, 1628.0f},
    {0.0f, 1325.0f},   {5.0f, 1084.0f},   {10.0f, 889.0f},   {15.0f, 732.0f},
    {20.0f, 604.0f},   {25.0f, 500.0f},   {30.0f, 416.0f},   {35.0f, 348.0f},
    {40.0f, 292.0f},   {45.0f, 246.0f},   {50.0f, 209.0f},   {55.0f, 177.0f},
    {60.0f, 152.0f},
};
#define TS_ROWS (sizeof(k_ts) / sizeof(k_ts[0]))

/* The current a code stands for. */
static int charge_ma_of(uint8_t code)
{
    return code <= CHARGE_FINE_TOP_CODE
               ? CHARGE_FINE_STEP_MA * (int)code
               : CHARGE_FINE_TOP_MA + CHARGE_COARSE_STEP_MA * ((int)code - CHARGE_FINE_TOP_CODE);
}

uint8_t axp2101_charge_code(int ma)
{
    ma = ma < 0 ? 0 : ma > AXP2101_CHARGE_MA_MAX ? AXP2101_CHARGE_MA_MAX : ma;
    if (ma <= CHARGE_FINE_TOP_MA) {
        return (uint8_t)(ma / CHARGE_FINE_STEP_MA);
    }
    return (uint8_t)(CHARGE_FINE_TOP_CODE + (ma - CHARGE_FINE_TOP_MA) / CHARGE_COARSE_STEP_MA);
}

/* REG27H: the long-press IRQ's time in bits 5-4, the cut's in 3-2, the turning on's in 1-0. */
#define KEY_IRQ_1500_MS 0x01
#define KEY_IRQ_SHIFT 4
#define KEY_CUT_SHIFT 2

/* The first of `times` at or above `ms`: its index; the last when none is. */
static uint8_t at_or_above(const int times[4], int ms)
{
    for (uint8_t i = 0; i < 4; i++) {
        if (ms <= times[i]) {
            return i;
        }
    }
    return 3;
}

uint8_t axp2101_power_key_byte(int on_ms, int cut_ms)
{
    static const int k_on[4] = {128, 512, 1000, 2000};
    static const int k_cut[4] = {4000, 6000, 8000, 10000};
    return (uint8_t)((KEY_IRQ_1500_MS << KEY_IRQ_SHIFT) |
                     (at_or_above(k_cut, cut_ms) << KEY_CUT_SHIFT) | at_or_above(k_on, on_ms));
}

uint8_t axp2101_cutoff_code(int mv)
{
    const int code = (mv - 2600) / 100;
    return (uint8_t)(code < 0 ? 0 : code > 7 ? 7 : code);
}

int axp2101_charge_ma_for(int capacity_mah)
{
    if (capacity_mah <= 0) {
        return AXP2101_CHARGE_MA_UNKNOWN;
    }
    const int half = capacity_mah / 2;
    const int ma = charge_ma_of(axp2101_charge_code(half));
    return ma < CHARGE_FINE_STEP_MA ? CHARGE_FINE_STEP_MA : ma;
}

uint16_t axp2101_adc14(uint8_t high, uint8_t low)
{
    return (uint16_t)(((unsigned)(high & 0x3F) << 8) | low);
}

float axp2101_ts_celsius(float mv)
{
    if (!(mv <= k_ts[0].mv) || !(mv >= k_ts[TS_ROWS - 1].mv)) {
        return NAN; /* off the table, or not a number */
    }
    for (size_t i = 1; i < TS_ROWS; i++) {
        if (mv >= k_ts[i].mv) {
            const float share = (k_ts[i - 1].mv - mv) / (k_ts[i - 1].mv - k_ts[i].mv);
            return k_ts[i - 1].celsius + share * (k_ts[i].celsius - k_ts[i - 1].celsius);
        }
    }
    return k_ts[TS_ROWS - 1].celsius;
}

bool axp2101_ts_has_sensor(float mv)
{
    return !isnan(axp2101_ts_celsius(mv));
}

axp2101_charge_t axp2101_charge_of(uint8_t status_2)
{
    const unsigned phase = status_2 & STATUS2_PHASE_MASK;
    if (phase == STATUS2_PHASE_DONE) {
        return AXP2101_CHARGE_DONE;
    }
    const unsigned direction = (status_2 >> STATUS2_DIRECTION_SHIFT) & STATUS2_DIRECTION_MASK;
    const bool phase_on =
        phase == STATUS2_PHASE_PRE || phase == STATUS2_PHASE_CC || phase == STATUS2_PHASE_CV;
    return direction == STATUS2_DIRECTION_IN || phase_on ? AXP2101_CHARGE_ON : AXP2101_CHARGE_NONE;
}

/*
 * board - the AXP2101 power manager's registers: what its charger is told for a cell, what its
 * ADC and its status say. Pure (no ESP-IDF): the port reads and writes the registers, this says
 * what the bytes mean; the host tests hold it against the datasheet (X-Powers AXP2101 V1.0, its
 * § 6.7 charger, § 6.10 ADC and § 6.13 registers). Both boards wire it alike (their schematics):
 * DCDC1 the 3.3 V of the board, ALDO1 the 3.3 V of the audio path, a 10 kΩ NTC on TS.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/** The most this firmware charges any cell with (the AXP2101 goes to 1500 mA). */
#define AXP2101_CHARGE_MA_MAX 1000
/** A cell whose capacity is not said is charged slowly: safe for any cell this board takes. */
#define AXP2101_CHARGE_MA_UNKNOWN 100

/**
 * @brief The charge current for a cell of this capacity: half of it (a LiPo cell is charged at
 *        0.5 C), down to a step the charger holds (25 mA up to 200, 100 mA above), at least its
 *        first step, at most AXP2101_CHARGE_MA_MAX. A capacity not said (0 or less) charges at
 *        AXP2101_CHARGE_MA_UNKNOWN.
 */
int axp2101_charge_ma_for(int capacity_mah);

/** @brief REG62H's code for a charge current: the step at or under it, within 0..the ceiling. */
uint8_t axp2101_charge_code(int ma);

/**
 * @brief REG27H for the power key: held `on_ms` it turns the device on (128 ms, 512 ms, 1 s or
 *        2 s), held `cut_ms` the power manager cuts it (4, 6, 8 or 10 s), each the nearest time at
 *        or above the one asked (the longest when none is); its long-press IRQ at 1.5 s.
 */
uint8_t axp2101_power_key_byte(int on_ms, int cut_ms);

/** @brief REG24H's code for the power-off voltage: 2.6 to 3.3 V by 0.1 V, the step at or under. */
uint8_t axp2101_cutoff_code(int mv);

/** The rails the boards use (REG80H: DCDC1 to 4 in bits 0-3; REG90H: ALDO1-4, BLDO1-2, CPUSLDO,
 *  DLDO1 in bits 0-7; REG91H: DLDO2 in bit 0). */
#define AXP2101_RAIL_DCDC1 0x01
#define AXP2101_RAIL_ALDO1 0x01

/** @brief A 14-bit ADC result from its two registers: the high one's six low bits, then the low. */
uint16_t axp2101_adc14(uint8_t high, uint8_t low);

/**
 * @brief The temperature a 10 kΩ NTC on TS reads, from its voltage at the 50 µA source in
 *        millivolts: the datasheet's table (TH11-3H103F, -20 to 60 °C), interpolated; NAN off it.
 */
float axp2101_ts_celsius(float mv);

/**
 * @brief Whether TS reads a sensor: a voltage within the table. Open, the pin floats high; tied to
 *        ground, it reads nothing; then the charger must not read it (REG50H[4]).
 */
bool axp2101_ts_has_sensor(float mv);

typedef enum {
    AXP2101_CHARGE_NONE = 0, /**< Not charging: on the battery, standing by, or no battery. */
    AXP2101_CHARGE_ON,       /**< Pre-charge, constant current or constant voltage. */
    AXP2101_CHARGE_DONE,     /**< The cell is full. */
} axp2101_charge_t;

/** @brief What the charger does, from status 2 (REG01H). */
axp2101_charge_t axp2101_charge_of(uint8_t status_2);

#ifdef __cplusplus
}
#endif

/* sources: components/board/src */
/* The AXP2101 power manager's registers: what the charger is told for a cell, what its ADC and
 * its status say (X-Powers AXP2101 datasheet V1.0, § 6.7, 6.10, 6.13). */
#include <math.h>
#include <stdint.h>

#include "board/axp2101.h"
#include "test.h"

/* REG62H: 25 mA steps up to 200 mA, then 100 mA steps (datasheet § 6.13.2.61). */
static void the_charge_code_is_the_datasheets(void)
{
    CHECK(axp2101_charge_code(0) == 0x00);
    CHECK(axp2101_charge_code(25) == 0x01);
    CHECK(axp2101_charge_code(100) == 0x04);
    CHECK(axp2101_charge_code(200) == 0x08);
    CHECK(axp2101_charge_code(300) == 0x09);
    CHECK(axp2101_charge_code(400) == 0x0A);
    CHECK(axp2101_charge_code(1000) == 0x10);
    /* Between two steps: the lower one, never more current than asked. */
    CHECK(axp2101_charge_code(224) == 0x08);
    CHECK(axp2101_charge_code(299) == 0x08);
    CHECK(axp2101_charge_code(49) == 0x01);
    /* Out of range: nothing below 0, nothing above the firmware's ceiling. */
    CHECK(axp2101_charge_code(-5) == 0x00);
    CHECK(axp2101_charge_code(5000) == axp2101_charge_code(AXP2101_CHARGE_MA_MAX));
}

/* A LiPo cell is charged at half its capacity (0.5 C), down to the register's step. */
static void a_cell_is_charged_at_half_its_capacity(void)
{
    CHECK(axp2101_charge_ma_for(450) == 200); /* the owner's 702530, 450 mAh: 225 mA, 200 set */
    CHECK(axp2101_charge_ma_for(400) == 200);
    CHECK(axp2101_charge_ma_for(300) == 150);
    CHECK(axp2101_charge_ma_for(1000) == 500);
    CHECK(axp2101_charge_ma_for(1100) == 500); /* 550: down to the 100 mA step */
    CHECK(axp2101_charge_ma_for(100) == 50);
    /* Never above the ceiling, never nothing at all for a real cell. */
    CHECK(axp2101_charge_ma_for(10000) == AXP2101_CHARGE_MA_MAX);
    CHECK(axp2101_charge_ma_for(20) == 25);
    /* Unknown: the cautious current. */
    CHECK(axp2101_charge_ma_for(0) == AXP2101_CHARGE_MA_UNKNOWN);
    CHECK(axp2101_charge_ma_for(-1) == AXP2101_CHARGE_MA_UNKNOWN);
    /* Whatever the capacity, the current set is one the register holds exactly. */
    for (int mah = -10; mah <= 4000; mah += 7) {
        const int ma = axp2101_charge_ma_for(mah);
        const uint8_t code = axp2101_charge_code(ma);
        const int back = code <= 8 ? 25 * code : 200 + 100 * (code - 8);
        CHECK(back == ma);
        CHECK(mah <= 0 || ma <= (mah < 50 ? 25 : mah / 2));
    }
}

/* Fourteen bits: the high register's six low bits, then the low register. */
static void an_adc_value_is_fourteen_bits(void)
{
    CHECK(axp2101_adc14(0x00, 0x00) == 0);
    CHECK(axp2101_adc14(0x0F, 0xA0) == 4000); /* 4.000 V of a cell, 1 mV a step */
    CHECK(axp2101_adc14(0x3F, 0xFF) == 0x3FFF);
    CHECK(axp2101_adc14(0xFF, 0xFF) == 0x3FFF); /* the high bits above are something else */
    CHECK(axp2101_adc14(0xC0, 0x01) == 1);
}

/* TS at 50 µA through a 10 kΩ NTC (TH11-3H103F): the datasheet's table, interpolated. */
static void the_sensor_reads_the_datasheets_temperatures(void)
{
    CHECK_NEAR(axp2101_ts_celsius(500.0f), 25.0f, 0.01f);
    CHECK_NEAR(axp2101_ts_celsius(1325.0f), 0.0f, 0.01f);
    CHECK_NEAR(axp2101_ts_celsius(246.0f), 45.0f, 0.01f);
    CHECK_NEAR(axp2101_ts_celsius(3150.0f), -20.0f, 0.01f);
    CHECK_NEAR(axp2101_ts_celsius(152.0f), 60.0f, 0.01f);
    /* Between two rows: on the line between them. */
    CHECK_NEAR(axp2101_ts_celsius(0.5f * (500.0f + 416.0f)), 27.5f, 0.01f);
    /* The warmer, the lower: never the other way. */
    float last = -100.0f;
    for (float mv = 3150.0f; mv >= 152.0f; mv -= 1.0f) {
        const float t = axp2101_ts_celsius(mv);
        CHECK(t >= last - 1e-4f);
        last = t;
    }
    /* Off the table: no temperature. */
    CHECK(isnan(axp2101_ts_celsius(3600.0f)));
    CHECK(isnan(axp2101_ts_celsius(20.0f)));
    CHECK(isnan(axp2101_ts_celsius(NAN)));
}

/* A sensor is there when TS reads within the table: open, the pin floats high; tied to ground,
 * it reads nothing. Both boards carry one (RP2 on the 1.8, RP4 on the 1.75C, 10 kΩ). */
static void a_sensor_is_there_when_ts_reads_within_the_table(void)
{
    CHECK(axp2101_ts_has_sensor(500.0f));
    CHECK(axp2101_ts_has_sensor(160.0f));
    CHECK(axp2101_ts_has_sensor(3100.0f));
    CHECK(!axp2101_ts_has_sensor(4000.0f)); /* open */
    CHECK(!axp2101_ts_has_sensor(0.0f));    /* tied to ground */
    CHECK(!axp2101_ts_has_sensor(NAN));
}

/* REG01H: the battery current's way in bits 6-5, the charger's phase in bits 2-0. */
static void the_charger_says_what_it_does(void)
{
    CHECK(axp2101_charge_of(0x00) == AXP2101_CHARGE_NONE);       /* standby, trickle at rest */
    CHECK(axp2101_charge_of(0x21 | 0x00) == AXP2101_CHARGE_ON);  /* current in, pre-charge */
    CHECK(axp2101_charge_of(0x22) == AXP2101_CHARGE_ON);         /* constant current */
    CHECK(axp2101_charge_of(0x23) == AXP2101_CHARGE_ON);         /* constant voltage */
    CHECK(axp2101_charge_of(0x04) == AXP2101_CHARGE_DONE);
    CHECK(axp2101_charge_of(0x05) == AXP2101_CHARGE_NONE);       /* not charging */
    CHECK(axp2101_charge_of(0x45) == AXP2101_CHARGE_NONE);       /* discharging */
    CHECK(axp2101_charge_of(0x12) == AXP2101_CHARGE_ON);         /* system on, CC */
}

/* REG27H: the long-press IRQ at 1.5 s (bits 5-4: 01), the cut (3-2: 4, 6, 8, 10 s), the turning
 * on (1-0: 128 ms, 512 ms, 1 s, 2 s); a time between two codes takes the nearest above, never a
 * shorter press than asked. */
static void the_power_key_byte_is_the_datasheets(void)
{
    CHECK(axp2101_power_key_byte(1000, 6000) == 0x16);
    CHECK(axp2101_power_key_byte(128, 4000) == 0x10); /* the board as it came */
    CHECK(axp2101_power_key_byte(2000, 10000) == 0x1F);
    CHECK(axp2101_power_key_byte(512, 8000) == 0x19);
    CHECK(axp2101_power_key_byte(700, 5000) == 0x16);   /* up to 1 s, up to 6 s */
    CHECK(axp2101_power_key_byte(0, 0) == 0x10);        /* the shortest */
    CHECK(axp2101_power_key_byte(99999, 99999) == 0x1F); /* the longest */
}

/* REG24H: the power-off voltage, 2.6 to 3.3 V by 0.1 V (bits 2-0). */
static void the_cutoff_code_is_the_datasheets(void)
{
    CHECK(axp2101_cutoff_code(2600) == 0);
    CHECK(axp2101_cutoff_code(3000) == 4);
    CHECK(axp2101_cutoff_code(3300) == 7);
    CHECK(axp2101_cutoff_code(3050) == 4); /* between two: the lower, never cut above what is set */
    CHECK(axp2101_cutoff_code(2000) == 0);
    CHECK(axp2101_cutoff_code(4200) == 7);
}

int main(void)
{
    RUN(the_power_key_byte_is_the_datasheets);
    RUN(the_cutoff_code_is_the_datasheets);
    RUN(the_charge_code_is_the_datasheets);
    RUN(a_cell_is_charged_at_half_its_capacity);
    RUN(an_adc_value_is_fourteen_bits);
    RUN(the_sensor_reads_the_datasheets_temperatures);
    RUN(a_sensor_is_there_when_ts_reads_within_the_table);
    RUN(the_charger_says_what_it_does);
    return test_summary("test_axp2101");
}

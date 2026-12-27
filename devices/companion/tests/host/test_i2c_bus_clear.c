/* sources: components/board/src */
/* Freeing a bus a chip still holds (board/i2c_bus_clear.h), played against a chip that behaves as
 * the I2C-bus specification says one does: it puts each bit of the byte it sends on the falling
 * edge of the clock, reads the acknowledgement on the ninth clock's rise, and gives up on a start
 * or a stop. The restart that cut its exchange left both lines floating. */
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>

#include "board/i2c_bus_clear.h"
#include "test.h"

#define ACK_SLOT 8

typedef enum {
    CHIP_IDLE,
    CHIP_SENDING,       /* being read: it holds the data low on each 0 of its byte */
    CHIP_ACKNOWLEDGING, /* being written to: it holds the data low for its acknowledgement */
    CHIP_SHORTED,       /* no chip at all: the data line is held for good */
} chip_state_t;

typedef struct {
    /* What the master does with each line: true, it lets it float. */
    bool clock_floats;
    bool data_floats;
    /* The chip. */
    chip_state_t chip;
    const uint8_t *bytes;
    int count;
    int at;  /* the byte being sent */
    int bit; /* 0..7, most significant first; ACK_SLOT: it waits for the acknowledgement */
    bool acknowledged;
    /* What was seen on the lines. */
    int edges; /* level changes of either line */
    int falling_clocks;
    int starts;
    int stops;
    int hurried; /* a change of level that no half clock separated from the one before */
    bool waited;
} bus_t;

static bool chip_pulls(const bus_t *bus)
{
    switch (bus->chip) {
    case CHIP_SHORTED:
    case CHIP_ACKNOWLEDGING:
        return true;
    case CHIP_SENDING:
        if (bus->bit >= ACK_SLOT) {
            return false;
        }
        return ((bus->bytes[bus->at % bus->count] >> (7 - bus->bit)) & 1u) == 0u;
    default:
        return false;
    }
}

static bool data_level(const bus_t *bus)
{
    return bus->data_floats && !chip_pulls(bus);
}

static void changed(bus_t *bus)
{
    bus->edges++;
    if (!bus->waited) {
        bus->hurried++;
    }
    bus->waited = false;
}

static void set_clock(void *pins, bool high)
{
    bus_t *bus = pins;
    if (bus->clock_floats == high) {
        return;
    }
    bus->clock_floats = high;
    changed(bus);
    if (high) {
        /* The ninth clock's rise: the chip reads whether its byte was acknowledged. */
        if (bus->chip == CHIP_SENDING && bus->bit == ACK_SLOT) {
            bus->acknowledged = !data_level(bus);
        }
        return;
    }
    bus->falling_clocks++;
    if (bus->chip == CHIP_ACKNOWLEDGING) {
        bus->chip = CHIP_IDLE; /* its acknowledgement ends with the clock */
    } else if (bus->chip == CHIP_SENDING) {
        if (bus->bit < ACK_SLOT) {
            bus->bit++;
        } else if (bus->acknowledged) {
            bus->at++; /* acknowledged: the next byte */
            bus->bit = 0;
        } else {
            bus->chip = CHIP_IDLE; /* not acknowledged: it stops sending */
        }
    }
}

static void set_data(void *pins, bool high)
{
    bus_t *bus = pins;
    if (bus->data_floats == high) {
        return;
    }
    const bool before = data_level(bus);
    bus->data_floats = high;
    changed(bus);
    const bool after = data_level(bus);
    if (bus->clock_floats && before != after && bus->chip != CHIP_SHORTED) {
        /* The data moving while the clock is high: a start (falling) or a stop (rising). */
        if (after) {
            bus->stops++;
        } else {
            bus->starts++;
        }
        bus->chip = CHIP_IDLE;
    }
}

static bool data_is_high(void *pins)
{
    return data_level(pins);
}

static void wait_half_clock(void *pins)
{
    ((bus_t *)pins)->waited = true;
}

static bus_t bus_with(chip_state_t chip, const uint8_t *bytes, int count, int bit)
{
    return (bus_t){
        .clock_floats = true,
        .data_floats = true,
        .chip = chip,
        .bytes = bytes,
        .count = count,
        .bit = bit,
        .waited = true,
    };
}

static i2c_wires_t wires_of(bus_t *bus)
{
    return (i2c_wires_t){
        .set_clock = set_clock,
        .set_data = set_data,
        .data_is_high = data_is_high,
        .wait = wait_half_clock,
        .pins = bus,
    };
}

/* A bus nobody holds gets no edge at all: a chip cut while it was written to would take a clock
 * for one bit more of its byte. */
static void a_free_bus_is_left_alone(void)
{
    static const uint8_t k_ones[] = {0xFF};
    bus_t free_bus = bus_with(CHIP_IDLE, k_ones, 1, 0);
    i2c_wires_t wires = wires_of(&free_bus);
    int clocks = -1;
    CHECK(i2c_bus_clear(&wires, &clocks) == I2C_BUS_WAS_FREE);
    CHECK(clocks == 0);
    CHECK(free_bus.edges == 0);
    /* A chip cut on a 1 of its byte holds nothing either: the next exchange's start resets it. */
    bus_t on_a_one = bus_with(CHIP_SENDING, k_ones, 1, 3);
    wires = wires_of(&on_a_one);
    CHECK(i2c_bus_clear(&wires, &clocks) == I2C_BUS_WAS_FREE);
    CHECK(on_a_one.edges == 0);
    CHECK(i2c_bus_clear(&wires, NULL) == I2C_BUS_WAS_FREE);
}

/* Cut on any 0 of any byte, the chip lets go, the exchange is closed by one stop, and the bus is
 * left as an exchange expects it: both lines high, no chip sending. */
static void a_chip_cut_anywhere_in_a_read_lets_go(void)
{
    static const uint8_t k_reads[][3] = {
        {0x00, 0x00, 0x00}, {0x00, 0xFF, 0x00}, {0x55, 0xAA, 0x55}, {0x7F, 0x00, 0x01},
        {0xFE, 0x80, 0x00}, {0x4A, 0x15, 0x20}, {0x01, 0x00, 0xFF}, {0x80, 0x7E, 0x3C},
    };
    int freed = 0;
    for (size_t read = 0; read < sizeof k_reads / sizeof k_reads[0]; read++) {
        for (int at = 0; at < 3; at++) {
            for (int bit = 0; bit < ACK_SLOT; bit++) {
                bus_t bus = bus_with(CHIP_SENDING, k_reads[read], 3, bit);
                bus.at = at;
                if (!chip_pulls(&bus)) {
                    continue; /* cut on a 1: a free bus, played above */
                }
                const i2c_wires_t wires = wires_of(&bus);
                int clocks = 0;
                CHECK(i2c_bus_clear(&wires, &clocks) == I2C_BUS_FREED);
                CHECK(clocks >= 1 && clocks <= I2C_BUS_CLEAR_CLOCKS);
                CHECK(clocks == bus.falling_clocks);
                CHECK(bus.chip == CHIP_IDLE);
                CHECK(bus.stops == 1);
                CHECK(bus.starts == 0);
                CHECK(bus.clock_floats && bus.data_floats && data_level(&bus));
                CHECK(bus.hurried == 0);
                freed++;
            }
        }
    }
    CHECK(freed > 80);
}

/* The longest a chip takes: cut on the first bit of a byte of zeros, it lets go on the clock that
 * follows its eighth bit, where it waits for an acknowledgement nobody gives. */
static void a_byte_of_zeros_takes_eight_clocks(void)
{
    static const uint8_t k_zeros[] = {0x00, 0x00};
    bus_t bus = bus_with(CHIP_SENDING, k_zeros, 2, 0);
    const i2c_wires_t wires = wires_of(&bus);
    int clocks = 0;
    CHECK(i2c_bus_clear(&wires, &clocks) == I2C_BUS_FREED);
    CHECK(clocks == 8);
    CHECK(bus.chip == CHIP_IDLE);
    CHECK(bus.at == 0); /* it was not led into its next byte */
    /* Cut on the last bit, one clock. */
    bus_t last = bus_with(CHIP_SENDING, k_zeros, 2, 7);
    const i2c_wires_t last_wires = wires_of(&last);
    CHECK(i2c_bus_clear(&last_wires, &clocks) == I2C_BUS_FREED);
    CHECK(clocks == 1);
}

/* A chip cut while it acknowledged a byte written to it holds the line to the end of that clock. */
static void a_chip_acknowledging_lets_go(void)
{
    static const uint8_t k_none[] = {0xFF};
    bus_t bus = bus_with(CHIP_ACKNOWLEDGING, k_none, 1, 0);
    const i2c_wires_t wires = wires_of(&bus);
    int clocks = 0;
    CHECK(i2c_bus_clear(&wires, &clocks) == I2C_BUS_FREED);
    CHECK(clocks == 1);
    CHECK(bus.stops == 1 && bus.starts == 0);
    CHECK(bus.clock_floats && bus.data_floats && data_level(&bus));
    CHECK(bus.hurried == 0);
}

/* A line held for good is said, after the clocks a chip could need and no more, and both lines
 * are given back. */
static void a_line_held_for_good_is_said(void)
{
    static const uint8_t k_none[] = {0x00};
    bus_t bus = bus_with(CHIP_SHORTED, k_none, 1, 0);
    const i2c_wires_t wires = wires_of(&bus);
    int clocks = 0;
    CHECK(i2c_bus_clear(&wires, &clocks) == I2C_BUS_HELD);
    CHECK(clocks == I2C_BUS_CLEAR_CLOCKS);
    CHECK(bus.falling_clocks == I2C_BUS_CLEAR_CLOCKS);
    CHECK(bus.clock_floats && bus.data_floats);
    CHECK(bus.hurried == 0);
    CHECK(i2c_bus_clear(NULL, &clocks) == I2C_BUS_HELD);
    CHECK(clocks == 0);
}

int main(void)
{
    RUN(a_free_bus_is_left_alone);
    RUN(a_chip_cut_anywhere_in_a_read_lets_go);
    RUN(a_byte_of_zeros_takes_eight_clocks);
    RUN(a_chip_acknowledging_lets_go);
    RUN(a_line_held_for_good_is_said);
    return test_summary("test_i2c_bus_clear");
}

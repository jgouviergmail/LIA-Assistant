/*
 * board - freeing an I2C bus a chip still holds, before anything talks on it.
 *
 * A restart may fall in the middle of an exchange. A chip that was being read then goes on
 * sending: it keeps the data line low until it is clocked to the end of its byte, however long
 * that takes (the power manager, cut in a reading, was lost at 38 of the 60 starts that followed:
 * bench of 2026-12-22). With the line low no exchange can begin, and the first one a start makes
 * is the power manager's own, reported absent for the whole session. This is the bus clear of the
 * I2C-bus specification (UM10204, § 3.1.16): the clock is pulsed until the chip lets go of the
 * data, then the exchange is closed by a stop. Pure (no ESP-IDF): the port lends its two pins.
 */
#pragma once

#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

/** The clocks a chip may take to let go: the eight bits of the byte it was sending, and the
 *  acknowledgement it then waits for and does not get. */
#define I2C_BUS_CLEAR_CLOCKS 9

/** The bus's two lines, open-drain: `high` lets a line float (its pull-up raises it unless a chip
 *  holds it), `wait` lasts half a clock. */
typedef struct {
    void (*set_clock)(void *pins, bool high);
    void (*set_data)(void *pins, bool high);
    bool (*data_is_high)(void *pins);
    void (*wait)(void *pins);
    void *pins;
} i2c_wires_t;

typedef enum {
    I2C_BUS_WAS_FREE, /* the data line was high: nothing was sent on the bus */
    I2C_BUS_FREED,    /* a chip held the data line, and let go of it */
    I2C_BUS_HELD,     /* the data line stays low: no chip can be talked to */
} i2c_bus_cleared_t;

/**
 * @brief Frees the bus when a chip holds its data line; both lines are left floating.
 *
 * A free bus is left alone, without an edge: a chip cut while it was written to holds nothing,
 * and the start of the next exchange is what resets it (a clock here would give it one bit more).
 *
 * @param wires   The two lines, floating when called.
 * @param clocks  Out, may be NULL: the clocks sent, 0 on a free bus.
 */
i2c_bus_cleared_t i2c_bus_clear(const i2c_wires_t *wires, int *clocks);

#ifdef __cplusplus
}
#endif

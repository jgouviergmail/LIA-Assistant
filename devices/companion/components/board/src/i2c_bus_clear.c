/* Freeing an I2C bus a chip still holds (board/i2c_bus_clear.h). */
#include "board/i2c_bus_clear.h"

#include <stddef.h>

i2c_bus_cleared_t i2c_bus_clear(const i2c_wires_t *wires, int *clocks)
{
    int sent = 0;
    if (clocks != NULL) {
        *clocks = 0;
    }
    if (wires == NULL) {
        return I2C_BUS_HELD;
    }
    void *pins = wires->pins;
    if (wires->data_is_high(pins)) {
        return I2C_BUS_WAS_FREE;
    }
    /* Each fall of the clock moves the chip to the next bit of its byte, where it holds the line
     * (a 0) or not (a 1, or the acknowledgement it waits for after the eighth). */
    bool free = false;
    while (!free && sent < I2C_BUS_CLEAR_CLOCKS) {
        wires->set_clock(pins, false);
        wires->wait(pins);
        sent++;
        free = wires->data_is_high(pins);
        if (!free) {
            wires->set_clock(pins, true);
            wires->wait(pins);
        }
    }
    if (clocks != NULL) {
        *clocks = sent;
    }
    if (!free) {
        return I2C_BUS_HELD;
    }
    /* A stop, in the very bit the chip leaves the line to the master: the data taken low under
     * a low clock, then let go once the clock is high. */
    wires->set_data(pins, false);
    wires->wait(pins);
    wires->set_clock(pins, true);
    wires->wait(pins);
    wires->set_data(pins, true);
    wires->wait(pins);
    return I2C_BUS_FREED;
}

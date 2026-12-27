/*
 * board - the pads a board leaves unused. A pad left as the chip starts it is an open input: it
 * draws when it floats, and the chip restarts on waking from a sleep when such a pad takes an
 * electrostatic pulse (ESP-IDF's CONFIG_ESP_SLEEP_GPIO_RESET_WORKAROUND, whose own answer, every
 * pad cut off at each sleep, would let go of the panel's bus and of the amplifier a hundred
 * times a second). The port switches the input of each unused pad off once, for good: what a
 * board uses keeps its state through a sleep, what it does not use is no input at all.
 *
 * Never among them: the pads of the console's USB link, and those of the chip's flash and extra
 * memory.
 *
 * Pure: the port names the pads its board uses and switches the others off.
 */
#pragma once

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/** The chip's pads are numbered under this (an ESP32-S3: 0 to 48, 22 to 25 not there). */
#define BOARD_PADS 49

/**
 * @brief The pads a board leaves unused, one bit each (bit n: pad n).
 *
 * @param used  The pads the board uses; a line it does not have (negative) and a number that is
 *              no pad are passed over.
 * @param count How many are named.
 */
uint64_t board_pads_unused(const int8_t *used, size_t count);

#ifdef __cplusplus
}
#endif

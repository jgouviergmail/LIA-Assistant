/*
 * sys - the device's small memory across restarts (the person's choices made on the device,
 * such as the volume), in the flash's key-value partition. To read it as to write it, a task
 * needs a stack in internal RAM: one whose stack is in PSRAM is refused, and the log says so.
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "esp_err.h"

#ifdef __cplusplus
extern "C" {
#endif

/** @brief Open the memory; one the firmware cannot read is cleared and opened again. */
esp_err_t store_init(void);

/** @brief A small number kept under `key`, or `fallback` when none is (or it cannot be read). */
uint8_t store_get_u8(const char *key, uint8_t fallback);

/** @brief Keep a small number under `key` (written only when it changed). */
esp_err_t store_set_u8(const char *key, uint8_t value);

/**
 * @brief The text kept under `key`, into `out`; false (and "") when none is, or it does not fit.
 */
bool store_get_str(const char *key, char *out, size_t size);

/** @brief Keep a text under `key`. */
esp_err_t store_set_str(const char *key, const char *value);

/** @brief Forget what `key` holds (nothing kept: done). */
esp_err_t store_erase(const char *key);

/**
 * @brief How full the memory is, in its entries of 32 bytes (a number takes one; a text one, and
 *        one more for each 32 bytes of it): those used, and those still free to write.
 * @return False, both left as they were, when it cannot be read.
 */
bool store_room(size_t *used, size_t *available);

#ifdef __cplusplus
}
#endif

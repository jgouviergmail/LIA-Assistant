/*
 * sys - the device's small memory across restarts (the person's choices made on the device,
 * such as the volume), in the flash's key-value partition.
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
 *        The flash is only read: any task.
 */
bool store_get_str(const char *key, char *out, size_t size);

/** @brief Keep a text under `key`. It writes the flash: a task whose stack is internal RAM only. */
esp_err_t store_set_str(const char *key, const char *value);

/** @brief Forget what `key` holds (nothing kept: done). Internal-RAM stack only, as above. */
esp_err_t store_erase(const char *key);

#ifdef __cplusplus
}
#endif

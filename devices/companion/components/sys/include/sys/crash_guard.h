/*
 * sys - what the restarts say (spec § 6.10). A crash soon after a start,
 * SYS_EARLY_CRASHES_FOR_SAFE_MODE times in a row, and the device starts in a safe mode: no
 * network, no audio, the eyes alive, a notice saying so. A start survives once it lived
 * SYS_EARLY_CRASH_WINDOW_MS: its crash, if one comes, is counted alone. A restart asked on purpose (the person, upkeep), power and the host (a
 * flash, a monitor) start the count over. A restart upkeep asks is quiet: the start after it
 * shows nothing of its own (no « Starting up… »), the eyes come back as the hour wants them.
 *
 * Pure code: the memory that survives a restart (RTC, not initialised at start) is the caller's;
 * the port reads the restart's reason. A memory the guard did not write is never trusted.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/** Why the device started, as the hardware tells it. */
typedef enum {
    RESTART_POWER = 0, /**< Power on, or a reason it cannot tell. */
    RESTART_HOST,      /**< The reset line, the USB host or the debugger. */
    RESTART_SOFTWARE,  /**< The firmware restarted: on purpose only if it said so first. */
    RESTART_FAULT,     /**< A panic, a watchdog, a power drop, a locked core. */
} restart_kind_t;

typedef enum {
    BOOT_NORMAL = 0,
    BOOT_SAFE, /**< No network, no audio: the eyes live, a notice says so. */
} boot_mode_t;

/** What survives a restart; the caller places it in memory a restart keeps. */
typedef struct {
    uint32_t magic;         /**< The guard's own mark: anything else is read as empty. */
    uint32_t early_crashes; /**< In a row, each before its start survived. */
    uint32_t clean_asked;   /**< The next software restart was asked on purpose. */
    uint32_t quiet_asked;   /**< ... and the start after it is quiet. */
    uint32_t quiet_start;   /**< This start was asked quiet. */
} crash_memory_t;

/** @brief At start: the mode the device starts in, the count kept for the next start. */
boot_mode_t crash_guard_start(crash_memory_t *memory, restart_kind_t kind);

/** @brief The start lived its window: a crash from now on is counted alone. */
void crash_guard_survived(crash_memory_t *memory);

/** @brief Said just before a restart asked on purpose: it is no crash. `quiet`: the start that
 *  follows shows nothing of its own (an upkeep restart). */
void crash_guard_clean_restart(crash_memory_t *memory, bool quiet);

/** @brief Whether this start was asked quiet (after crash_guard_start). */
bool crash_guard_quiet(const crash_memory_t *memory);

#ifdef __cplusplus
}
#endif

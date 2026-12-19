/* sys - what the restarts say (see crash_guard.h). */
#include "sys/crash_guard.h"

#include <stdbool.h>

#include "constants.h"

/* The guard's mark: a memory without it is one a power loss (or a firmware of another layout:
 * "LIAC" had no quiet start) left. */
#define CRASH_MEMORY_MAGIC 0x4C494144u /* "LIAD" */
#define CLEAN_ASKED 0x434C4E21u        /* "CLN!": any other value is no request */
#define QUIET_ASKED 0x51555421u        /* "QUT!": likewise */

boot_mode_t crash_guard_start(crash_memory_t *memory, restart_kind_t kind)
{
    if (memory->magic != CRASH_MEMORY_MAGIC) {
        *memory = (crash_memory_t){.magic = CRASH_MEMORY_MAGIC};
    }
    const bool clean = memory->clean_asked == CLEAN_ASKED;
    const bool quiet = clean && memory->quiet_asked == QUIET_ASKED;
    memory->clean_asked = 0; /* a request serves one restart */
    memory->quiet_asked = 0;
    memory->quiet_start = kind == RESTART_SOFTWARE && quiet ? QUIET_ASKED : 0u;
    if (kind == RESTART_POWER || kind == RESTART_HOST ||
        (kind == RESTART_SOFTWARE && clean)) {
        memory->early_crashes = 0;
    } else {
        memory->early_crashes++;
    }
    return memory->early_crashes >= SYS_EARLY_CRASHES_FOR_SAFE_MODE ? BOOT_SAFE : BOOT_NORMAL;
}

void crash_guard_survived(crash_memory_t *memory)
{
    memory->early_crashes = 0;
}

void crash_guard_clean_restart(crash_memory_t *memory, bool quiet)
{
    memory->clean_asked = CLEAN_ASKED; /* the memory is the guard's: start marked it */
    memory->quiet_asked = quiet ? QUIET_ASKED : 0u;
}

bool crash_guard_quiet(const crash_memory_t *memory)
{
    return memory->magic == CRASH_MEMORY_MAGIC && memory->quiet_start == QUIET_ASKED;
}

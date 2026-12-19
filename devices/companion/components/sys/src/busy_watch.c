/* sys - the watch over tasks that may block long (see busy_watch.h). */
#include "sys/busy_watch.h"

#include <stdatomic.h>
#include <stdbool.h>
#include <stddef.h>

typedef struct {
    const char *name;
    atomic_bool busy;
    atomic_uint since_ms;
    atomic_uint deadline_ms;
} entry_t;

static entry_t s_entries[BUSY_WATCH_MAX];
static atomic_int s_count;

static entry_t *entry_of(int id)
{
    return id >= 0 && id < atomic_load(&s_count) ? &s_entries[id] : NULL;
}

int busy_watch_add(const char *name)
{
    const int id = atomic_fetch_add(&s_count, 1);
    if (id >= BUSY_WATCH_MAX) {
        atomic_fetch_sub(&s_count, 1);
        return -1;
    }
    s_entries[id].name = name;
    return id;
}

void busy_watch_begin(int id, uint32_t now_ms, uint32_t deadline_ms)
{
    entry_t *entry = entry_of(id);
    if (entry != NULL) {
        atomic_store(&entry->since_ms, now_ms);
        atomic_store(&entry->deadline_ms, deadline_ms);
        atomic_store(&entry->busy, true);
    }
}

void busy_watch_end(int id)
{
    entry_t *entry = entry_of(id);
    if (entry != NULL) {
        atomic_store(&entry->busy, false);
    }
}

const char *busy_watch_overdue(uint32_t now_ms)
{
    const int count = atomic_load(&s_count);
    for (int i = 0; i < count && i < BUSY_WATCH_MAX; i++) {
        entry_t *entry = &s_entries[i];
        /* Unsigned difference: right across the clock wrapping round. */
        if (atomic_load(&entry->busy) &&
            now_ms - atomic_load(&entry->since_ms) >= atomic_load(&entry->deadline_ms)) {
            return entry->name;
        }
    }
    return NULL;
}

void busy_watch_reset(void)
{
    for (int i = 0; i < BUSY_WATCH_MAX; i++) {
        atomic_store(&s_entries[i].busy, false);
        s_entries[i].name = NULL;
    }
    atomic_store(&s_count, 0);
}

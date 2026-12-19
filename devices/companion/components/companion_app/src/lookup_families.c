/* companion_app - the kind of work a lookup in flight does (see lookup_families.h). */
#include "companion_app/lookup_families.h"

#include <stddef.h>
#include <string.h>

#define PENDING_MAX ((int)(sizeof(((lookup_families_t *)0)->pending) / sizeof(lookup_pending_t)))

uint32_t lookup_key(const char *words)
{
    /* FNV-1a, 32 bits. */
    uint32_t hash = 2166136261u;
    for (const char *c = words != NULL ? words : ""; *c != '\0'; c++) {
        hash ^= (uint8_t)*c;
        hash *= 16777619u;
    }
    return hash != 0 ? hash : 1;
}

void lookup_families_init(lookup_families_t *families)
{
    memset(families, 0, sizeof(*families));
}

void lookup_families_asked(lookup_families_t *families, uint32_t call, uint32_t tool)
{
    /* A free place, else the oldest call is let go (the door holds no more anyway). */
    int place = 0;
    for (int i = 0; i < PENDING_MAX; i++) {
        if (families->pending[i].call == 0) {
            place = i;
            break;
        }
        if (families->pending[i].order < families->pending[place].order) {
            place = i;
        }
    }
    families->pending[place] = (lookup_pending_t){
        .call = call,
        .tool = tool,
        .order = ++families->asked,
    };
}

static lookup_known_t *known_tool(lookup_families_t *families, uint32_t tool)
{
    for (int i = 0; i < LOOKUP_TOOLS_KNOWN_MAX; i++) {
        if (families->known[i].tool == tool) {
            return &families->known[i];
        }
    }
    return NULL;
}

void lookup_families_answered(lookup_families_t *families, uint32_t call, lookup_family_t family)
{
    for (int i = 0; i < PENDING_MAX; i++) {
        if (families->pending[i].call != call) {
            continue;
        }
        const uint32_t tool = families->pending[i].tool;
        families->pending[i] = (lookup_pending_t){0};
        lookup_known_t *known = known_tool(families, tool);
        if (known == NULL) {
            known = &families->known[families->next_known];
            families->next_known = (families->next_known + 1) % LOOKUP_TOOLS_KNOWN_MAX;
            known->tool = tool;
        }
        known->family = family;
        return;
    }
}

void lookup_families_withdraw(lookup_families_t *families, uint32_t call)
{
    for (int i = 0; i < PENDING_MAX; i++) {
        if (families->pending[i].call == call) {
            families->pending[i] = (lookup_pending_t){0};
            return;
        }
    }
}

lookup_family_t lookup_families_now(const lookup_families_t *families)
{
    const lookup_pending_t *latest = NULL;
    for (int i = 0; i < PENDING_MAX; i++) {
        const lookup_pending_t *p = &families->pending[i];
        if (p->call != 0 && (latest == NULL || p->order > latest->order)) {
            latest = p;
        }
    }
    if (latest == NULL) {
        return LOOKUP_FAMILY_UNKNOWN;
    }
    for (int i = 0; i < LOOKUP_TOOLS_KNOWN_MAX; i++) {
        if (families->known[i].tool == latest->tool) {
            return families->known[i].family;
        }
    }
    return LOOKUP_FAMILY_UNKNOWN;
}

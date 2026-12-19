/*
 * companion_app - the kind of work a lookup in flight does, for the eyes' looking-up variant
 * (spec § 6.4). LIA names a lookup's family when it answers it, and the family is the tool's own
 * (its catalogue entry decides it): what LIA said of a tool earlier in the session is what the
 * eyes show the next time that tool runs. A tool not answered yet stays unknown, never guessed.
 *
 * Pure code. Calls and tools are held as keys (a hash of their words: lookup_key's, never 0, the
 * free mark), so the memory stays a few hundred bytes.
 */
#pragma once

#include <stdint.h>

#include "companion_app/eye_mapping.h"
#include "constants.h"

#ifdef __cplusplus
extern "C" {
#endif

/** Tools whose kind is remembered in a session; the oldest learnt is forgotten first. */
#define LOOKUP_TOOLS_KNOWN_MAX 16

typedef struct {
    uint32_t call; /**< 0: a free place. */
    uint32_t tool;
    uint32_t order; /**< When it was asked: the latest shows. */
} lookup_pending_t;

typedef struct {
    uint32_t tool; /**< 0: a free place. */
    lookup_family_t family;
} lookup_known_t;

typedef struct {
    lookup_pending_t pending[LIA_TOOLS_PENDING_MAX];
    lookup_known_t known[LOOKUP_TOOLS_KNOWN_MAX];
    int next_known; /**< Where the next tool learnt goes, round. */
    uint32_t asked; /**< Calls asked so far: their order. */
} lookup_families_t;

/** @brief A call's or a tool's key: never 0 (the free mark), NULL read as "". */
uint32_t lookup_key(const char *words);

void lookup_families_init(lookup_families_t *families);

/** @brief The door took the call `call` for the tool `tool`. */
void lookup_families_asked(lookup_families_t *families, uint32_t call, uint32_t tool);

/** @brief LIA answered `call`: its tool's family is learnt (a call not asked teaches nothing). */
void lookup_families_answered(lookup_families_t *families, uint32_t call, lookup_family_t family);

/** @brief The door could not take `call`: it is let go, and teaches nothing. */
void lookup_families_withdraw(lookup_families_t *families, uint32_t call);

/** @brief The family of the latest call in flight, as LIA named it for its tool; UNKNOWN when
 *  that tool was not answered yet in the session, or when no call is in flight. */
lookup_family_t lookup_families_now(const lookup_families_t *families);

#ifdef __cplusplus
}
#endif

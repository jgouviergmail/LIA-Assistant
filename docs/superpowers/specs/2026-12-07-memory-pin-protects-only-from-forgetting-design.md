# A memory's pin protects it from forgetting, and from nothing else — design

**Date**: 2026-12-07 · **Status**: approved by the owner in conversation · **Size**: medium

## Intent

The owner's request, in three messages:

1. Every memory or directive is **pinned when it is created**, whoever creates it: the
   person (the settings form, a creation card they confirm in the chat, an import) or LIA
   (the automatic extraction that follows a discussion).
2. The person **unpins** a memory when they accept that it fades with time, according to
   its use.
3. A pinned memory or directive **keeps receiving maintenance**: update, correction,
   retirement, deduplication. The pin protects it from forgetting (the retention purge)
   and from nothing else.

This returns the pin to its original meaning (ADR-013: never deleted by the automatic
purge). The pin had since come to mean "user-locked", too: no automated correction, and
no merge.

## Goals

- Pinned at creation, through every creation path (`MemoryService.create_memory` is the
  only constructor of a `Memory` row).
- The pin is read by the retention purge alone (`should_purge`, `classify_purge_risk`,
  the cleanup delete).
- No category-specific maintenance rule. The 2026-09-10 arbitration's directive
  protection is withdrawn, so a directive is corrected, deduplicated and retired like
  any fact. When unpinned, it fades like any fact.
- No row changes its forgetting behaviour by surprise. Every active `procedural` row is
  pinned by the migration: its category protection was its only shield against the
  purge.
- Deduplication stays bounded although nothing fades by itself any more.

## Non-goals

- A pin switch in the creation form: the person unpins afterwards, as asked.
- Pinning the existing non-procedural rows: they keep their state, and the purge-risk
  badge already names the ones that may fade.
- An "author" column to make the person's wording win a merge.
- A bulk unpin action.

## Anti-goals

- A pin that locks a memory against corrections or merges.
- A correction or a merge that silently reverses the person's pin choice.
- A deduplication whose daily cost grows with the square of a store that no longer
  shrinks.

## Approaches

- **Chosen: one flag, one meaning.** `pinned` keeps its column and loses its lock
  semantics everywhere they were read: the extractor's update and delete, the service's
  `invalidate_memory` and `supersede_with_update`, the consolidation SQL and its
  re-check, the extraction prompt's `[PINNED]` rule.
- Rejected: two flags (`pinned` against forgetting, `locked` against maintenance). The
  owner wants no lock at all.
- Rejected: keeping "the extractor never retires a directive". It is a category
  exception, and it fabricated "rules" such as "you may suggest X" once a rule was
  revoked.

## Decisions

1. **Creation.** `memories/protection.py` declares the creation pin (`True`) once. The
   service applies it, and the assistant's creation draft shows it and re-checks it at
   execution. An import keeps the pin the file states; a file that states none gets the
   creation pin.
2. **A correction inherits its predecessor's pin.** `supersede_with_update` creates the
   successor with `memory.pinned`, so an unpin survives maintenance.
3. **A merge keeps a pin if either memory had one.** `merge_unchanged_candidates` sets
   `survivor.pinned = survivor.pinned OR loser.pinned` in the merge's transaction.
4. **Directives.** The extractor may `delete` (soft-retire) a `procedural` memory, but
   only on an explicit revocation by the person, never on a one-off exception. The
   prompt states this, and the extractor's per-run delete cap still applies.
5. **Incremental deduplication.** A new nullable column `memories.consolidation_checked_at`
   marks when a memory was last compared with its neighbours. NULL means "to compare":
   created, imported, a successor, or edited. Each run takes the account's unchecked
   active rows, oldest first. For each one it reads its near-duplicates (same account,
   active, exact cosine similarity at or above the threshold, through the same exact
   expression the job uses today) and examines each pair under the existing rules
   (category, emotional divergence, survivor cascade, guarded merge).
   - A row is stamped once all its pairs were examined and none of its merges was
     withdrawn by a concurrent change.
   - `MEMORY_CONSOLIDATION_MAX_PAIRS_PER_USER` keeps bounding the pairs examined per
     account and run; its description is corrected (it said "fusions").
   - One transaction per account instead of one for the whole job.
   - The first run after deployment compares every row once, which is today's daily
     cost; after that, the cost follows the new rows.
6. **Migration.** Add `consolidation_checked_at`, and pin every active `procedural` row.
   The downgrade drops the column and keeps the pins: the rows it pinned cannot be told
   apart from rows that were already pinned (precedent: `b62a8d193f04`).
7. **Every surface that states the pin's meaning follows:**
   - the extraction prompt and its `[PINNED]` tag, the assistant's tool descriptions and
     its confirmation notes (six languages);
   - the creation dialog (one sentence), the directive note under the category, the
     onboarding tip;
   - the FAQ, the landing page, the how guide and the functional map (six languages);
   - the env template comments;
   - a new ADR (ADR-405), with amendment pointers in ADR-235 and ADR-236,
     LONG_TERM_MEMORY.md, docs/INDEX.md and the decision history map.

## Accepted limits

- Forgetting becomes the person's decision: a pinned memory never fades. A past event
  stays until a conversation corrects it, and is recalled with its date.
- Maintenance may misread a correction or a retirement on a pinned memory. The previous
  version stays in the supersession trail for its retention window, and the extractor's
  deletes per run are capped.
- A merge keeps the more important or more complete wording, not necessarily the
  person's.

## Left to the builder

The batch order, the exact queries (checked with `EXPLAIN` on the development database),
the test layout, the wording in six languages, and the history-map chapter of ADR-405.

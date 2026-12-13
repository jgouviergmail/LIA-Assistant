# ADR-405: A memory's pin protects it from forgetting, and from nothing else

**Status:** Accepted, 2026-12-07. Owner request of 2026-12-07, in three messages:
- every memory or directive is pinned when it is created, whether the person creates it or
  the extraction learns it from a discussion;
- the person unpins one to let it fade with time according to its use;
- a pinned memory or directive keeps receiving maintenance: update, deduplication, correction.

Design: [the design note](../superpowers/specs/2026-12-07-memory-pin-protects-only-from-forgetting-design.md).
Journal: [the plan](../superpowers/plans/2026-12-07-memory-pin-protects-only-from-forgetting.md).
Amends [ADR-235](ADR-235-memory-supersession-trail.md) and
[ADR-236](ADR-236-procedural-memory.md) (amendment of 2026-10-05), withdraws the owner
arbitration of 2026-09-10 on directives, and returns the pin to the meaning
[ADR-013](ADR-013-LangMem-Long-Term-Memory.md) gave it.

## Context

ADR-013 defined the pin as one thing: a pinned memory is never deleted by the automatic purge.
Over time it came to mean "user-locked" as well:

- the extractor skipped every update and delete of a pinned row, and told the model so through
  a `[PINNED]` tag. A fact that contradicted a pinned memory was stored beside it, and the old
  one stayed. A person who typed « Ma fille s'appelle Emma » and later said « elle s'appelle
  Elsa, pas Emma » kept the wrong name.
- the daily consolidation excluded pinned rows at SQL level (ADR-235's consequences), so two
  pinned near-duplicates were never merged.

Directives carried a second lock of their own, the owner arbitration of 2026-09-10: a
`procedural` memory was never purged, never paired by the consolidation and never retired by
the extractor, whatever its pin. The amendment of 2026-10-05 then pinned new directives at
creation and left every other category unpinned.

So a row could hold two locks, and the pin blocked the very corrections the person asked for.
The owner's request removes both.

## Decision

1. **Every memory is pinned at creation.** `memories/protection.PINNED_AT_CREATION` is declared
   once. `MemoryService.create_memory`, the only constructor of a memory row, applies it to
   every path:
   - the settings form;
   - the assistant's creation card, which shows the pin and re-checks it at execution;
   - an import that states no pin (a file that states one keeps it);
   - the automatic extraction.
2. **The pin is read by forgetting alone.** Only `retention.should_purge`,
   `retention.classify_purge_risk` and the cleanup's conditional delete read it.
3. **Maintenance reaches every memory.**
   - The extractor supersedes (update) and invalidates (delete) a pinned row or a directive
     like any other.
   - The consolidation pairs pinned rows and directives.
   - No category rule remains: `PROTECTED_CATEGORIES`, `is_protected_from_deletion` and
     `automated_edit_refusal` are gone.
   - The extraction prompt no longer tags pins. It retires a directive only on an explicit
     revocation by the person; a one-off exception changes nothing, and a different rule is an
     update. An unpinned directive fades like any memory.
4. **Maintenance never reverses the person's pin.** A correction's successor inherits its
   predecessor's pin. A merge leaves the survivor pinned if either memory was, set in the
   merge's own statements under the row locks.
5. **No row changes its forgetting behaviour by surprise.** Migration `77a522764a21` pins every
   active `procedural` row, because the category shield was its only protection from the purge.
   That includes rows a person had unpinned: under the old rule, unpinning lifted the lock on
   automated edits, never the purge shield. The downgrade keeps the pins, since the rows it
   pinned cannot be told apart.
6. **Deduplication is incremental.** Nothing fades by itself any more, so the store only grows,
   while the daily consolidation compared every pair of an account (cost n²).
   - `memories.consolidation_checked_at` marks when a memory was last compared; NULL means "to
     compare".
   - A pass reads the account's unchecked rows, oldest first. It compares each with its exact
     near-duplicates (a SQL join on the memory's own row, never the HNSW order, checked with
     `EXPLAIN`), examines each pair under the unchanged rules, and stamps the row once every pair
     was examined and none of its merges was withdrawn.
   - An edit of the content, the category or the emotional weight clears the stamp.
   - The stamp writes `updated_at` back as it was.
   - The pass runs one transaction per account.
   - `MEMORY_CONSOLIDATION_MAX_PAIRS_PER_USER` bounds the pairs examined per account and run; a
     row with an unexamined pair waits for the next run.

## Consequences

- **Forgetting becomes the person's decision.** A pinned memory never fades. A past event stays
  until a conversation corrects it, and is recalled with its date. The purge-risk badge names
  the unpinned memories that may fade.
- **Maintenance may misread a correction or a retirement on a pinned memory.** The previous
  version stays in the supersession trail for its retention window, and the extractor's deletes
  per run are capped.
- **A merge keeps the more important or the more complete wording**, not necessarily the
  person's.
- **The first consolidation after deployment compares every row once**, which is what every run
  did until now. After that, a run costs the new and edited rows.
- **Existing non-procedural rows keep their state**: the creation pin applies to new rows only.

### Rejected

- A second flag, `locked`, beside the pin: the owner wants no lock at all.
- Keeping "the extractor never retires a directive": it is a category exception, and it
  fabricated rules such as « tu peux me proposer X » once a rule was revoked.

## Proofs

- `apps/api/tests/unit/domains/memories/test_creation_pin.py` — every category pinned at
  creation; a correction keeps its predecessor's pin.
- `apps/api/tests/unit/domains/memories/test_pin_protects_only_from_forgetting.py` — forgetting
  reads the pin alone; maintenance retires and corrects pinned memories and directives; the
  extractor reads no pin (AST).
- `apps/api/tests/unit/domains/memories/test_consolidation_stamp.py` — which edits clear the
  comparison stamp.
- `apps/api/tests/unit/infrastructure/scheduler/test_memory_consolidation.py` — the settling of
  one account: budget, pending rows, withdrawn merges, consumed rows.
- `apps/api/tests/integration/test_memory_consolidation_incremental.py` — on PostgreSQL: rows
  compared and stamped, checked pairs not compared again, a row created during the run left
  unchecked, an edited row compared again, pinned directives deduplicated, one failing account
  isolated.
- `apps/api/tests/integration/test_memory_merge_pin_race.py` — a pinned pair is merged; the
  survivor keeps either pin.
- `apps/api/tests/integration/test_memory_cleanup_pin_race.py` — an unpinned directive is
  purged like any fact.
- `apps/api/tests/integration/test_memory_pin_only_forgetting_migration.py` — the migration
  pins active directives only, twice over, and its downgrade keeps the pins.

## Amendment — a fact lasts or passes (2026-12-10, ADR-415)

[ADR-415](ADR-415-A-Fact-Lasts-Or-Passes-And-Directives-Are-Always-Read.md) keeps this
decision's core (the pin protects from forgetting and from nothing else; maintenance reaches
every memory and never reverses a pin) and changes three of its points:

- **Point 1.** A fact the extraction learns is no longer always born pinned: a judgement may
  read it as passing, and it is then born unpinned. Whatever the person creates themselves is
  still born pinned, and a doubt keeps the pin.
- **Point 2.** The retention formula is gone. The pin is read by one rule,
  `memories/forgetting`: an unpinned fact fades N days after its last recall, N the person's
  own setting, through the trail where it stays restorable. The purge-risk badge is replaced
  by the day the fact fades.
- **Point 3, last sentence.** A directive is always pinned and is read at every turn: it no
  longer fades, and the pin's door refuses to remove its pin.

Two proofs listed above changed with it: `test_memory_cleanup_pin_race.py` now proves, on two
connections, that a pin or a recall committed while the nightly statement waits withdraws
that fact; `test_pin_protects_only_from_forgetting.py` proves the pin against the day a fact
fades.

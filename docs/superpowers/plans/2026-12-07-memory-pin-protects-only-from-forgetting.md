# A Memory's Pin Protects Only From Forgetting — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every memory is pinned at creation; the pin protects only from the retention purge; maintenance (correction, retirement, deduplication) reaches every memory and directive; deduplication becomes incremental.

**Architecture:** One creation constant read by the only row constructor (`MemoryService.create_memory`) and by the assistant's creation draft. The lock semantics of `pinned` and the category protection of `procedural` are removed from every reader except the retention purge. The daily consolidation compares only memories not yet compared (`consolidation_checked_at IS NULL`) with their exact near-duplicates, one transaction per account.

**Tech Stack:** FastAPI, SQLAlchemy 2 async, PostgreSQL + pgvector, Alembic, pytest (unit + testcontainers integration), Next.js 16 / react-i18next / vitest.

**Spec:** `docs/superpowers/specs/2026-12-07-memory-pin-protects-only-from-forgetting-design.md`

## Global Constraints

- No git action: never stage or commit; the owner indexes. List every new file in the final report.
- MyPy strict, Black 100, Ruff; Google docstrings; `structlog` facts only (ids, counts, codes — never content, never `str(e)`).
- Cyclomatic complexity < 15 per function; the SLOC and CC baselines only shrink.
- Six locales with strict key parity (en, fr, de, es, it, zh; backend `zh-CN`); prompts in `prompts/v1/` only; model-facing text in technical English.
- Integration tests run on the host with testcontainers and `--no-cov`, never inside `lia-api-dev`.
- Migration `down_revision = "fe468ff245d8"` (current single head).
- `MEMORY_CONSOLIDATION_MAX_PAIRS_PER_USER` keeps its name and default (50), and now means "pairs examined per account and run".

## Review Focus

1. A memory created while the job runs (after the unchecked read) must stay unchecked → Task 3, `test_a_memory_created_during_the_run_stays_unchecked`.
2. A checked memory whose text, category or emotional weight the person edits must be compared again → Task 3, `test_an_edit_marks_the_memory_to_compare_again` + `test_an_edited_checked_memory_is_compared_on_the_next_run`.
3. A merge withdrawn by a concurrent change leaves both rows unchecked, retried next run → Task 3, `test_a_withdrawn_merge_leaves_its_row_unchecked`.
4. Maintenance never reverses the person's pin choice (correction of an unpinned row stays unpinned; a pinned loser pins its survivor) → Task 2, `test_a_correction_keeps_its_predecessors_pin`, `test_a_pinned_loser_pins_its_survivor`.
5. A failing account rolls back alone; other accounts are consolidated → Task 3, `test_one_failing_account_does_not_stop_the_others`.

---

### Task 1: Schema — the comparison stamp and the directives' pins

**Files:**
- Modify: `apps/api/src/domains/memories/models.py` (column after `pinned`; docstring Attributes)
- Create: `apps/api/alembic/versions/2026_12_07_1700-<rev>_memory_pin_only_forgetting.py`
- Test: `apps/api/tests/integration/test_memory_pin_only_forgetting_migration.py`

**Interfaces:**
- Produces: `Memory.consolidation_checked_at: Mapped[datetime | None]` (`DateTime(timezone=True)`, nullable, comment `"When the daily consolidation last compared this memory with its neighbours; NULL = to compare."`).

- [ ] **Step 1: Write the failing migration test** (pattern: `tests/integration/test_application_commands_migration.py`): seed four rows (active unpinned `procedural`, invalidated unpinned `procedural`, active unpinned `personal`, active pinned `personal`), run `downgrade()` then `upgrade()` twice with `op` bound to the test connection, and assert:
  - the column exists, is nullable, and matches the ORM column;
  - after upgrade, only the active `procedural` row changed to `pinned = true`;
  - the invalidated directive and both `personal` rows keep their pin;
  - `downgrade()` drops the column and keeps the pins.
- [ ] **Step 2: Run it**: `cd apps/api && .venv/Scripts/pytest tests/integration/test_memory_pin_only_forgetting_migration.py --no-cov -v` → FAIL (no migration file).
- [ ] **Step 3: Write the migration:**
  - `upgrade()`: `op.add_column("memories", sa.Column("consolidation_checked_at", sa.DateTime(timezone=True), nullable=True, comment=...))`, then `UPDATE memories SET pinned = true WHERE category = 'procedural' AND invalidated_at IS NULL AND pinned = false`.
  - `downgrade()`: drop the column; docstring says why the pins stay (precedent `b62a8d193f04`).
  - Add the model column.
- [ ] **Step 4: Re-run the test** → PASS. Then `task db:migrate:replay-check` → exit 0, single head.

### Task 2: The pin policy — pinned at creation, no lock, no category exception

**Files:**
- Modify: `apps/api/src/domains/memories/protection.py` (rewrite: doctrine docstring + `PINNED_AT_CREATION`)
- Modify: `apps/api/src/domains/memories/service.py` (`create_memory`, `invalidate_memory`, `supersede_with_update`)
- Modify: `apps/api/src/domains/memories/retention.py` (`should_purge`, `classify_purge_risk`)
- Modify: `apps/api/src/domains/memories/cleanup_commands.py`
- Modify: `apps/api/src/domains/memories/consolidation_commands.py` (`_still_eligible`, OR pins in `merge_unchanged_candidates`)
- Modify: `apps/api/src/domains/memories/repository.py` (`find_consolidation_pairs`: drop pinned and category filters; Task 3 replaces it)
- Modify: `apps/api/src/infrastructure/scheduler/memory_cleanup.py` (docstrings)
- Modify: `apps/api/src/domains/agents/services/memory_extractor.py` (update and delete branches)
- Modify: `apps/api/src/domains/agents/services/memory_extraction_context.py` (no `[PINNED]` tag)
- Modify: `apps/api/src/domains/agents/prompts/v1/memory_extraction_prompt.txt` (lines 59 and 75)
- Modify: `apps/api/src/domains/agents/application/memory_creation.py`
- Test: rewrite `tests/unit/domains/memories/test_creation_pin.py`
- Test: delete `tests/unit/domains/memories/test_protected_categories.py` and create `tests/unit/domains/memories/test_pin_protects_only_from_forgetting.py`
- Test: modify `tests/unit/domains/memories/test_supersession.py`, `tests/unit/domains/memories/test_retention.py`, `tests/unit/domains/agents/services/test_memory_extractor.py`, `tests/integration/test_memory_cleanup_pin_race.py`, `tests/integration/test_memory_merge_pin_race.py`, `tests/integration/test_memory_management_creation.py`, `tests/integration/test_memory_management_import.py`, `tests/integration/test_application_memory_creation.py`

**Interfaces:**
- Produces: `PINNED_AT_CREATION: Final[bool] = True` (module `src.domains.memories.protection`, sole export).
- Produces: `MemoryService.create_memory(..., *, memory_id: UUID | None = None, pinned: bool = PINNED_AT_CREATION) -> Memory`.
- Removes: `PROTECTED_CATEGORIES`, `is_protected_from_deletion`, `automated_edit_refusal`, `initial_memory_pin`.

- [ ] **Step 1: Write the failing tests:**
  - `test_creation_pin.py`:
    - `test_every_category_is_pinned_at_creation` (parametrized over `MemoryCategory`): `memory.pinned is True`.
    - `test_a_correction_keeps_its_predecessors_pin` (parametrized `pinned` in `(True, False)`): `successor.pinned is pinned`, `old.superseded_by_id == successor.id`.
    - `test_manual_edit_keeps_the_pin`: kept as is.
  - `test_pin_protects_only_from_forgetting.py`:
    - `should_purge`: a stale unpinned `procedural` row → `(True, score)`; a pinned row of any category → `(False, 1.0)`.
    - `classify_purge_risk`: unpinned stale directive → `IMMINENT`; pinned → `PROTECTED` with score `None`.
    - `invalidate_memory`: a pinned row and a directive are both invalidated (`invalidated_at` set).
    - `supersede_with_update`: works on a pinned row; the successor is pinned.
    - `protection.__all__ == ["PINNED_AT_CREATION"]`.
  - `test_supersession.py`: `test_pinned_memory_cannot_be_invalidated` becomes `test_pinned_memory_is_invalidated`; `test_pinned_memory_cannot_be_superseded` becomes `test_pinned_memory_is_superseded_and_keeps_its_pin`; the stale-write refusal stays.
  - `test_memory_extractor.py`: the three `[PINNED]` tests become `test_no_pin_tag_reaches_the_extraction_prompt` (a pinned memory's line contains its id and content, and no `[PINNED]`).
  - New `test_extraction_prompt_states_no_pin_lock` in the same file: the loaded prompt contains neither `[PINNED]` nor `NEVER emit \`delete\` on a \`procedural\``, and it contains `explicitly revokes`.
- [ ] **Step 2: Run them**: `.venv/Scripts/pytest tests/unit/domains/memories tests/unit/domains/agents/services/test_memory_extractor.py -q -p no:cacheprovider` → the new assertions FAIL.
- [ ] **Step 3: Implement:**
  - **Service:**
    - `create_memory` writes `pinned=pinned`.
    - `supersede_with_update` passes `pinned=memory.pinned` and keeps only the already-invalidated refusal.
    - `invalidate_memory` refuses nothing.
  - **Readers:**
    - `retention` reads only `memory.pinned`.
    - `cleanup_commands` keeps `Memory.pinned.is_(False)` and drops the category filter.
    - `_still_eligible(row, expected)` is `row.invalidated_at is None and row == expected`.
  - **Merge:** after superseding the loser, if the locked loser row was pinned and the survivor was not, the merge updates `survivor.pinned = True` in the same statement batch.
  - **Extractor:**
    - The update branch drops its pinned skip.
    - The delete branch drops `automated_edit_refusal`; the per-run delete cap stays.
    - `format_existing_memories_with_ids` loses its tag.
  - **Prompt:**
    - Line 59 keeps only "Use ONLY UUIDs from EXISTING MEMORIES. Never invent IDs."
    - Line 75 becomes: emit `delete` on a `procedural` memory only when the user explicitly revokes the instruction itself; a one-off exception changes nothing; a different rule is an `update`.
  - **Assistant draft:** `memory_creation.py` uses `PINNED_AT_CREATION` both for the draft's `pinned` and for the stale check `proposal.pinned is not PINNED_AT_CREATION`.
  - **Docstrings and comments:** every one that says "user-locked" or "never deleted automatically" in the touched files is rewritten to the new contract.
- [ ] **Step 4: Update the integration expectations, then add the new ones:**
  - Creation, import-without-pin and assistant creation all assert `row.pinned is True`.
  - The cleanup race renames its `procedural` intervention to `recategorized`; it is still withdrawn, because the row changed.
  - The cleanup race gains a parametrized "none" case over `personal` and `procedural`: both are purged.
  - The merge race gains `test_a_pinned_pair_is_merged` and `test_a_pinned_loser_pins_its_survivor`.
- [ ] **Step 5: Run:**
  - Unit: `.venv/Scripts/pytest tests/unit/domains/memories tests/unit/domains/agents -q -p no:cacheprovider` → PASS.
  - Integration: `.venv/Scripts/pytest tests/integration/test_memory_cleanup_pin_race.py tests/integration/test_memory_merge_pin_race.py tests/integration/test_memory_management_creation.py tests/integration/test_memory_management_import.py tests/integration/test_application_memory_creation.py --no-cov -q` → PASS.

### Task 3: Incremental deduplication

**Files:**
- Modify: `apps/api/src/domains/memories/repository.py` (replace `find_consolidation_pairs`)
- Modify: `apps/api/src/infrastructure/scheduler/memory_consolidation.py` (job rewrite)
- Modify: `apps/api/src/domains/memories/service.py` (`update_memory` resets the stamp)
- Modify: `apps/api/src/core/config/agents.py` (consolidation comment and the cap's description), `apps/api/src/core/constants.py` (comment)
- Modify: `.env.example`, `.env.prod.example` and any env template carrying the consolidation block (comment only; the same phrase in the four live files, edited without printing them)
- Test: `tests/unit/infrastructure/scheduler/test_memory_consolidation.py` (pure helpers kept, plus the settling loop over a fake repository)
- Test: `tests/unit/domains/memories/test_active_set_filters.py` (the new queries filter the active set)
- Test: create `tests/integration/test_memory_consolidation_incremental.py`

**Interfaces:**
- Consumes: `Memory.consolidation_checked_at` (Task 1); `merge_unchanged_candidates` with OR pins (Task 2).
- Produces:
  - `MemoryRepository.get_unchecked_for_consolidation(user_id: UUID) -> list[Memory]`: active rows with an embedding and no stamp, oldest first, then by id; embeddings deferred.
  - `MemoryRepository.find_near_duplicates(memory_id: UUID, user_id: UUID, similarity_threshold: float, limit: int) -> list[tuple[Memory, float]]`: other active rows of the account with an embedding, at or above the threshold. It uses an exact self-join on the target row (`1 - target.embedding <=> other.embedding`), never the HNSW order, ordered by similarity descending, then id.
  - `MemoryRepository.mark_consolidation_checked(memory_id: UUID, user_id: UUID, seen_updated_at: datetime) -> bool`: `UPDATE … SET consolidation_checked_at = now() WHERE id, user_id, invalidated_at IS NULL, updated_at = seen_updated_at RETURNING id`.
  - `consolidate_memories() -> dict[str, Any]`: the existing stat keys, plus `memories_checked` and `memories_pending`.

- [ ] **Step 1: Write the failing tests:**
  - **Unit, settling loop** (fake repository):
    - `test_a_row_without_neighbours_is_stamped_without_spending_budget`;
    - `test_the_pair_budget_stops_the_account_and_leaves_rows_pending`;
    - `test_a_pair_examined_from_one_side_is_not_examined_again`;
    - `test_a_consumed_row_is_never_stamped`;
    - `test_a_withdrawn_merge_leaves_its_row_unchecked`.
  - **Unit, `update_memory`:** `test_an_edit_marks_the_memory_to_compare_again`. Content, category or emotional weight → `None`; an importance-only edit keeps the stamp.
  - **Integration, real PostgreSQL** (two near-identical vectors, one distant):
    - `test_unchecked_rows_are_compared_and_stamped`: the pair is merged, the survivor and the distant row are stamped;
    - `test_checked_pairs_are_not_compared_again`;
    - `test_a_memory_created_during_the_run_stays_unchecked`;
    - `test_an_edited_checked_memory_is_compared_on_the_next_run`;
    - `test_pinned_and_procedural_rows_are_deduplicated`;
    - `test_one_failing_account_does_not_stop_the_others`.
- [ ] **Step 2: Run them** → FAIL (methods missing).
- [ ] **Step 3: Implement the repository methods** (signatures above), then the job:
  - **Accounts:** list user ids in a short session. Each account runs `_consolidate_account(repo, user_id, settings) -> _AccountOutcome` inside its own `get_db_context()`. A failure is logged as `memory_consolidation_account_failed` with `error_type` and the job continues.
  - **Settling a row** (the algorithm the signatures leave open):

    ```
    budget = max_pairs; examined: set[frozenset[UUID]] = set(); consumed: set[UUID] = set()
    for row in unchecked:                      # oldest first
        if budget == 0: pending += 1; continue
        if row.id in consumed: continue
        complete = True
        for other, similarity in await repo.find_near_duplicates(row.id, user_id, threshold, max_pairs + 1):
            key = frozenset({row.id, other.id})
            if key in examined: continue
            if budget == 0: complete = False; break
            examined.add(key); budget -= 1
            if other.id in consumed: count stale; continue
            if skip := _should_skip(row, other, diff): count skip; continue
            survivor, loser = _pick_survivor(row, other)
            if not await _apply_merge(repo, survivor, loser): complete = False; count stale; continue
            consumed.add(loser.id); count merged
            if loser.id == row.id: break
        if row.id not in consumed and complete and await repo.mark_consolidation_checked(row.id, user_id, row.updated_at):
            checked += 1
        elif row.id not in consumed: pending += 1
    ```

  - **`update_memory`:** sets `consolidation_checked_at = None` when content, trigger topic, category or emotional weight changes.
  - **Texts:** correct the cap's description ("near-duplicate pairs examined per account and run"), the config and constants comments, and the env template comment (it no longer says "excluding pinned memories").
- [ ] **Step 4: Check exactness on dev:** run `EXPLAIN` of `find_near_duplicates` against `lia-postgres-dev` (read-only). The plan must not use `ix_memories_embedding_cosine`.
- [ ] **Step 5: Run** the unit and integration files above, plus `tests/integration/test_memory_merge_pin_race.py` → PASS.

### Task 4: What the person and the assistant read (six languages)

**Files:**
- Modify: `apps/api/src/core/i18n_application.py` (`APPLICATION_MEMORY_CREATION` and `APPLICATION_MEMORY_PIN` notes, 6 languages)
- Modify: `apps/api/src/domains/agents/application/memory_catalogue.py` (create and pin descriptions)
- Modify: `apps/web/locales/{en,fr,de,es,it,zh}/translation.json`:
  - `memories.create_description`, `memories.pin`, `onboarding.page4.pin_tip`;
  - rename `memories.procedural_never_deleted` to `memories.procedural_note`;
  - `faq.intro.features.memory.description` and `landing.features.memory.description`;
  - the FAQ answers that state the old contract (`faq.sections.settings.questions.q10`, `q26`, `q30`, and any other found by searching `pingl` / `pinned` / `angeheftet` …).
- Modify: `apps/web/src/components/settings/MemorySettings.tsx` (comment and key of the directive note)
- Test: `apps/web/src/components/settings/__tests__/MemorySettings.test.tsx` (the directive note renders `memories.procedural_note`; the create dialog shows its description)
- Test: the backend i18n guards (`test_language_table_completeness_guard.py`) are unchanged and must stay green.

French copy (the source; the five other languages translate it):
- `create_description`: « Ajoute un souvenir à ta mémoire long terme. Il est épinglé dès sa création : LIA ne l'oubliera pas, mais pourra le corriger. Désépingle-le pour qu'il s'efface avec le temps s'il ne sert pas. »
- `pin`: « Épingler (protéger de l'oubli) »
- `procedural_note`: « Ces consignes sont les tiennes. Épinglées, elles ne s'effacent jamais avec le temps ; LIA les corrige quand tu en changes et retire celles que tu révoques. »
- `pin_tip`: « Tes souvenirs naissent épinglés : désépingle ceux que LIA peut laisser s'effacer avec le temps s'ils ne servent pas. »
- FAQ and landing: each memory or directive is pinned at creation; the pin protects only from forgetting; correction, deduplication and retirement always apply; unpinning lets a memory fade with use.

- [ ] **Step 1:** Update the frontend test to the renamed key and run `pnpm vitest run src/components/settings/__tests__/MemorySettings.test.tsx` from PowerShell → FAIL.
- [ ] **Step 2:** Write the six locales (lia-i18n skill: temporary file + `os.replace`, never a heredoc), the component, the backend notes and the catalogue descriptions.
- [ ] **Step 3:** Run the vitest file → PASS; `task lint:i18n` → exit 0; `.venv/Scripts/pytest tests/unit/core -q -k "i18n or language" -p no:cacheprovider` → PASS.

### Task 5: Documentation and living maps

**Files:**
- Create: `docs/architecture/ADR-405-A-Memory-Pin-Protects-Only-From-Forgetting.md` (context, decision, consequences, amends ADR-013/235/236 and the 2026-09-10 arbitration)
- Modify:
  - `docs/architecture/ADR-235-memory-supersession-trail.md` and `docs/architecture/ADR-236-procedural-memory.md`: amendment lines pointing to ADR-405;
  - `docs/architecture/ADR_INDEX.md`: the ADR-405 entry;
  - `docs/technical/LONG_TERM_MEMORY.md`: the directive section and its table, rewritten to the new contract;
  - `docs/INDEX.md`: the LONG_TERM_MEMORY line;
  - `docs/technical/DATABASE_SCHEMA.md`: the new column, if the table lists the memory columns;
  - `apps/web/src/data/guides/how.{6}.md`: the memory sentence.
- Modify (maps): `apps/web/src/data/maps/history.json` (ADR-405 entry: date `2026-12-07`, memory theme, brick `memory`), `apps/web/src/data/maps/text/history.{6}.json` (title + summary), `apps/web/src/data/maps/text/functional.{6}.json` (the memory brick's role)
- Generated: `task docs:maps`, `task release:sync-counts`, `task docs:sync-agents`.

- [ ] **Step 1:** Write the ADR and the amendments, then the six-language map and guide texts.
- [ ] **Step 2:** Run `task docs:maps`, `task release:sync-counts`, `task docs:sync-agents`.
- [ ] **Step 3:** Run `task lint:docs` → exit 0. If it reports a finding on an unstaged new file, run `task lint:docs:preview` and report what the owner must index, never "fix" it otherwise.

### Task 6: Verification, runtime proof, cold review

- [ ] **Static gates:** `task lint` → exit 0. If the machine cannot hold it, run its parts: `lint:backend`, `lint:frontend`, `lint:i18n`, `lint:docs`, `lint:hygiene`.
- [ ] **Backend unit:** `task test:backend:unit:fast` → green. On a memory shortage, rerun the affected directories one by one and say so.
- [ ] **Backend integration:** every integration file touched or created above → green.
- [ ] **Frontend:** `task test:frontend` (or the settings and onboarding test files when the full run cannot hold), plus `pnpm exec tsc --noEmit --incremental false`.
- [ ] **Runtime on Docker dev:**
  - `task db:migrate`;
  - `POST /memories` for a `personal` fact → `pinned: true`;
  - run `consolidate_memories()` in `lia-api-dev`, then a second run → the first stamps the rows, the second examines none;
  - screenshot the settings section (create dialog, directive note) in both themes and at 320 px.
- [ ] **Cold review:** reread every changed file and line against the spec, the Systemic Rules and this plan; fix what it finds, with a test.

# LLM defaults from production, power tier from the configured model — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task (the owner wants the work done inline). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make production's current LLM configuration the code defaults (Reset and first install), seed no LLM row at install, recalibrate each slot's declared power tier from that configuration, and pin the demonstrator's effort.

**Architecture:** `LLM_DEFAULTS` becomes one explicit table of production's effective values, generated from a read-only production read. Each slot's declared `power_tier` is recalibrated from that configuration with the owner's table (three tiers); the web card maps it to today's tints. The installer's LLM seed inserts nothing. The demo provisioning writes a reasoning intent from a new setting.

**Tech Stack:** Python 3.14 / FastAPI / Pydantic v2 / pytest; Next.js 16 / React 19 / vitest; PostgreSQL seeds (psql).

**Spec:** `docs/superpowers/specs/2026-12-05-llm-defaults-from-production-design.md`

## Global Constraints

- No git action, no deployment, no write to the production or development database (production is read with `default_transaction_read_only=on`).
- Production is re-read immediately before the defaults are written; the values written are production's effective values (`merge_config(code default, row)`), never a stale read.
- Voice ids (`voice_female`, `voice_male`) never enter a default `provider_config`.
- Tiers are declared per slot (never read from the configured model), calibrated from production's configuration of 2026-12-05 with the owner's table: Haiku 5.5 up to `medium` → `low`; Sonnet 5.5 with no effort or `low` → `medium`; Sonnet 5.5 from `medium`, and DeepSeek → `high`; anything else → `None`.
- Tints are today's: `low` → `bg-success/5 border-success/30`, `medium` → `bg-primary/5 border-primary/20`, `high` → `bg-destructive/5 border-destructive/30`, `None` → no class.
- New setting `DEMO_INSTANCE_LLM_REASONING_LEVEL`: empty = inherit; `low` in `.env.demo-instance.example`, `.env.demo-instance.prod.example`, `.env.demo-instance`, `.env.demo-instance.prod`.
- English for code, comments and new documents; no model name in a test assertion that reads a default (tests read `LLM_DEFAULTS`).

## Review Focus

- An administrator pointing a slot at another model must not change its colour. → Task 1 test `test_the_tier_does_not_follow_the_configured_model` (proved on a mutant).
- Decision, speech and image slots carry no tier (no tint). → Task 1 test `test_decisions_voices_and_images_carry_no_tier`.
- Production's voice ids must not leak into the defaults. → Task 3 test `test_no_default_speech_slot_names_a_voice`.
- The demo setting empty must leave rows' reasoning untouched; set, it reaches inserted AND updated rows. → Task 5 tests.
- A test that read a slot's default budget with a fixed context window breaks on production's larger budgets: compute the window from the budget. → Task 3 step 4.

---

### Task 1: Declared tiers recalibrated from production (backend)

> Revised 2026-12-05 02:16 after the owner's correction: the tier is declared per slot, never read from the configured model.

**Files:**
- Modify: `apps/api/src/domains/llm_config/constants.py` (`POWER_TIER_LOW/MEDIUM/HIGH`, `POWER_TIERS`; `critical` gone; each slot's `power_tier` from the calibration)
- Modify: `apps/api/src/domains/llm_config/service.py` (one `_type_config` builder for the listing and the single read)
- Test: `apps/api/tests/unit/domains/llm_config/test_power_tier.py` — `test_every_declared_tier_is_one_of_the_three`, `test_decisions_voices_and_images_carry_no_tier`, `test_the_tier_does_not_follow_the_configured_model`, `test_the_web_vocabulary_is_the_api_one`

- [ ] Step 1: compute each slot's tier from production's effective configuration with the owner's table (scratchpad `tiers.json`), write it into the registry.
- [ ] Step 2: run the tests; prove `test_the_tier_does_not_follow_the_configured_model` fails on a mutant service.

### Task 2: Three tints on the card (web)

**Files:**
- Modify: `apps/web/src/types/llm-config.ts` (`PowerTier = 'low' | 'medium' | 'high'`), `apps/web/src/components/settings/AdminLLMConfigSection.tsx` (three styles, `config.info.power_tier`)
- Test: `AdminLLMConfigSection.test.tsx` — a card declared `high` carries the destructive tint, `medium` the primary, `low` the success, none no tint.

- [ ] Step 1: test, implementation, `pnpm vitest run src/components/settings`, `pnpm exec tsc --noEmit --incremental false`.

### Task 3: `LLM_DEFAULTS` is production's configuration now

**Files:**
- Modify: `apps/api/src/domains/llm_config/constants.py` (header comment, the 66 literal entries, the derived-copy loops for discussion / inbox analysis / Media / contract judge become explicit entries; the JEV loop keeps the registry and copies the decision default, with a per-slot timeout where production differs)
- Modify: `apps/api/src/core/constants.py` (remove the budget constants that only fed the defaults; keep any another module, a test or a migration reads)
- Test: `apps/api/tests/unit/domains/llm_config/test_llm_defaults_compliance.py` (+ `test_no_default_speech_slot_names_a_voice`)

- [ ] Step 1: re-read production (read-only) and compute the effective table (`scratchpad/analyse.py`); strip voice ids; generate the new entries (field order: provider, model, temperature, top_p, frequency_penalty, presence_penalty, max_tokens, timeout_seconds, context_window when set, provider_config when not `{}`, reasoning_effort as `ReasoningIntent(...)`).
- [ ] Step 2: write `test_no_default_speech_slot_names_a_voice`; run → fails on the old Edge default? (it must pass only once no voice key is in a default) — then rewrite the block; obsolete rationale comments go, constraint comments stay.
- [ ] Step 3: prove equality: a script compares `llm_defaults_for_slot(slot)` of the tree (writing_assist excepted for its env budgets) with production's effective table → zero difference.
- [ ] Step 4: run `apps/api/.venv/Scripts/pytest apps/api/tests/unit/domains/llm_config apps/api/tests/unit/core apps/api/tests/unit/infrastructure/llm -q -p no:cacheprovider`; fix each test that encoded an old default by reading `LLM_DEFAULTS` instead of a name.

### Task 4: The installer seeds no LLM row

**Files:**
- Modify: `infrastructure/database/seeds/llm_config_seed.sql` (header only, no INSERT)
- Modify: `infrastructure/database/seeds/verify_reference_seeds.sql` (drop the `llm_config_overrides` floor; keep the referential check)
- Modify: `apps/api/src/domains/llm_config/install_contract.py` (docstrings; `OPTIONAL_SEEDED_CAPABILITIES` re-derived)
- Modify: the guards reading the seed: `test_llm_config_seed_references_guard.py`, `test_pricing_seed_extraction_guard.py`, `test_orphan_slot_rows_migration_guard.py`, `test_image_slot_model_catalogue_row_migration_guard.py`, `test_llm_slot_vocabulary_guard.py`, `test_reference_seed_bundle_contract.py`, `test_bootstrap_install_contract.py`
- Modify: `docs/GETTING_STARTED.md` (reference tables regenerated from the defaults, by rubric; bundle warning), `docs/architecture/ADR-215-Self-Host-Installer.md` (amendment 2026-12-05)

- [ ] Step 1: empty the seed; run the guards above → note each failure.
- [ ] Step 2: adapt each guard to read the defaults where it checked what a fresh install runs (every default model has an `llm_models` row and an active tariff in the pricing seed), and to accept a seed with no row; re-derive the install contract; run them → pass.
- [ ] Step 3: regenerate the GETTING_STARTED tables with a script from `LLM_DEFAULTS` and `LLM_CATEGORY_LAYOUT` (JEV excluded, as today); write the ADR-215 amendment.

### Task 5: The demonstrator pins its effort

**Files:**
- Modify: `apps/api/src/core/config/demo.py` (`demo_instance_llm_reasoning_level: Level | Literal[""] = ""`)
- Modify: `apps/api/src/infrastructure/provisioning/demo_llm.py` (`build_demo_overrides` unchanged; `apply_demo_llm_configuration` writes `ReasoningIntent(level=...)` serialised like the admin path on inserted and updated rows when the setting is set)
- Modify: `.env.demo-instance.example`, `.env.demo-instance.prod.example`, `.env.demo-instance`, `.env.demo-instance.prod`, `docs/technical/DEMO_INSTANCE.md`
- Test: `apps/api/tests/unit/infrastructure/provisioning/test_demo_llm_configuration.py`

- [ ] Step 1: tests — `test_the_configured_effort_reaches_every_row` (new and existing rows carry `{"level": "low", ...}`), `test_an_empty_effort_leaves_the_rows_reasoning_alone`; run → fail.
- [ ] Step 2: implement; add the key next to `DEMO_INSTANCE_LLM_MODEL` in the four files with its reason; run the demo tests and `test_demo_instance_env_template.py`, `test_env_template_parity_guard.py` → pass.

### Task 6: Documentation and gates

**Files:**
- Modify: `docs/technical/LLM_CONFIG_ADMIN.md` (defaults = production of 2026-12-05, fresh install without rows, the tier rule and tints), `docs/technical/BRIEFING_DOMAIN.md`, `docs/technical/DOCUMENT_GENERATION.md` (no declared tier, no default model named), `docs/architecture/ADR-078-LLM-Catalogue-DB-Source-Of-Truth.md` (amendment: tier read from the configuration)

- [ ] Step 1: docs.
- [ ] Step 2: gates — `task test:backend:unit:fast`, `task lint:backend`, `task lint:docs`, `task lint:frontend`, `pnpm exec tsc --noEmit --incremental false`; the admin screen looked at in a browser if `lia-web-dev` answers.
- [ ] Step 3: re-read production a last time; if a row changed since Task 3, regenerate the affected entries.
- [ ] Step 4: cold adversarial review of every touched file, line by line; report.

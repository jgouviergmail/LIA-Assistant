# AGENTS.md

<!-- GENERATED FILE — do not edit.
     Source: CLAUDE.md. Regenerate with `task docs:sync-agents`.
     Verified by `task lint:docs`. -->

This file provides guidance to coding agents working in this repository. It is a
generated mirror of [CLAUDE.md](CLAUDE.md), which is the single source: the two
must never be edited separately.

Always check the available plugins/skills at session start and use the ones
relevant to the current task.

## Project Overview

LIA is a multi-agent conversational AI assistant built with **FastAPI** (backend), **Next.js 16** (frontend), and **LangGraph 1.x** (agent orchestration). It integrates Google/Apple/Microsoft APIs, supports HITL (Human-in-the-Loop) approval flows, and features enterprise observability (Prometheus, Grafana, Langfuse).

## Build & Development Commands

This project uses [Task](https://taskfile.dev/) as its build tool. All commands are defined in `Taskfile.yml`.

```bash
# Full setup (backend + frontend + git hooks)
task setup

# Start dev environment (Docker Compose: API + Web + PostgreSQL + Redis + observability)
task dev                    # foreground
task dev:detach             # background

# Run services individually (requires PostgreSQL + Redis already running)
task dev:api                # Backend on :8000
task dev:web                # Frontend on :3000

# Stop
task stop
```

### Backend Testing (from apps/api/)

```bash
task test:backend:unit:fast        # Fast unit tests, xdist, no coverage (pre-commit)
task test:backend:unit:coverage    # The CI unit suite verbatim, measuring coverage (no floor of its own)
task test:backend:coverage         # The floor, on unit + integration together (AC-030b; both suites first)
task test:backend:diff-coverage    # Changed apps/api/src lines covered at the floor (after test:backend:coverage)
task test:backend:unit             # All unit tests
task test:backend:integration      # Integration tests (PostgreSQL + explicit disposable TEST_REDIS_URL on /15)
task test:backend:agents           # Agent-specific tests
task test:markers                  # F006 gate: no test may run in zero CI jobs
task test:backend:exhaustive       # Full suite with coverage (do not use, too long)

# Run a single test file
cd apps/api && .venv/Scripts/pytest tests/unit/path/to/test_file.py -v

# Run a single test by name
cd apps/api && .venv/Scripts/pytest tests/ -k "test_name" -v
```

### Frontend Testing (from apps/web/)

```bash
task test:frontend          # vitest run
task test:frontend:coverage # + aggregate global and scoped-glob thresholds enforced by CI
task test:e2e               # Playwright + axe journeys (hermetic, mocked API)
```

Prefer the task over `pnpm test` directly: it blanks `NEXT_PUBLIC_API_URL`, which the Taskfile's global `dotenv: .env` would otherwise inject and which changes measured branch coverage.

### Native shell generator tests (from the repository root)

```bash
task mobile:test            # Node built-in tests for native preparation/build contracts
```

Node 24 runs these filesystem and invocation tests without Android or iOS SDKs. The same task runs in CI before native compilation and in `ci:fast`.

### Linting & Formatting

```bash
task lint                   # All linters + ratchets + hygiene + lockfiles + CI parity
task format                 # Auto-format all code

# Backend: Black (formatter) + Ruff (linter) + MyPy (type checker)
task lint:backend
task format:backend

# Frontend: ESLint + a11y/react-hooks/complexity ratchets + non-incremental tsc
task lint:frontend
task format:frontend

# Cross-cutting gates (all included in `task lint`)
task lint:hygiene           # .bak, sync Store calls, Redis setex, raw HTTPException, alembic heads, .env.example
task lint:lockfiles         # manifests vs compiled lockfiles (ADR-112)
task lint:ci-parity         # the workflow orchestrates, it never implements (ADR-151)
task lint:i18n              # strict key parity across the 6 locales
task lint:docs              # documentation drift: broken links, stale code paths,
                            # orphans, quoted facts vs their sources, AGENTS.md mirror,
                            # living maps
task docs:maps              # living maps: stamp new translations, regenerate facts + French docs
```

**Documentation is gated on what it STATES, not only on how it links.** `task lint:docs` runs seven instruments:

| Instrument | Answers | Repair |
|---|---|---|
| `scripts/audit/doc_audit.py` | Do the links resolve? Are the code paths real? Is any living document unreachable? | by hand |
| `scripts/audit/doc_facts.py` | Does a quoted version or threshold equal its source? | `task docs:fix-facts` |
| `scripts/audit/agents_mirror.py` | Is each `AGENTS.md` the current render of its `CLAUDE.md`, the root one of the area rules too? | `task docs:sync-agents` |
| `scripts/audit/doc_maps.py` | Do the living maps know every ADR, backend domain and infrastructure module, in every language of the site with no stale translation, and is every generated file what its data renders, every data file in Prettier's layout? | `task docs:maps` (`--restamp` after a re-translation) |
| `scripts/audit/findings_register.py` | Does `docs/audit/findings_register.json` agree with every audit report and proof? Is an open P1 past its horizon? (`release:check` fails on it unless deferred) | by hand |
| `scripts/audit/doc_language.py` | Is any new document French? Has a frozen French one been translated? | `task docs:language:update` |
| `scripts/audit/claude_md_budget.py` | Is this file within its budget (total size, length of a block, what a default Codex reaches), and does each line of an area rule name the code it governs, under the rule's paths? | `task docs:budget -- --update` tightens; a justified addition lifts a limit with one sentence: `-- --raise "<why>"`, `-- --allow "<start>" "<why>"` |

`lint:docs` decides existence from the **git index**, so its verdict matches a fresh clone: a file moved but not staged is invisible to it, and the links to its new home read as broken. `task lint:docs:preview` re-runs the audit over tracked files plus what `git add -A` would stage. Never "fix" a finding the preview clears; stage instead.

Four rules follow, and they are not stylistic:

1. **Never restate a value the code owns.** The coverage floor, a pinned version, a derived count: quote it and `doc_facts` holds you to it, or point at the source.
2. **A document may choose its precision, not be precise and wrong.** `Next.js 16` and the exact pinned version both pass; `LangGraph 1.0` against a pinned `1.2.11` fails. When you mean the generation, write `1.x`.
3. **`AGENTS.md` is generated — never edit it.** Edit `CLAUDE.md` or an area rule, then run `task docs:sync-agents`; the pre-commit hook refuses a staged mirror that disagrees.
4. **This file is a budget, not a record.** It opens every session: a rule takes 2-4 lines (the rule, what enforces it, the ADR), and the measurements and the story go to the ADR. An addition that earns its place lifts the limit with one sentence. A pointer that matters to one area goes to that area's rule (`.claude/rules/areas/`), never here: this file keeps what holds everywhere and the doors code elsewhere must find.

### CI & Pre-commit

```bash
task pre-commit             # format + lint + fast unit tests (commit gate)
task ci:fast                # every CI gate that needs no service — run this before pushing
task ci                     # ci:fast + suites needing PostgreSQL, Redis, Docker, a browser
```

**`.github/workflows/ci.yml` orchestrates, `Taskfile.yml` implements** (ADR-151): every CI step is a `task <name>` call, so a gate added inline is a gate nobody can run before pushing. `task lint:ci-parity` fails on a `run:` step that is neither a task call nor declared runner provisioning; genuine CI-only steps live in `CI_ONLY` in `scripts/audit/check_ci_parity.py`, each with a written reason.

`task pre-commit` is deliberately narrower than `ci:fast`: it skips the ratchets, the marker-coverage gate, the deploy tests and the frontend coverage thresholds, and each of those has redded a build after a green local run.

Git hooks are installed via `task setup:hooks` and live in `.github/hooks/` (`git config core.hooksPath`). The pre-push hook runs the CI's secret scan on what the push sends (`task security:secrets`, gitleaks in Docker): a secret on the remote cannot be taken back.

### Database

```bash
task db:migrate                          # Run migrations (alembic upgrade head)
task db:migrate:create -- "description"  # Create new migration
task db:migrate:down -- REVISION          # Roll back to an explicitly reviewed target
task db:seed                             # Seed dev data
task db:seed:sql                         # Apply SQL seeds (personalities, pricing)
task db:reset                            # Drop all + migrate + seed
task db:create-admin                     # Create admin user for first-time setup
```

### Release surfaces

The version lives in ~25 places (6 manifests, 18 guide stamps, README, GETTING_STARTED)
and three public counts are derived from their source (ADR files, latest ADR number,
CHANGELOG entries). All of it is mechanical, so none of it belongs in a checklist:

```bash
task release:check                # report any version/count drift; refuse an overdue P1 finding (read-only)
task release:bump -- 1.32.0       # write every mechanical surface + realign the counts
task release:sync-counts          # realign the ADR/CHANGELOG counts alone
```

`scripts/release/version_surfaces.py` is the single declaration, shared by the bump
script and the CI guard `test_version_surface_consistency_guard.py` — what a release
writes is exactly what CI verifies. Guide stamps are **discovered**, so a new stamped
guide must be declared tracked or exempt (with a reason) or the build reds. What the
tool deliberately does NOT write is printed after every bump: the CHANGELOG entry, the
FAQ changelog, the README theme sentence, and `LANDING_STATS.tests` (a real
measurement, never derived).

## Good Practices

The review checklists below are the **process** (what to verify on every plan/PR); the Systemic Rules are the **hard constraints** (what must never ship). Where they overlap (prompts, logging, i18n), the Systemic Rules entry gives the canonical example to imitate. Checklist numbering is stable and referenced elsewhere (e.g. "rule #18"): do not renumber.

- Pull Request Process :
1. Analyze impact and potential incompatibilities.
2. Present findings and wait for approval (green light).
3. Merge only after validation.
4. Test thoroughly.
5. Commit/Push only upon request.

- This is an open-source repo — follow all best practices rigorously.
- Comments, docstrings, and documentation are in English; every NEW document is. An existing French document may be edited in French, but the frozen list of French documents only shrinks (`doc_language.py`, in `task lint:docs`). Exempt by decision: living maps, dated plans (`docs/superpowers/plans/`), audit reports (`docs/audit/`).
- Never perform git actions — let the user handle git operations.
- Never work around problems. Analyze root causes thoroughly with evidence (not assumptions) and fix the actual source of the issue.

- Before validating a plan or implementation, be sure to be fully satisfied intellectually (functional logic), functionally (correct execution), and technically (correct, compliant, optimal implementation) and complete.

- Review all plan and code on substance and form:
  — PLAN & COMPLETENESS —
  1.  Validate completeness of the implementation plan
  2.  Conformity with existing codebase patterns (reuse existing classes, methods, helpers, constants, mixins, base classes)
  — PYTHON TYPING & STYLE —
  3.  Complete type hints on every function (args + return) — MyPy strict mode, no untyped defs, no implicit Optional, prefer PEP 604 `X | None` over `Optional[X]`
  4.  Follow the Google Python Style Guide — Google-style docstrings with Args, Returns, Raises sections; module-level docstrings on every file
  5.  Import ordering: stdlib → third-party → local (enforced by Ruff/isort), use `TYPE_CHECKING` block for circular import avoidance
  — NAMING & STRUCTURE —
  6.  Verify naming consistency (imports, classes, methods, variables, constants) and that all arguments are properly defined and passed
  7.  Private helpers use `_method_name` prefix; internal modules use `_` convention
  — FRAMEWORK PATTERNS —
  8.  Pydantic v2: `Field()` with description on every field, `field_validator` with `ValidationInfo`, `model_config = ConfigDict(from_attributes=True)` for ORM models, separate request/response schemas, reuse validator mixins (`TimezoneValidatorMixin`, `LanguageValidatorMixin`, etc.)
  9.  SQLAlchemy v2: `Mapped[Type]` + `mapped_column()`, `ondelete="CASCADE"` on FKs, UTC timestamps (`DateTime(timezone=True)`), inherit `UUIDMixin`/ `TimestampMixin`, `selectinload()` for async eager loading
  10. Repository layer: inherit `BaseRepository[T]`, domain-specific queries with comprehensive docstrings, pagination returns `tuple[list[T], int]`
  11. Service layer: constructor receives `AsyncSession` and creates repositories, uses centralized exception raisers (never raw `HTTPException`), business logic encapsulated with structured logging
  12. Router layer: `Depends(get_current_active_session)` for auth, `Depends(get_db)` for sessions, `check_resource_ownership()` with correct `hide_existence` value, response models declared
  13. Tool system: return `ToolResponse.model_dump()` / `ToolErrorModel.from_exception()` with `ToolErrorCode`, use `safe_parse_json()` and `parse_list_field()` helpers
  14. Respect framework patterns and versions (LangChain 1.x, LangGraph 1.x, FastAPI 0.x, Pydantic 2.x, SQLAlchemy 2.x — look up docs if needed)
  — CONFIGURATION & CONSTANTS —
  15. Centralize constants and magic strings → `src/core/constants.py` for defaults, `src/core/field_names.py` for field name constants, `.env` for configurable settings, Enums for constrained values (prevents invalid config)
  16. Prompts into versioned files in `src/domains/agents/prompts/v1/`, loaded via `load_prompt()` (no inline fallback — ADR-284)
  — CROSS-CUTTING CONCERNS —
  17. Logging: `structlog.get_logger(__name__)` exclusively — never `print()` or `logging.getLogger()`. Structured fields on every log call, `logger.exception()` for tracebacks, snake_case event names
  18. Error handling: use centralized exception raisers (`raise_user_not_found`, `raise_permission_denied`, etc.) — never raw `HTTPException`. Tools use `ToolErrorModel` with `ToolErrorCode` enum
  19. Security: `check_resource_ownership()` on every resource access (public → `hide_existence=False`, private → `hide_existence=True`), `encrypt_data()` for PII, `validate_password_strict()` for passwords
  20. Handle internationalization (6 languages: fr, en, es, de, it, zh) — all locale files updated, feature namespace grouping, `useTranslation()` in frontend
  — DESIGN PRINCIPLES —
  21. Respect DRY, YAGNI, KISS, SRP, SoC, Boy Scout Rule, Composition over Inheritance
  22. Write generic, extensible code — no duplication, reuse validator mixins and base classes
  — TESTS —
  23. Tests mirror source structure, proper pytest markers (`@pytest.mark.unit`, `integration`, `slow`), fixtures properly scoped, `asyncio_mode = "auto"`
  — DOCUMENTATION —
  24. Update documentation in `docs/` as well as all cross-cutting docs, `README.md`, ADR if architectural decision, `docs/INDEX.md` index, `docs/technical`, `docs/guides`, `docs/ARCHITECTURE.md`, `docs/ARCHITECTURE_AGENT.md`, `docs/ARCHITECTURE_LANGRAPH.md`, `docs/GETTING_STARTED.md`, and every other impacted document
  — PROVIDER CALLS —
  25. State what each trigger (an act, a screen load, a poll, a job, a tool) costs in provider calls, per provider, and why each call is needed (ADR-414)

  - Verify all runtime integration points on completeness and correctness:
  1. **Config composition** — New settings module added to `Settings` MRO in `src/core/config/__init__.py`, feature flag (`{FEATURE}_ENABLED`) defined, `.env.example` and `.env.prod.example` and `.env.min.prod` (if necessary) updated with all new env vars
  2. **Constants centralization** — All magic values, defaults, scheduler job names, and thresholds extracted to `src/core/constants.py` and referenced (not inlined) in config/code
  3. **Database model registration** — A new model is declared in ONE place: `import_all_models` in `src/infrastructure/database/registry.py`. `alembic/env.py` and the lifespan startup (`startup/registries.py::import_domain_models`) both CALL it — they are readers, not a second and third list, and editing them instead is the wrong fix (verified 2026-09-11)
  4. **Migration integrity** — Alembic migration file created, `upgrade()`/`downgrade()` correct, revision chain unbroken (`alembic heads` returns single head)
  5. **Router wiring** — Domain router included in `src/api/v1/routes.py` with feature-flag guard (`if getattr(settings, "{feature}_enabled", False)`), correct prefix and tags
  6. **Startup initialization** — Required services, caches, or registrations added to `main.py` lifespan context manager in correct order, with error handling and structured logging (step bodies live in `src/infrastructure/startup/` — ADR-123; the lifespan stays the single ordering point)
  7. **Scheduler registration** — Background jobs registered in `startup/schedulers.py::init_scheduler` (before `leader_elector.start()`) with correct trigger (cron/interval), job ID from constants, `replace_existing=True`, feature-flag guard, and its label on the admin agenda in six languages (`test_scheduler_agenda_labels_guard.py`, ADR-046 amendment 2026-12-04)
  8. **Prompt files** — New prompts placed in `src/domains/agents/prompts/v1/`, loaded via `load_prompt()`, prompt name added to `PromptName` Literal; every `{placeholder}` produced by the loader (guarded), one-line scaffolds in a `key|template` lines file read by `parse_prompt_sections`
  9. **LangGraph wiring** — New compiled agents registered via `registry.register_agent()` in `startup/agents.py::init_agent_registry`, a domain being its manifests (ADR-371), tools using `@tool` + `ToolResponse`/`ToolErrorModel`, catalogue entries present
  10. **Frontend API integration** — Hook created in `src/hooks/use{Feature}.ts` using `useApiQuery`/`useApiMutation`, component/page wired in App Router under `app/[lng]/`
  11. **Internationalization (6 languages)** — Translation keys added to all 6 locale files (en, fr, de, es, it, zh) in `apps/web/locales/`, backend i18n strings handled
  12. **Observability** — Structured logging via `structlog.get_logger(__name__)` (no `print()`), Prometheus metrics defined if domain-critical, error paths logged with context
  13. **Exception handling** — Custom exceptions from `src/core/exceptions.py` used (not raw HTTPException), error responses consistent with existing API contract
  14. **Dependencies** — New packages pinned in `requirements.txt` (runtime) or `requirements-dev.txt` (dev), lockfiles regenerated via `task deps:lock` (ADR-112), Docker image rebuild considered
  15. **Middleware & security** — New endpoints respect rate limiting, auth guards (`Depends`), CORS implications verified, no new security surface exposed unintentionally
  16. **Documentation** — `docs/` updated (ADR if architectural decision, technical doc if new system), `docs/INDEX.md` and `docs/architecture/ADR_INDEX.md` cross-referenced, `README.md` updated if user-facing

## Code Standards

- **Python**: Black (line-length=100), Ruff, MyPy strict. Target: Python 3.14.
- **Ruff rules**: E (pycodestyle errors), W (warnings), F (pyflakes), I (isort), B (bugbear), C4 (comprehensions), UP (pyupgrade), ASYNC2 (blocking calls in async code, `src` only — AC-035). E501 ignored (handled by Black).
- **TypeScript**: ESLint + Prettier.
- **Commits**: Conventional Commits (`feat(agents):`, `fix(auth):`, etc.)
- **Tests**: pytest with `asyncio_mode = "auto"`. Coverage threshold: 88% (ratchet: never lowered — raise the floor after coverage-improving work to lock the gains, keeping ≥2 pts margin vs measured; see GUIDE_TESTING.md). Markers: `e2e`, `integration`, `slow`, `benchmark`, `multiprocess`.
- **Logging**: structlog (structured JSON). Use `structlog.get_logger(__name__)`, never `print()`.
- **i18n**: 6 languages (en, fr, de, es, it, zh). Frontend uses react-i18next with locale files in `apps/web/locales/{lang}/translation.json`. **The pre-commit hook enforces strict key parity** vs `en/translation.json` — every key present in `en` MUST exist in the 5 other locales (the hook diffs `en` keys against each language and aborts the commit on any missing/extra). When using i18next pluralization (`_one` / `_other` suffixes), zh has no plural form per CLDR — duplicate the value to `_one` anyway so parity passes.

## Audit-Derived Quality Gates (Security Excluded)

These mandatory **non-security** gates apply to new code and every touched file. The detailed subsystem rules below remain authoritative; this section defines the cross-cutting release contract.

### Release contract

- Coverage thresholds and the cycle, complexity, MyPy-debt, React-hooks, accessibility, and file-size baselines are **shrink-only**. Never lower a threshold, raise a baseline, suppress a rule, or exclude business code to absorb a regression. Generated/vendor/unreachable-code exclusions require a written rationale and a comparable measurement.
- Completion requires fresh evidence from the current snapshot: exact commands, exit status, test counts, warnings, and material limits. A targeted or cached success does not replace the relevant clean gate when types, discovery, configuration, migrations, or generated artifacts changed.
- Test code obeys production contracts. Builders use precise override types (for example `Partial<Props>`) and return the declared type without `Any`, double assertions, ignored diagnostics, or mocks that bypass the boundary under test.
- Fix root causes: do not relocate complexity, split one violation into several files, weaken an oracle, substitute a real integration boundary, or update a baseline before measured debt actually decreases.
- Production build inputs are explicit and immutable: no `latest` image, unversioned global installation, or undeclared transitive import. Pin production base images by version and digest, pin globally installed tools, declare every imported package directly, and validate through a clean frozen install and no-cache production build.

### Architecture and reliability

- New dependencies must not add runtime import cycles or invert domain/layer boundaries. Break cycles with ports/`Protocol`s, injection, events, or composition modules — not local imports that hide graph edges. Do not add a function with cyclomatic complexity >= 15 or grow an existing hotspot; characterize behavior, then extract cohesive rules/state machines/pure helpers.
- MyPy strict and the logical-SLOC cap remain defaults. New/broader overrides, `Any`, generic ignores, unjustified casts, speculative layers, and unwired code are forbidden. A touched exempt or oversized area must shrink when the change can safely do so.
- Every async client, pool, transport, task, and executor has one owner and is closed/awaited on its owning loop before teardown. Resource warnings, unclosed transports, or stderr emitted after the test summary are failures.
- Persistence transitions are atomic or explicitly resumable and are tested for rollback, crash, retry, and concurrency against the real database when semantics matter. Rebuilds keep the last known-good path serving until validation and an atomic switch; a RAG reindex must never purge or disable the active generation before its replacement is ready.

### Assurance

- Tests are risk-driven and behavioral: cover relevant success, empty/loading, partial failure, retry, cancellation, concurrency, idempotency, cache invalidation, time/timezone, i18n, and recovery paths. Snapshots, CSS assertions, and broad mocks cannot be the sole oracle for business behavior.
- Interactive UI correctness includes native semantics, a stable translated accessible name, keyboard equivalence, deterministic focus, and disabled/error states. Critical changed journeys require hermetic browser coverage with controlled API/SSE traffic; periodic evidence extends Chromium smoke to Firefox/WebKit, zoom/reflow, and assistive technologies.
- Coverage grows by business risk: prioritize orchestration, App Router pages, chat/SSE, connectors, uploads, voice/audio, persistence transitions, and error paths before trivial wrappers.
- A test module never disables itself on a missing provider key (`pytestmark = skipif(not os.getenv("OPENAI_API_KEY"))`): a skipped test is green, so the suite silently leaves CI and rots (measured 2026-07-26: 219 test functions that had never run, 142 of them red on re-enable against a since-migrated API). Mock the provider and keep the tests unconditional, or mark the file `integration`/`e2e` so the exclusion is visible in the CI `-m` filter. Enforced in CI by `apps/api/tests/unit/test_no_env_skipped_suite_guard.py` (shrink-only allowlist, ADR-155).
- A test double that receives a coroutine owns it: it must await it, schedule it, or explicitly capture and close it. A no-op mock of a fire-and-forget boundary is forbidden. Any unawaited coroutine, `PytestUnraisableExceptionWarning`, unclosed transport, or post-summary stderr is a test failure. Changes to background execution must pass both the fast xdist gate and the sequential coverage gate.

### Minimum verification by impact

```bash
# Every code change: all static gates plus the smallest relevant behavioral suite
task lint                         # backend + frontend + i18n + docs + the shrink-only ratchets
task test:backend:unit:fast       # backend changes
task test:frontend                # frontend changes

# Frontend coverage: aggregate global and scoped-glob thresholds (`thresholds.perFile` is not enabled)
task test:frontend:coverage

# Before pushing: every CI gate that needs no service
task ci:fast

# Database or deployment paths: use disposable/hermetic targets only
task db:migrate:replay-check      # migration/model changes
task test:deploy                  # deployment-script changes
```

`task lint:frontend` first refuses a `node_modules` that is not what `pnpm-lock.yaml` pins (`pnpm lockfile:installed`: a green check over stale packages proves nothing about the production build), then runs ESLint, Prettier (`pnpm format:check`, pinned), the shrink-only ratchets (a11y, react-hooks, complexity, double assertions) and a **non-incremental** `tsc --noEmit`: run them through the task, so the local gate cannot be the more permissive of the two (`apps/web/tsconfig.json` sets `"incremental": true`, and a cached local run could pass where the runner's cold one fails).

Choose additional integration, agents, E2E, load, or multi-platform suites from the actual impact. Never run `task test:backend:exhaustive` by default; it remains intentionally excluded because of duration.

## Systemic Rules (hard-won)

These rules close recurring bug classes identified by the 2026-07 full-codebase audit. Each cites the canonical in-repo example to imitate. They are **mandatory** for all new code and for any file being touched (Boy Scout Rule).

Nine principles run through them; where no rule fits a new case, apply these:

1. **One fact, one door**: what several places read goes through ONE function, and a guard forbids a second.
2. **Declared, never inferred**: what cannot be read from a file (who pays, who files, how it reads) lives in a registry a guard holds complete.
3. **Enforced means published, published means enforced** (ADR-184).
4. **A count is exact, or it does not exist; a cut is stated** (ADR-185).
5. **A failure is said, never guessed, never read as success** (ADR-303).
6. **An effect is claimed before it happens and closed from an explicit result** (ADR-263).
7. **A switch removes the capability, never the record** (ADR-280).
8. **Nothing is held across a wait**: no session, transaction or lock around a network call (ADR-304).
9. **A prompt states what the code enforces, and nothing else** (ADR-284).

### Concurrency & async

- **An `AsyncSession` is never shared across concurrent tasks** (SQLAlchemy forbids it): each parallel fetcher opens its own through `get_db_context()`, imitate `domains/briefing/fetchers.py`. For a handful of indexed queries a sequential loop is simpler.
- **A session lives no longer than the queries it serves, never around a wait**: `get_db_context()` and `get_db` commit at exit, and the pooled connection returns only at commit/rollback. A `yield` dependency lives as long as the response, so a route that STREAMS authenticates through `get_current_active_session_for_stream` (guard `test_streaming_routes_hold_no_session_guard.py`); a runner drives a model turn with NO session open. Measure with `pg_stat_activity` (`state`, `xact_start`) during the act, never by reading the code.
- **No transaction stays open across a network call** (ADR-304). A connector client is never built on `ConnectorService(db)`: hand it a `DetachedConnectorService` or open it through `connectors/active_client.open_active_client` (guard `test_connector_client_on_session_guard.py`). A job that keeps its session commits its reads before every wait, in a session it owns. The chat turn's connector operations each end their transaction (`ConcurrencySafeConnectorService`), a client's own writes running on a short session of their own.
- **The server bounds it too** (ADR-304 amendment 2026-10-23): every application connection starts with `DATABASE_LOCK_TIMEOUT_MS` and `DATABASE_IDLE_IN_TRANSACTION_TIMEOUT_MS` (`database/server_bounds.py`; the migration engine carries none), and each one reached is counted (`db_bound_reached_total`).
- **A credential read writes nothing on its caller's session, and a claim that only `flush`es is no claim** (ADR-304): the API-key stamp is one atomic `||` merge apart, under a bounded `lock_timeout` (`connectors/api_key_use.py`); reminders are claimed ONE at a time, committed, settled conditioned on the claim, stale claims released on `updated_at`. A bot-global resource (the Telegram webhook) is set by the scheduler LEADER alone, never deleted by one stopping worker.
- **A token has ONE refresh door** (`connectors/oauth_refresh.py`, ADR-302 amendment 2026-10-23): one exchange per token across callers and workers, a write conditioned on the token it started from and bounded in its wait, `invalid_grant` re-verified before anyone is disconnected; a caller owning its session reads (`read_connector_credentials`) THEN asks `fresh()`. Only `oauth_refresh_exchange.py` sends `grant_type=refresh_token` (guarded).
- **No synchronous network or CPU-heavy call on an async path**: it freezes the whole event loop, SSE included. Use native async clients (`aembed_documents`, never `embed_documents`: `domains/journals/service.py`) or `asyncio.to_thread` for Pillow, Firebase, disk I/O (`domains/skills/executor.py`). Ruff ASYNC2 refuses what it can type (`open`, `pathlib`, `os.path`, `time.sleep`), never a path a helper returned; a file upload streams through `infrastructure/multipart_upload.py` (AC-035).
- **Singletons and module-level tool instances store no per-request state on `self`** (runtime, user language, metrics, contexts): it leaks between users. Pass parameters, use a `ContextVar`, or instantiate per call: `_LANGUAGE_RESULT_KEY` in `agents/tools/base.py`, `labels_tools.py`.
- **The lifespan is the last place a task finalizes**: uvicorn re-raises the stop signal once it returns (measured on 0.48), and no pending `finally` runs after it. Whatever holds a durable claim is stopped AND joined inside it — executions through `run_admission.drain_held_executions` (ADR-117 amendment 2026-12-04, `test_shutdown_order.py`).
- **All datetimes are timezone-aware UTC** (`datetime.now(UTC)`; `utcnow()`, naive `now()` and `date.today()` are forbidden). The display timezone comes from preferences / `DEFAULT_USER_DISPLAY_TIMEZONE`, never a `"Europe/Paris"` literal or default (guard `apps/api/tests/unit/test_no_hardcoded_timezone_guard.py`).
- **Elapsed time is computed on absolute instants**: Python subtracts two datetimes sharing a `tzinfo` on their wall clocks, 24 h for the 25 of a clock change (ADR-318).
- **A time a person says travels as a wall time WITH its zone** (`core/wall_time.WallTime`, ADR-380): the calendar clients take typed bounds (`connectors/clients/event_bounds`), never text, and tell the provider the wall time beside its zone — an offset stamped on the way is ANOTHER hour. Where a zone's clocks skip or repeat an hour, the instant is said (`zone_suffices`). A proof about time is a round trip in a zone away from UTC (`apps/api/tests/helpers/calendar_providers.py`), never a frozen form.
- **Periodic jobs that share a divisor align forever**: an `IntervalTrigger` counts from scheduler start. Every interval job carries `jitter=jitter_seconds_for(...)` or an entry in `JITTER_EXEMPT` with the reason it must stay exact (guard `apps/api/tests/unit/infrastructure/startup/test_scheduler_jitter.py`).
- **An external call needs a shock absorber sized for the burst, not for the volume** (ADR-254): the shaper's window is short, it composes the existing `RedisRateLimiter`, and it **expires open** on timeout and Redis failure: our own throttle is never why a request fails.
- **A provider call is spent on what changed** (ADR-414): after an act a screen reads again what the act may have changed, everything when it cannot say, never an estimate (`figuresMoved`); one trigger reads a thing once; a change is learnt from the provider's own feed, never assumed from an age the person would see. `connector_api_requests_total{operation}` names a route, never a resource (`test_operation_label.py`).
- **A provider's 429 is backpressure on ONE key, never the service's health** (ADR-108 amendment 2026-10-13): the API-key client records it as an answer, retries it jittered and hands a spent one back typed (`ConnectorAPIError` 429 with `Retry-After`).
- **A generation whose outcome is unknown is never relaunched** (ADR-221 amendment 2026-10-28): ONE policy for every LLM family (`providers/retry_policy.py`, applied by `create_llm`): never after a timeout or a loss once sent, at most `LLM_TRANSIENT_RETRY_MAX` after a 429, a 5xx or a connection that never left, never a stream after its first byte, nor answered by another form of the call (`client_retries.may_send_in_another_form`).
- **A connector request too** (ADR-221 amendment 2026-10-29): a transport failure is resent only when it cannot repeat an act (`connectors/clients/retry_policy.may_resend`); an event create carries the provider's idempotency derived from the effect key; a create with none to carry (contacts, tasks, mail) is sent once, its lost answer a failure.
- **Two endpoints serving one screen make ONE act** (ADR-271): `infrastructure/utils/single_flight.py`: whoever asks first runs it, whoever asks meanwhile gets the SAME object. It takes a FACTORY, its key is the WHOLE identity (a forced refresh never joins an unforced build), waiters are `shield`ed, and it is deliberately not a cache. A joiner collects nothing and files no decision.
- **It coalesces within ONE process only**: production sets `WEB_CONCURRENCY` to 4, so the Dockerfile `CMD` and the compose `replicas` do not prove a service single-process: read the environment. Across workers, `infrastructure/utils/shared_flight.py`: one worker CLAIMS the build in Redis, the others wait for the cache it fills; the OWNER releases by compare-and-delete on a token, waiting is bounded, a waiter that times out builds, a failure falls back to building, a FORCED refresh never waits, and the caller composes the whole key with its declared family head.
- **The predicate that redoes work asks « has this been built? »**, never « does it hold anything interesting? », which cannot tell a cold cache from an empty day and re-implements a threshold another module owns (ADR-248). A value with no TTL is never written, so it is invisible to every cache-only reader.
- **A retry needs a FACTORY, not an awaitable**: a coroutine is awaitable once. `retry_async` (`infrastructure/utils/retry.py`) is the core, `retry_with_backoff` delegates to it. Classify retryability structurally: the status code through `__cause__`, never the message; the message is a fallback when the chain carries none (`apps/api/src/infrastructure/llm/embedding_errors.py`, one classifier for every embedding caller).
- **A text flattener is linear by construction, and a validated URL is fetched on the address the check saw** (ADR-326): every paired span a flattening rule reads is bounded (`MARKDOWN_SPAN_MAX_CHARS`), no character belongs to two neighbouring classes (growth and exhaustive-equivalence tests, API and browser twins), and a validated URL leaves through `pinned_stream` alone, one validated hop at a time, never a client that follows redirects.

### Persistence

- **Never mutate a JSONB column in place** (`obj.meta["k"] = v`, `obj.meta.update(...)`, the same dict reassigned): SQLAlchemy silently skips the UPDATE. Always build a **new** dict: `obj.meta = {**(obj.meta or {}), **updates}`. `flag_modified`/`MutableDict` are intentionally absent (guard `apps/api/tests/unit/test_jsonb_mutation_guard.py`).
- **Concurrent counters use server-side atomic UPSERTs** (`pg_insert ... ON CONFLICT DO UPDATE` with column arithmetic): imitate `ChatRepository.create_or_update_token_summary`. Never SELECT → increment in Python → flush (lost updates).
- **Rows consumed by schedulers use `FOR UPDATE SKIP LOCKED` + an atomic status transition in the same transaction**: imitate `scheduled_actions/repository.py`.
- **Every distributed lock, lease or durable claim has a unique owner token** and, where stale writers can commit, a monotonic fencing token. Acquire, renew, release, heartbeat, complete, fail and retry are atomic and conditioned on the current owner/token; a failed heartbeat immediately aborts all later effects. `SET NX` then unconditional `EXPIRE`/`DELETE`, and `SKIP LOCKED` then work outside the claiming transaction, are forbidden. Test expiry, takeover, stale completion/failure and stale shutdown with two actors.
- **A bare enum member as the RESULT of a SQL expression is bound as `NullType`**: in `case((cond, Status.X), else_=...)` its VALUE reaches a `native_enum=False` column storing its NAME, and the transaction rolls back. Carry the column's type (`literal(member, Model.column.type)`, `_status_literal` in `meetings/repository.py`) and prove every repository transition on real PostgreSQL (`tests/integration/domains/meetings/test_repository_jobs.py`; guard `apps/api/tests/unit/test_no_bare_enum_in_sql_case_guard.py`).
- **Absence of an exception is not proof of delivery.** Durable work reaches `DELIVERED` or `SUCCEEDED` only from an explicit successful result: claim before external effects, persist attempts and errors, propagate a stable idempotency key; test total failure, partial success, crash after effect before commit, two workers. **And test a cancellation**: `except Exception` never sees `CancelledError`, so a claim's owner closes it `abandoned` through it (`write_through_cancellation`, ADR-263 amendment 2026-09-27 b).
- **A notification is delivered when `NotificationResult.durably_delivered` says so**: archived, pushed or sent on a channel, never an SSE event alone. A consumer filing « delivered » passes `require_durable=True` and counts a failure on a session of its own (guard `test_durable_delivery_guard.py`, ADR-263 amendment 2026-10-23).
- **A worker rebuilds a cached table from the DATABASE at startup, never from a shared blob**; only a cross-worker invalidation adopts the blob, because the writer republished it just before notifying (`load_published_pricing_cache`, ADR-063). Every writer of such a table publishes that invalidation after its commit, rebuild then notify (`refresh_and_publish_pricing_cache`). A cached value has as many writers as the tables it is built from: find them all.
- **A Redis key named by a user id declares the scope of its family** in `apps/api/src/infrastructure/cache/key_families.py` (`CONVERSATION`, `USER_CACHE`, `USER_LEARNING`, `USER_RUNTIME`, `GLOBAL`). The reset purges by declared family, never by pattern alone; an undeclared family is kept and counted (ADR-260; boot assert over `core.constants` prefixes, `apps/api/tests/unit/test_redis_key_family_guard.py`). Account deletion and « Tout oublier » remove learning keys; a reset never does.
- **No `CHECK` spans two columns a foreign-key action can touch**: a delete fires the FK actions independently, the CHECK rejects whichever intermediate state comes first, and `CHECK` cannot be `DEFERRABLE`: drop the column, not the invariant (ADR-276; only a real `INSERT` then `DELETE` on PostgreSQL proves it).
- **A Python `None` on a JSONB column is the JSON `null`, which `IS NULL` does not match**: `JSONB(none_as_null=True)` where a constraint or a query reads the column's NULL, proven on PostgreSQL (ADR-322).
- **A directory a setting names for files is declared in `core/storage_roots.py`** (durable, ephemeral with its reason, shipped): a durable one is a mount in every compose file (guard by VALUE, `test_storage_roots_mounted_guard.py`), the boot refuses one on the container's own filesystem, the account deletion purges every per-account root from that registry (ADR-395), and the account export carries or withholds each with its reason (`account_export/file_roots.py`, ADR-145 amendment 2026-12-16).
- **A same-named parameter bound in a select list and a comparison is two types under asyncpg**: bind each once, typed (ADR-305).
- **Every module reading the message table outside its repository declares how it reads** (`conversations/message_readers.py`: `VISIBLE_ONLY` or `WHOLE_RECORD` with a reason, AST guard), and every archived metadata is built by a `build_*_metadata` (`agents/api/archive_metadata.py`, AST guard). A turn archives up to THREE rows, and a repair predicate names the KIND of row, never only its correlation key (ADR-276).

### Registries & vocabulary

- **The domain vocabulary is singular** (`contact`, `email`, `event`, `file`, `task`, `place`, `route`), `DOMAIN_REGISTRY` (`registry/domain_taxonomy.py`) the single source of truth, `result_key` derived there. Extend the registry, never a new hand-maintained table.
- **A domain is decided on every surface** (ADR-423): its row in `shared/domain_surfaces.py` says what the voice does with it and which key of each telling surface (briefing, feed, radio, heartbeat, discussions, routines) tells it, or why none does; the boot refuses a domain with no row (`assert_domain_surfaces_complete`), and `PHONE_DOMAINS` is derived from the table.
- **Every registry keyed by an enum or domain gets a boot-time completeness assert** (model: `drafts/display.py::assert_registry_completeness`, ADR-085): the app refuses to boot on a missing entry. Silent fallbacks on unknown keys are how features die invisibly.
- **Serialization pairs (`to_serializable_dict` / `reconstruct_*`) have a round-trip equality test over all serialized fields**: a field added on one side is lost after every HITL checkpoint resume.
- **A status vocabulary is a contract: every member is PRODUCED somewhere and READ somewhere else** (ADR-303). `AgentResultStatus` is binary (`SUCCESS`/`ERROR`), a partial failure is a `SUCCESS` carrying `AgentResult.failed_steps`. `test_agent_status_vocabulary_guard.py`: the `Literal` IS the enum, no reader compares a status to a retired value, every member lives in at least two modules. Writer and reader share the field CONSTANT (`FIELD_SUCCESS`, `FIELD_ERROR`, `FIELD_ERROR_CODE`), never a convention.
- **A graph config's run id has ONE reader** (`core/run_config.run_id_of`, guard `test_run_id_single_reader_guard.py`): it lives in `metadata`, and a reader of `configurable`, a key no writer writes, files its acts under the THREAD id.
- **A ReAct answer reaches the response model as PROSE, and it never sees a tool result** (ADR-263 §23): the register's succeeded acts are stated in a directive of their OWN, as the model's own acts (`response_directive_performed_actions.txt`), never as data lines beside the answer.
- **Registry items meet through ONE door, and a narrower reading never strips a card** (ADR-022 amendment 2026-12-04): every merge goes through `data_registry/merge.py` (AST guard `test_registry_merge_door_guard.py`); the newest reading stays the item, its card keeps a richer one of the same turn and clean effect epoch. A read declares its `coverage` (the projection its request sent) through `create_registry_item`, or nothing.

### i18n & prompts

- **Backend user-visible strings go through the central i18n mechanisms** (`core.i18n_*`, `APIMessages`, `HitlMessages`, `i18n_drafts`): never inline French or any language in Python, fallbacks, parameter defaults and LLM scaffolding around versioned prompts included. All 6 languages, zh included.
- **A language nobody passed is the DECLARED one** (ADR-323): `resolve_language(x)` answers an explicit `x` normalised, else the language declared where the person became known (`Accept-Language` through `RequestLanguageMiddleware`, the account in `_authenticate` / `get_optional_session`, `language_scope` for out-of-turn runs, sweeps, Telegram and voice lookups), else `DEFAULT_LANGUAGE`, validated at boot. A stored language is read through `normalize_language`; a code bound for a PROVIDER passes verbatim (`language or resolve_language()`) and is mapped at the client boundary.
- **Language guards** (ADR-323): no parameter, field or constant defaults to a language (`test_no_language_default_guard.py`); every table keyed by language holds exactly the six canonical codes (`test_language_table_completeness_guard.py`); gettext catalogs hold exactly the msgids the code names, translated in six languages, `.mo` equal to `.po` (`test_gettext_catalog_guard.py`, kept by `apps/api/scripts/i18n/sync_catalogs.py`); an `Annotated` never sits inside a union (`test_annotated_metadata_guard.py`).
- **What only the MODEL reads is technical English or a versioned prompt**, never a translation of one language. ADR-323 lists what remains French or translated (prompt files, section headers, `memories/emotional_state.py`, classifier action types, tool messages through `_()`), changed only after a measurement.
- **Every model call declares what it is told of who the person is** (ADR-412): `infrastructure/llm/identity_roads.py`, keyed like `LLM_SPEND_ROADS`: `STATED` through builders calling `owner_identity_block`, `PROJECTED`, `OUTWARD` (never the block: a writer to others, an untrusted-ground sub-agent) or `UNNEEDED`, guarded both ways. The identity has ONE door (`infrastructure/owner_identity`); a mail a model reads says whether the person wrote it (`connectors/mail_authorship`, `MAIL_LISTERS.authorship`).
- **Chinese has TWO canonical codes by layer**: backend `zh-CN` (`User.language`, `SUPPORTED_LANGUAGES`, all backend table keys), frontend `zh` (URL locales, `apps/web/locales/zh/`). Never key a backend table on `zh`, never do ad-hoc normalization (`language[:2]`…): every raw locale goes through the chokepoint `normalize_language` (`core/i18n.py`).
- **Prompt text lives in versioned files under `prompts/v1/`**, few-shot examples and system scaffolding included, loaded via `load_prompt()`; never inline in `.py`.
- **A prompt never carries a tunable numeric value in prose**: it reads settings via a placeholder (model: `{semantic_broad_batch}` in `smart_planner_prompt.txt`, ADR-184).
- **Every `{placeholder}` of a prompt has a producer in the module that loads it**, and a file containing `{{` is rendered by `.format()`, never `.replace()` (ADR-284; `test_prompt_placeholders_are_produced.py`, `RENDERED_BY`, `PROVIDER_TEMPLATE_SYNTAX`).
- **One instruction per context, emitted only when the content exists** (ADR-284): `response_context_sections.txt` declares `key|Tag|description` in injection order, and `get_response_prompt` neither wraps nor escapes anything itself.
- **The bound a prompt publishes is the bound the tool enforces, from ONE constant, and a prompt promises only what the turn can run** (ADR-284): `<Computation>` is rendered iff `run_python_tool` is bound AND the capability is on, with the enforced budget.
- **Prose never lives in a `.py`, and neither does a fallback** (ADR-284): one-line scaffolds go in a `key|template` lines file read by `parse_prompt_sections` (`core/prompt_store.py`, ONE parser); tool payload messages are technical English (ADR-256); a language's NAME goes through `core.i18n.get_language_name`; every `*_prompt_version` setting has a reader (`test_prompt_version_settings_have_readers.py`).
- **A model-authored HTML answer is held to a declared vocabulary** (ADR-177 amendment 2026-11-23): `display/response_vocabulary.py` says each component's element and the blocks it holds; ONE normaliser (`display/response_structure.py`) writes the token stream and the archived text alike, never a browser twin; the directive teaches exactly that vocabulary (`test_html_directive_css_sync.py`).

### Constraints & verdicts

- **A constraint the system enforces is published to whoever produces the value** (ADR-184): `_manifest_to_dict` gives the planner `min`/`max` on every bounded parameter. Whatever a validator can reject, its producer must be able to read: each bound of a model's answer schema is stated in its prompt, tolerated or out of reach (`test_model_output_bounds_guard.py`).
- **What a page may refuse is held to what the server sends, and a refusal is said** (ADR-411): every `z.enum`, `z.discriminatedUnion` and strict object of the web is declared against its server shape, a model the server builds from, never a hand-written `dict` (`test_web_closed_lists_guard.py`, `test_web_strict_objects_guard.py`): a member or a field added on the server goes to the page in the same change. An answer is read through `readAnswer` (`useApiQuery`'s `decode`), which reports a refused 2xx (alert `WebAnswerRefused`).
- **What is mechanically repairable is repaired before validation**, never reported as a defect: out-of-bounds numbers are clamped in `SmartPlannerService._build_plan` (`planner/parameter_bounds.py`), beside the `for_each_max` auto-correction. What needs invented intent (`pattern`, `enum`, wrong types) stays a real error.
- **A count shown to the user is a claim: it is exact, or it does not exist** (ADR-185): an aggregate over the whole set (`GROUP BY`, `COUNT(*)`), the ROWS paged alone, the exact total shipped beside the page so a cap is stated. A page and its counts come from ONE filtered statement, and every ordering ends on the primary key.
- **The agents' per-request ceiling bounds ONE request, never an internal reader** (ADR-185 amendment 2026-11-15): a one-request door (`list_events`, `search_emails`, `list_task_lists`…) says its cut (`truncated`); a reader of a window or a set drains pages (`list_events_window`, `read_history`, `list_every_task_list`), a figure shown is the provider's (guard `test_connector_ceiling_guard.py`), and a reader of the person's calendar reads every calendar they own (`read_owned_events`; not the agent's calendar tools nor a peer's read).
- **Folding identity has exactly one implementation** (ADR-185): resolve the raw spellings from an aggregate and match them EXACTLY in SQL (`IN (...)`), never re-express `fold_name` as `unaccent`+`lower` (`_spellings_for` in `relations/service.py`).
- **A validation verdict is not a failure**: `route_from_planner` never reads `is_valid`, a rejected plan executes unchanged. Telling the user an operation was blocked requires the capability never to have run (`attempted_tool_names` in `plan_blockers.py`, ADR-184); one that ran and failed is told by the failures directive.
- **A Google scope judges only the provider it describes** (ADR-184 amendment 2026-10-13): a scope verdict reads `ungranted_scopes` (the category from the tool CLASS, the account's connectors from `active_connector_types_ctx`), never `required ⊆ granted` alone.
- **A step that ran is never « blocked », and nothing offers a tool no connector serves** (ADR-184 amendment 2026-10-14): a failure has ONE channel, the failures directive, or the CARD for a confirmed draft; « no connector is active » is `ToolErrorCode.CONNECTOR_NOT_ACTIVATED`; a card never shows a code or an error's text (census guard, ADR-303); a provider-bound tool no ACTIVE connector serves leaves the turn's and the voice's catalogue.
- **A narrowing filter is more permissive than the decider, never less**: an `ILIKE` on the raw needle is stricter than the `fold_name` it feeds and discards the rows folding exists to catch (ADR-276).
- **A source says why it has nothing**: `used | empty | disabled | unavailable` (ADR-292), `NOT_REQUESTED` (ADR-269): « I did not look » is neither « found nothing » nor « could not look », and a blind source is named, never read as empty.
- **What is stored is read** (`SELECTORS_READ_BY`, ADR-268): a value accepted, stored, displayed and dropped is ADR-184 pointing the other way.
- **A chained field means what the ontology relates, never what a role on it says** (ADR-335 amendment 2026-12-06): the card's entity (`semantic/card_entities.py`) composed with declared relations down to the field's type; a consumer declares its role. ONE rule (`source_grounding.chained_output_admitted`) for hints, examples, pre-execution check and guard, through every form the executor reads (`test_link_agreement.py`, `test_reference_site_agreement.py`); a refused legitimate link is a missing relation, entity or element.

### Tools

- **Every tool carries `@track_tool_metrics` and `@rate_limit`** (settings-driven via lambda), especially tools hitting paid external APIs. This is a policy, not a per-file choice.
- **Tool-module imports fail loudly in dev/CI**: a swallowed `ImportError` silently removes a tool family, so never `except Exception: pass` around them. `_import_tool_modules` raises outside production (counts `tool_module_import_failures_total` in prod); `tests/unit/domains/agents/tools/test_tool_registry_smoke.py` imports and invokes every registered tool.
- **A tool that acts declares what it owes the user**: `mutation_policy` on the manifest (`read`, `draft`, `confirm`, `direct`, `reversible`, `artefact`, `sandboxed`, the last four with a written reason), checked at boot by `assert_mutation_policy_completeness`. `direct` needs execution identity and a durable claim, never fabricated approval. Only `search` (`get_`/`search_`/`list_` names) is exempt; `readonly` is an inference fallback, no exemption. MCP tools use `confirm`: annotations bound effects, existing owner choices grant authority separately (ADR-255/ADR-368).
- **A boot-time completeness assert must actually stop the boot**: completeness failures raise `StartupCompletenessError` and are re-raised by the step; unrelated failures keep their resilience (ADR-263).
- **Error payloads returned to the LLM embed no raw traceback or user params.** Classify with the `ToolErrorCode` taxonomy, never by string-matching an exception message: shrink-only ratchet `test_no_message_substring_classification_guard.py`, over the whole of `src/`, following the alias a message is read through.
- **A tool fails by RETURNING, and what it returns is READ by one predicate** (`core/tool_outcome.explicit_success`, ADR-303): `ToolErrorModel.to_response()` and `UnifiedToolOutput.failure()` never raise, so a reader watching for exceptions counts every failure as a success. The register, the metrics decorator and the ReAct loop share it; a failure log carries the error CODE, never the message.
- **What a failure means reaches the model** (ADR-303): pipeline step failures through the runtime failures directive (the exact total, the tool named), ReAct failures through a STRUCTURAL marker (`ToolMessage.status="error"`), because told nothing a model invents a diagnosis. A declared failure buys NO iteration (ADR-256; `bool(pydantic_model)` defeats it).
- **What reaches a provider SDK is an EXACT `str`**: `HumanMessage.text` is a `TextAccessor`, a `str` subclass google-genai validates into an EMPTY request. Normalise at the funnel (`GeminiRetrievalEmbeddings._exact_str`) and at the chokepoint naming the user's message, never caller by caller (ADR-266).
- **A provider branch never hands a STORED value to an SDK**: `kwargs_for` is the only seam on EVERY branch of `_prepare_provider_config` (`test_reasoning_seam_guard.py`: every `ProviderType` × every level, nothing non-JSON in the constructor kwargs). A value an operator types is normalised ONCE for every reader (`providers/ollama_urls.py`); a kwarg several sources write (`extra_body`) is merged, never assigned.
- **A provider is served by its native client, never by an OpenAI-compatible shim** (ADR-267): the shim cannot say what the bridge does not spell, and its silence reads as a model defect.
- **A sub-loop's budget end is a closing pass, never an answer of LangGraph's** (ADR-083 amendment 2026-10-13 b): `ReactSubAgentRunner` gives its last call no tool (`react_runner_closing`), its limits count graph STEPS (`react_runner_budget`), and every reader maps the typed `outcome`, never the text, the partial in its own fields.
- **A step's words and its result are two facts** (ADR-074 amendment 2026-12-12): a tool publishing its own `result` (an MCP answer, the calculator's value) keeps it as the step's result, its words beside it under `FIELD_STEP_WORDS`; whoever reads a step's words goes through `core/tool_outcome.step_words`, never `result`.
- **A read tool's data reaches the answer through its data block, in both modes, and a payload's declared failure is never returned as a success** (ADR-347): put facts in `structured_data` (the message is a header); a tool whose message renders its data declares `pipeline_data_channel` with a reason; formatters answer a failure with `failure()`; a connector tool runs in registry mode.
- **What a turn may offer is filtered once** (ADR-280 amendment 2026-10-18): a switched-off capability, a disabled MCP server, a missing connector and a forbidden application operation all apply in `services/turn_catalogue.build_turn_catalogue`; the planner, the ReAct loop, the router, the initiative, a sub-agent and a skill's plan read that snapshot (`test_turn_catalogue_single_authority_guard.py`).
- **An MCP tool is confirmed on ONE rule in every mode** (ADR-263 amendment 2026-10-30 (b)): the gate reads the turn's offered manifest, ReAct asks on `registry/confirmation_rule`, a Pipeline step reading, or ordered after, a pending act waits and resumes on its real result, the answer telling the work done beside it (`nodes/plan_resume`) and what a confirmed tool call returned (ADR-368 §10); a routine confirms only what its FORM pre-approved.
- **`context_domain` on a read tool needs its whole chain**: a `RegistryItemType`, a registered `ContextTypeDefinition`, emitted `registry_updates` and a `context_key` on the manifest (the loader validates the key at boot); declared alone it is inert (ADR-276, `agents/workboard/context.py`).

### Observability & honesty

- **No PII above DEBUG** (ADR-317): names, emails, GPS coordinates, memory/journal content, message bodies, and every text a person wrote or a model wrote about them (queries, topics, instructions, answers, file and label names, URLs). A line above DEBUG carries FACTS (counts, lengths, identifiers, codes, a URL's host). Enforced by the VALUE, not the field name: `tests/unit/test_log_content_guard.py` refuses a preview or a value derived from content, each allowance with a written reason.
- **Under a content NAME the filter keeps a count, a flag or an absence and nothing else** (a coordinate name, nothing at all), so a fact is logged under a name saying what it is (`origin_id=`, never `origin=`). Other containers' lines reach Loki through the same URL rules, applied by Alloy (`test_promtail_query_redaction_guard.py`). An unparsable output goes through `log_unreadable_text`.
- **What an error TEXT quotes is withheld by the filter** (`observability/quoted_content.py`: PostgreSQL `DETAIL`/`CONTEXT`, SQLAlchemy parameters, Pydantic `input_value=`, tracebacks). A database failure is logged by its facts (`infrastructure/database/errors.py`: SQLSTATE, constraint, table, never `str(e)`), every engine hides its parameters (`test_sql_parameters_hidden_guard.py`), and a vendor's refusal by status and bounded code (`voice/vendor_refusal.py`, ADR-345; shrink-only `test_vendor_body_excerpt_guard.py`). The DB encrypts what the logs must not leak.
- **Logging is configured before the application is imported, and a logger is bound where it logs**: whatever logs before `configure_logging()` keeps structlog's defaults, no level or PII filter. The configuration is `main.py`'s first application import (`observability/logging_bootstrap.py`, guard `test_logging_configured_first_guard.py`), and the tool bases expose `logger` as a property (`_ToolLoggerMixin`), never bound in a singleton's `__init__`.
- **A latency SLI observes only a turn a person waits for** (ADR-119 amendment 2026-10-18): `streaming/latency_sli.py` is the one door to the two latency histograms (AST-guarded), and a quantile alert evaluates only from `1 / (1 − q)` observations up.
- **An `except` handler whose body is only `pass` is forbidden** (CodeQL `py/empty-except`): use `contextlib.suppress(SpecificError)` with the justification ABOVE the block (`infrastructure/database/session.py`); when one branch swallows while another logs, nest `with suppress(...)` inside the `try` (`agents/api/sse_keepalive.py`). A swallow hiding a real signal gets a `logger.debug(...)`. Guard `apps/api/tests/unit/test_no_empty_except_guard.py`.
- **A docstring describing behavior the code does not have is a bug**: fix the code or the doc in the same change.
- **A metric nobody can see is a metric nobody acts on**: a panel, a recording rule or an alert reads every Prometheus metric in its EXPRESSION (shrink-only `test_metric_coverage_ratchet_guard.py`; `task ratchet:metrics` only removes). A labelled counter that never fired has no series: a panel reads `... or on() vector(0)` with `"noValue": "0"`, an alert needs the series exported at zero from boot (`export_at_zero`, `test_alerted_series_exported_at_zero_guard.py`, ADR-119).
- **A dashboard is held to what it states** (ADR-333 amendment 2026-12-03): add a panel with its `w` and `h`, then `task dashboards:fix` writes what a machine decides (ids, positions, sources, query mode, zero fallback); `task lint:observability` refuses the rest — a label the series lacks, two sides that cannot pair, a window shorter than its step, a metric nothing writes (`scripts/observability/dashboard_lint.py`, `test_grafana_dashboard_lint_guard.py`).
- **A gauge that counts rows is set from the rows** (ADR-185, ADR-333 amendment 2026-12-03): moved by `inc()` / `dec()` alone it restarts from zero with every worker and goes negative. Only work in flight is counted that way, declared in `IN_FLIGHT_GAUGES` (`scripts/audit/measure_metric_coverage.py`, guard `test_metric_producer_guard.py`); a rule whose label set changes takes a new name.
- **Dead code is deleted, not kept "for later"**: wire it or remove it, and record the decision in a short ADR.
- **Optional configuration is validated as a matrix**, not only empty and fully configured: every supported Alertmanager receiver combination starts and routes representative labels; every dashboard query resolves to a metric producer, recording rule or documented datasource. Syntax-only validation is insufficient.
- **A guard that runs for no case guards nothing, and one that matches a NAME validates a name**: prove it on a failing fixture and read AST calls (ADR-245 amendment, ADR-263).
- **A figure declares what it is** (`SeriesKind`: a count, two measures stacked, a mean), a mean computed from a SUM and its observations: a sum of means is not a quantity (ADR-263).

### Spend, quota and authorship

- **Where a module's model spend is recorded is DECLARED, never inferred** (`LLM_SPEND_ROADS`, `infrastructure/llm/spend_roads.py`): accounting is ambient, so a file cannot answer it. Four roads: `TURN` (ambient), `ACCOUNTED` (its own, out of turn), `CALLER` (a NAMED accountant, itself checked), `INSTANCE` (no owner, a written reason). The guard reads AST calls and refuses an omission, a stale entry, or a road the module does not take.
- **A euro nobody owns still reaches a ledger**: self-diagnosis, catalogue translations and the broadcast translator must NOT touch `user_statistics`; `domains/usage_limits/instance_spend.py` feeds `InstanceDailyBudget`, a separate path since `token_usage_logs.user_id` is `NOT NULL`. Recording is half a ledger, asking first the other: modules call `is_instance_spend_blocked`, and an ungated one declares why in `INSTANCE_GATE_EXEMPT`.
- **Who pays decides who is billed** (`domains/usage_limits/cost_bearers.py`): `provider_api_keys` has no `user_id`, so LLM, TTS, STT, image and Maps run on the deployment's key; `get_api_key_credentials(user_id, …)` is per-account, so Perplexity, Brave, the weather connector and telephony run on the person's own. The guard compares the declaration to what `check_user_allowed` enforces, in BOTH directions.
- **The authorship of a register row is declared by the CALL SITE**: `track_proactive_tokens` has no default, one predicate decides it (`effects/source.py`). The briefing is reached from `GET /briefing/*`, a reminder is `scheduled`, only a runner sweep is `proactive`.
- **A capability that is not a TOOL records no consultation by construction** (`record_treatment` fires from the tool gate alone): `effects/user_data_readers.py` makes every out-of-turn surface declare its recorder module or a written reason, over a COMPLETE list (every funnel `task_type` plus every `ProactiveTask.task_type`). A cache hit is not a consultation, a hidden section was never opened, a source that refused reads `failed`.
- **A tracker writes once, whichever door opens first** (ADR-117 amendment 2026-11-05): `_write_pending` holds a lock and rereads what is pending, a write of its own runs through its caller's cancellation, and a cancelled pump is awaited (`cancel_and_wait`), never left to close beside its caller.
- **A row recorded outside a published collector is DROPPED**: a surface running alone opens its own run (`consultation_collector`) when `collector_is_active()` says nobody did, and joins the turn otherwise.
- **The register is OFFERED, never fetched**: `agents` imports `relations`, so `domains/shared/consultation_sink` holds the seam, the register installs itself at import, and the contract is NAMED, never `**Any`. The coupling ratchet counts LOCAL imports: a function-level import only hides the edge.
- **Every direct client caller is ENUMERATED** (`effects/direct_client_callers.py`): a module importing from `connectors/clients` never meets the tool gate, so the import graph is walked and each declares itself a recorder (naming its surface), not-a-read (with the verified reason) or a debt (empty, shrink-only).
- **A capability reached through its CLIENT is invisible to the gate**: the register answers « which capability LIA used », never « whose data »: an interest sweep's Brave query is recorded at `_try_source`, the one place every source runs.
- **A proactive notification is an ACTION, and it is CLAIMED** (`effects/out_of_turn_effects.py`): claimed before the push leaves, settled from `NotificationResult`, never from the absence of an exception. One claim per THING SAID, not per run: the seam names the `occurrence`.
- **A direct-read surface DECLARES its vocabulary; nobody transcribes it** (`domains/shared/consultation_surfaces.py`): `TREATMENT_DOMAIN_OVERRIDES` merges the declaration, `assert_treatment_domain_completeness` checks the capabilities too, `record_surface_consultations` is the ONE door (a guard refuses any other caller of the seam), and the surface key is shared with `CONSULTATION_RECORDERS`.
- **Every accounted run names who files it in the decision register** (ADR-263 amendment 2026-09-27): a module opening `TrackingContext(` or `out_of_turn_spend(` is declared in `effects/decision_filers.py` (AST guard); a one-shot act is filed once (`record_decision_once`); a click that acts is an ACTION (`shared/action_sink.py`).
- **Every token the PLATFORM pays for answers to BOTH ceilings** (ADR-272): the account's and the instance's day; only what a person pays with their OWN connector key is outside. A chokepoint is the INNERMOST door (`get_structured_output`), never its wrapper; a gate that returns early bounds nothing. The verdict is one, the transport decides how it is received: a request path raises (`enforce_usage_limit`, `usage_limits/enforcement.py`), a background path degrades (`spend_blocked`) and logs **skipped**, never *failed*. `test_every_spend_site_is_bounded` walks the registry.
- **One usage guard, and `LLM_CHOKEPOINTS` names every door** (`infrastructure/llm/usage_guard.py`): a call with no owner is never blocked (its bound is the instance ledger), and `"system"` is not an account.
- **Reading a provider's usage metadata has ONE implementation** (`infrastructure/llm/usage_metadata.py`), with `model_name_of`.
- **Every euro the platform pays for a person is traced, displayed, attributed and counted for that person, whatever the modality or the path** (owner rule, ADR-272 amendment 2026-09-20): `pending_families()` is the ONE persistence predicate (a guard refuses a `_*_records` bucket it does not read); a counter never fails open (`track_google_api_call` counts `google_api_calls_unaccounted_total`, alert `GoogleApiCallsUnaccounted`); an out-of-turn surface opens its accounting around the WHOLE act; the road is declared in `domains/google_api/spend_roads.py`.
- **A billed Google Maps image is counted where Google bills it**: at the proxy, on the 200, through ONE helper, never pre-counted when the URL is built, joined to its turn by a run id SIGNED over (run id, account). One figure for what a run cost: `MessageTokenSummary.billed_cost_eur`.
- **A Maps call is filed at the SKU its REQUEST triggers, and a price is the vendor's, read** (migration `d5f8b2a6c9e3`): Places by field mask (`:lite`), Routes by request features (`routes_sku_suffix`), a Route Matrix per ELEMENT (`units`, persisted as `request_count`). A correction migration replaces only a value LIA shipped, never an administrator's.

### Size & structure

- **A logical file stays under 600 logical SLOC** (tokenize + AST, no docstrings/comments/blanks: `scripts/audit/measure_sloc.py`). Larger files are frozen at their audited size +2% in `apps/api/tests/unit/file_size_baseline.json` and only shrink (`task ratchet:update` lowers, never raises; guard `apps/api/tests/unit/test_file_size_ratchet_guard.py`; doctrine `docs/guides/GUIDE_DEVELOPPEMENT.md`). Data modules (`core/i18n_*`, `core/config/`, `core/constants`, `domains/llm_config/constants`) are exempt. Extract a cohesive module, never bump the cap.
- **What a worker holds for its whole life takes its compact form, once** (ADR-283 amendment 2026-10-12): an embedding vector is a `float32` array, never a `list[float]` (`agents/services/tool_vectors.py`), a per-user MCP catalogue is parsed once per worker (`ServerVectorCache`), an argument model class is built once per JSON schema (`build_args_schema`), its output fields walked once (`output_fields_from_schema`), the startup heap is frozen last (`startup/process_heap.py`), a BM25 index is one per key. A census walks types and sizes only: a referrer walk killed a production worker.
- **What a singleton loads is multiplied by the worker count**: bound it (`VOICE_STT_MAX_RECOGNIZERS`, least recently used out), a decode in flight keeping its own reference (ADR-283).
- **A heavy library is imported where it is used**: `LAZY_ONLY` in `test_lazy_heavy_imports_guard.py` declares each measured cost and refuses a module-level import under `src/`, module-level `try` included (ADR-283).
- **A connection budget has a FLOOR as well as a ceiling**: `ConnectionBudget.persistent_total`, with `test_postgres_memory_floor_guard.py` reading compose and profile together (ADR-283).

## Architecture

### Monorepo Structure

- `apps/api/` — Python 3.14 FastAPI backend (source in `src/`, tests in `tests/`)
- `apps/web/` — Next.js 16 + React 19 + TypeScript frontend
- `infrastructure/` — Docker, database seeds, observability config (Prometheus, Grafana)
- `docs/` — 1,000+ documentation files, ADRs, guides, runbooks
- `scripts/` — Deployment, analysis, and utility scripts

### Backend Architecture (DDD)

The backend follows Domain-Driven Design. Entry point: `apps/api/src/main.py`.

- `src/core/config/` — Modular settings composed via multiple inheritance into a single `Settings` class. Access via `from src.core.config import settings`. Each domain module (agents, llm, database, security, etc.) is a separate Pydantic `BaseSettings` subclass.
- `src/core/constants.py` — Global constants and default values used by config modules.
- `src/domains/agents/` — The main domain. Contains the LangGraph graph, nodes, tools, services, and orchestration.
- `src/domains/` — Other bounded contexts: `auth/`, `connectors/`, `voice/`, `interests/`, `habits/`, `heartbeat/`, `user_mcp/`, `users/`, `conversations/`, `reminders/`, etc.
- `src/infrastructure/` — Cross-cutting: Redis cache, LLM factory/providers, MCP client pool, rate limiting, observability.
- `src/infrastructure/startup/` — Lifespan step modules (ADR-123): one module per subsystem (registries, caches, agents, integrations, schedulers, observability, shutdown), one typed function per contiguous boot segment. The `lifespan` in `main.py` remains the single orchestration point — a new startup step means a function in the matching module AND a call in the lifespan, in the position dictated by the order-dependency header comment.
- `src/api/v1/routes.py` — FastAPI route definitions.

### LangGraph Agent Flow

Two engines run a turn, chosen in the chat header's menu (ADR-070) or per request by « auto » (ADR-390):

**Pipeline mode** (default — economical, deterministic, ~4-8× fewer tokens than ReAct):

```
User Message → Router Node → (conversation → Response)
                           → (actionable → Planner → Semantic Validator → Approval Gate → Task Orchestrator → Tools → Response)
```

**ReAct mode** (autonomous, iterative — for exploratory or ambiguous queries):

```
User Message → Router Node → (react mode → ReAct Setup → ReAct Call Model ↔ ReAct Execute Tools → ReAct Finalize → Response)
                                                                 ↕ ReAct Recovery (a declared gap, bounded passes — ADR-310)
```

Both modes converge on the same Response Node and stream via SSE. The `react_agent` LLM type in `LLM_TYPES_REGISTRY` is dedicated to the ReAct loop.

**A MODE is chosen, an ENGINE ran** (ADR-390): « auto » is never an engine. The router settles the turn's engine once (`TurnEngine`, a resumed turn keeps its own), and every reader of « which engine » goes through `executed_mode_of(context)` (guard `test_execution_mode_door_guard.py`); the web vocabulary is held to the API's (`test_execution_mode_frontend_sync.py`).

**Six ReAct invariants (ADR-248, ADR-286, ADR-310), each paid for by a defect measured on a real turn:**

1. **A message that still carries `tool_calls` is never an answer**, nor is a reply the provider cut at its output budget: it never reaches `messages` and stops the loop as `output_truncated` (`react_output_guard.py`, ADR-275 amendment). On a budget exit `react_finalize_node` publishes an EMPTY `final_message`, the response node synthesises from the tool results, and the stop reason travels to a versioned directive forbidding announced work, deliberately not gated on `DIAGNOSTICS_ENABLED`: a turn ends when its answer is sent.
2. **The stop condition is ONE predicate** (`react_exit_reason`), read by the router to decide and by the finalize node to explain.
3. **The loop knows what the pipeline knows.** `react_setup_node` injects the psychological profile through `build_psychological_profile` and the KNOWLEDGE SPACES through `build_knowledge_block` (the pipeline's own `<UserDocuments>`, from the bundle the router prefetched, read with `peek_response_context`, never consumed); the tool cap keeps every family reachable (ADR-293). A rule that only reaches the response node can reword a promise, never turn it into an action. Context blocks live in `nodes/react_context.py`, one best-effort builder each.
4. **A turn that stops mid-flight closes its own books**: the persisted `AIMessage` keeps `tool_calls` nobody will answer, and every later turn on the thread would be rejected by the provider. `react_finalize_node` emits one `ToolMessage` (`status="error"`, saying it never ran and what to do next) per abandoned call; a call with no `id` is skipped, never paired by guesswork. The turn-start repair stays the net for a hard kill and purges BOTH shapes of a call: `tool_calls` and the typed block in list-shaped `content` (`function_call`, `tool_use`).
5. **A tool result is projected item by item under a token budget, and the cut is stated** (ADR-286): `render_data_block` (`tools/react_tool_wrapper.py`) pages the heaviest list of `structured_data` at ITEM boundaries, the first item whole, under `min(react_tool_result_max_tokens, window × react_tool_result_window_fraction)`; `compose_tool_message` appends `tool_result_budget_note` AFTER `</external_content>` and counts it (`react_tool_result_truncated_total`).
   - The provider's raw tree never leaves the builder (`build_emails_output` pops `payload`); a tool whose data only the executor injects declares `execution_modes={pipeline}` (`local_query_engine_tool`). The block fails CLOSED: `mark_untrusted_data` wraps it as external unless every registry item it carries is INTERNAL.
6. **A turn is judged on its RESULT: a gap it declares buys a bounded recovery pass** (ADR-310). Every fact the loop SET OUT to obtain (the person's, and each cross-check it started) ends obtained or declared in an `<unresolved>` block with the rungs tried; a detail nobody asked for is no gap. A result answering ANOTHER question is an obstacle like an error. The ladder: the call corrected, another source marked `(fallback)`, the declaration.
   - `should_recover` CALLS `react_exit_reason` and routes a declared gap to `react_recovery` while a pass is left (`REACT_RECOVERY_PASSES_MAX`, `0` = off). The node calls no model and removes the draft; later calls are SHOWN the draft and a directive, never written to `messages`. The final message REPLACES the draft, so it restates every finding, and a pass ending with no usable answer hands the draft back.
   - Relative dates become ISO 8601 before any tool parameter, and **a tool never replaces a value it cannot read**: it refuses it (`INVALID_INPUT`, the format, today's date), under ONE constant read by the manifest AND the `@tool` schema (the loop binds the schema, never the manifest).

**Ephemeral Python (ADR-249, ReAct only).** `run_python_tool` runs a short script in the SKILLS sandbox (SEC-001) when a step needs computation a model does badly. The manifest declares `execution_modes={"react"}`, and nothing may OFFER it to a planner that cannot run it: a CATALOGUE reader applies `manifests_for_mode`, the initiative node is bounded by `is_initiative_eligible`, which refuses by CAPABILITY ahead of every preference.

`execute_source` refuses any sandbox mode but `container`. The turn's data reaches the script on stdin, never re-typed into the source; the code is admin-visible in the debug panel and nowhere else.

The iteration budget is ADR-238's domain-span value as a STARTING allowance, extended while the loop keeps producing results (`react_progress_extension_enabled`); `react_agent_max_iterations` and the compute timeout stay the hard bounds. A `success: false` or empty result is not production.

Key files:
- `src/domains/agents/nodes/routing.py` — Conditional routing functions between nodes
- `src/domains/agents/nodes/planner_node_v3.py` — Plan generation (ExecutionPlan DSL)
- `src/domains/agents/nodes/task_orchestrator_node.py` — Parallel task execution
- `src/domains/agents/nodes/response_node.py` — Final response synthesis
- `src/domains/agents/nodes/react_*.py` — ReAct mode 5-node loop (setup, call model, execute tools, recovery, finalize)
- `src/domains/agents/models.py` — `MessagesState` (LangGraph TypedDict state with message truncation reducer)
- `src/domains/agents/orchestration/` — ExecutionPlan schemas, parallel executor, validators

### Alternative orchestration: read-only domains without LangGraph

Not every feature needs the LangGraph pipeline. **`domains/briefing/`** (Today Briefing, [BRIEFING_DOMAIN.md](docs/technical/BRIEFING_DOMAIN.md)) is the pattern for a read-only, latency-sensitive feature that would be unnatural in the state machine (dashboards, periodic snapshots): follow it instead of bolting nodes onto the main graph.

- Direct orchestration via `asyncio.gather` of independent fetchers, each on its own `AsyncSession` from `get_db_context()`.
- Per-section Redis cache with a TTL adapted to each source's change rate; split endpoints (`/cards` fast + `/synthesis` LLM-bound) for progressive rendering.
- LLM cost through the in-memory pricing cache (`get_cached_cost_usd_eur`), surfaced in the payload (`LLMUsage`).

### State Management

LangGraph state is a `TypedDict` (`MessagesState`) with a custom `add_messages_with_truncate` reducer (token-based truncation, message windowing, OpenAI message sequence validation), checkpointed to PostgreSQL.

Six traps when touching state:
- Any key a node writes **must be declared in `MessagesState`**: undeclared keys are silently dropped by LangGraph (recurring: an object "mirror" of a dict field under an undeclared key; only the declared dict survives the checkpoint).
- State survives msgpack round-trips: custom objects are stored as dicts (`to_serializable_dict`) and reconstructed on read, both sides in sync (round-trip test).
- **A counter charged as `previous + spent` is a debt for the life of the thread unless the turn start resets it**: each discussion's checkpoint restores it every turn. What a ReAct turn starts with is ONE declaration, `react_turn_reset()` (`utils/react_budget.py`, spread by the router, `test_react_turn_reset_guard.py`); a list in state is an accumulator too. Never a list in a node.
- **A per-turn value lives in the turn's `query_intelligence`**, never in a state key of its own: the router rewrites it every turn, while a copy written only when non-empty is inherited by every later turn (ADR-120 amendment 2026-10-11).
- **The graph input is the turn's DIFF, never the restored state** (ADR-022 amendment 2026-10-12): the loader keeps a deep copy (`orchestration/turn_input.snapshot_restored_state`), the stream hands the graph what changed (`turn_input.prepare_graph_input`); a writer between the two declares nothing.
- **Nothing that must hold for a whole turn is derived from the LENGTH of `messages`**: the reducer trims the head by tokens on every update. Anchor on `current_turn_id`, or count from the END (ADR-309 amendment).

### Tool System

Tools live in `src/domains/agents/tools/`. Each file groups tools by domain (e.g., `calendar_tools.py`, `emails_tools.py`, `google_contacts_tools.py`). Tools use LangChain's `@tool` decorator and return standardized responses via `ToolResponse` and `ToolErrorModel` from `src/domains/agents/tools/common.py`:

```python
from src.domains.agents.tools.common import ToolResponse, ToolErrorModel

async def my_tool(...) -> dict:
    try:
        result = await do_something()
        return ToolResponse(success=True, data=result).model_dump()
    except Exception as e:
        return ToolErrorModel.from_exception(e, context={"tool": "my_tool"}).to_response()
```

### Prompt System

Prompts are versioned files in `src/domains/agents/prompts/v1/` (`.txt` files). Loaded via `load_prompt()` from `src/domains/agents/prompts/prompt_loader.py` — there is no fallback loader: a prompt has one text, the versioned file (ADR-284). Versions are configurable via environment variables (e.g., `RESPONSE_PROMPT_VERSION=v1`), and every `*_prompt_version` setting must have a reader (guarded).

### Configuration

Settings are composed from domain-specific Pydantic modules in `src/core/config/`, all read from environment variables. Feature flags control optional subsystems: `MCP_ENABLED`, `CHANNELS_ENABLED`, `HEARTBEAT_ENABLED`, `SKILLS_ENABLED`. There is **no** `SCHEDULED_ACTIONS_ENABLED` flag: scheduled actions are always wired; do not add a guard on it without creating the setting first.

**A model call's time is its slot's** (ADR-221 amendment 2026-11-05): a wall clock around a call reads `llm_call_timeout_seconds`, a bound around work that calls a model `run_bound_seconds` (a slot lifts a bound, never shortens one), and `TOOL_LLM_SLOTS` declares what a tool calls: no constant or setting cuts a call before admin-llm-config says, a voice turn's budget apart (`test_llm_wall_clock_guard.py`).

**The database overrides the environment, which overrides the constants** (owner rule): an env template states the code's default, omits the key, or says why it differs (`# … — differs from default: <reason>`); the templates carry production's proven values except the documented opt-ins, and a `(default: X)` a comment states must be the code's — `test_env_template_parity_guard.py`, [GUIDE_CONFIG_ARCHITECTURE.md](docs/guides/GUIDE_CONFIG_ARCHITECTURE.md) (AC-036).

Dependencies are managed in `apps/api/requirements.txt` (runtime) and `requirements-dev.txt` (dev tools) — these are **intent manifests**; the compiled universal lockfiles `requirements.lock.txt` / `requirements-dev.lock.txt` are what every environment actually installs (ADR-112). After editing a manifest, run `task deps:lock` and commit manifest + locks together (CI enforces it). `pyproject.toml` is only used for tool configuration (black, ruff, mypy, pytest).

### Model capability catalogue (ADR-244)

`llm_models` is the runtime authority on what a model can do; its capability columns are curated from two vendored public registries, never from the network on an execution path.

```bash
task llm:catalogue:fetch          # refresh the vendored snapshot (network; review the diff)
task llm:catalogue:sync           # print the reviewable diff + the retirement report (read-only)
task llm:catalogue:preflight      # before deploying a catalogue change, on the target instance (read-only)
```

- `llm_models.capability_provenance` says who filled the capabilities: `declared` (defaults nobody curated; `get_effective_context_window` refuses to trust it), `imported` (corroborated by the snapshot) or `verified` (a human edit through `LLMModelService.update`). It is row-level, its evidence field-level: `imported` vouches for `sync_diff.CORRECTABLE_FIELDS` alone, so a reader of any other column (`supports_strict_mode`, the sampling flags) must require `verified`.
- Prices, reasoning metadata, streaming, the sampling flags and `kind` are never imported (each exclusion asserted in `apps/api/tests/unit/infrastructure/llm/catalogue/`). Deactivating a model takes an uncontradicted past deprecation date AND no reference: `is_retiring` (warn) and `is_retired` (may deactivate), in `catalogue/field_mapping.py`.
- A slot's `max_tokens` is held to the output cap a vouched row declares (`infrastructure/llm/output_cap.py`, read by the slot resolution, the client door and the admin metadata; `declared`, discovered, Ollama or a default no registry states = no cap).
- The real per-agent configuration lives in `llm_config_overrides`, in the database, and deployments do not run the same models: the preflight reports what the instance would deactivate, what it keeps because it references it, which configured models fail their slot's capabilities, and whether a `verified` row would lose strict structured output. A unit test reads `LLM_DEFAULTS`, never a database.

### Reasoning configuration (ADR-245)

Asking a model to think has one stored shape for every provider: `ReasoningIntent(level, budget_tokens, exclude_from_output)` (`core/reasoning_intent.py`). The former shapes are still READ (`intent_from_legacy`, shared by the migration, the reference seeds and the golden test); nothing writes them.

- **The ladder is ordinal and provider-independent**: `provider_default < none < minimal < low < medium < high < xhigh < max`. `provider_default` is the identity: it produces no kwarg on any family.
- **What a model accepts is a derived `ReasoningProfile`**, not a column: `resolve_reasoning_profile(provider, model, model_levels=...)` (`core/reasoning_profiles.py`, re-exported by `llm/reasoning/profiles.py`). A new provider is one rule entry plus one renderer in `translate.py`, never a branch inside an existing family.
- **`kwargs_for(provider, model, stored)` is the ONLY seam** an adapter may call. It never raises: an unknown model produces no kwarg.
- **Runtime coerces, the write path rejects.** Ties break upward, `none` is never a coercion target, and `can_disable`, not ladder membership, governs the off switch: a catalogue row narrows the DEPTHS, never the switch. Every coercion is counted and logged (`llm_reasoning_coerced_total`).
- **The UI is offered exactly what the API accepts**: `/llm-config/metadata` publishes the resolved profile (`LLMConfigService._reasoning_metadata`), never the raw catalogue declaration.
- The only catalogue value the resolution reads is `reasoning_enum_values`, in the LADDER's vocabulary (a seed guard refuses any level off it). `llm_models.reasoning_widget` and `reasoning_budget_range` are gone.
- Every model row shows its `capability_provenance`, and `GET /admin/llm/catalogue-status` reports the verdict of `task llm:catalogue:sync` by the same code (`llm/catalogue/status.py`). A correction stays a reviewed migration: no endpoint writes.
- `tests/unit/infrastructure/llm/reasoning/golden_kwargs.json` freezes what the builders produced: a new family extends it, never edits an existing entry.

### Native JEV decisions (ADR-325)

JEV is a native `decision` provider, never a chat adapter. Every integration belongs to `domains/llm_config/jev_registry.py`: one configuration slot and one independently switchable usage, behind a general switch. Each operation reads its routing from PostgreSQL and retains that snapshot; switching off affects subsequent operations.

`infrastructure/llm/jev_runtime.py` owns native execution, usage limits, spend attribution and bounded diagnostics; a paid failure and its fallback both count. Uncertain decisions fall back: relevance previews never remove canonical results, extraction observers never suppress writes, HITL exclusions never approve execution. Read [the integration guide](docs/technical/JEV_INTEGRATION.md) before adding a usage.

### Third-party skills and the skill library (ADR-327)

- A skill name is unique per ACCOUNT: every lookup names its scope, deletes go by id. `skills.provenance` `url`/`plugin`/`library` is third-party, asked of `skills/trust.py` only (unbound request = third-party): isolated runner, `untrusted_markdown`, external content, no frame.
- The library installs at the commit its preview read, through `import_directory`. The chat's import tool only PROPOSES: the card's click installs (`skills/proposal_service.py`), never a version it did not describe.
- `run_skill_command` runs a skill's command in a COPY of its folder (tar in, tar out, the command as `$1` of a constant bootstrap); files under `out/` are filed by name AND first bytes, a page as text. Every sandbox run starts from `Dockerfile.sandbox` (no Docker client, no code), proven by `task sandbox:libraries:check`.
- A command's `hosts` go through ADR-298's decision (`skills/command_network.py`): an unknown host is asked in the ReAct loop only, refused elsewhere naming the settings; a third-party skill never reaches a connector.
- Peer sharing (2026-10-18) is decided by the same trust seam: server-owned `peer` provenance, or `plugin` with server-owned `peer_authored`, gets the recipient-authored execution policy after activation; a received copy commits disabled, without credentials, grants or an HITL override; client metadata confers nothing, origin metadata is informational. See [peer capability transfers](docs/technical/PEER_CAPABILITY_TRANSFERS.md).

### Mermaid diagrams in guides

Markdown rendered through `<GuideMarkdown>` (the HOW / WHY guides, `apps/web/src/data/guides/{how,why}.{lang}.md`) supports fenced `mermaid` blocks, rendered client-side by `apps/web/src/components/guides/MermaidDiagram.tsx` (dark-mode aware). Use them for any architecture or flow diagram, never ASCII art.

## Key Patterns

- **Connector abstraction**: Google, Apple, Microsoft APIs share a common connector pattern with provider resolver (`src/domains/connectors/`). Only one provider active per functional category (email, calendar, contacts, tasks). When touching a provider client, check the **other providers' behavior for the same operation** (cache invalidation, reply-all semantics, multi-valued field updates): provider asymmetries are a recurring bug source, parity is the rule.
- **A scope added to a connector is one every grant refresh then holds it to** (ADR-369 amendment 2026-11-06): what the connector works without goes in `_OFFERED_ONLY` (`connectors/oauth_bulk.py`), or an upgrade sends every grant-bound row to ERROR.
- **An e-mail speaks ONE vocabulary at the client boundary** (`EmailMessage`, ADR-287): clean text body, quoted history and signature removed, no fabricated Gmail tree. Readers read what the layout shows (`shown_words`); a mailbox write never carries `[link](url)`. A digest is computed once per message and cached (`EmailDigestService`, family `email:digest`); `get_emails_tool` chooses what it serves through `detail` (`metadata` | `summary` | `full`), and a tool's model spend travels on the runtime's `RunnableConfig`.
- **A Graph query is ONE request Graph accepts** (`graph_mail_query`): what it cannot carry is checked on the page and the count set aside published (`set_aside_on_page`). An IMAP id carries its folder (`imap_handles`): a UID names a message within one folder (ADR-287 amendment 2026-10-13).
- **A listed mail says whether it was answered** (ADR-379): a surface listing mail asks ONE door (`connectors/mail_reply_states`, one read per page, fail-open: no state is « not known », never « unanswered ») and declares itself in `connectors/mail_listers.py` (`SITUATED`, `MARKED` or `NOT_SITUATED`, with a reason; AST guard). A cached or archived surface shows the durable facts alone.
- **HITL (Human-in-the-Loop)**: the approval types of `HitlInteractionType` (clarification, draft critique, entity disambiguation, tool confirmation, FOR_EACH confirmation, plus the plan approval and destructive confirm of the note below), classified in `src/domains/agents/services/hitl_classifier.py`. Note: the plan-approval level is auto-approved (`approval_gate_node` is a pass-through, tool-level HITL supersedes it) and the destructive-confirm level is emitted by no node (ADR-323): do not build on either without wiring it.
- **The confirmation card has ONE author, the renderer** (`render_confirmation_card`, streamed before the model's first token; the model only asks the question). The HITL preview speaks Markdown, a plain surface flattens through ONE door (`markdown_to_plain_text`, which only ever shortens), `drafts/summary_renderer.py` is a dispatch table with a boot assert, and the punctuation between a label and its value travels with the labels (ADR-276).
- **Smart Services**: QueryAnalyzerService, SmartPlannerService, SmartCatalogueService use LRU caching and pattern learning to reduce LLM token usage.
- **SSE Streaming**: Responses stream to the frontend via Server-Sent Events.
- **Observability**: 715 Prometheus metrics defined in `src/infrastructure/observability/`. Langfuse for LLM tracing.
- **LLM Factory**: `src/infrastructure/llm/factory.py` provides multi-provider LLM instantiation (OpenAI, Anthropic, Google, DeepSeek, Ollama). Provider adapters in `src/infrastructure/llm/providers/`.

## Dev Container Pitfalls

Three traps observed repeatedly when working from the dev environment:

1. **One workspace lockfile on host and in development** — Compose mounts the root manifests, lockfile, pnpm configuration and patches read-only into `lia-web-dev`. Change dependencies on the host. On web start, the mounted entrypoint checks every direct dependency against the lockfile and repairs a stale container tree with a frozen install; recreate only the web service when its mounts change. `pnpm install --frozen-lockfile` keeps the host's tooling aligned too.
2. **MyPy alignment between venv (host) and Docker** — The pre-commit hook runs MyPy via the host's `apps/api/.venv` (Windows), not via Docker. Some packages without type stubs trigger `[import-untyped]` on one side and `unused-ignore` on the other (e.g. `striprtf`). The fix is to add the offending module to `[[tool.mypy.overrides]] module = [...]` with `ignore_missing_imports = true` in `pyproject.toml` so both runners agree.
3. **Pre-commit hook runs on the host, not in Docker** — The hook executes `ruff`, `black`, `mypy`, `pytest`, `eslint`, `tsc` and i18n parity check from the host. Any new dependency must therefore be installed on **both** sides (container for runtime, host for the hook to find it). Skipping the hook with `--no-verify` is forbidden — fix the underlying issue instead.

When working with settings-driven thresholds in tests (e.g. `mcp_user_max_servers_per_user`, `react_agent_max_iterations`), **never hardcode the threshold in the test** — read it from `settings` and compute relative values. Configs change, hard-coded thresholds silently drift the assertion.

## Native mobile shells (measured, not assumed)

LIA ships **one published app per store**, a client for a **self-hosted** LIA server: the WebView loads the **remote web origin** and the user types their server URL at first launch, because the API accepts nothing but its session cookie (`core/session_dependencies.py`, `Cookie()` only). The UI is never duplicated: the native layer only adds what the web cannot do, and where possible opens an existing web route (share → `/{lng}/share?…`, notification → `?intent=` under ADR-210).

Invariants, each backed by a measurement in `scripts/mobile-probe/`:

- **`CapacitorHttp` and `CapacitorCookies` stay disabled** (their default): they replace `window.fetch` / `document.cookie` for the whole application.
- **Push is native on BOTH platforms, and asymmetric** (ADR-246): the Push API exists in neither WebView. **Android** initialises Firebase at runtime with options its own server publishes: never bake a `google-services.json` in. **iOS cannot** (APNs authenticates against the Apple team owning the bundle id): it goes through a **wake relay** carrying an opaque handle and a fixed contentless sentence, and `PUSH_RELAY_URL` has **no default**: a default would be a privacy decision taken by a constant.
- The delivery route travels **with the token** (`relay:` prefix), never inferred from configuration: only the shell knows which route it used. **Doubt never deletes**: only "handle unreadable" and "device gone" may drop a token.
- **No cross-origin isolation in either shell**, even under COEP `require-corp`; the wake word's engine is single-threaded (ADR-329).
- **Android: `CookieManager.flush()` on pause is mandatory**: the cookie store is written on a ~30 s timer and Capacitor never flushes.
- **iOS: no Service Worker**, because `WKAppBoundDomains` is frozen at build time and cannot follow a runtime server URL; `apps/mobile/www/offline.html` replaces the ADR-146 page, loaded by Capacitor's `server.errorPath`. Do not "fix" this with per-deployment builds: that would require an Apple developer account from every self-hoster.
- **Anything the shell must fetch from a host that is not the user's server is NATIVE, not `fetch`** (`LiaShell`): the page runs on the user's own origin, and neither a relay nor a self-hosted server can enumerate every origin in a CORS policy.
- **iOS: the API must be same-site as the web app**: WebKit's ITP blocks cross-**site** credentialed cookies (`lia.` / `lia-back.` under one registrable domain is fine).
- **OAuth never runs inside the WebView** (`disallowed_useragent` on both engines): a `native_challenge` on `/auth/google/login`, a `lia://auth-callback?code=…` return, `POST /auth/native/callback` to redeem it (`domains/auth/native_handoff.py` + `oauth_router.py`). The code is bound to a verifier the shell keeps, because a **custom scheme** must be assumed intercepted. Connectors need no handoff: the user id travels in the server-side OAuth state.
- **Provider sign-in enforces the second factor**: a redirect cannot answer with JSON, so the pending token travels in an httpOnly cookie (`set_mfa_pending_cookie`) and `/auth/mfa/verify` reads it from there when the body carries none.
- **A new auth route's NAME is a security decision**: `forbid_federated_signin_in_demo` classifies by path SHAPE (`…/auth/<provider>/<login|callback>`), so `/auth/native/callback` inherits the demonstrator's refusal while `/auth/native/handoff` would have bypassed it in silence.
- **The shell's version is decoupled from LIA's**: do NOT add it to `scripts/release/version_surfaces.py`, or every LIA release would force a store submission.

`task mobile:probe:{android,ios}` re-measures both engines under the production CSP/COEP, which it **imports** from `apps/web/src/lib/csp.ts`. Run it after any Capacitor upgrade or any CSP change.

## Useful Documentation Pointers

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before touching the area; **read the named document before designing there**: it holds the reasons, the measurements and the remaining rules. The longer text this file carried until November 2026: `git show 69e9f7ad1:CLAUDE.md`.

### Index and process

- Full documentation index: `docs/INDEX.md`
- ADR index (422 ADR files, ADR-425 latest — ADR-008 has no separate file and ADR-349 remains reserved): `docs/architecture/ADR_INDEX.md`
- Living maps (site `/maps` in six languages, French `docs/maps/`), from ONE set of data in `apps/web/src/data/maps/`: every commit keeps them true. A new ADR gets its entry and its words in the SIX languages, a new backend domain or infrastructure module is claimed by its brick, then `task docs:maps`; a changed French sentence stays STALE until translated and `--restamp`ed. `lint:docs` and `test_doc_maps_guard.py` refuse otherwise. Procedure: `docs/maps/README.md`.
- Agent creation guide: `docs/guides/GUIDE_AGENT_CREATION.md`
- Tool creation guide: `docs/guides/GUIDE_TOOL_CREATION.md`
- Testing strategy: `docs/guides/GUIDE_TESTING.md`
- CI/CD pipeline and the thin-CI doctrine (ADR-151): `docs/technical/CI_CD.md`
- Native mobile shells: `docs/guides/GUIDE_MOBILE_ANDROID.md`, `docs/guides/GUIDE_MOBILE_IOS.md` — measured platform behaviour, not assumptions
- 360° audit protocol (recurring; on "run the audit and update the public report", follow it end-to-end including the publication pipeline): `docs/audit/AUDIT_PROTOCOL.md` — public report: `docs/audit/README.md`, size metrics: `scripts/audit/measure_sloc.py`, complexity metrics: `scripts/audit/measure_cc.py`
- Dependencies (ADR-331): `task deps:watch` reads what no gate sees against the dated acceptances of `scripts/audit/dependency_watch_accepted.json` (weekly issue and every release, never a PR gate); `task deps:refresh` moves Python after its cooldown, never backwards; a security fix is a manifest floor; a muted gate (ignored advisory, peer rule, held update, dismissed alert) is a dated acceptance there, never a date in prose.
- Traceability, and what the sealing proves and does not (ADR-263): `docs/technical/AI_ACT_TRACEABILITY.md`

### Doors every area must find

Code anywhere goes through these. Each door's detail, and every pointer that matters to one area alone, loads with that area's code (next section).

- Exchange rhythm: read only through `core/exchange_rhythm` (ADR-311).
- Memory lookup: ONE door, `domains/memories/search.py`; a failure is never « nothing remembered » (ADR-313).
- Structured output: a truncated answer is a refusal, never retried; pass `user_id` to the structured door, LangGraph never sets it (ADR-275).
- A model reading the conversation gets each message's instant through `with_written_at` / `written_prefix` (ADR-381).
- A short model answer: `short_answer_config` (the thinking counts inside the cap); an empty or truncated answer is a refusal (ADR-285).
- A context window is the slot's: `get_effective_context_window_for_slot` alone (ADR-278).
- A structured-output schema inherits `OutputSchema` (census guard) (ADR-306).
- A single model call: static part as the system message through `single_call_messages` (AST guard), stable before volatile (ADR-309).
- Image generation: a model is offered, priced and run only through its family (`image_generation/families.py`) and ONE preference resolver (ADR-305).
- A spoken sentence (TTS) goes through ONE door, `domains/voice/spoken.py`, billed once (ADR-345).
- Memory directives are read whole through ONE door (`memories/directives`); forgetting runs by ONE statement (`memories/forgetting`) (ADR-415).
- Searching what was said: ONE statement (`conversations/discussion_search`); a switched-off history is read by nothing (ADR-417).
- HTML becomes text through `html_to_markdown` alone (ADR-291).
- A record domain feeds the portrait by offering its reader through `domains/shared/portrait_sources.py` (boot-complete); `journals` imports no source domain (ADR-292).
- A file LIA generates declares its `origin` (closed vocabulary); the reset removes uploads only (ADR-279).
- A third party's words shown in someone else's chat are quoted literally through `domains/shared/markdown_literal` (ADR-316).
- Outgoing e-mail with files: ONE MIME builder, `infrastructure/email/outgoing.py`; each road publishes its limit (ADR-321).
- A mail's category is the inbox analysis's ONE judgement, derived at reading, the person's correction first; a record made from a mail keeps it (`record_sources`) (ADR-399).
- A document's words: ONE door, `rag_spaces/document_reading` (OCR page by page, stated windows), never a fixed cut (ADR-400).
- Learned habits are consumed only through `habits/consumption.load_consumable_profile`; the learning gate is fail-closed (ADR-214).
- A proactive message opens from the conversation: the heartbeat and the interests share `domains/shared/conversation_opening` (ADR-407).
- Anything that repeats uses ONE engine, `core/recurrence` (anchor mandatory, caps injected); a timezone change moves routines AND reminders (ADR-268).
- A platform switch: `PlatformCapability` (each spec checked), read by `is_capability_enabled` at call time; it removes the capability, never the record (ADR-280).
- Every act names ONE immutable target (`ConversationRef`); a turn holds its execution through `owned_execution`, a writer asks `current_run_authority()`, a driver declares its end (`RunAuthority.end`); reset and delete are one SQL transition (ADR-378, ADR-384).
- A durable claim records its boot; a dead holder is freed only through `dead_boots`, never on age (ADR-378, `test_orphan_work_guard.py`).
- The feed registers occurrence keys and re-reads LIA's records at display: nothing copied, no model; one kind = one module of `feed/sources/registry` (boot-complete) (ADR-422).
- Keyless connectors belong to the instance: ONE predicate (`connectors/keyless.py`), answered by `is_connector_active` (ADR-307).
- A surface searching the web without the person's key asks ONE door, `connectors/instance_search` (its failure raises) (ADR-382).
- A notification's channels: ONE registry (`shared/notification_events.py`), ONE door (`channel_policy.channels_for`); a new event is also read or left out by `heartbeat/other_surfaces.py` (boot-checked) (ADR-406, ADR-197).
- A message reaches the chat only through `archive_message`, which also writes the exchange history: a copy that age, the person or the account erase, never a reset; the web merges the thread, never replaces it (ADR-320, ADR-416).

### Area rules

A pointer that matters to one area lives in `.claude/rules/areas/`: Claude Code loads the file when a session reads, writes or edits a file its paths cover, and the root `AGENTS.md` carries every one for other agents. Read an area's file before designing there, even before opening its code.

- [The agent turn, tools and confirmations](.claude/rules/areas/agent-turn.md): `domains/agents`, the browser, the chat's cards.
- [Models, reasoning, prompt cache and images](.claude/rules/areas/models.md): `infrastructure/llm`, `llm_config`, `image_generation`.
- [Voice: Live, phone and voice sessions](.claude/rules/areas/voice.md): `live`, `telephony`, `voice`, `voice_sessions`, the web's `lib/live`.
- [Conversations, turns and what was said](.claude/rules/areas/conversations.md): `conversations`, `chat`, `infrastructure/streaming`, `agents/api`.
- [Memory, journal and relations](.claude/rules/areas/memory-and-journal.md): `memories`, `journals`, `relations`.
- [Proactivity and notifications](.claude/rules/areas/proactivity.md): `habits`, `interests`, `heartbeat`, `notifications`, `infrastructure/proactive`.
- [Routines, reminders and recurrence](.claude/rules/areas/routines.md): `core/recurrence`, `scheduled_actions`, `reminders`.
- [Mail, SMS and the person's writing](.claude/rules/areas/mail.md): `agents/emails`, `sms`, `mail_analysis`, `infrastructure/email`.
- [Files, documents, kept answers and meetings](.claude/rules/areas/files-and-documents.md): `attachments`, `rag_spaces`, `bookmarks`, `meetings`, `peers`.
- [Workboard](.claude/rules/areas/workboard.md): `workboard`.
- [Platform, connectors, accounts and devices](.claude/rules/areas/platform.md): `feature_switches`, `feed`, `auth`, `external_access`, `vault`.
- [Operations and observability](.claude/rules/areas/operations.md): `devops`, `diagnostics`, `observability`, `claude-cli`.
- [Web surfaces](.claude/rules/areas/web.md): the web's landing, public pages and shortcuts.
- [The web's controls, panels and states](.claude/rules/areas/web-ui.md): every `.tsx`, `components`, `app`, `features`, `styles`.
- [The chat: its thread, its answers and their cards](.claude/rules/areas/web-chat.md): `components/chat`, the cards' sheets, the answer's Markdown.
- [The companion: face, body and 3D models](.claude/rules/areas/web-companion.md): `components/eyes`, `spirit`, `avatars`, the 3D models.
- [The web inside the native shells](.claude/rules/areas/web-native.md): `lib/native`, `csp.ts`, `apps/mobile`.
- [Building and serving the web app](.claude/rules/areas/web-build.md): Tailwind's sources, the tsconfigs, the dev loop.
- [Personal radio](.claude/rules/areas/radio.md): `radio`.
- [Personal MCP servers](.claude/rules/areas/mcp.md): `infrastructure/mcp`, `user_mcp`.

## Area rules

Claude Code loads each rule below from `.claude/rules/areas/` when a session reads,
writes or edits a file its paths cover. They are copied here whole for the agents
that read this file alone.

### The agent turn, tools and confirmations

Applies to `apps/api/src/domains/agents/**`, `apps/api/src/infrastructure/browser/**`, `apps/api/src/core/date_contract.py`, `apps/api/src/core/exchange_rhythm.py`, `apps/api/src/infrastructure/database/export_stream.py`, `apps/web/src/components/chat/**`. Source: `.claude/rules/areas/agent-turn.md`.

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **Execution authority** (ADR-263): a capability declares `mutation_policy`; an effect is CLAIMED before it happens and closed from an explicit result; the gate (`effects/gate.py`) is installed on the capability at REGISTRATION (MCP adapters gate themselves inside `_arun`); an unconfirmed `confirm` ASKS (`DraftType.TOOL_CALL`). Every proof surface READS the register, nothing writes it.
- **Three registers that never add up** (ADR-263, `effects/models.py`): `agent_effects` (an action), `agent_treatments` (a consultation, collected in a LIVE LIST the turn's parent publishes because a child's `ContextVar.set()` never reaches it, written in ONE shielded batch), `agent_decisions` (a turn: points at its messages with `SET NULL`, a HITL resumption merges, the outcome is derived). No purge ships: growth is instrumented (`lia_ledger_rows`, `lia_ledger_bytes`).
- **Register surfaces** (ADR-263): one renderer for the extractions, ONE component for both audiences, nothing counted client-side, bounded labels only, inference parameters captured by allowlist from `invocation_params`; `agent_integrity_events` is written where the metric increments; `token_usage_logs` is `BILLING_RETAINED` and outlives the account. `ledger_chain` (`effects/notary.py`, `LEDGER_CHAIN_ENABLED`, off by default) seals per ACCOUNT, asynchronously with a published lag, in two stages; nothing repairs a chain.
- **Register extractions are complete** (ADR-273): a server-side cursor (`infrastructure/database/export_stream.py`, `EFFECT_EXPORT_BATCH_ROWS`) replaces any row ceiling, the exact count is published first, `truncated: false` is CLAIMED, gzip is transport only; rows detach ONE BY ONE (`expunge_all` kills the identity map an open cursor loads into). The screen keeps its page size.
- **Several drafts in one turn** (ADR-288): reviewed one at a time (`nodes/draft_sequence.py`); the producer declares the mode (`pending_drafts_grouped`, true only for a FOR_EACH lot approved this turn); each decision banks in `confirmed_drafts`, the last answer `settle`s one ordered `confirm_batch`, a terminal cancel reports what was queued; a new turn starts clean (`draft_turn_reset()`, spread by the router). A ReAct message's drafts join one sequence, its reads run, its other calls await the answers (2026-12-12).
- **Draft cards** (ADR-289): described once (`drafts/card_spec.py`: `Row`, `Note`, `Block`), drawn per surface (`to_markdown_lines`, `card_html.to_html_card`); `card_surface()` decides the surface, never a caller; `filter_for_llm_context` flattens a `lia-draft*` card to its words; `describe_execution_result` describes the result.
- **An application operation declares its card** (ADR-410, `application/cards/`): one view per operation, ONE engine, the screens' words; the boot refuses one that can ask with none, a guard holds each declaration tight against real drafts; a result reads what the act returned only as its view declares (`View.returned`). Never a dump of the envelope.
- **A tool failure is said, never guessed** (ADR-303): one status vocabulary whose every member is produced and read, a binary aggregate (`orchestration/schemas.AgentResult`) with `failed_steps` carrying the partial, one fact on one channel (the honesty directive, not gated on `DIAGNOSTICS_ENABLED`), a structural verdict in ReAct, one success predicate, and a ratchet against classifying an error by its words. A call a later call of the same tool answered is no failure of the turn (ADR-370).
- **A pipeline failure is said, never replayed** (ADR-346): the advisory re-planner is gone; a failed step reaches the response whole, a transient one is retried in its client, a plan-caused one is caught BEFORE execution by the validator's re-plan loop; `pipeline_step_failures_total{error_code}` counts through the directive's predicate (`orchestration/step_failure_metrics.py`); `StepType` is held equal to the executor's dispatch.
- **Read tool data reaches the pipeline's answer** (ADR-347): the executor projects what `structured_data` carries beyond the registry items (`orchestration/tool_data_projection.py`), the response reads it after the summary inside the chain alone (`formatters/tool_data.py`); `keep_declared_failure` holds a connector payload's failure; a partial FOR_EACH keeps its successes.
- **ReAct tool binding** (ADR-293, `docs/technical/REACT_EXECUTION_MODE.md`): `services/tool_selector.rank_tools` orders every manifest into `tool_selection_result["global_ranking"]`; the loop binds by composition, no tool name written anywhere (detected domains, then `CATALOGUE_DOMAIN_COVERAGE_TOP_N` per family, then `REACT_TOOL_SEMANTIC_TOP_K`); the cap is a safety net. A binding unit (`ToolManifest.binding_unit`) binds whole, through its domain. The planner keeps its catalogue. Replay: `task react:selection:measure`.
- **A ReAct turn is judged on its result** (ADR-310, `nodes/react_recovery.py`; invariant 6 above): `task react:recovery:measure` compares a doctrine with its predecessor. A started read forces a recovery pass only if it FAILED, on a code leaving the turn a chance, and no later read of its tool answered it (ADR-336).
- **Exchange rhythm** (ADR-311): `users.exchange_rhythm` (`frequent` | `occasional`; NULL follows `REACT_CROSS_TURN_CACHE_ENABLED`) decides the three cross-turn effects together; `core/exchange_rhythm` is the ONE reader of the setting; the router publishes it into the state, so a HITL resume keeps the rhythm its turn started with.
- **Sandbox network** (ADR-298, `docs/technical/REACT_EXECUTION_MODE.md` § « Network runs »): ONE proxy, the only routed member of the `internal` network `lia-sandbox`; every declared host has one of five statuses (`python_sandbox/egress/hosts.py`: `connector`, `operator`, `grant`, `skill_key`, `unknown`); a credential is a per-run token (`LIA_KEY_<CONNECTOR>`, or a skill key's own variable, ADR-327 amendment 2026-12-04) the proxy swaps for the person's own key, never OAuth, an instance key or a secret in the container.
- **Sandbox questions** (ADR-298): an unknown host is ASKED with three answers, settled IN the loop (`nodes/react_egress_question.py`), and `interrupt()` must be re-raised through the tool-error net; a network run is claimed before the container starts (`in_turn_effects.py`); a refused proxy reload is a run that never starts; the libraries a prompt promises live in ONE table (`task sandbox:libraries:check`).
- **Exact answers and LIA's records** (ADR-318): six read-only tools for both modes: `calculate_tool` (an `ast` tree walked, never executed), `date_time_tool`, `convert_currency_tool`, `search_journal_tool`, `get_my_activity_tool`, `find_generated_files_tool`. Dates through `core/date_contract.py`; every enforced bound is a setting stated in the wording the manifest AND the schema read.
- **Efficacy is learned from evidence, never from its own grade** (ADR-348, `services/efficacy_evidence.py`): two axes never merged (verified result, expressed usefulness), an index only from several observations, one bounded adjustment (verify / clarify / state a limit) read by planner, ReAct and synthesis.
- **A shown item designated by what it is** (ADR-367): the analyzer says HOW (`descriptive`), ONE matcher decides WHICH over the turn-stamped registry, never the context list; several → the `reference_disambiguation` node asks, read without a model. What an answer showed is recorded (`context/shown_items.py`), a fresh lookup an act takes `[0]` of asks when it finds several (`nodes/plan_choice.py`), a new turn never resumes a checkpoint (`turn_input.fresh_run_config`).
- **The person dispenses LIA from asking, act by act and target by target** (ADR-418): ONE registry declares each draft type, dispensable or never, with its reason (`agents/authority/acts.py`); grants, then the person's message naming every target (`authority/message_waiver.py`), answer BEFORE the card in a node execution no resume replays (`nodes/draft_standing.py`); only the card and Settings › Permissions grant; a routine's granted builder runs, drafts stamped (`effects/standing_unattended.py`); every approval names its draft (`effects/draft_approval.py`).
- **A browser act commits by what it carries of the person** (ADR-059 amendment (k), `docs/technical/BROWSER_CONTROL.md`): ONE door (`infrastructure/browser/stakes.ContextStakes`), never a word list or a form's shape; a call that asks goes on once answered (`tools/call_resume`), one asking browsing task per turn; a page handed over is a pause of its task, never an act of LIA's (ADR-403).
- **The answer places its media** (ADR-421): a result's pictures and videos ride in display fields (`_media`, found generically by `data_registry/media.find_media`), the response model places them by marker from the `<AnswerMedia>` catalogue and lays them out with its own words (size, side, whole or cropped, bare), the host draws them and the page honours every word (`display/answer_media`); it never writes an address, no host rule places or lays them out, nothing folds them with the cards.
- **ReAct across turns** (ADR-308): under `REACT_CROSS_TURN_CACHE_ENABLED`, every tool bound in registration order AND the turn's context after the question (`nodes/react_turn_layout.py`), both or neither; « after the question » has one shape per provider, declared (`CONTEXT_PLACEMENT`, boot-checked); what cannot be bound falls back to relevance, counted (`react_cross_turn_cache_fallback_total{reason}`).
- **An earlier turn reaches a model as what it SAID** (ADR-404 amendment (b)): `utils/message_filters.filter_conversational_messages` keeps the words and the reasoning that led to them; a provider's tool traffic stays in its turn, whose other half may be gone (a 400 on every later turn). A paused reply (`pause_turn`) goes back to the model.
- **Deterministic cards** (ADR-332, `docs/technical/HTML_CARDS.md`, `display/card_collection.py`): a received fact is shown whole and never invented, the model reads a versioned semantic view, an action belongs to the message that showed its source, a browser map is admitted, budgeted and recorded.

### Conversations, turns and what was said

Applies to `apps/api/src/domains/{conversations,chat}/**`, `apps/api/src/infrastructure/streaming/**`, `apps/api/src/infrastructure/cache/user_channel.py`, `apps/api/src/domains/agents/api/**`, `apps/api/src/domains/agents/services/past_exchanges.py`, `apps/api/src/domains/agents/services/orchestration/person_message.py`, `apps/api/src/infrastructure/llm/message_view.py`, `apps/web/src/lib/chat-{merge,sync}.ts`. Source: `.claude/rules/areas/conversations.md`.

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **A model reads when each message was written** (ADR-381): the person's message carries its instant (`message_view.WRITTEN_AT_KEY`, set by `orchestration/person_message`), ONE door renders it (`with_written_at`, `written_prefix`), and a new reader of the conversation stamps it and says what a stamp is; the four extractions read their present (`present_label`) and their stamps in the person's zone, an offset-less deadline being the person's wall time.
- **What was said is kept beyond its discussion** (ADR-416, `docs/technical/EXCHANGE_HISTORY.md`): a COPY with no key to the discussion, written by the archive's ONE door (`conversations/exchange_history.record_exchange`), in its transaction, behind a savepoint. Whoever archives an administration notice says so; age alone erases it (the person's own count), or the person, or the account — never a reset. Its owner reads it through ONE door (`conversations/exchange_listing`), whatever its switch says, the journal a period through `conversations/exchange_period`; no act stands on one exchange.
- **What was said is found and recalled, never as a fact** (ADR-417): ONE search statement over what the chat shows and what the history alone holds (`conversations/discussion_search`), each message once; a turn recalls earlier exchanges with the vector it already has (`conversations/exchange_recall`, `agents/services/past_exchanges`), dated and attributed, the answer of a turn that CONSULTED a capability left out. A history switched off is read by no search and no turn: the statement joins the switch.
- **A permanent Main and isolated annexes** (ADR-378, `docs/technical/SECONDARY_CONVERSATIONS.md`): every act names ONE immutable target (`ConversationRef`); a turn holds its execution through `owned_execution` (`infrastructure/streaming/run_admission.py`) and a writer asks `current_run_authority()`, never a discussion id of its own. A reset or a delete is one SQL transition with a receipt (`conversations/lifecycle.py`).
- **Words written while LIA works wait their turn** (ADR-384, `docs/technical/WAITING_MESSAGES.md`): the server keeps them, one per discussion; every run's driver declares its end (`RunAuthority.end`), the close writes it and settles what waited under the owner lock; only a normal end sends them (`agents/api/waiting_departure`), never as a question's answer. One the person JOINS to a ReAct answer is read at the loop's next model call, shown after where it arrived, never written to `messages`, folded into the question at the exit (ADR-385).
- **The chat follows the server without a reload** (ADR-320): `archive_message`, the ONE door, arms a signal that leaves on the session's `after_commit` (`conversations/sync_signal.py`); the person's channel has one name (`infrastructure/cache/user_channel.py`); the thread is MERGED, never replaced (`lib/chat-merge.ts`, `lib/chat-sync.ts`); a notification never builds its own bubble.

### Files, documents, kept answers and meetings

Applies to `apps/api/src/domains/{attachments,rag_spaces,document_ocr,document_generation,bookmarks,meetings,interactive_pages,peers}/**`, `apps/api/src/domains/agents/tools/text_window.py`, `apps/api/src/domains/shared/markdown_literal.py`, `apps/api/src/infrastructure/database/owner_lock.py`, `apps/api/src/core/map_tile_providers.py`. Source: `.claude/rules/areas/files-and-documents.md`.

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **Kept answers** (ADR-282, `docs/technical/BOOKMARKS.md`, `bookmarks/service.py`): a bookmark is a COPY: `message_id` / `conversation_id` are `SET NULL` and serve the toggle alone, so a reset never touches it; the request is resolved server-side under `visible_only`; keeping twice answers 200 (partial unique index); `BOOKMARKS_MAX_PER_USER` is published; `PlatformCapability.BOOKMARKS` guards the `POST` alone.
- **Kept answers in their space** (ADR-291): projected into a per-account space found by ROLE (`rag_spaces.kind = 'bookmarks'`); the bookmark stays the record, the state is derived (`bookmarks/projection.py`); a projection is claimed first (`claim_for_projection`) and gates leave honest states (`disabled`, `deferred`, `error`). HTML becomes text through `html_to_markdown` alone. A managed document refuses a move or a delete by ONE table (`MANAGED_DOCUMENT_CODES`); a space managed by role is not deletable by hand.
- **Meetings** (ADR-258, ADR-259, `docs/technical/MEETINGS.md`): the meeting row is the durable job, two audio sources behind one interface, a `meetings/template_ref.TemplateRef` rather than a row, ONE precedence for the format, a `transcript` section rewritten part by part, a reformat never a « copy ».
- **Generated files** (ADR-279): `origin` names the producer on a closed vocabulary (`attachments/models.AttachmentOrigin`), undeclared is never generated; the reset removes `origins={upload}` only; `capability_dependencies(ATTACHMENTS)` sits on `POST /attachments/upload` alone; an unreadable deadline reads as PAST; `reason` is `expired | conversation_reset | user_deleted`.
- **Keeping a file** (ADR-319): a kept file has no deadline (`attachments.expires_at IS NULL`), a CHECK keeps every upload's; two ceilings (`GENERATED_ASSETS_KEEP_MAX_FILES`, `GENERATED_ASSETS_KEEP_MAX_MB`) under ONE per-account advisory lock (`infrastructure/database/owner_lock.py`); history restates each card from its row (`attachments/card_lifetimes.py`).
- **Sharing an image** (ADR-316): the click is the confirmation; two daily quotas under an advisory lock; a copy, a gallery row and a ledger row in one transaction. A third party's words in someone else's chat are quoted LITERALLY (`domains/shared/markdown_literal`), by numeric character references, never backslashes.
- **A document attached from a space** (ADR-295, `docs/technical/ATTACHMENTS_INTEGRATION.md`): a COPY (`attachments/knowledge_copy.py`), paused space or not, from `ready` documents alone (`GET /rag-spaces/documents`, mounted BEFORE `/{space_id}`); a cut is stated to the model; hint labels through `normalize_language`.
- **A document's words go through ONE door** (ADR-400): `rag_spaces/document_reading` above the format readers (`rag_spaces/extraction`), its pictures transcribed page by page by the `document_ocr` slot (`domains/document_ocr`); a space refuses past `DOCUMENT_OCR_MAX_PAGES`, a waited reading names the pages it left; out of turn, `rag_spaces/ocr_accounting` bills and files it. A document is read whole by stated windows (`agents/tools/text_window`), never a fixed cut.
- **Drive folders** (ADR-297): a linked folder is a TREE, walked by ONE bounded walk (`rag_spaces/drive_walk.py`) shared by the sync and the preflight, which states the exact figures past `rag_drive_sync_confirm_threshold`; the walked set travels with the source (`rag_drive_sources.folder_ids`); a nested link is refused.
- **A page the model writes** (ADR-370, `docs/technical/INTERACTIVE_PAGES.md`): it runs in a `srcDoc` frame alone, `sandbox="allow-scripts allow-forms"`, the policy the document's prefix (`frame_policy.with_leading_policy`), naming no host but the declared map tile sources, for images (`core/map_tile_providers.py`); it embeds no document; the bridge hears a height, a failure and what the policy refused; read back it waits for a click; the model reads its title, never the page. Making goes to the domain with no skill, using stays the skill (`effective_skill_name`).
- **Document craft** (ADR-274): the renderer owns the form, the model the meaning: it says what a thing IS, the renderer draws it natively; nothing overflows by construction (`document_generation/fit.py`, a full-width glyph is one em); every incoherence is repaired; ONE predicate switches contents, numbering and part breaks. Corpus: `task documents:corpus:measure`.

### Mail, SMS and the person's writing

Applies to `apps/api/src/domains/agents/{emails,sms}/**`, `apps/api/src/domains/{sms,mail_analysis,email_share,writing_style}/**`, `apps/api/src/infrastructure/email/**`, `apps/api/src/domains/connectors/clients/*mail*.py`, `apps/api/src/infrastructure/scheduler/mail_analysis_runs.py`. Source: `.claude/rules/areas/mail.md`.

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **The person's voice** (ADR-383, `docs/technical/WRITING_STYLE.md`): every e-mail writer READS one door (`agents/emails/writing_style.writing_style_for`); the style is learned only when the person asks (the settings' button through the assists' door, or the assistant's confirmed card), never its facts. Whatever writes to someone passes ONE authorship door (`agents/emails/authorship.settle_words`): the words the person marked are kept, any other text goes to LIA's writer as what to say (amendment 2026-11-16).
- **E-mail to oneself** (ADR-314): `send_email_to_me_tool` (`emails/self_send_manifest.py`) has no recipient parameter and is `reversible`: the connected mailbox's own address (`get_own_address`), else LIA's relay to the VERIFIED address; a typed own address in `send_email_tool` still asks. A draft refused unattended names its stand-in (`ToolManifest.stands_in_unattended_for`).
- **Sending by e-mail** (ADR-321): ONE outgoing MIME (`infrastructure/email/outgoing.py`), `send_email(…, attachments)` on the three clients, Gmail's upload URI for a file; each road publishes its limit (`OUTGOING_FILE_MAX_BYTES`); the click is the confirmation; committed before the send; `PlatformCapability.EMAIL_SHARE`.
- **An SMS leaves through the person's iPhone** (ADR-394): a command e-mail from their own mailbox (subject = the account's code, line 1 = E.164, then the text) that their Shortcut sends; ONE door (`sms/sending.send_sms`) settles `emailed` (never « sent »), `failed` or `unknown` (never resent); LIA's command e-mails are set aside by SHAPE in every mail lister (`MAIL_LISTERS.command_mail`); a sending act is offered only behind `smsSendingAvailable`.
- **The inbox analysis judges each mail once** (ADR-399, `docs/technical/MAIL_ANALYSIS.md`): one claimed, encrypted row per mail, sorted then briefed out of turn; the category is derived at every READING (`mail_analysis/rules.displayed_category`), the person's correction first; panel, chip, assistant and settings read that one judgement. A record made from a mail keeps it (`record_sources`, ADR-369 amendment 2026-11-25).
- **Reading a mail attachment** (ADR-296, `docs/technical/REACT_EXECUTION_MODE.md`): `download_attachment` on the three clients, ONE selection (`clients/email_attachments.select_attachment`); a Gmail handle EXPIRES between two reads, so resolve by name and pass both; magic bytes decide the route (`agents/emails/attachment_content.py`), text or the `vision_analysis` slot.
- **Mailbox drafts** (ADR-344, `emails/mailbox_drafts_manifests.py`): kept, edited and trashed with no confirmation (`reversible`), sent only through `DraftType.MAILBOX_DRAFT_SEND`, whose executor refuses a draft changed since it was shown.

### Personal MCP servers

Applies to `apps/api/src/infrastructure/mcp/**`, `apps/api/src/domains/user_mcp/**`. Source: `.claude/rules/areas/mcp.md`.

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **When LIA asks before an MCP tool** (ADR-368): tool → server → account → instance (`infrastructure/mcp/confirmation.py`); a dedicated agent is asked once before its task (`task_requires_confirmation`); the synthesis is computed (`domains/user_mcp/behavior.py`); the chat only tightens.
- **Personal MCP catalogue** (ADR-366): a snapshot (`mcp/catalogue_snapshot`), served while it is revalidated and verified at use. The progressive dashboard is one act across requests (ADR-271 amendment 2026-10-28, `docs/technical/BRIEFING_DOMAIN.md`).
- **A personal MCP server may be managed by a platform** (ADR-413): declared once in `user_mcp/platforms.PLATFORMS` (boot-complete), its key read through one door (30 s hold), its answers' envelope declared and opened by the adapter (`result_envelope`), what describes them read through `declared_output_schema`; an unusable platform leaves its servers inert, never deleted; the assistant reaches Composio through `infrastructure/mcp/composio_contract` alone, and no vendor link enters the thread.
- **An MCP authorization server that answers on another host** (ADR-224 amendment 2026-11-18): every OAuth request goes through ONE door (`infrastructure/mcp/oauth_transport`): a redirect is followed one checked hop at a time, a body only on 307/308, the crossed host said on the server's card; the authorize door answers a code (`user_mcp/authorization_errors`), never the 502 or 504 a proxy on the path replaces.

### Memory, journal and relations

Applies to `apps/api/src/domains/{memories,journals,relations}/**`, `apps/api/src/domains/shared/portrait_sources.py`. Source: `.claude/rules/areas/memory-and-journal.md`.

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **Long-term memory lookup** (ADR-313): ONE door, `domains/memories/search.py` (`embed_lookup`, `search_memories`), read by every caller; a routable `memory` domain with `search_memories_tool`; a failure is never « nothing remembered »; on the voice the native `recall_memories` stands for it (`LiveToolSpec.stands_for`, ADR-423).
- **A fact lasts or passes** (ADR-415): the pin says which (`memories/protection`). A directive is always pinned and read whole at every turn through ONE door (`memories/directives`), a cut said, never silent. An unpinned fact fades N days after its last recall, N the person's own, by ONE statement (`memories/forgetting`), through the trail where it stays restorable. The screen's page lists the strongest first and its counts come from ONE aggregate (`MemoryRepository.count_live`): a cut drops the oldest passing facts, never a directive.
- **The portrait** (ADR-343, ADR-292, `docs/technical/JOURNALS.md`): nine records read whole under one share of the slot's window (`JOURNAL_CONSOLIDATION_SOURCES_WINDOW_FRACTION`), a cut stated; an ANALYSIS on seven facets, never an inventory; no model reviews the readings, structure refuses invention (`admit_portrait_claims`); a journal change marks it STALE, an erasure withdraws its claims (`journals/lifecycle.withdraw_journal_supports`); `consolidation_needed` pays an erasure at the next pass, what was gained or said once a background period. Measure: `task journals:portrait:measure`.
- **The journal's evidence has two doors** (ADR-079 amendment 2026-12-10): a reaction to a rule LIA applied (extraction) and a recurrence the consolidation cites by the history block's references (`journals/recurrence.py`): a person's line that pass showed, said after the rule, one event per exchange (`exchange:<id>`). The confidence a model asks for is clamped on those events.
- **Portrait sources** (ADR-292): `journals` imports no source domain: they are OFFERED through `domains/shared/portrait_sources.py`, the boot installs them and refuses an incomplete registry; a reader answers `used | empty | disabled | unavailable` with an EXACT total and never raises; the provenance is persisted with the portrait (`users.journal_portrait_sources`).
- **Relationship debrief** (ADR-269): the evidence assembly lives in `domains/relations/overview`, frozen by a golden file, shared with `get_person_overview_tool`; built lazily at card open, NEVER by a scheduler, once per the reader's local day, three legitimate rebuilds; no evidence settles `empty`, a failure keeps the previous text. In the chat it JOINS the peer block with the opposite directive (dated, facts go to the tools); an ambiguous name injects nothing.

### Models, reasoning, prompt cache and images

Applies to `apps/api/src/infrastructure/llm/**`, `apps/api/src/domains/llm_config/**`, `apps/api/src/domains/image_generation/**`, `apps/api/src/domains/agents/image_generation/**`, `apps/api/src/core/{claude_surface,tool_capacity,prompt_layout,reasoning_intent,reasoning_profiles}.py`, `apps/api/scripts/llm/**`, `apps/api/scripts/jev_practices/**`. Source: `.claude/rules/areas/models.md`.

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **Truncated structured output is a refusal, never a rescue** (ADR-275): `llm/output_truncation.is_output_truncated` reads the provider's verdict at all three doors, only once no complete answer exists; nothing retries it (a meeting's is permanent: `synthesis_too_long`); the document tool names the budget. `resolve_owner` reads `config.metadata.user_id`, which LangGraph never sets: pass `user_id` to the structured door.
- **Short answers and model families** (ADR-285): a caller needing two sentences declares `none` through the seam and keeps its small budget only where the resolved profile `can_disable` (`short_answer_config`): the thinking counts inside the cap. An empty or truncated answer is a refusal, the written fallback goes out. The DeepSeek thinking family is declared ONCE (`DEEPSEEK_THINKING_PREFIXES`, read through `is_deepseek_thinking_model`, AST guard); `model_name_of_response` / `reasoning_tokens_of` live in `llm/usage_metadata.py`.
- **Ollama, native** (ADR-267): `ChatOllama` (`providers/ollama_chat.py`), never the OpenAI shim; a DISCOVERED layer of `ModelCapabilitiesCache` holds what the server declares, in memory, wins over a seed row, refreshed when the ADDRESS changes; a per-model ladder; with nothing asked on a thinking model `reasoning=True` keeps the trace separated; what LIA accounts with is what it requests (`num_ctx`).
- **The context window belongs to the SLOT** (ADR-278): `llm_config_overrides.context_window`, through `get_effective_context_window_for_slot` alone; `GET /api/tags` first, `POST /api/show` as fallback (`providers/ollama_discovery.py`); a tag nobody described gets NO profile and is named; a cloud tag is recognised by its HOST (`remote_host`) and keeps its whole window; `OLLAMA_NUM_CTX_DEFAULT_CAP` protects local VRAM; asking for nothing is not neutral.
- **Reasoning models** (ADR-245 amendment): `_create_with_dedicated_client` runs BEFORE `_prepare_provider_config`, so the protection that runs is in `create_responses_llm`; it and the filter read ONE predicate, `llm/model_capabilities_cache.is_reasoning_model` (single-reader guard). The sampling flags are never read from the catalogue.
- **Claude request surface** (ADR-306): what each generation accepts is MEASURED and lives in ONE table, `core/claude_surface.py`; the reasoning rules, `providers/anthropic_kwargs.py`, the structured door and the admin lock read it, never a model name. `ReasoningProfile.implicit_level` reads an empty level as the depth it runs at.
- **A structured-output schema is sent in the form its provider reads** (ADR-306 amendment 2026-11-25): every door schema inherits `OutputSchema` (census guard); what a provider COMPILES carries the fixed shape, a declared function the published schema (`llm/native_form.py`); every admission is measured (`scripts/llm/structured_schema_proof.py`), never assumed.
- **The prompt cache is shaped and billed as the vendor measures it** (ADR-306): `providers/anthropic_payload.py` and `providers/openai_payload.py`, ONE policy each, mark the static prefix at `DYNAMIC CONTEXT`. `UsageTokens.cache_write` is the fourth count of the one reader, the tariff says its price (`cache_write_multiplier`), every pricing door takes it (`test_cache_write_reaches_every_price`). `prompt_cache_key` goes to the DECLARED families alone (a guard holds the list).
- **How many tools a model takes is DECLARED** (ADR-404): `llm_models.supports_deferred_tools` / `max_tools`, never imported, read through ONE door (`core/tool_capacity.py`); a deferring model gets every tool declared deferred, grouped by LIA domain, by ONE mechanism per provider (`infrastructure/llm/tool_deferral.py`); the ceiling bounds every eager binding; frequent exchanges need a model that takes every tool. A new model is measured (`scripts/llm/tool_capacity_proof.py`), never assumed.
- **One prompt layout for every cache mechanism** (ADR-309): stable before volatile; `core/prompt_layout.split_at_marker` is the one boundary each adapter translates; a single call sends its static part as the system message (`single_call_messages`, AST-guarded); the response sends the conversation ONCE, as its messages; under the flag the loop's history drops by blocks, counted by the turn counter from the END (`get_block_windowed_messages`), never aligned on the thread's length. Owner rule: never reason on one provider, aim at the best AVERAGE.
- **Claude across turns** (ADR-362): in a tool loop the history's end is a read point; a frequent turn writes its two read points for the hour (`llm/prompt_cache_horizon`, ONE writer), billed 2x on every path (`anthropic_hooks`); an earlier turn's thinking returns to its model only where kept unbound (`anthropic_thinking`, `ClaudeSurface.preserves_prior_turn_thinking`); the loop's call carries the node metrics (`enrich_config_with_node_metadata`).
- **An image model declares its offer** (ADR-305, `docs/technical/IMAGE_GENERATION.md`): a FAMILY (`image_generation/families.py`) declares what a model accepts; every surface reads it, and a model no family declares cannot be priced, offered, selected or run. One client per provider under `providers/`, the model that runs is the model that is priced. A preference is an intent, mapped at run time by ONE resolver (`preferences.py`). `ImageGenerationError` carries facts, never wording.
- **An image prompt may be rewritten, never distorted** (ADR-315, `image_generation/prompt_enhancement.py`): the person's opt-in, the operator's withdrawal (`IMAGE_PROMPT_ENHANCEMENT_ENABLED`), a slot of its own; every failed check sends the ORIGINAL prompt; generations only; the gallery keeps the person's words.
- **A decision model's version and its thresholds are one qualified pair** (ADR-325 amendment 2026-12-18): `JEV_DECISION_MODEL` (`llm_config/constants.py`) and the defaults of `llm_config/jev_gates.py` move in ONE change, after every gate is read again (`apps/api/scripts/jev_practices/requalify.py`, `--plan` first); `test_jev_gates.py` holds the pair and requires a migration to carry the version. Where every answer of a call must pass, each is read alone; development runs a new pair first.

### Operations and observability

Applies to `apps/api/src/domains/{devops,diagnostics}/**`, `apps/api/src/infrastructure/observability/**`, `apps/api/src/domains/agents/drafts/result_channel.py`, `infrastructure/{claude-cli,observability}/**`, `scripts/deploy/**`. Source: `.claude/rules/areas/operations.md`.

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **Operations: the Claude CLI on a host** (ADR-408, `docs/guides/GUIDE_DEVOPS_CLAUDE_CLI.md`): the host kit (`infrastructure/claude-cli/host`) owns the command policy and is the ONE producer of a verdict, `devops/verdict.py` its one reader; a run is a `devops_runs` row written BEFORE the host is asked, closed from the verdict and told once; an administrator closes one through `recovery.close_by_operator` alone; the credential rests nowhere on the host and no route returns it; every draft type declares its result channel (`drafts/result_channel.py`).
- **Logs carry facts, never words** (ADR-317, `docs/technical/PII_LOGGING_SECURITY.md`, `observability/pii_filter.py`): see Observability & honesty.
- **Linked signals** (ADR-333): log → trace → logs/metrics → exemplar links, the observability stack scraped on keep-lists, every dashboard (`grafana/dashboards`) on 7 days (logs/traces 4 h) behind one menu, guarded.
- **Diagnosis evidence** (ADR-266): the evidence pack is collected by the PUMP, per `diagnostics/evidence_recipes.EvidenceRecipe` (boot assert + CI test), fail-open source by source, a blind source named; runbooks are staged by `prepare-prod.ps1`.

### Platform, connectors, accounts and devices

Applies to `apps/api/src/domains/{feature_switches,feed,auth,external_access,workbench,tool_assists,vault}/**`, `apps/api/src/domains/connectors/{keyless,instance_search}.py`, `apps/api/src/domains/agents/authority/external_keys.py`, `apps/api/src/domains/agents/tools/browser_sign_in.py`, `apps/api/src/infrastructure/database/worker_liveness.py`, `apps/api/src/serve.py`, `apps/web/src/lib/feed/**`, `apps/web/src/hooks/useFeed*.ts`, `apps/web/src/components/feed/**`. Source: `.claude/rules/areas/platform.md`.

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **The person's vault** (ADR-419): ONE door (`vault/service.py`), ONE cipher (`vault/crypto.py`: AES-GCM bound to account, login and field, key from `FERNET_KEY`, versioned); a password or authenticator key is written, never read back, the password sealed as typed (no model-wide `str_strip_whitespace` near a `SecretStr`); a site is an https host (`vault/sites.py`). The SERVER signs in, on that exact site, after a card or a grant (`tools/browser_sign_in`), never a model; a code goes only into a field DECLARED `one-time-code`.
- **One switch per capability** (ADR-280): `feature_switches/registry.PlatformCapability` is partitioned against a list a person maintains, each spec checked. A switch removes the CAPABILITY, never the RECORD: the guard sits on the router where the router is the ability, at the ACT where it is a background act, read through `is_capability_enabled` AT CALL TIME. A map node says what it counts. `enforced_on_routes` and the service gate are separate fields.
- **Worker anatomy** (ADR-283): the supervisor (`api/src/serve.py`) imports nothing from `src` (`python -m src.serve`, AST guard); every worker publishes what it holds (`lia_worker_memory_bytes{kind}`, alert `ApiWorkerMemoryHigh`); see Size & structure.
- **A death is never inferred from a timeout** (ADR-378): it is ATTESTED by PostgreSQL — each worker boot holds a session lock for its life (`database/worker_liveness.py`, only `pg_try_` acquisitions), every durable claim records whether the server saw its boot holding it, and whoever next needs a claim frees it once ONE door (`dead_boots`: never its own boot, its own lock attested and settled) reads its boot gone (amendment 2026-12-04, `test_orphan_work_guard.py`). Anything unattested waits for an operator (`docs/runbooks/CONVERSATION_EXECUTION_RECOVERY.md`); no sweep takes it over on age.
- **The feed** (ADR-422, `docs/technical/FEED.md`): an update (the interval, or the button) reads the providers and registers new OCCURRENCE keys in `feed_entries`, dated by their addition; a display reads LIA's records again and shows what is registered and not removed: nothing copied, no model. One kind, one module of `feed/sources/registry` (boot-complete). The page opens on the feed its last read left in the browser (`lib/feed/kept.ts`, amendment 2026-12-19): an act on a card writes what the server confirmed into it, and it leaves with the session (`purgeOwnedClientStorage`).
- **Keyless connectors belong to the instance** (ADR-307): ONE predicate (`connectors/keyless.py`), no per-account row, what `ConnectorService.is_connector_active` answers; Google Weather is the DEFAULT, the person's own provider wins (`provider_resolver._instance_default`); `APIKeyActivationRequest` refuses a keyless type; a withheld one answers `CONFIGURATION_ERROR`.
- **The instance searches the web for whoever has no key** (ADR-382, `docs/technical/WEB_SEARCH.md`): the person's Brave key wins; a surface that searches the web asks the instance's SearXNG through ONE door (`connectors/instance_search`), whose failure RAISES; `SearXNGClient` is no API-key client (never a sandbox credential host).
- **The person's own devices speak in plain text** (ADR-420, `docs/technical/EXTERNAL_ACCESS.md`): a key's message runs as the person's turn (`external_access/turns.py`), its status derived from the records in a closed vocabulary, never an engine's error name; a `full` key answers a dispensable draft before its card for its own turns, for the acts `authority/external_keys.py` names (every `Act` classified, import-asserted), filed `external_key_authorization`, never a grant; a device's words never waive a card.
- **A device's voice has a key of its own** (ADR-424, `docs/technical/EXTERNAL_ACCESS.md` § Audio Direct): an `audio_direct_key` opens the Live door (`/assistant/live`) alone, each door reading the other kind as an unknown key; ONE predicate offers it (`external_access/audio_availability`); the session is LIA's own Live direct session, on the account's Live choice over a wire the device declares (`LiveProvider.wires`), driven by its key alone (`LiveService.require_key_session`).
- **Password reset** (ADR-363): ONE decision (`auth/password_reset_policy.decide_reset`) at the request AND at the use; one budget per account; a link is bound to the stored hash, so a changed password retires it; a rate-limit `key_prefix` carries no address or id. Administrator's way back: `python -m scripts.data.set_password`.
- **Turnstile** (ADR-364): `auth/turnstile_gate.py` guards the password doors after the per-IP limiter; with no usable answer from Cloudflare only the SIGN-IN proceeds, judged by the server's own view; off until the operator's widget.
- **The person's own hands** (ADR-369, `docs/technical/WORKBENCH.md`): « Tools » acts with no model and no register row (`NOT_A_CAPABILITY_READ`); one door (`workbench/clients.py`), one refusal seam (`workbench/errors.py`), a provider descriptor (`workbench/features.py`); what a client gains reaches the assistant's tools in the same lot.
- **What a click asks of LIA there** (ADR-372, `docs/technical/TOOL_ASSISTS.md`): `domains/tool_assists/`, one door (`run_assist`), a proposal and never a provider write; no control added to a screen with no room for one; a value citing a source is checked against it.

### Proactivity and notifications

Applies to `apps/api/src/domains/{habits,interests,heartbeat,proactive_discussions,moments,notifications,push_channels}/**`, `apps/api/src/infrastructure/proactive/**`, `apps/api/src/infrastructure/scheduler/{heartbeat,interest,moment,proactive}_*.py`, `apps/api/src/domains/shared/{conversation_opening,notification_events}.py`, `apps/web/src/lib/notifications/**`. Source: `.claude/rules/areas/proactivity.md`.

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **Learned habits** (ADR-214 amendment c, runbook `docs/runbooks/alerts/RecurrenceLedgerSilent.md`): every consumer goes through `habits/consumption.py::load_consumable_profile`, the window key has one producer (`window_keys.window_habit_key`), the nightly job owns the lifecycle (`recurrence_sync.sync_recurring_habits`), the learning gate closes every door (`learning_gate.read_learning_gate`, fail-closed), the consultation register is fed around the whole run (`_serve_user`).
- **Usage proposals** (ADR-375): the hour describes a need, never conditions it; six kinds open nightly (`habits/proposal_rules.evaluate_proposals`, pure), `habits` reaches `agents`/`heartbeat` only through `usage_ports` and `proposal_actions` (boot-asserted); a decision locks the person, claims, acts, commits once; the chat card is claimed under `SKIP LOCKED`. Calibrate with `task habits:proposals:measure`, never by moving a default.
- **Interest notifications** (ADR-407, `docs/technical/INTERESTS.md`): a draw tempered by subject size (`interests/selection.py`), a bounded score a thumbs-up keeps alive (`feedback_policy.py`), dated stories never told (`stories.py`, `story_keys`) and ONE writer that may abstain, opening from the conversation like the heartbeat (`writer.py`, `shared/conversation_opening`). An abstention is a skip, a failed search or writing a failure, search results are never sent; an unreadable key is a blind source, never « no key » (`helpers.read_connector_api_key`).
- **Anticipated moments** (ADR-281): a `proactive_moments` row (`moments/models.py`) is one instant for one account, unique on `(user_id, kind, source_ref)`, claimed with an owner token, REVALIDATED before it is served, under the full eligibility checker: an instant does not defer. The question is ASKED, never the evaluation. Each kind switches off alone.
- **The heartbeat has no daily quota** (ADR-328): `proactive/eligibility.EligibilityChecker`'s per-day bounds are both or neither, and the heartbeat's checker has none: ticks, push wakes and moments are bounded by the window and the cooldowns alone.
- **Heartbeat sources and window** (ADR-197 amendment 2026-12-15): a background source (`BACKGROUND_SOURCE_LABELS`) is never alone a reason to interrupt — it buys no decision call, and the floor `withhold_background_alone` holds it; the decision's floors are ONE chain (`held_to_the_floors`); the anti-redundancy window decides every `NotificationEvent` (`heartbeat/other_surfaces.py`): a new event refuses the boot until read or left out with its reason.
- **Proactive discussions** (ADR-358, ADR-359, ADR-360, `docs/technical/PROACTIVE_DISCUSSIONS.md`): the prompt ceiling is the slot's; a rebuild covers every admitted fact pass after pass; a run reserves the smaller of its ceiling and the day's room; every bound is a `DISCUSSION_*` setting; a run records why it ended, one that never starts names why (`proactive/discussion_runner.py`: `discussion_run_not_started`); an unanswered opening holds the next one back for a bounded time.
- **Silent-loops programme** (ADR-260, ADR-261, ADR-262), off by default where it adds a subsystem: a Redis key family declares its scope; a processed push queues a wake (`push_channels/wake.py`) served under the FULL eligibility; a space follows a Gmail LABEL, never the mailbox.
- **No transaction across a network call** (ADR-304): see Concurrency & async. Also: the Drive push drain is bounded and resumable, wakes are served one at a time (`push_channels/wake.py`, `PushWakeSweepStalled`), WebSockets run on uvicorn's sans-I/O implementation.
- **Each event's channels and the unread banner** (ADR-406): ONE registry (`shared/notification_events.py`) and ONE door (`channel_policy.channels_for`) for every delivery chain; push, toast and banner switched per event; the banner is a bounded queue of cascading pointers, its total exact, said after commit (`notices_changed`); what sticks under the header reads `--dashboard-bars-h`.
- **Broadcasts** (ADR-312, `notifications/broadcast_service.py`): `admin_broadcasts.audience` + `admin_broadcast_recipients`, the audience RESOLVED before the row is written, a selection addressing no active account refused.
- **ntfy** (ADR-391, `docs/technical/NTFY.md`): every road a push takes reaches ONE door (`notifications/ntfy_delivery.deliver`); the instance's server is trusted, a person's validated before every publication (ADR-326); a topic is a password; the instance's own server ships off (profile `ntfy`), LIA's account there holding its token alone.

### Personal radio

Applies to `apps/api/src/domains/radio/**`, `apps/web/src/{components,lib}/radio/**`. Source: `.claude/rules/areas/radio.md`.

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **A personal radio** (ADR-324, `docs/technical/RADIO.md`): a NEWSROOM for the instance (no model, reads only while someone listens) and an ANTENNA per listener; a deterministic grid (`radio/grid.py`) decides what airs, the `radio_writer` / `radio_analyst` / `radio_verifier` slots only write, every line cites a fact and a deterministic editor repairs, drops or refuses. The music is the PLAYER's; a segment is the voice alone; nothing the radio does is an action.
- **Radio state and money** (ADR-324): every euro on the session's run row, shown live; `RADIO_BUDGET_24H_EUR` is asked at the start, before every production and translation; the instance cap is taken by JOINING the live set, then counting; an end the core decides is WRITTEN before it is published (`radio/session.ended_for`); what was heard is filed once the player passes it; `RadioNewsroomStalled` reads a stamp written only by a completed tick.

### Routines, reminders and recurrence

Applies to `apps/api/src/core/recurrence/**`, `apps/api/src/domains/{scheduled_actions,reminders}/**`, `apps/api/src/domains/agents/registry/recurrence_parameters.py`, `apps/api/src/infrastructure/scheduler/{scheduled_action,reminder,routine}_*.py`, `apps/api/src/infrastructure/scheduler/{timezone_propagation,condition_evaluators,page_reading}.py`, `apps/api/src/infrastructure/routine_discussion_names.py`. Source: `.claude/rules/areas/routines.md`.

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **Mail watches** (ADR-281): the wake serves `mail_match` watches (`scheduled_actions/mail_watches.py`) from the Gmail delta, BEFORE the pre-filter's verdict: it advances `next_trigger_at` and NEVER runs the routine, the executor stays the sole judge, and it arms past the published search-cache TTL. A finished routine CLOSES (`is_enabled = false`, `status = completed`) through its `SeriesEnd`, no second authority. Two readings of « does this mail match » are pinned by an agreement test.
- **Recurrence** (ADR-268): ONE engine, `src/core/recurrence`, importing no domain and no configuration; `anchor_date` is mandatory; caps are INJECTED per consumer (a routine's through `scheduled_actions/recurrence_limits`, published and enforced on what is WRITTEN); `rearm_after` answers `None` for a consumed occurrence (a reminder with no future is deleted), so no branch reads « does this repeat ». `POST /reminders` refuses `trigger_at` with `recurrence`. A timezone change moves routines AND reminders (`infrastructure/scheduler/timezone_propagation.py`).
- **A reminder that rang** (ADR-268 amendment 2026-11-16) is postponed or stopped through the record of its OCCURRENCE (`reminders/firing_service`), never the reminder, once under the record's row lock; the record never gates the ringing.
- **Dictating a schedule** (ADR-268): what the model may say is declared once (`agents/registry/recurrence_parameters.py`, flat parameters) and translated once (`core/recurrence/dictation.py`); the oracle is the INSTANTS (`task recurrence:corpus:measure`); a stored selector is a read selector (`SELECTORS_READ_BY`); `RecurrenceError` is raised, never Pydantic's `ValidationError`.
- **Routine history** (ADR-265): the cards sort at the DISPLAY; one row per tick in `scheduled_action_runs` (`scheduled_actions/runs.py`), written at the result inside a savepoint, never a gate; `GET /scheduled-actions/week` is declared BEFORE `/{action_id}`; the week reads its instants from the one engine (`core/recurrence.week_slots`, ADR-268).
- **One clock per routine** (ADR-322): a `time` routine has a `RecurrenceSpec`, a `condition` routine a condition and no recurrence: ONE rule (`schemas.trigger_mode_refusal`) and `ck_scheduled_actions_one_clock`. The system's clock is declared in `scheduled_actions/trigger.py` (`CONDITION_CHECKS`, `TriggerPlan`); a fact is new when its hashed KEY was never seen (`condition_ledger.py`); an unmet check writes no run row.
- **A signed call starts a routine** (ADR-386, `docs/technical/ROUTINE_WEBHOOKS.md`, `scheduled_actions/webhooks.py`): the third clock; its secret leaves the server once, in the answer that drew it, never logged or exported; a call is stored before its 202 and served from a run's explicit success, read as external content; its NULL trigger is a sleep, never an end: a reader announcing a next run reads a SCHEDULE only.
- **A routine runs in the discussion it names** (ADR-378 amendment 2026-12-18): held by IDENTITY beside its name (a rename changes nothing); a name is resolved ONCE where the person sees it (`scheduled_actions/discussion_target.choose_discussion`), never at the tick; the tick makes or remakes it under the owner's lock (`infrastructure/scheduler/routine_discussion.py`), the deletion keeps its last name (`infrastructure/routine_discussion_names.py`); a run asked in the chat answers where it is asked.
- **A watched page is read without a model** (ADR-387): `page_change` reads a public page through the one public fetcher, as the lines a person reads; its ledger is a SNAPSHOT (`scheduled_actions/condition_ledger.SNAPSHOT_CONDITION_TYPES`), so a line that comes back is news again; the run reads the new lines as external content.

### Voice: Live, phone and voice sessions

Applies to `apps/api/src/domains/{live,telephony,voice,voice_sessions}/**`, `apps/api/src/domains/agents/telephony/**`, `apps/api/src/infrastructure/scheduler/{voice,phone}_*.py`, `apps/api/src/core/remote_stt.py`, `apps/web/src/lib/{live,audio}/**`, `apps/web/src/components/live/**`. Source: `.claude/rules/areas/voice.md`.

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **The phone as a channel** (ADR-290): LIA calls the PERSON on a number VERIFIED by a spoken code (`TelephonyIdentityService.verified_number`, the ONE seam the no-card exception rests on; the third-party tool refuses that number), through the same vendor agent under a per-call `conversation_config_override` rendered server-side (`telephony/mandates.py`, one mandate per `CallKind`, boot-asserted). `call_me_tool` is `reversible`.
- **Phone transcript** (ADR-290): it returns as the person's OWN turn (`infrastructure/scheduler/phone_relay_runner.py`, `StreamRequest.spoken_by_person`), claimed `RELAYING` before the turn, settled by conditional update; ten `RelayOutcome`s tell « nobody picked up » and « the line failed » from « someone else answered »; the call carries the chat's context under a token budget (`self_call_context.py`).
- **Phone lookups** (ADR-290, `TELEPHONY_LIVE_TOOLS_ENABLED`): read-only by construction: a RULE over the catalogue (`derive_live_tool_specs`, `shared/phone_domains.PHONE_DOMAINS`), results reduced to what a voice can say (`voice_projection.py`), every euro under one run id (`telephony/spend.phone_call_run_id`), switches in `users.phone_disabled_domains`. Vendor tools attach to the AGENT for the owner's call alone, detached when it ends and again before any stranger is dialled. What the agent SOUNDS like is the portal's, never a setting.
- **What a voice can fill** (ADR-423): `agents/telephony/voice_parameters.py` — a required request object is offered by its speakable fields and called back re-nested, an identifier is one by name or by the ontology, enforced bounds are published; the person's own withdrawals are the chat turn's (`turn_catalogue.without_person_withdrawals`).
- **Live voice mode** (ADR-299, `docs/technical/LIVE_MODE.md`): speech-to-speech on the PERSON's own provider key (connector category `live`). The voice model owns the conversation and delegates every data or action request through ONE `NON_BLOCKING` function, `send_to_lia` (`lib/live/delegation.ts`), an ordinary `POST /chat/stream` with the person's cookie: the turn runs in the graph. The voice holds no tool, credential or row of its own, and the mode is not bridled.
- **Live session rules** (ADR-299): a used single-use credential cannot reconnect (`POST /live/sessions/{id}/credential`); a voice name is validated against the vendored list, never by the provider; one session per account (`live:session`), `live:active` caps the instance; a voice-only exchange is archived at `turnComplete` as two `live_turn` rows; ONE `live_session_summary` card sums the delegated runs. Web: `LiveSessionController` (`lib/live/session-controller.ts`), `useLiveHoldsMicrophone`, CSP `LIVE_PROVIDER_CONNECT_SRC`.
- **Live providers: one seam, two wires** (ADR-300): a provider DECLARES its wire and the seam never branches on its name: `connection` (`token` | `offer`), `delegation_wire` (`tool` | `native`), `billing` (`tariff` | `vendor`). The transport derives what the seam needs (`transports/openai-webrtc.ts`). The `live` category is ADDITIVE (`CONNECTOR_ADDITIVE_CATEGORIES`), sessions on the account's choice (`users.live_preferences.provider`). A connector may open a model on another wire: ONE door, `live_provider_of(connector, model)` (guarded).
- **The camera** (ADR-299 amendments 2026-12-04, 2026-12-18): offered where the deployment allows it, the model's catalogue row sees (`supports_vision`, `live/model_vision.py`; a provider declares only what its wire carries) and its tariff prices the camera in its unit (`video_input_unit_price`, per image token or minute shared, 0 where nothing is seen). A socket takes still images (`sendVideoFrame`); a WebRTC wire the TRACK on a send-only transceiver of the offer (`setVideoTrack`: no new offer, a silent notice), held to the published pace and edge (`trackSendBounds`).
- **Live settings and cost** (ADR-300): a connector remembers every model's settings (`live/model_settings.py`); a `tariff` model is offered only when the table declares it (`domains/live/pricing.py`, `model_unpriced`); the cost is SHOWN, never recorded (`lib/live/meter.ts`, `LiveRates`); the PCM player is ONE AudioWorklet reading a queue; Gemini's `enableAffectiveDialog` is measured OUT; the two voices are exclusive.
- **Direct sessions and ElevenLabs Agents** (ADR-300): a DIRECT session holds LIA's READ-ONLY tools through ONE door (`POST /live/sessions/{id}/tools`, `live/tool_door.py`, `LIVE_DIRECT_TOOL_CALLS_MAX`) where `LiveModelCapabilities.direct_tools` says so. ElevenLabs: the person's AGENT stands where a model stands, `VendorBilling` is shown and recorded nowhere, a refused creation cancels its siblings (`TaskGroup`, never `gather`). The tariff table knows the SIMPLE API's grid only.
- **Voice sessions: one policy per mode, whichever the line** (ADR-301): `delegated` « Live » (every request a chat turn) or `direct` « Live direct » (the voice reads, acts on nothing, the words relayed at the end as the person's own turn). ONE closing (`infrastructure/scheduler/voice_session_closing.close_voice_session`); shared code in `domains/voice_sessions/`, runners in `infrastructure/scheduler/`; `POST /live/sessions/{id}/end` calls no model, and a voice runner holds no session across the turn.
- **Phone delegation** (ADR-301, `docs/technical/TELEPHONY.md`): `voice_delegation.delegate` mirrors the browser bridge: the newest request wins (a Redis marker), a question LIA asked IS the result, the next request resumes that run (`original_run_id`). Live needs a public callback host (`telephony/callback.py`); a refused delegation tool degrades the call to DIRECT and says so; a call nobody answered has no mode; the lookup admission is one sequence (`voice_lookup.serve_voice_lookup`).
- **Live standby and wake word** (ADR-329): asleep, no provider connection and nothing billed, only the person ends it; a wake opens a NEW connection; one trained phrase per interface language on ONNX Runtime Web in a worker, model files held to their manifest (`lib/audio/wake-word/`); training: `docs/technical/WAKE_WORD_TRAINING.md`.
- **Fish Audio** (ADR-345): a heard sentence goes through ONE door (`voice/spoken.py`), billed once in the unit of the engine that spoke; one Redis allowance per vendor account (`voice/provider_capacity.py`); the remote dictation engine is the `voice_transcription` slot's (`core/remote_stt.py`); a clone needs an attestation filed in the audit log first.
- **The personality governs the voice** (ADR-373): ONE block (`voice_sessions/mandate.personality_block`) in the four owner mandates, the same order in the spoken comment's frame: facts, acts and the language first, no tone of a frame's own; the expression wire is frozen at start (`expression_dialect`); on an ElevenLabs agent LIA writes the frame's permission, the default persona off, a palette described by sound, an empty greeting and exactly its tools; persona cues only where an engine was measured to perform them; a third party hears `third_party_manner`; no cue reaches the thread.
- **ElevenLabs tools, verified** (ADR-373 amendment 2026-11-11): every dial, live start, wake and reconnection first holds LIA's tools against the workspace (`telephony/workspace_tools.py`); inexact is refused.
- **Two voice vendors, two seams** (ADR-393): telephony asks `telephony/vendor.TelephonyVendor` (registry `telephony/vendors`, boot-complete against the exclusive `telephony` category), never a client; a refusal is read by `core/vendor_refusal.VoiceVendorRefusal`'s two facts. A Fish Audio agent runs its last PUBLISHED version: LIA publishes its tools in one atomic call, never the person's pending edits (`agent_draft_pending`, `agent_unpublished`); a phone prompt names only the tools of `AgentToolbox`. No Fish Audio call was placed yet.

### Building and serving the web app

Applies to `apps/web/src/styles/globals.css`, `apps/web/src/styles/__tests__/tailwind-source-scope.test.ts`, `apps/web/tsconfig*.json`, `apps/web/next.config.ts`, `apps/web/Dockerfile.{dev,prod}`, `docker-compose.dev.yml`, `scripts/audit/tsconfig_dist_dirs.py`. Source: `.claude/rules/areas/web-build.md`.

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **Tailwind never auto-detects its sources**: `globals.css` opens with `@import 'tailwindcss' source(none)` + an explicit `@source` bounded to `src/`, because automatic detection walks the whole working directory and declares EVERY file it finds as a webpack dependency; over a bind mount where one `stat()` costs ~1.5-2.8 ms, that is the single most expensive thing in the dev loop. Guarded by `src/styles/__tests__/tailwind-source-scope.test.ts` (shrink-only file cap, and a lower bound so a collapsed scan is caught too).
- **What an unscoped scan cost** (measured 2026-08-23, three leftover `.next-e2e*` proof dists in place): 35 331 files scanned (96 % of them build artefacts), 449 s to compile `src/styles/globals.css`, 10 min 32 s for the first page against ~20 s once scoped, and a stylesheet carrying 333 phantom selectors extracted from minified bundles.
- **The tsconfigs enumerate, and the build checks the shipped code**: `tsconfig.json` enumerates its `include` instead of globbing `**/*.ts`, for the same reason; a dist dir other than `.next` is refused there (`scripts/audit/tsconfig_dist_dirs.py`). `next build` checks `tsconfig.build.json`, the shipped code, tests out (`lib/__tests__/build-type-check.guard.test.ts`): build under the CI's 4 GB heap, never more.
- **A host edit only reaches the container in polling mode, and the interval is load-bearing**: the bind mount forwards no filesystem events on Windows and macOS (measured: zero `fs.watch` events for an edit whose content was already visible on disk), so Fast Refresh needs `WATCHPACK_POLLING` (`WEB_WATCH_POLL_MS`, **5000 ms**, in `docker-compose.dev.yml`); before it, every frontend change required `docker restart lia-web-dev`. If an edit still seems invisible, check the variable reached the container before doubting the component.
- **A shorter interval is NOT more responsive** (`docker-compose.dev.yml`): polling stats the tree over a transport costing ~3 ms per stat, and at 1000 ms webpack's graph never settles, so every page view pays a rebuild. Three consecutive hits on an ALREADY COMPILED `/dashboard`, nothing edited in between: **44.5 s / 3406 ms / 1958 ms at 1000 ms, against 5.6 s / 313 ms / 200 ms at 5000 ms**, the short interval reproducing the very « compiling on every page » symptom it was meant to fix.
- **Change the interval (`docker-compose.dev.yml`) only from a fresh measurement of BOTH navigation and reload**, never from reload latency alone: it is 12.4 s at 5000 ms (4.8-14 s at 1000 ms).

### The chat: its thread, its answers and their cards

Applies to `apps/web/src/components/chat/**`, `apps/web/src/reducers/chat-reducer.ts`, `apps/web/src/hooks/useChat*.ts`, `apps/web/src/styles/lia-cards*.css`, `apps/web/src/styles/__tests__/{card-shell,response-craft}.guard.test.ts`, `apps/web/src/lib/{markdown,rehype}-*.ts`. Source: `.claude/rules/areas/web-chat.md`.

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **Chat state**: `src/reducers/chat-reducer.ts` is a pure, immutable FSM (idle → sending → streaming → idle) with documented transitions and anti-race guards: no side effects in reducers, clear stale sub-state on transitions, add a reducer test for every new action.
- **The answer's Markdown keeps its plugin order** (the XSS boundary of `apps/web/CLAUDE.md`): `[rehypeRaw, [rehypeSanitize, sanitizeSchema], rehypeMathInText, rehypeRestoreDollars, rehypeKatex, rehypePhoneText, rehypeTableLabels, rehypeContactPhotos]` (+ `rehypeSearchHighlight` when a history search is active), with `src/lib/markdown-sanitize-schema.ts`.
- **Everything after sanitize (`src/lib/markdown-sanitize-schema.ts`) is sanitize-exempt on purpose**: the math-rendering stage, the visible phone text `rehypePhoneText` rewrites while preserving attributes and literal code or math content, the column names `rehype-table-labels` writes as attribute VALUES for the stacked-card layout of a narrow screen, the fixed image class `rehype-contact-photos` restores on saved contact cards, and the fixed-class search marks.
- **Math in the assistant's HTML**: `rehypeMathInText` (`src/lib/rehype-math-in-text.ts`) converts `$…$` and `$$…$$` found in the raw HTML the assistant emits into KaTeX markers, because `remark-math` only sees markdown, not the HTML blocks every answer is wrapped in; it reads only already-sanitized text and emits fixed-class `<span>`s, so the XSS posture is unchanged.
- **A REFERENCED dollar is never a delimiter**: `&#36;` (a card value drawn as itself) becomes a private-use marker in the string step, and `rehypeRestoreDollars` (`src/lib/markdown-dollars.ts`) writes a `$` back into text and attribute values: a character, never markup.
- **Every card of an answer wears ONE shell** (owner rule 2026-11-23, ADR-332 amendment): its edge, corners (`--lia-craft-radius`), paper, shadow and inset (`--lia-craft-pad`) are `styles/lia-cards-craft.css`'s alone. A family sheet composes INSIDE and declares none of them on a card (it may zero the padding to lay bands against the edge); a state is a chip, never a coloured side (guards `card-shell.guard.test.ts`, `e2e/smoke/chat-card-alignment.spec.ts`).
- **A card's MATERIAL goes through the shell's doors** (ADR-332 amendment 2026-12-12): a texture in the theme's ink, its pictures, its holes, through `--lia-card-art`, `--lia-card-cut`, `--lia-card-room-top`, declared in `styles/lia-cards-material.css` alone, under one `(forced-colors: none) and (prefers-contrast: no-preference)` query; a picture hangs on a free pseudo-element and never on a word (guards `card-material.guard.test.ts`, `e2e/smoke/chat-card-material.spec.ts`).
- **A card's motion is `styles/lia-cards-motion.css`'s alone**: opacity, translate and scale, once, nothing at rest (`e2e/smoke/chat-card-motion.spec.ts`). A card's title has ONE size, the shell door's `--lia-craft-title-size` (a step smaller on a phone's card), never a family's (owner rule 2026-11-24, ADR-332 amendment); a mail's lines start on the card's edge under its envelope, and on a phone no card indents its lines in a gutter beside an illustration (`e2e/smoke/chat-card-alignment.spec.ts`).
- **No card and no composed answer chooses a typeface** (owner rule 2026-11-24): they read in the font of the person's settings, shaped by size, weight, case and space; `font-family` is `inherit` or nothing (guards `styles/__tests__/card-shell.guard.test.ts`, `styles/__tests__/response-craft.guard.test.ts`).
- **The chat header's controls wear ONE shape** (owner request 2026-11-24): the discussion selector's 40 px and `rounded-lg`, read from `components/chat/header-chrome.ts` (`HEADER_CONTROL_SHAPE`; the neutral badges share `HEADER_BADGE_TONE`), each keeping its tone (oracle `chat-header-reachability.spec.ts`).
- **A chat answer's words run its bubble** (owner rules 2026-11-04 and 2026-11-24): the reading width is withdrawn for rendered answers and no `.lia-response` component bounds its words (`components/chat/ChatMessage.tsx`) (guards `chat-layout.guard.test.ts`, `response-craft.guard.test.ts`); FAQ answers and documents keep `max-w-reading`.
- **The chat's thread has no ceiling** (owner rule 2026-11-26, ADR-177 amendment): it runs its whole panel (`components/chat/ChatMessageList.tsx`), so its bubbles never stop following the window, and the chat's text has one size at every width: a wider window never narrows an answer, nor unwraps it as it narrows (`e2e/smoke/chat-answer-reflow.spec.ts`).

### The companion: face, body and 3D models

Applies to `apps/web/src/components/{eyes,spirit,avatars}/**`, `apps/web/src/styles/eyes.css`, `apps/web/src/stores/eyes*.ts`, `apps/web/src/lib/audio/voice-envelope.ts`, `apps/web/src/lib/runtime-ui.ts`, `apps/web/src/hooks/useAvatarStyleRollout.ts`, `apps/web/src/app/api/runtime-ui/**`, `apps/web/src/features/world/art/lia-*.ts`, `apps/web/src/features/world/{useWorldActingSource,world-acting}.ts`, `apps/web/public/avatars/**`, `apps/api/src/domains/connectors/companion_{weather,sun}.py`, `scripts/assets/bip3d/**`. Source: `.claude/rules/areas/web-companion.md`.

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **One motion owner** (ADR-252, ADR-294 amendment): `components/eyes/rig/` computes sprung channels; ONE writer shows them, `rig/apply.ts` (the sole DOM writer) or a 3D companion's `model/writer.ts` (ADR-425). CSS reads `--rig-*`, never declares one or transitions a rig-owned property; it owns material and layout, never swaps a contour by `data-expression`. Mouth and brows use continuous SVG contours; `traits` and `anneaux` morph fixed-topology eye contours too. The boundary guard checks consumed channels and rest-value fallbacks.
- **A 3D companion** (ADR-425, `docs/technical/COMPANION_3D.md`): the rig stays the ONE engine, and a model is one more `RigWriter` (`eyes/model/writer.ts`), one WebGL picture per frame of the shared clock, never a loop of its own. A new channel is read or declared unread (`every-channel.test.ts`); its mouth is one stroke that never opens, its brows never touch its eyes (owner rules); its files are immutable and written by `scripts/assets/bip3d/`.
- **An avatar style is the DEVICE's** (ADR-342, amendment 2026-12-19): the ids of `eyes/eye-styles.ts` live in the browser's `lia_eyes_widget_prefs`, never in an account column. The operator's one lever is a runtime campaign (`lib/runtime-ui.ts`: `AVATAR_STYLE_ROLLOUT_ID` and the style it selects), applied once per browser; a new style needs a new id.
- **Each skin keeps its silhouette**: preserve `STYLE_LID_MODE` (`rig/poses.ts`), and mood exaggeration never touches lids, blink or radii. The moving hold is a PIXEL budget (ADR-264), bounded by the screen-space tests. Couplings belong in `writeDerived` and are ABSOLUTE contributions, never an accumulating `output[key] += ...`. Maintain the injected clock/RNG simulations and the real SVG and browser oracles, not just assertions about channel names.
- **A scene owns the face**: a `SketchClock` the host keeps counts eligible resting time across mounts, remembers recent scenes and records completion or interruption; previews have no autonomous life. A scene owns the face except for spontaneous blinks; real activity or a new expression interrupts from the current position and velocity. Thinking uses held looks and quiet breathing, never chewing. `rig/direction.ts` and `rig/live-context.ts` are the shared direction for every skin, `smiley` included; every tape module shares `rig/choreo.ts`.
- **The voice the person hears opens the mouth** (ADR-294, follow-up of 2026-11-13): text streaming is attentive; speaking requires actual audio playback. Every voice output taps its sound into ONE door (`lib/audio/voice-envelope.ts`: a parallel analyser, a lent context resumed on the gesture, read as the ear hears it when the face shows it, the latency back, less `VOICE_LEAD_MS`). Generated speech (`rig/speech.ts`, never rewound) keeps the words' shape and takes over when nothing is heard, a tap that never hears a sound being blind.
- **A face that speaks looks at the person** (owner rules 2026-11-14, `eyes/useEyesBehavior.ts`): it plays no delivery and its gaze holds, never a reading walk; a presentation or an « à toi » under way is dropped when `speaking` lands.
- **What the face may claim**: psyche supplies temperament and drives, versioned execution evidence supplies activity, and the completed answer's tone holds, then fades. Plans, requested calls, drafts, unknown outcomes and replay cannot prove an accomplished action; archive hydration never replays a performance (`eyes/useEyesChatWiring.ts`).
- **The face FOLLOWS the text** (ADR-294, follow-ups of 2026-11-12): while a turn is open or the person types, `eyesSignalsStore.isAttending` (`stores/eyesSignalsStore.ts`) is the one predicate; the rig's own life stands aside (`ActingContext.attending`) and lets go on a whole silence, never a cue, as at the end of any pause (a click, a scroll, the pointer on the face).
- **A frame names WHAT it looks at** (ADR-294, follow-ups of 2026-11-12): `ExpressionFrame.target` (the answer being written, the field typed in, a notification); the screen declares it (`gazeTargetProps`; the toaster's front toast is declared in `eyes/gaze-target.ts`, no screen can decorate it), `locateGazeTarget` is the only reader, and the frame's `gaze` is only the direction for a screen that declares none.
- **A brow is never drawn on its eye** (owner rule 2026-11-12): `.lia-eye-brow` (`styles/eyes.css`) is placed by ONE transform, the smaller of its authored spot and a limit above the eye's visible top (`--eye-crest`, `--brow-floor`, `--brow-clear`), never by `top`. The PAINT is the oracle (`chat-avatar-brows.spec.ts`: the eyes and the brows photographed apart, then intersected), a sculpted eye being a texture with a transparent margin; `brow-clearance.test.ts` holds the sheet's reserve to the contours `browPath` and `sculptedBrowPath` draw.
- **The WAIT is acted on evidence**, with the rig's own vocabulary: a send is acknowledged and a tool that comes back with a result is marked (`eyes/exchange-beats.ts`: pure decisions keyed on the tool's identity, never on a failed or unknown end); a `reading` tool walks lines (`readingGaze`) and a long thought rotates three attitudes (`thoughtPattern(random, turn)`), all inside the moving hold's pixel budget.
- **An answer is HANDED OVER**: with no accent declared, its register presents it (`deliveryGesture`, `rig/delivery.ts`: a look at it and an open hand within the joints' envelope, then its own « voilà »); « à toi » follows unless the person writes, and a factual answer keeps the character's rest smile. The delivery waits for the frame that lands the answer's face, because the rig interrupts every beat on a new expression.
- **Observed weather is PLAYED with what the rig owns**: a squint in the wind, a greeting of weather that starts falling (remembered on the shared `SketchClock`, so a mount is not news), a likelier sneeze and a shiver in the cold, the sun on the face on a clear mild day (`rig/weather-scenes.ts`; a prop a scene carries is a PATH channel seated per head on the paint, `HEAD_TOPS` and `FLAKE_YS`, and a blink never opens the eyes a scene holds).
- **Weather HAPPENS around the face**: an ordinary day has its sky (`skyAt`, by day only, never a condition the face plays). Every particle reads one of the phases `ambientMotion` publishes, never a keyframe; the artwork is files the announcement installs (`public/avatars/sky/v1`), never inline drawings; props and acting read ONE set of conditions (`weatherConditions`).
- **A channel is not a pixel**: a sculpted eye ignores `sy` and hides a transparent margin, so its wind squint lives in its own clip (`--spirit-eye-crest`, `styles/eyes.css`), and an effect on a face is proven on the PAINT (`e2e/fixtures/organ-paint.ts`).
- **Head volume and ambience belong to the same rig** (ADR-294 amendment): eyes lead the head's yaw and pitch springs; CSS perspective (`styles/eyes.css`) projects the shared head and distinct facial depths. A round smiley body never occludes the far eye: keep the browser projection oracle and the compact mouth bounds.
- **The companion's weather is LIA's, never fetched for it** (ADR-294, follow-up of 2026-11-13): `eyes/useCompanionEnvironment.ts` owns the chat-only, abortable read of `/briefing/companion-context`, which borrows only what LIA already read at the person's place (the card's cache, or the newest observation another read left through `connectors/companion_weather`); a newer one is said on the person's channel (`companion_weather` → `requestRefresh`), read at once by the open page. Never fetch a provider or invent weather to decorate the avatar.
- **Its environment is ephemeral**: it expires on the original snapshot deadline and clears on unmount. The sun LIA read at the person's place (`sun`, one door `connectors/companion_sun`) drives the day's phases, night from sunset to sunrise; the account timezone's civil bands are only the fallback (ADR-294, 2026-12-11). Weather props yield to work and to the answer's release; reduced motion stays static. No additional LLM, token, memory or quota path.
- **A prop without its weather is `display: none`** (ADR-294, follow-up of 2026-11-11): every element with a box under `.lia-eyes` (`styles/eyes.css`) is restyled on each frame the rig writes (the `--rig-*` are inherited), so a prop without its weather, like a fallback the native cloth replaces, is never zero opacity or `visibility: hidden`; the `data-weather-props` announcement is the one switch, and `chat-avatar-environment.spec.ts` caps the elements with a box.

### The web inside the native shells

Applies to `apps/web/src/lib/native/**`, `apps/web/src/hooks/useFCMToken.ts`, `apps/web/src/lib/{api-client,csp,safe-navigation}.ts`, `apps/mobile/**`, `scripts/mobile-probe/**`. Source: `.claude/rules/areas/web-native.md`.

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **The shells load the remote origin** (`docs/guides/GUIDE_MOBILE_{ANDROID,IOS}.md`): the Android and iOS WebViews load the remote origin, so the BFF cookie contract is what makes the shells possible at all. Never assume a full browser (`lib/native/shell.ts`): `Notification`, `PushManager` and `SharedArrayBuffer` are absent in both WebViews (measured), `navigator.serviceWorker` is absent on iOS, and `crossOriginIsolated` is false, so anything gated on them degrades rather than throws, or does not need them, like the single-threaded wake word (`isWakeWordSupported()`, ADR-329).
- **Where a shell can do more, the existing hook delegates** (ADR-246): `useFCMToken` (`hooks/useFCMToken.ts`) asks `enrolNativePush()` for a token and keeps one implementation of everything after it, never a parallel hook the settings screen would have to choose between. The trap that pattern hides: `refreshTokens` re-read `Notification.permission` after enrolment and overwrote the state it had just established, which reads `unsupported` in a shell. A refresh must not undo the thing it follows.
- **The native layer never reimplements UI**: it opens existing routes, a deep link its fixed page, a notification tap the push's dashboard `url` under the service worker's rule (`ShellLinkRules.notificationPath`, `assistant/ShellLinkRules.java`), so those contracts are load-bearing: changing the push's `url` or the dashboard's paths breaks notification taps. `/{lng}/share?title=…` is the PWA's share target; neither shell offers one.
- **ONE module per native capability**: a new one gets ONE module in `src/lib/native/` (`shell.ts`, `push.ts`) with a web and a native implementation resolved at runtime, never a second component tree. Those modules import nothing from `@capacitor/core`: they read `window.Capacitor`, which the bridge injects at document start, because a native dependency in this bundle would be paid for on every page load in every browser.
- **A behaviour that differs by platform is decided at the chokepoint the flows already share**, never per flow (ADR-246): eight OAuth departures go through `navigateToAuthorizationUrl`, so that is where « leave for the system browser » lives; sign-in briefly had its own copy, and removing it deleted code. `lib/api-client.ts` adds `X-LIA-Native` on every request in a shell for the same reason: scoping it to a list of OAuth paths would be an allowlist to keep in step with every new connector.
- **Any change to `src/lib/csp.ts` is re-measured on both engines**: `task mobile:probe:{android,ios}` imports `buildAppCsp`/`resolveCoepMode` from that very module, so the probe follows policy automatically, but only if someone runs it. The Capacitor bridge survives the strict CSP today because it is injected out of band and its bundled JS contains no `eval`; a directive change is exactly what could break that silently.

### The web's controls, panels and states

Applies to `apps/web/src/**/*.tsx`, `apps/web/src/{app,components,features}/**`, `apps/web/src/styles/**`, `apps/web/src/lib/{status-tone,dashboard-nav}.ts`, `apps/web/src/lib/dock/**`, `apps/web/src/hooks/{useFocusKeeper,useArrivalFocus,useHandOnLeave,usePressedButton}.ts`, `apps/web/src/__tests__/chrome-focus.ts`. Source: `.claude/rules/areas/web-ui.md`.

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover. The design system itself is `.claude/skills/lia-design/readme.md`.

- **A re-read keeps the keyboard**: a list a re-read can regroup or filter keeps it with `useFocusKeeper` (`focusKeyProps` on its controls; React refocuses a node it only moves, the keeper a control remounted, removed or behind a closed layer; Chrome blurs inside the DOM call where jsdom does not: `__tests__/chrome-focus.ts`, then a Playwright journey). A row is keyed by what it IS across re-reads (a conversation's thread, never its newest message).
- **A control that leaves hands the focus on** (ADR-206 amendment 2026-11-26): a button or a bar that leaves holding the focus hands it on (`hooks/useHandOnLeave.ts`, carried by `RetryButton` for every failed read, `EmptyState`, `SelectionBar` and `ToolSelectionBar`), and what is drawn in place of a pressed control takes it (`useArrivalFocus`), both only while the focus is lost to `<body>`: a focus on its way (a Tab, a click) is not lost (`focusIsLost`), a dialog opened from a list moves its own, and a focus the page chooses is never a field where typing begins.
- **One busy flag, one pressed button**: buttons sharing one busy flag take `usePressedButton` (only the pressed one spins, only while its act is in flight); a primitive disabled while it holds the keyboard keeps it, refusing and deaf to its own handlers, until the focus leaves (`ui/held-disabled.ts`), and draws its busy look itself (`busy-look.guard.test.ts`); a `disabled` naming an act in flight is refused by `pressed-not-disabled.guard.test.ts` unless declared with its reason.
- **Loading, emptiness, selection**: first load of a known shape → `<Skeleton>` (`ui/skeleton.tsx`) matching the real geometry, with one `<LoadingAnnouncement/>` for the whole route; refresh of populated content → `aria-busy`, never an unmount; a pending action → `<Button isLoading>`.
- **Emptiness goes through `<EmptyState>`** (`ui/empty-state.tsx`): `variant="page"` **requires** an action (enforced by the types) and `reason` separates « nothing exists yet » from « the filter matched nothing ». A selected option is stated with `aria-current` and a guard inside the handler, **never** by putting `disabled` on the control the click just landed on, which blurs it and drops it from the tab order.
- **Shared primitives own their contract** (ADR-206): a labelled control goes through `useFieldA11y`/`FieldFrame` (`ui/field.tsx`): `useId` for identity, never the label text, which collides between homonymous fields and changes with the locale, plus `aria-invalid` and an **additive** `aria-describedby`, so a hint the caller attached survives the error.
- **A primitive never invents a user-facing string**: it resolves it from the locale (`LoadingSpinner` of `ui/loading-spinner.tsx`, `alert`, `pagination`, `search-input`) or takes it as a prop when a hook is impossible; `Skeleton` is rendered by App Router **server** components, so it is decorative (`aria-hidden`) and only speaks when given a `label`.
- **Accessible names of design-system controls are guarded on the rendered DOM** (`ui/__tests__/form-control-names.guard.test.tsx`), never through `jsx-a11y` component mapping: measured 2026-08-05, that mapping cannot follow `htmlFor` → `id` across sibling components and produced 96 findings on correct code.
- **One family of controls, drawn by the primitives** (owner rules 2026-11-24): buttons and square icon buttons are 40 px (`sm` 32, `lg` 44, `ui/button.tsx`); a filter, a toggle or a proposal is a `FilterChip` (`ui/filter-chip.tsx`); a field is `Input`, `Textarea`, `NativeSelect` or `SearchInput` (guard `raw-field.guard.test.ts`); a choice among options in the settings is an `OptionCard`.
- **One focus ring, colours that say a state**: every focus is `focus-visible:ring-2`, drawn by the primitives (`ui/button.tsx`) (guard `focus-ring.guard.test.ts`); a state says itself with `success` / `warning` / `destructive`, the chrome with the neutral tokens and `primary`, and only a declared identity keeps a raw palette hue (guard `raw-colour.guard.test.ts`).
- **One radius for every control** (owner rule 2026-11-24): a button of any size, an icon button, a field, a list, a search box and a chip are `rounded-lg`; the primitives draw it (`ui/button.tsx`), a call site adds no other radius (guard `control-radius.guard.test.ts`, its declared exceptions with their reasons). Cards, circles that are something (avatars, swatches) and tokens keep their own shape: `.claude/skills/lia-design/readme.md` › Corner radii.
- **Two corners for every panel** (owner rule 2026-11-24): a surface (a card, a page's panel, a dialog) is `rounded-surface` (14 px, the `Card`'s, `ui/card.tsx`), a block inside one (a framed row, a notice, a preview) `rounded-lg`; 12 px stays for a floating surface around controls and the chat's bubbles (guard `surface-radius.guard.test.ts`, which holds the vocabulary; the review holds which of the two a panel is).
- **One neutral line colour, a border on every panel** (owner rule 2026-10-21): panel edges and separators draw the default `border` colour, never `border-border/NN` / `divide-border/NN` (guard `neutral-line-colour.guard.test.ts`); a page rubrique heading runs into `HeadingRule` (`ui/heading-rule.tsx`). Details in `.claude/skills/lia-design/readme.md` › Lines and panels.
- **A title always carries an icon, and a title icon is never grey** (owner rule 2026-08-05): section titles, zone titles and sub-block headings pair their text with a lucide icon in the THEME colour (`ui/form-section.tsx` draws one) (`text-primary`), never `text-muted-foreground`. Metadata glyphs inside muted text lines are not titles and keep their line's colour.
- **The theme-icon heading has a component: `FormSection` (`ui/form-section.tsx`).** The pattern the charter mandates (a title always carries an icon, never grey) was written **68 times by hand** across this application. `FormSection` renders `fieldset`/`legend`, so a form asking two different questions (« what to do », « when ») becomes two ANNOUNCED groups instead of one undifferentiated column of inputs, and it resolves no string of its own (the `Skeleton` rule). New grouped forms use it; the 68 hand-written sites are a migration nobody has run yet.
- **Grey badges are reserved for INACTIVE elements** (owner rule 2026-08-05): `secondary` says disabled/dormant/idle, nothing else. A live state takes its semantic tone from `lib/status-tone.ts`; a live trait with no semantic family takes the theme colour (`default`). The legacy `secondary` badges were sorted on 2026-11-24: grey stays where it says expired, disabled, paused, deleted, not overridden or excluded.
- **An action has an altitude, and the altitude picks the shape** (ADR-207): a section-level CTA (create, export, import, a hub shortcut) is SOLID and themed (`variant="default"` of `ui/button.tsx`); bulk destruction is solid red at the SAME size as its toolbar neighbours; a row-level action stays `ghost size="icon"` with delete carrying `text-destructive` at rest (the passkeys pattern: a colour the pointer must reveal is not a code).
- **`outline` means one thing only**: a true secondary (cancel, close, filter preset, error retry), the Tools excepted: their Cancel is `ToolForm`'s (ADR-369 amendment 2026-11-06). Status and trait badges take their variant from `lib/status-tone.ts` (`lifecycleTone`, `skillTraitTone`…), never from per-screen class maps.
- **A list row exposes its actions ONE way** (ADR-208): row actions go through `RowActions` (`ui/row-actions.tsx`): always-visible ghost icons from `sm` up (delete red at rest), a named « ⋮ » `DropdownMenu` below; never `opacity-0 group-hover` (keyboard focus lands on invisible controls; measured 2026-08-05), never a tap-anywhere card handler, never a per-screen mobile action Dialog.
- **A list section's header bar goes through `SectionToolbar`** (`settings/SectionToolbar.tsx`, ADR-208): a labelled primary CTA at every size, secondary actions folded into a « ⋯ » menu on phones (never `hidden lg:flex`, which amputates the feature) unless `pinned: true` keeps them inline at every size (owner arbitration 2026-08-05: Export is pinned on the memory, interests and journals bars, folded it read as absent; the « ⋯ » only renders when something foldable remains); destructive is visible everywhere at the same geometry.
- **Metadata the reader consults (not scans) folds behind `Disclosure`** (`ui/disclosure.tsx`); min/max-per-day and hour-window controls come from `FrequencyControls` (`settings/FrequencyControls.tsx`).
- **The collapsible block is `Disclosure` (`ui/disclosure.tsx`), not a settings component.** It lived in `components/settings/` while settings were its only caller, and by 2026-09-06 three other domains imported it: a generic primitive owned by whoever mounted it first, which is exactly what `components/recurrence/__tests__/genericity-boundary.guard.test.ts` refuses.
- **When a fold hides a field (`ui/disclosure.tsx`), it opens itself on a non-default value**: a schedule already saying « every third week » that renders as a plain weekly rule reads as data lost, and the field that CARRIES the answer never folds at all (a single occurrence's anchor IS its date, caught by an existing test, not by review).
- **The label-to-control gap is `space-y-3` (12px), and the `Label` primitive is `block`** (`ui/label.tsx`): one value, everywhere (owner arbitration 2026-08-05, decided on real screenshots of the three candidates). The `block` half is load-bearing: a `<label>` is inline by browser default, and **vertical margins are computed but never rendered on inline elements** (measured in-browser 2026-08-05: every `space-y-*` under a `Label` produced a ~3px gap whatever its value, so three successive recalibrations were invisible and the owner's « nothing changed » reports were literally accurate).
- **Where the gap lives**: guarded by `ui/__tests__/label.test.tsx`; when a gap change has no visible effect, check the element's `display` before doubting the delivery chain. `FieldFrame` carries the gap for the `label=` path; hand-written `<Label>` + control stacks wrap in `space-y-3` (or `grid gap-3`), and a bare `<label>` above a control takes `mb-3`. Lowercase `<label>` counts: the first sweep missed 19 of them in the admin pricing modals by matching `<Label` only.
- **A row is not a form**: one deliberate exception to the gap, same logic as ADR-207 altitudes, is the in-row micro-editor (`commitments/CommitmentEditor.tsx`, 11px captions on compact inputs), which keeps its dense `gap-1`. Do not reintroduce per-screen variants.
- **A flex row measures a field's WRAPPER, not the field**: every `Input` wraps itself in `FieldFrame` (`ui/field.tsx`), which is `w-full`; inside `flex items-center`, that wrapper claims every spare pixel and throws what follows (a unit, a suffix, a second control) against the right edge. Measured in the browser 2026-09-06: `week(s)` sat 330 px from an 80 px field whose `w-20` looked correct in the source.
- **Bound the WRAPPER, not the input** (`ui/field.tsx`): `<div className="w-24 shrink-0">` around the `Input`, `w-full` on the input itself; a width on the input alone cannot fix it, and the class that looks wrong is not the one that is.
- **A form of the Tools opens and ends through `components/workbench/ToolForm.tsx`** and a list is `NativeSelect` (guard `toolForm.guard.test.ts`, ADR-369 amendment 2026-11-06).
- **A page stands on the rail** (owner rules 2026-11-04 and 2026-11-26, ADR-177 amendment): every ceiling is a `--container-*` token of `styles/globals.css` (`max-w-page`, `max-w-chat-composer`, `max-w-reading`), never a literal width. Pages and header take `PAGE_FRAME_RAIL` (`lib/dashboard-nav.ts`), only the world and the Tools leave it, and a chat ceiling carries `lg:` so that a tablet keeps its own. A frame's gutter grows with the window (`gutter-page`, `gutter-chat`), never by a breakpoint step (`e2e/smoke/desktop-widths.spec.ts`).
- **The header's destinations answer a mouse as a dock does** (owner request 2026-11-26): the row shows from the `dock` breakpoint (66.5rem, where its widest form fits with the wave's room; the logo's menu below); `lib/dock/` computes the wave and `components/dashboard/useHeaderDock.ts` alone writes the tiles' and glyphs' transforms.
- **The dock's link never moves** (`components/dashboard/useHeaderDock.ts`): what is under the pointer is what a click reaches; nothing transitions a transform, no `will-change` (the large glyph would be rastered blurred), and the row draws the pointed icon's title, so a destination carries no `title` (oracles `DashboardHeaderNav.dock.test.tsx`, `e2e/smoke/dashboard-header-dock.spec.ts`). The controls on the right keep their tooltips.

### Web surfaces

Applies to `apps/web/src/lib/landing/**`, `apps/web/src/components/{landing,shortcuts}/**`, `apps/web/src/lib/{page-freshness,settings-sections}.ts`, `apps/web/src/hooks/useFloatingDrag.ts`, `apps/web/src/lib/{public-page-metadata,public-pages,site-origin}.ts`, `apps/web/src/app/{sitemap,robots}.ts`, `apps/web/src/app/*/page.tsx`, `apps/web/src/app/*/{changelog,demo,faq}/**`, `apps/web/src/app/*/*/{login,register}/page.tsx`, `apps/web/scripts/build-article-images.mjs`. Source: `.claude/rules/areas/web.md`.

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **Landing media** (ADR-330): blog illustrations are pre-generated (`scripts/build-article-images.mjs`), never the image optimizer; the video with sound is the OPERATOR's (`LANDING_MEDIA_BASE_URL`), ONE `<video>` element for the visit (`LandingVideoHost`, `lib/landing/player-routes.ts`); a chapter's muted film is a repository file (`lib/landing/companion-film.ts`, amendment 2026-12-19). A value written at every frame goes on the element that reads it (`BEATING`, `lib/landing/beat-sync.ts`), never on the document: inherited, it restyled the whole page, ten pictures a second.
- **A page and its server** (ADR-411, `docs/runbooks/alerts/WebAnswerRefused.md`): every production build is stamped (`NEXT_PUBLIC_BUILD_STAMP`, `GET /api/build-stamp`), so a page opened before a deployment says so, offers the reload and is not counted (`lib/page-freshness.ts`); the channel's notices are `ChannelNotice`; a display-page decoder reads `display_fields`, never the raw row.
- **Settings dock** (ADR-277): WHAT is pinned is the ACCOUNT's (`users.settings_shortcuts`, the list riding the profile), WHERE the dock sits the DEVICE's (`lia_shortcuts_dock_prefs`); the backend keeps the tokens' SHAPE, the vocabulary is `SettingsSectionToken` (`lib/settings-sections.ts`); ONE floating mechanic, `useFloatingDrag` (`hooks/useFloatingDrag.ts`).
- **A public page names addresses that answer** (ADR-230 amendment 2026-11-14): its head comes from `publicPageMetadata` (`lib/public-page-metadata.ts`: canonical, six alternates plus `x-default`, share card), a prefixed home is `/{lng}` and never `/{lng}/` (that form answers 308), the sitemap announces every language version with the day the page changed, structured data describes only what the page shows, and a route of `NON_INDEXED_SEGMENTS` says `noindex` on the wire (`public-pages.test.ts`, `site-origin.test.ts`).

### Workboard

Applies to `apps/api/src/domains/workboard/**`, `apps/api/src/domains/agents/nodes/draft_preapproval.py`, `apps/api/src/infrastructure/scheduler/workboard_*.py`, `apps/web/src/components/workboard/**`. Source: `.claude/rules/areas/workboard.md`.

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **Workboard** (ADR-276, `docs/technical/WORKBOARD.md`): ONE row per ticket (`workboard/models.py`) shared by owner and holder; a NULL assignee means « the owner holds it » and the FK is `SET NULL`, the account purge releasing explicitly (`build_workboard_release`); cross-account delegation is refused from both sides; the execution mode is a column of the ROW, read at the next run; a ticket's spend is the ACCOUNT's (`total_*` adds `last_run_*` in the settle's transaction).
- **Ticket runs and questions** (ADR-276): a run ASKS instead of refusing: the ticket carries the draft in « à confirmer », the owner's last note classifies the answer without a model, the replay runs in the graph under a digest lock (`nodes/draft_preapproval.py`). The pending-question probe reads the Redis record the chat routes on, never the checkpoint. A question goes to the HOLDER alone, under the holder's flag; `assigned` is the one event no flag filters.
- **Workboard UI** (ADR-276): every list is `workboard/GlyphSelect`; below `lg` nothing drags; the priority is the card's EDGE, never a badge; `GET /workboard/summary` figures are aggregates over the WHOLE set, counts over what the account SEES, sums over what it OWNS.
- **Workboard categories** (ADR-276 amendment 2026-11-11): a category is the ticket OWNER's lane (`category_id`, `SET NULL`), drawn from `BoardPage.lanes`, never a colour; who sees one, and whose name may be read, has ONE spelling (`workboard/category_repository.on_board_of`); every category write takes the account fence; the assistant reads, filters and files by NAME and administers none.
- **Workboard order and contract** (ADR-276): an order is written WITH the ticket (`after`), by its owner; a contract is judged on the TICKET's record, decided by `workboard/contract.decide`.

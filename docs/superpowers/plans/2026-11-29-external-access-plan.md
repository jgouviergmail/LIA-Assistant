# External access, Part 1 (personal plain-text REST API for Siri, ESP32 and servers) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Version**: 4 (2026-12-11). It replaces the v2 (`git show 09a9421e6:docs/superpowers/plans/2026-11-29-external-access-plan.md`); v3 was never committed. The MCP server and OAuth belong to Part 2, which gets its own plan once this one ships.

**Goal:** Let a person's iPhone (Siri and Shortcuts), Android automation apps, ESP32 boards and website back ends talk to LIA with a personal key. Each request runs as their own chat message in the discussion it names. Text goes in and plain text comes out. A `full` key lets dispensable acts run without asking.

**Architecture:**
- One transport-agnostic core, `ExternalTurnService` (`domains/external_access/`), served now by a key-authenticated plain-text REST router and later by the MCP adapter.
- Turns run through `stream_instruction`, in a supervised task with a bounded wait.
- A request's status is derived from recorded facts, never from a copy.
- The `full` level is one more source of approval at chantier VII's door (`authority/standing.standing_approval`), bounded by the act registry.

**Tech Stack:** Python 3.14, FastAPI 0.163, SQLAlchemy 2 async, Alembic, Redis, Next.js 16, React 19, react-i18next, zod, vitest, Playwright.

**Spec:** [`docs/superpowers/specs/2026-11-29-external-access-design.md`](../specs/2026-11-29-external-access-design.md), Part 1. Read it first; every §n below refers to it. The analysis (French: measurements, decisions, risks) is [`2026-11-29-external-access-analysis.md`](2026-11-29-external-access-analysis.md).

## Global Constraints

- **No git action of any kind.** Every task ends with a checkpoint, and the owner stages and commits.
  - The tree is shared with other sessions: touch only the files a task names.
  - Run one heavy suite at a time, and tell the « veille » session before a long one.
- **Python**:
  - mypy strict, Black 100, Ruff (E, W, F, I, B, C4, UP, ASYNC2), Google docstrings;
  - logging through `structlog.get_logger(__name__)` only;
  - errors through centralized raisers (`core/exceptions_domains.py`).
- **Sizes and complexity**:
  - no new module above 600 logical SLOC, and no function of cyclomatic complexity ≥ 15;
  - `apps/api/src/domains/agents/nodes/response_node.py` (2153/2153) and `apps/api/src/domains/agents/api/service.py` (856/874) are **not** edited;
  - `apps/api/src/core/exceptions.py` (835/839) gains at most 2 logical lines;
  - after each task that touches a file listed in `apps/api/tests/unit/file_size_baseline.json`, measure with `scripts/audit/measure_sloc.py` (run by `apps/api/.venv/Scripts/python.exe`).
- **Nothing held across a wait** (ADR-304).
- **Numbers**: every number comes from settings, with the spec §10 defaults verbatim; tests read `settings` (a defaults test asserts the constant).
- **Vocabulary, verbatim from the spec**:
  - levels `read`, `standard` (default), `full`; key prefix `lak_`;
  - REST prefix `/api/v1/assistant`; settings prefix `/api/v1/external-access`;
  - query parameters `discussion`, `create`, `wait`, `mode`, `lat`, `lon`, `accuracy`;
  - headers `X-LIA-Status`, `X-LIA-Request`, `X-LIA-Error`;
  - statuses `answered`, `question`, `running`, `busy`, `question_pending`, `failed`, `refused`, `unknown`, and `error` for a pre-turn refusal.
- **Plain text both ways (D9)**:
  - the request body is the message;
  - every response of `/api/v1/assistant/*` is `text/plain; charset=utf-8`;
  - nothing of `/api/v1/assistant/*` returns markdown, HTML or JSON.
- **Interface and data**:
  - user-visible strings in six languages (en, fr, de, es, it, zh; backend `zh-CN`) through `APIMessages`;
  - logs carry ids, codes, counts and durations only (ADR-317);
  - new env vars go into the five templates and the four live env files, edited by script: names and states only, never a value printed. The capability is **off** on the demonstrator.
- **Frontend**: `apps/web/CLAUDE.md` rules (`decode`, refresh in place, `aria-disabled`, `RowActions`, `OptionCard`, `FormSection`, 16 px fields, translated names). vitest runs from PowerShell.
- **Integration tests** run on the host with testcontainers (`-m integration --no-cov`), never inside `lia-api-dev`.

## Review Focus

1. **A device posts while a confirmation waits in that discussion.** Expected: 409 `question_pending`, with the question and the app's link in the body; nothing runs; nothing is confirmed. Pinned in Task 4.4 (`test_confirmation_pending_is_never_answered_from_a_device`).
2. **A device posts while a clarification or a choice waits** (« Quel Paul ? »). Expected: the message answers it, exactly as a typed message does in the chat. Pinned in Task 4.4 (`test_next_message_answers_a_clarification`).
3. **A Shortcut sends its default JSON body, or forgets `Content-Type`.** Expected: JSON and forms get 415, with a body saying to send the message as plain text. A missing type is read as text. Pinned in Task 5.1 (`test_json_body_is_415_and_says_why`, `test_missing_content_type_is_text`).
4. **A Shortcut re-sends after a network drop, or the worker dies between the idempotency claim and the handle.** Expected: one turn; the retry observes it. After a refusal or a crash, the key is free again. Pinned in Task 4.1 (`test_claim_released_after_refusal`, `test_dead_claim_expires_with_its_lease`) and Task 4.4 (`test_submit_replays_idempotent_request`).
5. **A `full` key asks for a deletion, or acts while the operator's switch is off.** Expected: the card waits in the app as at Standard; only acts the registry declares dispensable run without asking, each filed under the key. Pinned in Task 8.1 (`test_full_key_never_dispenses_a_deletion`, `test_full_key_asks_when_operator_switch_off`, `test_full_key_dispenses_mail_and_files_it_under_the_key`).

---

## Lot 0 — Measurements (done) and the S5 budget

Production measurements were taken on 2026-12-11, read-only, over 30 days of aggregates (analysis §1.3):
- pipeline p50 22.6 s; ReAct p50 37.2 s, with 42.4 % above 45 s;
- a chat turn costs 0.023 € at the median and 0.071 € on average;
- busiest-account occupancy 1.75 %;
- 53 of 628 executions closed without a declared end.

### Task 0.1: Budget the S5 measurement before Lot 9

- [ ] **Step 1:** On dev, read `prompt_tokens` and `completion_tokens` of a recent pipeline turn of the proof account (`six-needs.proof@proof-lia.dev`, id starting `d7db1a08`) in `token_usage_logs`.
- [ ] **Step 2:** Compute 20 requests × 4 variants (`cards` stripped; `markdown`; `markdown` with the section before `user_query`; `markdown` with it after) × the measured cost per turn. Record the figure under « Lot 0 findings ».
- [ ] **Step 3:** The owner approved the measurements on 2026-12-11. If the figure exceeds 8 €, ask the owner again before Lot 9. Checkpoint — no git action.

---

## Lot 1 — Foundations

### Task 1.1: Settings, constants, capability and environment files

**Files:**
- Create: `apps/api/src/core/config/external_access.py`.
- Modify:
  - `apps/api/src/core/config/__init__.py` (the `Settings` MRO);
  - `apps/api/src/core/constants.py`:
    - the spec §10 defaults as `EXTERNAL_ACCESS_*_DEFAULT`;
    - `EXTERNAL_ACCESS_KEY_PREFIX = "lak_"`;
    - `REDIS_KEY_EXTERNAL_ACCESS_RATE`, `_IDEM`, `_STAMP`;
  - `apps/api/src/infrastructure/cache/key_families.py` (three `USER_RUNTIME` families);
  - `apps/api/src/domains/feature_switches/registry.py` (`PlatformCapability.EXTERNAL_ACCESS`, `family="reach"`, `route_enforced=True`, `service_enforced=True`);
  - `apps/api/src/domains/system_settings/models.py` (`CAPABILITY_EXTERNAL_ACCESS_ENABLED`);
  - `apps/api/src/domains/capabilities/service.py` (the node `external_access`);
  - the six `apps/web/locales/*/translation.json` (`capabilities.items.external_access`, `capabilities.nodes.external_access.*`);
  - `apps/web/src/lib/capability-sections.ts` (`external_access: 'external-access'`);
  - `.env.example`, `.env.prod.example`, `.env.min.prod.example` (only if it carries capability flags), `.env.demo-instance.example`, `.env.demo-instance.prod.example`, and the four live env files.
- Test: `apps/api/tests/unit/core/config/test_external_access_settings.py`; the guards `test_capability_coverage_guard.py`, `test_redis_key_family_guard.py`, `test_env_template_parity_guard.py`, `test_demo_instance_exposed_routes.py`.

**Interfaces:**
- Produces: `settings.external_access_enabled`, every `external_access_*` number of spec §10, and `PlatformCapability.EXTERNAL_ACCESS`.

- [ ] **Step 1: Write the failing tests**

```python
def test_defaults_match_spec() -> None:
    s = ExternalAccessSettings()
    assert s.external_access_enabled is False
    assert s.external_access_default_wait_seconds == EXTERNAL_ACCESS_DEFAULT_WAIT_SECONDS_DEFAULT == 25
    assert s.external_access_max_wait_seconds == EXTERNAL_ACCESS_MAX_WAIT_SECONDS_DEFAULT == 90
    assert s.external_access_requests_per_day_per_key == 100

def test_max_wait_above_edge_bound_is_refused() -> None:
    with pytest.raises(ValidationError):
        ExternalAccessSettings(external_access_max_wait_seconds=91)

def test_default_wait_above_max_is_refused() -> None:
    with pytest.raises(ValidationError):
        ExternalAccessSettings(external_access_default_wait_seconds=60, external_access_max_wait_seconds=30)
```

- [ ] **Step 2: Run** `cd apps/api && .venv/Scripts/pytest tests/unit/core/config/test_external_access_settings.py -v`. Expected: FAIL, `ImportError`.
- [ ] **Step 3: Implement** `ExternalAccessSettings`:
  - every field is `Field(default=<constant>, ge=, le=, description=)`;
  - a `model_validator(mode="after")` refuses a default wait above the maximum.

  Then add the capability spec, the node, the families and the locale keys (six languages). Edit the env files by script. The demonstrator's line reads `# off — differs from default: a public demonstrator never opens a personal-key door`.
- [ ] **Step 4: Run** the test and the four guards. Expected: PASS; `test_demo_instance_exposed_routes.py` is unchanged.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 1.2: Data model, migration, data map and export

**Files:**
- Create:
  - `apps/api/src/domains/external_access/__init__.py` and `models.py`;
  - the migration, through `task db:migrate:create -- "external access keys"`.
- Modify:
  - `apps/api/src/infrastructure/database/registry.py`;
  - `apps/api/src/domains/users/models.py` (`external_access_preferences`, `JSONB(none_as_null=True)`);
  - `apps/api/src/domains/users/user_column_map.py` (`_SCRUBBED_PREFERENCE`);
  - `apps/api/src/domains/users/user_data_map.py` (grants `_PURGED_FULL`; tokens `USER_PURGED` + `EXCLUDED` with a reason; 15 lines of room, so measure);
  - `apps/api/src/domains/account_export/builder.py` (`_DECRYPTED_COLUMNS["external_access_grants"] = frozenset({"label_encrypted"})`);
  - `apps/api/src/domains/conversations/execution_models.py` (index `ix_conversation_executions_user_run`).
- Test: `apps/api/tests/integration/domains/external_access/test_models_db.py`; `apps/api/tests/unit/domains/users/test_user_data_map_guard.py`; `task db:migrate:replay-check`.

**Interfaces:**
- Produces: `ExternalAccessGrant` and `ExternalAccessToken`, with the columns exactly as spec §4.2.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.integration
async def test_deleting_user_cascades_grants_and_tokens(db_session, user_factory) -> None:
    user = await user_factory()
    grant = ExternalAccessGrant(user_id=user.id, kind="personal_key", label_encrypted=encrypt_data("iPhone"),
                                access_level="standard")
    db_session.add(grant); await db_session.flush()
    db_session.add(ExternalAccessToken(grant_id=grant.id, user_id=user.id, kind="personal",
                                       token_hash="a" * 64, token_prefix="lak_abcdefgh"))
    await db_session.flush()
    await db_session.delete(user); await db_session.flush()
    assert (await db_session.scalar(select(func.count()).select_from(ExternalAccessToken))) == 0

@pytest.mark.integration
async def test_token_hash_is_unique(db_session, grant_factory) -> None: ...  # a second insert with the same hash raises IntegrityError
```

- [ ] **Step 2: Run** `cd apps/api && .venv/Scripts/pytest tests/integration/domains/external_access/test_models_db.py -v -m integration --no-cov`. Expected: FAIL.
- [ ] **Step 3: Implement** the models (`UUIDMixin`, `TimestampMixin`, `ondelete="CASCADE"`, `DateTime(timezone=True)`), the migration (`upgrade` and `downgrade`, one head), and the data-map entries.
- [ ] **Step 4: Run** the tests, the data-map guard and `task db:migrate:replay-check`. Expected: PASS, and `alembic heads` prints one head.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 1.3: Shared token primitives, vocabulary and the key service

**Files:**
- Create:
  - `apps/api/src/core/security/bearer_tokens.py`;
  - `apps/api/src/domains/external_access/vocabulary.py`, `principal.py`, `repository.py`, `keys.py`.
- Modify: `apps/api/src/domains/ingestion/token_auth.py`, which re-exports the two primitives (no second body).
- Test:
  - `apps/api/tests/unit/core/security/test_bearer_tokens.py`;
  - `apps/api/tests/unit/domains/external_access/test_vocabulary.py`;
  - `apps/api/tests/integration/domains/external_access/test_keys_db.py`;
  - the existing ingestion token tests, unchanged.

**Interfaces:**
- Produces:
  - `extract_token(authorization: str | None, *, prefix: str) -> str | None` and `hash_token(raw_token: str) -> str`;
  - `AccessLevel`, `CredentialKind`, `level_allows_acts(level) -> bool`, `level_dispenses(level) -> bool`;
  - `@dataclass(frozen=True) ExternalPrincipal(user_id: UUID, grant_id: UUID, kind: CredentialKind, level: AccessLevel, language: str, timezone: str)`;
  - `async issue_key(db, owner_id: UUID, *, label: str, level: AccessLevel) -> IssuedKey`;
  - `async change_level(db, owner_id: UUID, key_id: UUID, level: AccessLevel) -> KeyView`;
  - `async rotate_key(db, owner_id: UUID, key_id: UUID) -> IssuedKey` and `async revoke_key(db, owner_id: UUID, key_id: UUID) -> None`;
  - `async list_keys(db, owner_id: UUID) -> list[KeyView]`;
  - `IssuedKey(key: KeyView, secret: str)`; `KeyView` (id, label, prefix, level, created_at, last_used_at; never the hash).

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("header,expected", [(None, None), ("", None), ("Basic x", None),
    ("Bearer lak_abc", "lak_abc"), ("bearer   lak_abc  ", "lak_abc"), ("lak_abc", "lak_abc"), ("Bearer hm_abc", None)])
def test_extract_token_with_prefix(header, expected) -> None:
    assert extract_token(header, prefix="lak_") == expected

def test_ingestion_reexports_one_implementation() -> None:
    from src.domains.ingestion import token_auth
    assert token_auth.hash_token is hash_token and token_auth.extract_token is extract_token

def test_level_meanings() -> None:
    assert not level_allows_acts(AccessLevel.READ) and level_allows_acts(AccessLevel.STANDARD)
    assert level_dispenses(AccessLevel.FULL) and not level_dispenses(AccessLevel.STANDARD)

@pytest.mark.integration
async def test_issue_shows_secret_once_and_stores_hash_only(db_session, user) -> None:
    issued = await issue_key(db_session, user.id, label="iPhone", level=AccessLevel.STANDARD)
    assert issued.secret.startswith("lak_") and len(issued.secret) >= 47
    row = await db_session.scalar(select(ExternalAccessToken))
    assert row.token_hash == hash_token(issued.secret) and issued.secret not in row.token_prefix + row.token_hash

@pytest.mark.integration
async def test_issue_refuses_above_max_keys(db_session, user) -> None:
    for i in range(settings.external_access_max_keys_per_user):
        await issue_key(db_session, user.id, label=f"k{i}", level=AccessLevel.READ)
    with pytest.raises(ResourceConflictError):
        await issue_key(db_session, user.id, label="extra", level=AccessLevel.READ)

@pytest.mark.integration
async def test_rotate_revokes_previous_token(db_session, user) -> None: ...  # old token revoked; new secret valid; same grant; reason "rotated"
@pytest.mark.integration
async def test_revoke_revokes_every_token_of_the_key(db_session, user) -> None: ...  # reason "owner"
@pytest.mark.integration
async def test_change_level_keeps_the_secret(db_session, user) -> None: ...  # same token row, new access_level
```

- [ ] **Step 2: Run** the tests. Expected: FAIL.
- [ ] **Step 3: Implement**:
  - issue, change level, rotate and revoke lock the owner with `ingestion/authority.lock_active_owner` and commit once;
  - labels go through `encrypt_data`. A label is validated (1 to 128 characters, no NUL) through `raise_invalid_input`;
  - the secret is `EXTERNAL_ACCESS_KEY_PREFIX + secrets.token_urlsafe(32)`, and `token_prefix = secret[:12]`.
- [ ] **Step 4: Run** the tests and `tests/unit/domains/ingestion/`. Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 1.4: The person's switch and the settings routes

**Files:**
- Create: `apps/api/src/domains/external_access/preferences.py`, `schemas.py`, `settings_router.py`.
- Modify: `apps/api/src/api/v1/routes.py`, which mounts the router under `if getattr(settings, "external_access_enabled", False)`.
- Test: `apps/api/tests/integration/domains/external_access/test_settings_router.py`.

**Interfaces:**
- Consumes: Task 1.3.
- Produces:
  - `ExternalAccessPreferences(enabled: StrictBool = False)` and `from_stored(value: object)` (fails closed);
  - `async set_external_access_enabled(db, owner_id: UUID, enabled: bool) -> ExternalAccessPreferences`;
  - `rest_resource_url() -> str`, which is `settings.api_url.rstrip("/") + "/api/v1/assistant"`;
  - the routes of spec §9.3, with `ExternalAccessView{enabled, capability_open, dispensing_open, rest_url, keys}`, `KeyCreateRequest{label, level}`, `KeyLevelRequest{level}`, `IssuedKeyView` and `PreferencesUpdateRequest{enabled}`.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.integration
async def test_create_key_requires_step_up(client_with_session) -> None:
    r = await client_with_session.post("/api/v1/external-access/keys", json={"label": "iPhone", "level": "standard"})
    assert r.status_code == 403 and r.json()["detail"]["error"] == "step_up_required"

def test_unreadable_preferences_read_as_disabled() -> None:
    assert ExternalAccessPreferences.from_stored({"enabled": "yes"}).enabled is False
    assert ExternalAccessPreferences.from_stored(None).enabled is False

@pytest.mark.integration
async def test_view_gives_the_server_address_and_dispensing_state(client_with_session) -> None:
    body = (await client_with_session.get("/api/v1/external-access")).json()
    assert body["rest_url"] == rest_resource_url() and body["dispensing_open"] is settings.act_authorizations_enabled

@pytest.mark.integration
async def test_raising_to_full_requires_step_up(client_with_session, standard_key) -> None: ...
@pytest.mark.integration
async def test_switch_off_keeps_keys(client_with_step_up) -> None: ...  # ADR-280
@pytest.mark.integration
async def test_capability_closed_lists_and_revokes_but_refuses_creation(client_with_step_up, capability_closed) -> None: ...
@pytest.mark.integration
async def test_revoke_other_users_key_hides_existence(client_with_session, other_key) -> None: ...  # 404
```

- [ ] **Step 2: Run** the tests. Expected: FAIL.
- [ ] **Step 3: Implement**, following `sms/management_commands.set_sms_preference`:
  - write a **new** dict, never a mutation in place;
  - check the capability with `require_capability_fresh` on creation and level change;
  - check ownership with `check_resource_ownership(..., hide_existence=True)`;
  - rate-limit through `create_user_rate_limiter("external_access", RATE_LIMIT_PER_MINUTE_DEFAULT)`;
  - send `Cache-Control: no-store` on every answer.
- [ ] **Step 4: Run** the tests. Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

---

## Lot 2 — The entry door

### Task 2.1: Key authentication and the last-used stamp

**Files:**
- Create: `apps/api/src/domains/external_access/authentication.py`.
- Modify:
  - `apps/api/src/core/exceptions.py`: `raise_bearer_auth_failed(detail, *, realm: str | None = None, **context)`, in at most 2 logical lines;
  - `apps/api/src/core/exceptions_domains.py`: `raise_external_access_disabled()` and `raise_external_capability_closed()` (403).
- Test: `apps/api/tests/integration/domains/external_access/test_authentication_db.py`.

**Interfaces:**
- Produces: `async authenticate_key(authorization: str | None) -> ExternalPrincipal` and `async stamp_last_used(grant_id: UUID) -> None` (best effort).

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.integration
async def test_revoked_key_refused_on_next_call(issued_key, db_session) -> None:
    await revoke_key(db_session, issued_key.key.user_id, issued_key.key.id)
    with pytest.raises(AuthenticationError) as e:
        await authenticate_key(f"Bearer {issued_key.secret}")
    assert e.value.headers["WWW-Authenticate"] == 'Bearer realm="LIA"'

@pytest.mark.integration
async def test_switch_off_answers_403_disabled(issued_key, user_switch_off) -> None: ...  # detail.error == "external_access_disabled"
@pytest.mark.integration
async def test_inactive_user_refused(issued_key, user_deactivated) -> None: ...
@pytest.mark.integration
async def test_principal_carries_level_and_language(issued_key) -> None: ...
@pytest.mark.integration
async def test_stamp_never_fails_the_request(monkeypatch, issued_key) -> None: ...
@pytest.mark.integration
async def test_no_session_held_after_authentication(pg_activity, issued_key) -> None: ...
```

- [ ] **Step 2: Run** the tests. Expected: FAIL.
- [ ] **Step 3: Implement**:
  - one `get_db_context()` read joins token, grant, user and preferences, and is closed before returning;
  - the stamp runs through `safe_fire_and_forget`, at most once a minute per key (`SET NX EX 60` in `external_access:stamp`);
  - measure `core/exceptions.py` afterwards (≤ 839).
- [ ] **Step 4: Run** the tests. Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 2.2: Admission — rate buckets and ceilings

**Files:**
- Create: `apps/api/src/domains/external_access/admission.py`.
- Modify: `apps/api/src/core/exceptions_domains.py` (`raise_admission_unavailable()`: 503 with `Retry-After: 60`).
- Test: `apps/api/tests/integration/domains/external_access/test_admission.py`.

**Interfaces:**
- Produces: `async require_external_admission(principal: ExternalPrincipal) -> None`. It raises `RateLimitError` with `Retry-After`, the 503, or the ceiling refusal through `raise_for_blocked_verdict`.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.integration
async def test_key_minute_bucket(principal, redis_clean) -> None:
    for _ in range(settings.external_access_requests_per_minute_per_key):
        await require_external_admission(principal)
    with pytest.raises(RateLimitError):
        await require_external_admission(principal)

@pytest.mark.integration
async def test_redis_down_fails_closed(principal, broken_redis) -> None:
    with pytest.raises(ExternalServiceError) as e:
        await require_external_admission(principal)
    assert e.value.headers["Retry-After"] == "60"

@pytest.mark.integration
async def test_account_minute_bucket_spans_keys(two_principals_same_user, redis_clean) -> None: ...
@pytest.mark.integration
async def test_ceiling_refused_before_any_turn(principal, blocked_user) -> None: ...
```

- [ ] **Step 2: Run** the tests. Expected: FAIL.
- [ ] **Step 3: Implement** with `get_rate_limiter().acquire(key, limit, window, fail_open=False)` on `external_access:rate:key:{grant}:m`, `…:key:{grant}:d` and `…:user:{user}:m`. Then call `UsageLimitService.check_user_allowed`.
- [ ] **Step 4: Run** the tests. Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 2.3: Discussion resolution

**Files:**
- Create: `apps/api/src/domains/external_access/discussions.py`.
- Modify:
  - `apps/api/src/domains/conversations/catalogue_repository.py` (`list_titled_secondaries(owner_id) -> list[tuple[UUID, str, int]]`);
  - `apps/api/src/core/exceptions_domains.py`: `raise_discussion_not_found()`, `raise_discussion_ambiguous(titles)` (409), `raise_discussion_changed()` (409).
- Test:
  - `apps/api/tests/unit/domains/external_access/test_discussion_names.py`;
  - `apps/api/tests/integration/domains/external_access/test_discussions_db.py`.

**Interfaces:**
- Produces:
  - `normalize_discussion_title(text: str) -> str`;
  - `async resolve_discussion(owner_id: UUID, reference: str | None, *, create_if_missing: bool, language: str, request_id: UUID) -> ResolvedDiscussion`;
  - `ResolvedDiscussion(ref: ConversationRef, view: DiscussionView)`, where `DiscussionView(id, kind, title)` moves to `views.py` in Task 4.2.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("a,b", [("Maison", "maison"), ("  Maison   bleue ", "maison bleue"), ("ＭＡＩＳＯＮ", "maison")])
def test_titles_normalize_equal(a, b) -> None:
    assert normalize_discussion_title(a) == normalize_discussion_title(b)

def test_accents_are_kept_distinct() -> None:
    assert normalize_discussion_title("Été") != normalize_discussion_title("Ete")

@pytest.mark.integration
async def test_two_annexes_with_one_title_are_ambiguous(user, two_annexes_titled_maison) -> None:
    with pytest.raises(ResourceConflictError) as e:
        await resolve_discussion(user.id, "MAISON", create_if_missing=False, language="fr", request_id=uuid4())
    assert len(e.value.detail["titles"]) == 2

@pytest.mark.integration
async def test_empty_reference_is_main(user) -> None: ...
@pytest.mark.integration
async def test_uuid_of_other_owner_is_404(user, other_discussion) -> None: ...
@pytest.mark.integration
async def test_untitled_annex_is_reachable_by_id_only(user, untitled_annex) -> None: ...
@pytest.mark.integration
async def test_create_if_missing_is_idempotent_on_request_id(user) -> None: ...
@pytest.mark.integration
async def test_create_refused_when_secondary_disabled(user, monkeypatch) -> None: ...
```

- [ ] **Step 2: Run** the tests. Expected: FAIL.
- [ ] **Step 3: Implement**: normalize with `unicodedata.normalize("NFKC")`, `casefold()` and `" ".join(text.split())`; compare in Python; create through `ConversationCatalogueService.create_secondary(ConversationCreateRequest(request_id=…, title=…))`.
- [ ] **Step 4: Run** the tests. Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

---

## Lot 3 — Shared seams (characterize first)

### Task 3.1: The answer surface replaces `plain_surface_ctx`

**Files:**
- Modify:
  - `apps/api/src/domains/agents/api/run_origin.py`: `AnswerSurface`, `answer_surface_ctx`, `answer_surface()`, `renders_markup()`; the old name is removed;
  - `apps/api/src/domains/agents/drafts/card_html.py`, `apps/api/src/domains/agents/api/turn_preparation.py`;
  - `apps/api/src/domains/agents/api/channel_gateway.py` (sets `AnswerSurface.TELEGRAM`).
- Test: `apps/api/tests/unit/domains/agents/api/test_run_origin.py` (extended); the existing Telegram suites as characterization.

**Interfaces:**
- Produces: `AnswerSurface(StrEnum)` (`TELEGRAM = "telegram"`, `EXTERNAL = "external"`) and `answer_surface_ctx: ContextVar[AnswerSurface | None]`.

- [ ] **Step 1: Run the characterization first**: `cd apps/api && .venv/Scripts/pytest tests/unit/domains/channels tests/unit/infrastructure/channels tests/unit/domains/agents/api -q`. Record the counts.
- [ ] **Step 2: Write the failing tests**

```python
def test_renders_markup_false_on_any_plain_surface() -> None:
    for surface in AnswerSurface:
        token = answer_surface_ctx.set(surface)
        try:
            assert renders_markup() is False and chat_cards_reach_the_person() is False
        finally:
            answer_surface_ctx.reset(token)

def test_no_module_reads_the_retired_boolean() -> None:  # AST over src/: no "plain_surface_ctx" name
    ...
```

- [ ] **Step 3: Run** the tests. Expected: the new ones FAIL.
- [ ] **Step 4: Implement** the replacement. Every reader goes through `renders_markup()`.
- [ ] **Step 5: Run** the new tests, then Step 1 again. Expected: PASS, with the same counts.
- [ ] **Step 6: Checkpoint** — no git action.

### Task 3.2: One plain-text door

**Files:**
- Create: `apps/api/src/domains/agents/display/answer_text.py`.
- Modify: `apps/api/src/infrastructure/channels/telegram/formatter.py`, which imports `answer_markdown` and `strip_html_cards` from the new module.
- Test: `apps/api/tests/unit/domains/agents/display/test_answer_text.py`, plus the existing formatter tests.

**Interfaces:**
- Produces: `answer_markdown(content: str) -> str`, `strip_html_cards(text: str) -> str` and `answer_plain_text(content: str) -> str`. The HTML door is imported lazily, as in `plain_text.py`.

- [ ] **Step 1: Write the failing tests**

```python
def test_cards_are_left_out_and_prose_kept() -> None:
    content = "Demain : **réunion** à 9 h.\n\n<div class=\"lia-response-wrapper\"><div>card</div></div>"
    assert answer_plain_text(content) == "Demain : réunion à 9 h."

def test_plain_text_has_no_markup_and_keeps_lines() -> None:
    text = answer_plain_text("# Titre\n\n- **A** [lien](https://x.y)\n- B")
    assert "#" not in text and "*" not in text and "](" not in text and "\n" in text

def test_formatter_reexports_one_implementation() -> None:
    from src.infrastructure.channels.telegram import formatter
    assert formatter.answer_markdown is answer_markdown
```

- [ ] **Step 2: Run** the tests. Expected: FAIL.
- [ ] **Step 3: Implement** by moving the code, keeping the same bodies; `answer_plain_text` composes `markdown_to_plain_text`.
- [ ] **Step 4: Run** the new tests and the formatter tests. Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 3.3: The pending-question policy

**Files:**
- Create: `apps/api/src/domains/agents/services/hitl/question_kinds.py`.
- Modify: the startup step that calls `assert_keyboard_completeness`, which also calls `assert_question_kinds_complete`.
- Test: `apps/api/tests/unit/domains/agents/services/hitl/test_question_kinds.py`.

**Interfaces:**
- Produces:
  - `CONFIRMATION_KINDS: frozenset[str]` (every `HitlInteractionType` except `clarification` and `entity_disambiguation`);
  - `pending_kind(pending: Mapping[str, Any]) -> str`, read from `action_requests[0]["type"]` as `out_of_turn_run._interrupt_of` reads it;
  - `answerable_by_next_message(pending: Mapping[str, Any]) -> bool`;
  - `assert_question_kinds_complete(kinds: Iterable[str]) -> None`.

- [ ] **Step 1: Write the failing tests**

```python
def test_every_interaction_type_is_classed() -> None:
    assert_question_kinds_complete(t.value for t in HitlInteractionType)

def test_clarification_and_choice_are_answered_by_the_next_message() -> None:
    assert answerable_by_next_message(pending(kind="clarification"))
    assert answerable_by_next_message(pending(kind="entity_disambiguation"))

def test_every_confirmation_waits_in_the_app() -> None:
    for kind in CONFIRMATION_KINDS:
        assert not answerable_by_next_message(pending(kind=kind))

def test_unknown_kind_waits_in_the_app() -> None:  # fails closed
    assert not answerable_by_next_message(pending(kind="something_new"))
```

- [ ] **Step 2: Run** the tests. Expected: FAIL.
- [ ] **Step 3: Implement** the table and the boot assert.
- [ ] **Step 4: Run** the tests. Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 3.4: Access context, provenance stamp and the read-only catalogue

**Files:**
- Create: `apps/api/src/domains/agents/api/access_scope.py`.
- Modify:
  - `apps/api/src/domains/agents/api/run_origin.py` (`with_origin_stamp` adds the access stamp);
  - `apps/api/src/domains/agents/services/turn_catalogue.py` (the **sixth** filter, documented in the module docstring);
  - `apps/api/tests/unit/domains/agents/api/test_archive_rows_are_stamped_guard.py` (extended).
- Test:
  - `apps/api/tests/unit/domains/agents/api/test_access_scope.py`;
  - `apps/api/tests/unit/domains/agents/services/test_turn_catalogue_read_only.py`.

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) ExternalAccessContext(grant_id: UUID, kind: str, level: str)`;
  - `external_access_ctx: ContextVar[ExternalAccessContext | None]` and `current_external_access() -> ExternalAccessContext | None`;
  - `is_offerable_read_only(manifest: ToolManifest) -> bool`, in `turn_catalogue.py`.

- [ ] **Step 1: Write the failing tests**

```python
def test_stamp_added_on_a_new_dict() -> None:
    token = external_access_ctx.set(ExternalAccessContext(uuid4(), "personal_key", "standard"))
    try:
        original = {"run_id": "r"}
        stamped = with_origin_stamp(original)
        assert stamped is not original and stamped["external_access"]["kind"] == "personal_key"
        assert "hidden" not in stamped
    finally:
        external_access_ctx.reset(token)

def test_read_level_offers_no_acting_and_no_third_party_tool(registry_snapshot) -> None:
    offered = [m for m in registry_snapshot if is_offerable_read_only(m)]
    assert offered and all(m.mutation_policy == "read" and not is_third_party_tool(m) for m in offered)
    assert all(m.name != "send_email_tool" for m in offered)

def test_standard_level_is_not_filtered(registry_snapshot) -> None: ...
```

- [ ] **Step 2: Run** the tests. Expected: FAIL.
- [ ] **Step 3: Implement**:
  - the filter runs last, and only when `current_external_access()` says `read`;
  - the stamp is `{**metadata, "external_access": {"grant_id": str(...), "kind": ...}}`.
- [ ] **Step 4: Run** these tests, the stamped-rows guard and `tests/unit/domains/agents/services/`. Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 3.5: `StreamRequest` carries position and cancellability; the stop is honoured

**Files:**
- Create: `apps/api/src/domains/agents/api/turn_stop.py` (`StopWatch` and `settle_stop`, moved from `channel_gateway.py`).
- Modify:
  - `apps/api/src/domains/agents/api/channel_gateway.py`, which imports them;
  - `apps/api/src/infrastructure/scheduler/out_of_turn_run.py` (84 lines of room):
    - new fields `browser_context` and `cancellable`;
    - `_drive_admitted` passes `cancellable` to `internal_turn` and arms the watch when true;
    - `_one_attempt` passes `browser_context`;
    - a stop the watch honours settles `FAILED` with `error_code=RUN_STOPPED_ERROR_CODE`, and the end is declared `INTERRUPTED`.
- Test:
  - `apps/api/tests/unit/infrastructure/scheduler/test_out_of_turn_run_fields.py`;
  - `apps/api/tests/unit/domains/agents/api/test_turn_stop.py`;
  - `task test:backend:agents`.

**Interfaces:**
- Produces:
  - `StreamRequest.browser_context: BrowserContext | None = None` and `StreamRequest.cancellable: bool = False`;
  - `StopWatch(redis, stream_id)` with `armed()` and `honoured() -> bool`;
  - `async settle_stop(redis, admission) -> None`.

- [ ] **Step 1: Write the failing tests**

```python
async def test_position_reaches_stream_chat_response(fake_agent_service) -> None:
    request = make_stream_request(browser_context=BrowserContext(geolocation=BrowserGeolocation(lat=1, lon=2)))
    await _one_attempt(request, attempt=1)
    assert fake_agent_service.last_call_kwargs["browser_context"].geolocation.lat == 1

async def test_cancellable_reaches_admission(fake_internal_turn) -> None: ...

async def test_stop_signal_settles_interrupted(fake_slow_attempt, redis_clean) -> None:
    task = asyncio.create_task(stream_instruction(make_stream_request(cancellable=True)))
    await request_cancel(redis_clean, fake_slow_attempt.stream_id)
    result = await task
    assert result.outcome is RunOutcome.FAILED and result.error_code == RUN_STOPPED_ERROR_CODE
    assert fake_slow_attempt.declared_end is RunEnd.INTERRUPTED

async def test_not_cancellable_arms_no_watch(fake_slow_attempt) -> None: ...  # routines, tickets and voice unchanged
```

- [ ] **Step 2: Run** the tests. Expected: FAIL.
- [ ] **Step 3: Implement** the pass-through and the watch.
- [ ] **Step 4: Run**, in this order:
  1. the new tests;
  2. `grep -rn "stream_chat_response\|channel_gateway\._" apps/api/tests/agents/`, then update the fakes;
  3. `task test:backend:agents` (skill `lia-agent-tool`);
  4. the routine, workboard and voice delegation suites.

  Expected: PASS. Measure `out_of_turn_run.py` (≤ 600).
- [ ] **Step 5: Checkpoint** — no git action.

---

## Lot 4 — The core

### Task 4.1: Handles and idempotency

**Files:**
- Create: `apps/api/src/domains/external_access/handles.py` and `idempotency.py`.
- Modify: `apps/api/src/core/exceptions_domains.py`: `raise_request_unknown()` (404), `raise_request_in_progress()` (409, `Retry-After: 2`), `raise_idempotency_key_reused()` (422).
- Test: `apps/api/tests/unit/domains/external_access/test_handles.py`; `apps/api/tests/integration/domains/external_access/test_idempotency.py`.

**Interfaces:**
- Produces:
  - `RequestHandle(user_id: UUID, grant_id: UUID, conversation_id: UUID, revision: int, run_id: str, issued_at: datetime)`;
  - `seal_handle(h: RequestHandle) -> str` and `open_handle(token: str, principal: ExternalPrincipal) -> RequestHandle`;
  - `payload_digest(command: SubmitCommand) -> str`;
  - `async claim(user_id: UUID, key: str, digest: str) -> Claim`, where `Claim(kind: ClaimKind, owner: str | None, handle: str | None)` and `ClaimKind` is `NEW`, `REPLAY`, `IN_PROGRESS` or `MISMATCH`;
  - `async bind(user_id: UUID, key: str, owner: str, handle: str) -> bool` and `async release(user_id: UUID, key: str, owner: str) -> None`.

- [ ] **Step 1: Write the failing tests**

```python
def test_handle_round_trip(principal) -> None:
    h = make_handle(principal)
    assert open_handle(seal_handle(h), principal) == h

def test_tampered_handle_is_unknown(principal) -> None: ...
def test_other_key_cannot_open(principal, other_principal) -> None: ...
def test_other_purpose_cannot_open(principal) -> None: ...
def test_expired_handle_is_unknown(principal, freezer) -> None: ...

@pytest.mark.integration
async def test_same_key_same_payload_replays(redis_clean) -> None: ...
@pytest.mark.integration
async def test_same_key_other_payload_mismatch(redis_clean) -> None: ...
@pytest.mark.integration
async def test_claim_released_after_refusal(redis_clean) -> None:
    first = await claim(USER, "k", "d")
    await release(USER, "k", first.owner)
    assert (await claim(USER, "k", "d")).kind is ClaimKind.NEW

@pytest.mark.integration
async def test_dead_claim_expires_with_its_lease(redis_clean, monkeypatch) -> None: ...
@pytest.mark.integration
async def test_only_the_owner_binds_or_releases(redis_clean) -> None: ...
```

- [ ] **Step 2: Run** the tests. Expected: FAIL.
- [ ] **Step 3: Implement**:
  - **handles**: JSON with `"p": "external_access_handle"` and `"v": 1`, then `encrypt_data`; on the way back, `decrypt_data` and validation; the age is compared on absolute UTC instants;
  - **idempotency**: the claim is `SET NX EX lease`; bind and release are Lua compare-and-set and compare-and-delete on `owner`, as in `infrastructure/utils/shared_flight.py`.
- [ ] **Step 4: Run** the tests. Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 4.2: Views, facts and the status table

**Files:**
- Create: `apps/api/src/domains/external_access/views.py` and `observation.py`.
- Modify:
  - `apps/api/src/domains/conversations/message_readers.py`: declare `external_access/observation.py` as `VISIBLE_ONLY`, with its reason;
  - `apps/api/src/domains/conversations/execution_repository.py`: `latest_for_run(user_id, run_id) -> ClosedRunFacts | None`;
  - `apps/api/src/core/i18n_api_messages.py`: the status sentences and the confirmation line, in six languages.
- Test:
  - `apps/api/tests/unit/domains/external_access/test_derive_turn_status.py`;
  - `apps/api/tests/integration/domains/external_access/test_collect_turn_facts.py`.

**Interfaces:**
- Produces:
  - `TurnStatus`, `DiscussionView`, `TurnView` (spec §6.4);
  - `TurnFacts(revision_now: int, active: RunBusy | None, latest_end: RunEnd | None, latest_closed: bool, pending: Mapping[str, Any] | None, answer_row: AnswerRow | None)`;
  - `derive_turn_status(facts: TurnFacts, handle: RequestHandle, *, principal: ExternalPrincipal, language: str) -> TurnView`, which is pure;
  - `async collect_turn_facts(handle: RequestHandle) -> TurnFacts`;
  - `confirm_url(discussion: DiscussionView, language: str) -> str`, built from `settings.frontend_url`.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("facts,status,code", [
    (facts(revision_now=2), TurnStatus.UNKNOWN, "discussion_reset"),
    (facts(active=busy(RUN, "running")), TurnStatus.RUNNING, None),
    (facts(active=busy(RUN, "draining")), TurnStatus.RUNNING, None),
    (facts(active=busy(RUN, "recovering")), TurnStatus.UNKNOWN, "recovering"),
    (facts(active=busy("other", "running")), TurnStatus.UNKNOWN, "not_found"),
    (facts(pending=pending(run_id=RUN)), TurnStatus.QUESTION, None),
    (facts(answer_row=row()), TurnStatus.ANSWERED, None),
    (facts(answer_row=row(interrupted=True)), TurnStatus.FAILED, "interrupted"),
    (facts(latest_closed=True, latest_end=RunEnd.INTERRUPTED), TurnStatus.FAILED, "interrupted"),
    (facts(latest_closed=True, latest_end=RunEnd.UNSTARTED), TurnStatus.FAILED, "not_started"),
    (facts(latest_closed=True, latest_end=RunEnd.NORMAL), TurnStatus.UNKNOWN, "no_answer_recorded"),
    (facts(latest_closed=True, latest_end=None), TurnStatus.UNKNOWN, "end_not_declared"),
    (facts(), TurnStatus.UNKNOWN, "not_found"),
])
def test_status_table(facts, status, code, handle, principal) -> None:
    view = derive_turn_status(facts, handle, principal=principal, language="fr")
    assert view.status is status and view.error_code == code

def test_answer_text_is_plain(handle, principal) -> None:
    view = derive_turn_status(facts(answer_row=row(content="**Oui**, à [9 h](https://x)")), handle, principal=principal, language="fr")
    assert view.text == "Oui, à 9 h"

def test_confirmation_question_carries_the_app_link(handle, principal) -> None: ...  # confirm_url set, text ends with the localized line

@pytest.mark.integration
async def test_hitl_question_row_is_not_an_answer(db_with_question_row) -> None: ...
@pytest.mark.integration
async def test_answer_before_issued_at_is_ignored(db_with_older_answer) -> None: ...
```

- [ ] **Step 2: Run** the tests. Expected: FAIL.
- [ ] **Step 3: Implement**:
  - write the table as an ordered tuple of small rule functions;
  - `collect_turn_facts` uses one short session per read and `check_pending_hitl_uncached(runtime_id, raise_on_error=True)`.
- [ ] **Step 4: Run** these tests and the message-readers guard. Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 4.3: The runner `run_external_turn`

**Files:**
- Create: `apps/api/src/infrastructure/scheduler/external_turn_run.py`.
- Test: `apps/api/tests/unit/infrastructure/scheduler/test_external_turn_run.py`.

**Interfaces:**
- Consumes: Tasks 3.1, 3.4 and 3.5; `stream_instruction`, `resolve_run_context`, `unattended_turn_seconds`.
- Produces:
  - `ExternalTurnRequest` (spec §7);
  - `build_stream_request(request: ExternalTurnRequest) -> StreamRequest`, which is pure;
  - `async run_external_turn(request: ExternalTurnRequest) -> RunResult`.

- [ ] **Step 1: Write the failing tests**

```python
def test_stream_request_matches_spec(external_request) -> None:
    s = build_stream_request(external_request)
    assert s.display_mode == "markdown" and s.max_attempts == 1 and s.cancellable is True
    assert s.spoken_by_person is True and s.execution_mode == external_request.execution_mode
    assert s.timeout_seconds == unattended_turn_seconds(settings.external_access_run_timeout_seconds)

def test_resume_carries_the_pending_run(external_request) -> None: ...  # resume_pending, original_run_id == run_id == the pending run
async def test_admitted_event_set_before_the_graph(fake_stream_instruction) -> None: ...
async def test_surface_and_access_contexts_reset_after_run(fake_stream_instruction) -> None: ...
async def test_busy_retries_then_reports_busy(busy_stream_instruction) -> None: ...
```

- [ ] **Step 2: Run** the tests. Expected: FAIL.
- [ ] **Step 3: Implement**: set the ContextVars inside the task and reset them in `finally`; retry admission every second within the bound; pass `before_run=admitted.set` as an awaitable.
- [ ] **Step 4: Run** the tests. Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 4.4: `ExternalTurnService`

**Files:**
- Create: `apps/api/src/domains/external_access/turns.py`.
- Test:
  - `apps/api/tests/unit/domains/external_access/test_turns.py`;
  - `apps/api/tests/integration/domains/external_access/test_turns_flow.py` (stubbed graph).

**Interfaces:**
- Consumes: Tasks 2.1 to 2.3, 3.3, and 4.1 to 4.3.
- Produces:
  - `ExternalTurnService` with `submit`, `observe` and `cancel` (spec §6);
  - `SubmitCommand`;
  - `view_from_result(result: RunResult, handle: RequestHandle, *, principal, discussion, language) -> TurnView`.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.integration
async def test_confirmation_pending_is_never_answered_from_a_device(service, principal, discussion_with_pending_draft) -> None:
    view = await service.submit(principal, SubmitCommand(text="oui"))
    assert view.status is TurnStatus.QUESTION_PENDING and view.confirm_url
    assert stream_instruction_calls() == 0

@pytest.mark.integration
async def test_next_message_answers_a_clarification(service, principal, discussion_with_pending_clarification) -> None:
    view = await service.submit(principal, SubmitCommand(text="Paul Martin"))
    call = last_stream_instruction_call()
    assert call.resume_pending is True and call.original_run_id == discussion_with_pending_clarification.run_id

@pytest.mark.integration
async def test_submit_replays_idempotent_request(service, principal) -> None:
    first = await service.submit(principal, cmd(idempotency_key="k1", wait_seconds=0))
    second = await service.submit(principal, cmd(idempotency_key="k1", wait_seconds=0))
    assert first.request == second.request and stream_instruction_calls() == 1

@pytest.mark.integration
async def test_wait_elapsed_returns_running_and_turn_continues(service, principal, slow_graph) -> None:
    view = await service.submit(principal, cmd(wait_seconds=0))
    assert view.status is TurnStatus.RUNNING and view.request
    await slow_graph.finish(answer="Il fera 12 °C.")
    observed = await service.observe(principal, view.request, wait_seconds=0)
    assert observed.status is TurnStatus.ANSWERED and observed.text == "Il fera 12 °C."

@pytest.mark.integration
async def test_cancel_stops_the_turn(service, principal, slow_graph) -> None: ...  # request_cancel sent; observe → FAILED "interrupted" once the run closes
@pytest.mark.integration
async def test_standard_key_act_waits_in_the_app(service, standard_principal, graph_drafting_mail) -> None: ...  # QUESTION with confirm_url
@pytest.mark.integration
async def test_sync_and_observed_views_agree(scenario) -> None: ...
@pytest.mark.integration
async def test_discussion_reset_between_resolution_and_admission_is_409(service, principal, reset_race) -> None: ...
@pytest.mark.integration
async def test_no_session_held_during_the_wait(service, principal, slow_graph, pg_activity) -> None: ...
```

- [ ] **Step 2: Run** the tests. Expected: FAIL.
- [ ] **Step 3: Implement** the flows of spec §6.2 to §6.7. The language comes from `resolve_language(user.language)` inside `language_scope`.
- [ ] **Step 4: Run** the unit and integration suites. Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

---

## Lot 5 — The plain-text REST adapter

### Task 5.1: Router, query parameters, text rendering and wiring

**Files:**
- Create: `apps/api/src/domains/external_access/router.py` and `text_rendering.py`.
- Modify:
  - `apps/api/src/api/v1/routes.py`;
  - `apps/api/src/core/i18n_api_messages.py` (the message of every code, in six languages).
- Test:
  - `apps/api/tests/integration/domains/external_access/test_rest_api.py`;
  - `apps/api/tests/unit/domains/external_access/test_text_rendering.py`;
  - `apps/api/tests/unit/test_demo_instance_exposed_routes.py` (unchanged list).

**Interfaces:**
- Produces:
  - the routes of spec §9;
  - `status_code_for(view: TurnView) -> int` and `render_view(view: TurnView) -> PlainTextResponse`, both pure;
  - `render_refusal(exc: BaseAPIException, language: str) -> PlainTextResponse`, used by a router-scoped handler.

- [ ] **Step 1: Write the failing tests**

```python
def test_status_mapping() -> None:
    assert status_code_for(view(TurnStatus.ANSWERED)) == 200
    assert status_code_for(view(TurnStatus.RUNNING)) == 202
    assert status_code_for(view(TurnStatus.BUSY)) == 409
    assert status_code_for(view(TurnStatus.REFUSED)) == 429

@pytest.mark.integration
async def test_plain_text_in_and_out(api, key, fast_graph) -> None:
    r = await api.post("/api/v1/assistant/messages?wait=25", content="Quel temps demain ?",
                       headers={"Authorization": f"Bearer {key}", "Content-Type": "text/plain; charset=utf-8"})
    assert r.status_code == 200 and r.headers["X-LIA-Status"] == "answered"
    assert r.headers["Content-Type"].startswith("text/plain") and r.headers["Cache-Control"] == "no-store"
    assert "<" not in r.text and "**" not in r.text

@pytest.mark.integration
async def test_json_body_is_415_and_says_why(api, key) -> None:
    r = await api.post("/api/v1/assistant/messages", json={"text": "x"}, headers={"Authorization": f"Bearer {key}"})
    assert r.status_code == 415 and r.headers["X-LIA-Error"] == "plain_text_required" and r.text

@pytest.mark.integration
async def test_missing_content_type_is_text(api, key, fast_graph) -> None: ...
@pytest.mark.integration
async def test_running_has_location_retry_after_and_handle(api, key, slow_graph) -> None: ...
@pytest.mark.integration
async def test_long_poll_returns_the_answer(api, key, slow_graph) -> None: ...
@pytest.mark.integration
async def test_unknown_query_parameter_is_422_and_named(api, key) -> None: ...
@pytest.mark.integration
async def test_token_in_query_is_ignored(api, key) -> None: ...          # 401
@pytest.mark.integration
async def test_bare_key_in_authorization_is_accepted(api, key, fast_graph) -> None: ...
@pytest.mark.integration
async def test_foreign_origin_gets_no_cors_header(api, key) -> None: ...
@pytest.mark.integration
async def test_body_over_bound_is_413(api, key) -> None: ...
@pytest.mark.integration
async def test_refusals_are_plain_text_with_their_code(api) -> None: ...  # 401: text body, X-LIA-Status error, X-LIA-Error code
@pytest.mark.integration
async def test_delete_request_cancels(api, key, slow_graph) -> None: ...
```

- [ ] **Step 2: Run** the tests. Expected: FAIL.
- [ ] **Step 3: Implement**:
  - authentication is a dependency calling `authenticate_key`, then `require_external_admission`. It never uses `Depends(get_db)`;
  - the body is read through `ingestion/parser.read_bounded_body(request.stream(), max_bytes=settings.external_access_max_body_bytes)` and decoded as UTF-8; an invalid byte gets 422;
  - the query parameters are a strict Pydantic model;
  - every response goes through `render_view` or `render_refusal`;
  - mount the router under the capability guard and the flag.
- [ ] **Step 4: Run** these tests, the demo-routes guard, `test_streaming_routes_hold_no_session_guard.py` and `task lint:backend`. Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 5.2: Metrics, logs, dashboard and alert

**Files:**
- Create: `apps/api/src/infrastructure/observability/metrics_external_access.py` and `docs/runbooks/alerts/ExternalAccessAuthRefusalsHigh.md`.
- Modify: `infrastructure/observability/grafana/dashboards/12-channels.json` (an « External access » row, then `task dashboards:fix`), and the alert rules file that holds the channel alerts.
- Test: `test_metric_coverage_ratchet_guard.py`, `test_alerted_series_exported_at_zero_guard.py`, `test_log_content_guard.py`, `test_alerts_core_guard.py`, and `task lint:observability`.

- [ ] **Step 1:** Add the metrics of spec §12, with bounded labels, exported at zero. Wire them in Tasks 1.3, 2.1, 2.2 and 4.4. `external_access_dispensed_total{act}` is wired in Task 8.1.
- [ ] **Step 2: Run** the guards. Expected: FAIL until the panels and the alert exist.
- [ ] **Step 3:** Add the panels, the alert and the runbook.
- [ ] **Step 4: Run** the guards and `task lint:observability`. Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

---

## Lot 6 — The surface section (D4)

### Task 6.1: The `answer_surface` context section

**Files:**
- Create: `apps/api/src/domains/agents/prompts/v1/answer_surface_lines.txt`.
- Modify:
  - `apps/api/src/domains/agents/prompts/v1/response_context_sections.txt`: the line of spec §8, **after** `user_query` and before `answered_mail` until S5 decides;
  - `apps/api/src/domains/agents/prompts/__init__.py`: `get_response_prompt` computes `"answer_surface": answer_surface_line()` itself, and `PromptName` gains `answer_surface_lines`.
- Test: `apps/api/tests/unit/domains/agents/prompts/test_answer_surface_section.py`; `test_prompt_placeholders_are_produced.py`.

**Interfaces:**
- Produces: `answer_surface_line() -> str`, the section's VALUE. It is empty outside a plain surface; otherwise it is the surface's line from the lines file.

- [ ] **Step 1: Write the failing tests**

```python
def test_section_absent_in_web_chat() -> None:
    assert "<AnswerSurface>" not in render_response_prompt_for_test()

@pytest.mark.parametrize("surface", list(AnswerSurface))
def test_section_present_on_plain_surfaces(surface) -> None:
    with surface_scope(surface):
        assert "<AnswerSurface>" in render_response_prompt_for_test()

def test_static_prefix_identical_with_and_without_surface() -> None:
    web, ext = render_response_prompt_for_test(), render_with(AnswerSurface.EXTERNAL)
    assert split_at_marker(web)[0] == split_at_marker(ext)[0]
```

- [ ] **Step 2: Run** the tests. Expected: FAIL.
- [ ] **Step 3: Implement**: the lines file is read through `parse_prompt_sections(load_prompt("answer_surface_lines"), 2)`.
- [ ] **Step 4: Run** these tests, the prompt guards and the Telegram suites. Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

---

## Lot 7 — Frontend

### Task 7.1: Section registration, types and the hook

**Files:**
- Modify:
  - `apps/web/src/lib/settings-sections.ts` (`'external-access'`, after `channels`, tab `preferences`);
  - `apps/web/src/components/settings/settings-section-registry.tsx`;
  - `apps/web/src/lib/settings-search.ts`, with its keywords in six locales;
  - `apps/web/src/lib/settings-section-icons.ts`;
  - `apps/api/tests/unit/test_web_closed_lists_guard.py` and `test_web_strict_objects_guard.py` (declare the level enum and the strict objects against `src.domains.external_access.schemas`).
- Create: `apps/web/src/types/external-access.ts` (zod) and `apps/web/src/hooks/useExternalAccess.ts`.
- Test: `apps/web/src/hooks/__tests__/useExternalAccess.test.tsx`; the existing settings-sections and settings-search tests.

**Interfaces:**
- Produces: `useExternalAccess()`, which returns `{ view, loading, refreshing, error, setEnabled(v), createKey({label, level}), changeLevel(id, level), rotateKey(id), revokeKey(id), secret, clearSecret }`.
  - `createKey`, `changeLevel` and `rotateKey` are wrapped by `useStepUpGuard().guard`;
  - the secret lives in component state only.

- [ ] **Step 1: Write the failing tests**:
  - a mutation re-reads in place (`refreshing`, never `loading`);
  - a step-up challenge replays `createKey` once;
  - `clearSecret` empties the secret;
  - nothing is written to `localStorage` or `sessionStorage`;
  - a 2xx the schema refuses surfaces as `AnswerRefused`.
- [ ] **Step 2: Run** them from PowerShell: `cd apps/web; pnpm vitest run src/hooks/__tests__/useExternalAccess.test.tsx`. Expected: FAIL.
- [ ] **Step 3: Implement** with `useApiQuery` (`decode`) and `useApiMutation`.
- [ ] **Step 4: Run** the tests and the two web guards. Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 7.2: `ExternalAccessSettings`

**Files:**
- Create:
  - `apps/web/src/components/settings/ExternalAccessSettings.tsx`, `ExternalAccessKeys.tsx`, `ExternalAccessKeyForm.tsx`, `ExternalAccessFullStep.tsx`;
  - the `externalAccess.*` keys in the six locales.
- Test: `apps/web/src/components/settings/__tests__/ExternalAccessSettings.test.tsx`.

- [ ] **Step 1: Write the failing tests**, by role and name, in fr and en:
  - the switch is a `Switch` with a translated name, `busy` while it saves;
  - the three levels are `OptionCard`s with Standard preselected;
  - choosing Complete opens the second step:
    - it lists what LIA will no longer ask and what it will always ask, and the person's responsibility;
    - it says that Complete behaves as Standard when `dispensing_open` is false;
    - confirming it is required before the key is made or raised;
  - creating a key shows the secret once, focused and announced;
  - rows use `RowActions` (change level, rotate, revoke);
  - with the capability closed, the reason is said and revocation still works;
  - nothing unmounts on refresh.
- [ ] **Step 2: Run** the tests. Expected: FAIL.
- [ ] **Step 3: Implement** per spec §11.1:
  - reuse `IngestionApiPanel`, `FormSection`, `SettingsSection`, `CopyValueField` and `OptionCard`;
  - the second step follows the dispensation step of `HitlActionCard` (ADR-418);
  - title icons in `text-primary`.
- [ ] **Step 4: Run** the tests, `task lint:frontend`, `pnpm exec tsc --noEmit --incremental false`, and `pnpm a11y:ratchet && pnpm react-hooks:ratchet && pnpm cc:ratchet && pnpm double-cast:ratchet`. Expected: PASS, ratchets not raised.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 7.3: Integration guides (D8)

**Files:**
- Create:
  - `apps/web/src/data/guides/external-access.{en,fr,de,es,it,zh}.md`;
  - `apps/web/src/app/[lng]/dashboard/settings/external-access/guide/page.tsx`, a server component that reads the file as `components/guides/HowContent.tsx` does;
  - `apps/web/src/components/settings/ExternalAccessGuide.tsx`, which fills the placeholders from `useExternalAccess().view`.
- Test: `apps/web/src/components/settings/__tests__/ExternalAccessGuide.test.tsx`.

- [ ] **Step 1: Write the failing tests**:
  - `{{REST_URL}}` and `{{APP_URL}}` are all replaced, with the server's `rest_url`, and none remains;
  - the six files share the same seven section headings, in order;
  - no secret-shaped string (`lak_[A-Za-z0-9_-]{20,}`) appears in any file.
- [ ] **Step 2: Run** the tests. Expected: FAIL.
- [ ] **Step 3: Write the guides** (spec §11.2), Siri first:
  - the Shortcut uses POST with body « Fichier » (the dictated text), `Content-Type: text/plain` and `?wait=25`;
  - on `running`, it repeats GET `…/requests/<X-LIA-Request>?wait=25`, up to 8 times;
  - « Énoncer le texte » reads the result on the iPhone;
  - a clarification is answered by running the Shortcut again.

  The examples use `lak_XXXXXXXX`. Check each client's syntax against its current documentation the day it is written, and state the date.
- [ ] **Step 4: Run** the tests and `task lint:i18n`. Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 7.4: Browser journeys

**Files:**
- Create: `apps/web/e2e/smoke/external-access-settings.spec.ts`.

- [ ] **Step 1: Write the journeys**, hermetic with a mocked API:
  - enable, create a Standard key (step-up dialog), copy, revoke;
  - create a Complete key through its second step;
  - the guide renders with the instance's address;
  - keyboard only;
  - viewport 320 px with no horizontal scroll (`expectNoZoomOnFocus`).
- [ ] **Step 2: Run** them with the method of memory `reference_e2e_standalone_in_dev_container`. Expected: PASS.
- [ ] **Step 3: Checkpoint** — no git action.

---

## Milestone 1 — a test deployment and the first device proofs (owner's go)

- [ ] **Step 1:** Ask the owner for the go: a deployment of the working tree to production (skill `lia-deploy-prod`), with `EXTERNAL_ACCESS_ENABLED=true` in `.env.prod`, and the capability and the switch on for the owner's account only.
- [ ] **Step 2:** Watch the API boot with the flag on (skill `lia-agent-tool`), and read the provenance in the container.
- [ ] **Step 3:** The owner's proofs, with Read and Standard keys:
  - **S2**: Siri on the iPhone, with waits of 10, 25, 45 and 70 s and the loop;
  - **S3**: the edge, with the Shortcut and an ESP32; never by probing from the workstation;
  - **S4**: an ESP32 over TLS, with a 55 s wait;
  - Android HTTP Shortcuts.

  Record each result under « Lot 0 findings ». Never change a default without the owner.

---

## Lot 8 — The `full` level (coordinated with chantier VII)

**Precondition:** chantier VII's lots are in the tree, and its session (« veille ») has agreed to start. This lot touches `authority/standing.py`, `nodes/draft_standing.py`, `effects/draft_approval.py` and `services/draft_executor.py`, all four written by that chantier.

### Task 8.1: Dispensable acts run without asking for a `full` key

**Files:**
- Modify:
  - `apps/api/src/domains/agents/effects/draft_approval.py`: a third approval kind (working name `external_key_authorization`), added to `DRAFT_APPROVAL_KINDS`;
  - `apps/api/src/domains/agents/authority/standing.py`: one more source in `standing_approval`, read only when `current_external_access()` says `full` and `settings.act_authorizations_enabled` is on;
  - `apps/api/src/domains/agents/nodes/draft_standing.py`, only if the source cannot live inside `standing_approval`;
  - `apps/api/src/domains/agents/services/draft_executor.py`: `_approval_of` admits the new kind;
  - `apps/api/src/infrastructure/observability/metrics_external_access.py`: `external_access_dispensed_total{act}`.
- Test:
  - `apps/api/tests/unit/domains/agents/authority/test_external_key_approval.py`;
  - `apps/api/tests/integration/domains/external_access/test_full_level_flow.py`.

**Interfaces:**
- Consumes: Task 3.4 (`current_external_access`); chantier VII's `act_reach`, `StandingApproval` and `valid_draft_approval`.
- Produces: `external_key_approval(draft_type: str, content: Mapping[str, Any]) -> StandingApproval | None`. Its `decision_fields()` names the new kind. `approval_ref` stays the draft's id, and the key is read from the turn's origin.

- [ ] **Step 1: Write the failing tests**

```python
def test_full_key_dispenses_a_dispensable_draft(full_access_scope) -> None:
    approval = external_key_approval("email", {"to": ["anyone@example.com"]})
    assert approval is not None and approval.decision_fields()["approval_kind"] == EXTERNAL_KEY_APPROVAL_KIND

def test_full_key_never_dispenses_a_deletion(full_access_scope) -> None:
    assert external_key_approval("email_delete", {"message_id": "m"}) is None

def test_full_key_asks_when_operator_switch_off(full_access_scope, monkeypatch) -> None:
    monkeypatch.setattr(settings, "act_authorizations_enabled", False)
    assert external_key_approval("email", {"to": ["a@example.com"]}) is None

def test_standard_key_and_web_chat_dispense_nothing(standard_access_scope) -> None: ...
def test_not_yet_read_types_still_ask(full_access_scope) -> None: ...      # event_update, file_share, document_replace…
def test_connected_tool_keeps_its_own_choice(full_access_scope) -> None: ...  # tool_call → None

@pytest.mark.integration
async def test_full_key_dispenses_mail_and_files_it_under_the_key(full_key_flow) -> None:
    view = await full_key_flow.submit("Envoie à paul@example.com : j'arrive")
    assert view.status is TurnStatus.ANSWERED and full_key_flow.sent_mails == 1
    effect = await full_key_flow.last_effect()
    assert effect.approval_kind == EXTERNAL_KEY_APPROVAL_KIND and effect.approval_ref == full_key_flow.last_draft_id

@pytest.mark.integration
async def test_full_key_deletion_waits_in_the_app(full_key_flow) -> None: ...  # QUESTION with confirm_url; nothing deleted
@pytest.mark.integration
async def test_strict_families_accept_the_kind(full_key_flow) -> None: ...      # an application command and an SMS run under it
@pytest.mark.integration
async def test_a_lot_confirmed_whole_keeps_its_card(full_key_flow) -> None: ...  # FOR_EACH still asks
```

- [ ] **Step 2: Run** the tests. Expected: FAIL.
- [ ] **Step 3: Implement**, with the « veille » session's agreement on the kind's final name. Then run chantier VII's own suites (`tests/unit/domains/agents/authority`, the draft standing and preapproval tests) and `task test:backend:agents`.
- [ ] **Step 4: Run** the tests. Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

## Milestone 2 — S6 with a `full` key (owner's go)

- [ ] **Step 1:** After a deployment with the owner's go, the owner asks Siri for a mail to themselves with a `full` key: the mail leaves without a card, and the register names the key. Then they ask for a deletion: the card waits in the app.
- [ ] **Step 2:** Record the result under « Lot 0 findings ».

---

## Lot 9 — S5 measurement and the wording

### Task 9.1: Measure, then settle the wording and the placement

- [ ] **Step 1:** Within the budget of Task 0.1, run the corpus `apps/api/tests/fixtures/external_access/plain_surface_corpus.json` (20 requests, each with the facts it must surface). Use the dev stack and the proof account, in the four variants.
- [ ] **Step 2:** Record, per variant: the share of expected facts present in the plain text, and the output tokens of the response node.
- [ ] **Step 3:** Keep the variant that maximizes completeness without exceeding +15 % output tokens, and move the section if S5 says so. Report to the owner.
- [ ] **Step 4: Checkpoint** — no git action.

---

## Lot 10 — Documentation

### Task 10.1: ADR, documents, FAQ, maps, CLAUDE.md, gitleaks

**Files:**
- Create:
  - `docs/architecture/ADR-<next free>-External-Access-Speaks-As-The-Person-In-Plain-Text.md`: check the number when writing (ADR-419 on 2026-12-11; neither 402 nor 409). It amends ADR-418 for the `full` level;
  - `docs/technical/EXTERNAL_ACCESS.md`;
  - `docs/knowledge/51_external_access.md`: check the number when writing.
- Modify:
  - `docs/architecture/ADR_INDEX.md`, `docs/INDEX.md` (line edits only), `docs/technical/CHANNELS_INTEGRATION.md` (D4 for Telegram), and the ADR-418 file (an amendment pointer);
  - the FAQ sections in six locales, plus `apps/web/src/components/faq/FAQContent.tsx` and `faq-sections.ts`;
  - `apps/web/src/data/maps/{technical,functional,history}.json` and the six text files per map;
  - `CLAUDE.md` (at most three lines), then `task docs:sync-agents`;
  - `.gitleaks.toml` (a rule for `lak_` tokens).

- [ ] **Step 1:** Write the ADR (D1 to D9, A1 to A7, the facts and measurements, the ADR-418 amendment) and the technical document.
- [ ] **Step 2:** Run `task docs:maps`, then `task lint:docs:preview`. Expected: PASS.
- [ ] **Step 3:** Run `task docs:budget` and `task release:check`.
- [ ] **Step 4: Checkpoint** — no git action.

---

## Lot 11 — Final qualification

### Task 11.1: Gates and the cost per request

- [ ] **Step 1:** Run, in order, recording each command, its exit code and its counts in this plan:
  1. `task lint`;
  2. `task test:backend:unit:fast`;
  3. `task test:backend:agents`;
  4. `task test:backend:integration`;
  5. `task test:frontend:coverage`;
  6. `task test:e2e` (the new journey);
  7. `task ci:fast`;
  8. `task db:migrate:replay-check`.
- [ ] **Step 2:** On production, read-only: the external requests of the owner's account, their outcomes, durations and costs (`message_token_summary` by the `run_id` of rows stamped `external_access`). Compare them with the chat's 0.023 € median.
- [ ] **Step 3:** Report to the owner with the evidence. No commit, no further deploy.

---

**Not in this plan**:
- the notification of a late answer or of a confirmation waiting in the app (analysis Q1), which gets its own tasks if the owner chooses it;
- Part 2 (MCP and OAuth), which gets its own plan.

## Implemented — what changed against v4 (2026-12-11)

Implemented on 2026-12-11 (Lots 1 to 8 and 10; ADR-420). Where the code and this document
differ, the code and [ADR-420](../../architecture/ADR-420-External-Access-Speaks-As-The-Person-In-Plain-Text.md)
are right, and these are the differences:

- **Error envelope**: a refusal's body is `detail: {code, …}` (`external_access/errors.py`), never
  `error` / `message`; the web reads `getApiErrorCode`.
- **The settings view**: `ExternalAccessView{enabled, rest_url, keys, full_dispenses}`. There is no
  `capability_open` (the web reads the operator's door at its one door, `/config`) and no
  `dispensing_open`: `full_dispenses` lists the acts a Complete key answers on this instance, empty
  when `ACT_AUTHORIZATIONS_ENABLED` is off.
- **The settings routes**: `PATCH /keys/{id}/level` (re-authentication; Complete passes the second
  step in the screen) and `PATCH /keys/{id}` (« concise answers ») are two routes.
- **No `revoke_reason`, no realm**: one value each, so neither is stored. The secret's prefix is
  `EXTERNAL_ACCESS_SECRET_PREFIX` (`lak_`), and `.gitleaks.toml` recognises a real key.
- **D4 narrowed**: the `AnswerSurface` section is emitted for a device alone; Telegram and the chat
  are unchanged (owner, 2026-12-11: no regression, only a new channel).
- **A device that cannot read headers**: an iPhone Shortcut reads the body alone, so a Shortcut cannot
  loop on `X-LIA-Status`. `GET /assistant/requests/latest` answers for the latest request of the
  calling key, and the guide gives two Shortcuts (ask with `wait=50`; ask for the rest). The
  `running` sentence says « ask for the rest », not « with this request ».
- **A closed failure vocabulary**: a failed run reaches the device as `interrupted`, a ceiling's code
  or `failed`, never an engine's exception name; a ceiling's refusal always carries
  `usage_limit_exceeded` or `instance_budget_exhausted`, at the door as in the run.
- **The `full` level**: the key's source lives in `authority/standing.py` (`_key_approval`), before
  the grants; the acts a key dispenses are NAMED in `authority/external_keys.py`, every `Act`
  classified and the import refusing a gap (`Act.SIGN_IN`, ADR-419, is kept asking until the owner
  decides). A device's words never waive a card (`draft_standing._persons_own_words`): without that,
  a Standard key would have dispensed a card whose message named every target.
- **The register** names the kind (« one of your Complete keys »); which key is read from the turn's
  archive stamp, not shown in the journal.
- **The evidence recipe** of `ExternalAccessAuthRefusalsHigh` (ADR-266) and the dashboard panel of
  `external_access_dispensed_total` were added for the existing gates.

## Lot 0 findings

| # | Question | Finding | Consequence |
|---|---|---|---|
| S1 | Chat turn durations, production, 30 days | pipeline p50 22.6 s; ReAct p50 37.2 s, 42.4 % above 45 s | default wait 25 s; the loop is the nominal path |
| S7 | Account occupancy | median 0.09 %, busiest 1.75 %; routines p50 89 s | `busy` is rare; admission wait 10 s |
| S9 | Cost per chat turn | p50 0.023 €, mean 0.071 € | per-key daily cap 100 |
| S11 | Answer length (`html_cards`) | p50 3,240 characters | plain text to be measured in S5 |
| S5 budget | 0.003 € per dev turn, 65 turns | about 0.2 € | within the 8 € approved |
| S5 | Plain text keeps the facts (13 requests, 5 variants) | 22/22 in every variant; placement changes nothing beyond noise; concise −48 % characters, −16 % tokens, no fact lost | the section stays after `user_query`; concise ships as is |
| S2 | Siri limit | — | — |
| S3 | Edge with real clients | — | — |
| S4 | ESP32 over TLS | — | — |
| S6 | `full` key on the iPhone | — | — |

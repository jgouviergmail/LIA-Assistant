# External access (personal REST API + MCP server) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let a person's devices and programs (iOS Shortcuts, Android automation apps, ESP32,
website back ends, MCP clients) talk to LIA as the person does. Each request runs as their own chat
turn in the discussion it names, and the answer comes back as text.

**Architecture:**
- One transport-agnostic core, `ExternalTurnService` (`domains/external_access/`), served by two
  adapters: a Bearer-authenticated REST router, and a stateless MCP 2026-07-28 server built on the
  SDK's `MCPServer` and mounted at `/mcp`.
- Turns run through the existing `stream_instruction` in a supervised task with a bounded wait.
- A request's status is derived from recorded facts (execution rows, the pending question, the
  archived answer), never from a copy.
- A dedicated credential store holds personal keys and OAuth grants. An OAuth 2.1 authorization
  server (CIMD, DCR fallback, PKCE, RFC 8707, RFC 9207) serves MCP clients that need it.

**Tech Stack:** Python 3.14, FastAPI 0.163, SQLAlchemy 2 async, Alembic, Redis, `mcp==2.2.0`
(SDK v2), Next.js 16, React 19, react-i18next, vitest, Playwright.

**Spec:** [`docs/superpowers/specs/2026-11-29-external-access-design.md`](../specs/2026-11-29-external-access-design.md) — read it first.
Every section number below (§n) refers to it. The decisions D1–D8 are the owner's (2026-11-29).

## Global Constraints

- **No git action of any kind.** Every task ends with a checkpoint; the owner stages and commits.
- **Code and runtime:**
  - Python: mypy strict, Black 100, Ruff (E, W, F, I, B, C4, UP, ASYNC2); Google docstrings;
    `structlog.get_logger(__name__)` only; exceptions from `core/exceptions.py`, never raw
    `HTTPException`;
  - no session, transaction or lock held across a Redis wait, a graph run or a poll (ADR-304);
  - no new module above 600 logical SLOC; `apps/api/src/domains/agents/nodes/response_node.py`
    (2151/2153) and `apps/api/src/domains/agents/api/service.py` are **not** edited; no function with
    cyclomatic complexity ≥ 15;
  - every number from settings (spec §12 table, verbatim defaults); no literal threshold in a prompt
    or a test (tests read `settings`);
  - `mcp>=2.2.0,<2.3.0` unchanged.
- **Vocabulary, verbatim from the spec:**
  - scopes `assistant:converse`, `assistant:act`, `assistant:confirm`; levels `read`, `standard`
    (default), `full`;
  - token prefixes `lak_` (personal key), `lat_` (OAuth access), `lrt_` (OAuth refresh);
  - MCP endpoint `{api_url}/mcp`; REST prefix `/api/v1/assistant`; OAuth endpoints under
    `/api/v1/oauth/`; discovery at `/.well-known/oauth-protected-resource/mcp` and
    `/.well-known/oauth-authorization-server`.
- **Interface and data:**
  - user-visible strings in six languages (en, fr, de, es, it, zh; backend `zh-CN`);
  - logs carry ids, codes, counts and durations only (ADR-317);
  - new env vars go into the five templates **and** the four live env files (`.env`, `.env.prod`,
    `.env.demo-instance`, `.env.demo-instance.prod`), capability **off** on the demonstrator;
  - frontend rules of `apps/web/CLAUDE.md`: `useApiQuery`/`useApiMutation` only, refresh in place,
    `aria-disabled` and not `disabled` on a focused control, `RowActions`, `OptionCard`, `FormSection`,
    `rounded-lg` controls, 16 px fields, translated accessible names.

## Review Focus

1. **A device posts while a question waits in that discussion.** Expected: `question_pending` with
   the question, nothing resumed. Pinned in Task 4.4 (`test_submit_never_answers_a_pending_question`).
2. **A Shortcut re-sends the same request after a network drop** (same `Idempotency-Key`). Expected:
   one turn; the second call observes the first. Pinned in Task 4.4
   (`test_submit_replays_idempotent_request`).
3. **Discussion names differing in case, accents or spaces, or two annexes still titled with the
   placeholder.** Expected: exact normalized match, else 409 with candidates. Pinned in Task 2.3
   (`test_placeholder_titles_are_ambiguous`).
4. **The client gives up before the answer** (REST timeout, MCP stream closed). Expected: the turn
   continues and the answer is readable through the handle. Pinned in Tasks 4.4 and 7.4
   (`test_wait_elapsed_returns_running_and_turn_continues`, `test_stream_close_cancels_wait_not_turn`).
5. **A key is revoked or the person turns the feature off while a turn runs.** Expected: the running
   turn finishes; every later call is refused. Pinned in Task 2.1
   (`test_revoked_key_refused_on_next_call`).

---

## Phase 0 — Spikes and measurements (no product code)

### Task 0.1: Prove the MCP SDK v2.2 server behaviors LIA relies on

**Files:**
- Create (scratchpad only, never in the repo): `spike_mcp_server.py` in the session scratchpad.
- Modify: this plan, section "Lot 0 findings" at the end (fill the table).

**Interfaces:**
- Produces: the findings table that Tasks 7.1–7.4 read.

- [ ] **Step 1: Write the spike** — a FastAPI app mounting `MCPServer(name="spike",
  token_verifier=FakeVerifier(), auth=AuthSettings(issuer_url="http://test",
  resource_server_url="http://test/mcp", validate_token_resource=True),
  request_state_security=...)`.
  - The server is mounted through `.streamable_http_app(streamable_http_path="/", stateless_http=True,
    transport_security=TransportSecuritySettings(allowed_hosts=["test"]))` at `/mcp`.
  - Tools: `echo`, and `confirm_me`, which returns `InputRequiredResult` with a form elicitation.
  - Driven with `httpx.AsyncClient(transport=ASGITransport(app))` and with the SDK's `Client` in
    modern and in legacy mode.
- [ ] **Step 2: Run it with the API venv** — `apps/api/.venv/Scripts/python.exe -I <scratchpad>/spike_mcp_server.py`.
  Expected: one line per check, PASS or FAIL.
- [ ] **Step 3: Record each answer** in "Lot 0 findings":
  1. A modern request without `initialize` succeeds.
  2. A legacy `initialize` then `tools/call` succeeds statelessly, across two separate app instances.
  3. What a legacy client receives when the tool returns `InputRequiredResult`.
  4. A 401 carries `WWW-Authenticate` with `resource_metadata`.
  5. A wrong `Origin` gets 403; a header mismatch gets -32020.
  6. Whether `ctx.client_capabilities` exposes form and url elicitation for both eras.
  7. How the SDK's lifespan or session manager must be run when mounted.
- [ ] **Step 4: Decide** — when check 3 fails for legacy clients, Task 7.3 uses the complete-result
  fallback for them. Write the decision in the findings.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 0.2: Measure production turn durations (read-only, owner's go)

- [ ] **Step 1:** Ask the owner for the go to read production (memory `reference_safe_measurement_harness`).
- [ ] **Step 2:** With `PGOPTIONS="-c default_transaction_read_only=on"`, run the duration-percentile
  query of the analysis (§2.3) on 30 days of `conversation_messages` (assistant rows, `execution_trace.duration_ms`).
- [ ] **Step 3:** Record p50, p90, p95, p99 and the share above 25 s, 45 s and 90 s below. If more than
  10 % exceed 45 s, propose to the owner a new `EXTERNAL_ACCESS_DEFAULT_WAIT_SECONDS`; never change
  the default without the owner.
- [ ] **Step 4: Checkpoint** — no git action.

### Task 0.3: Prepare the plain-surface measurement (S5) and its budget

- [ ] **Step 1:** Write the corpus file
  `apps/api/tests/fixtures/external_access/plain_surface_corpus.json`: 20 requests, each with the
  facts its tool results must surface (`{"request": "...", "domains": [...], "facts": ["09:00", "Dr Martin"]}`).
- [ ] **Step 2:** Estimate the cost: 20 requests × 3 modes × the median turn cost measured in Task 0.2.
  Present it to the owner and wait for approval (memory: paid measurement needs a validated budget).
- [ ] **Step 3: Checkpoint** — no git action.

---

## Phase 1 — Foundations

### Task 1.1: Settings, constants, capability and environment files

**Files:**
- Create: `apps/api/src/core/config/external_access.py`.
- Modify:
  - `apps/api/src/core/config/__init__.py` (add `ExternalAccessSettings` to the `Settings` MRO);
  - `apps/api/src/core/constants.py` (defaults of spec §12, `EXTERNAL_ACCESS_KEY_PREFIX = "lak_"`,
    `EXTERNAL_ACCESS_OAUTH_ACCESS_PREFIX = "lat_"`, `EXTERNAL_ACCESS_OAUTH_REFRESH_PREFIX = "lrt_"`,
    every `REDIS_KEY_EXTERNAL_ACCESS_*` prefix);
  - `apps/api/src/infrastructure/cache/key_families.py` (families of spec §12);
  - `apps/api/src/domains/feature_switches/registry.py` (`PlatformCapability.EXTERNAL_ACCESS` and its
    `CapabilitySpec`, `family="reach"`, `route_enforced=True`, `service_enforced=True`);
  - `apps/api/src/domains/system_settings/models.py` (`CAPABILITY_EXTERNAL_ACCESS_ENABLED`);
  - `apps/api/src/domains/capabilities/service.py` (`PLATFORM_CAPABILITY_NODES[EXTERNAL_ACCESS] = "external_access"`
    and its node);
  - the six `apps/web/locales/*/translation.json` (`capabilities.items.external_access`,
    `capabilities.nodes.external_access.*`);
  - `apps/web/src/lib/capability-sections.ts` (`external_access: 'external-access'`);
  - `.env.example`, `.env.prod.example`, `.env.min.prod.example` (if it carries capability flags),
    `.env.demo-instance.example`, `.env.demo-instance.prod.example`, and the four live env files.
- Test:
  - `apps/api/tests/unit/core/config/test_external_access_settings.py`;
  - existing guards: `test_capability_coverage_guard.py`, `test_redis_key_family_guard.py`,
    `test_env_template_parity_guard.py`, `test_demo_instance_exposed_routes.py`.

**Interfaces:**
- Produces:
  - `settings.external_access_enabled: bool`, `external_access_mcp_enabled: bool`,
    `external_access_oauth_enabled: bool`;
  - every `external_access_*` number of spec §12;
  - `PlatformCapability.EXTERNAL_ACCESS`.

- [ ] **Step 1: Write the failing test**

```python
def test_defaults_match_spec() -> None:
    s = ExternalAccessSettings()
    assert (s.external_access_enabled, s.external_access_mcp_enabled, s.external_access_oauth_enabled) == (False, False, False)
    assert s.external_access_default_wait_seconds == EXTERNAL_ACCESS_DEFAULT_WAIT_SECONDS_DEFAULT == 45
    assert s.external_access_max_wait_seconds == 90

def test_wait_above_cloudflare_bound_is_refused() -> None:
    with pytest.raises(ValidationError):
        ExternalAccessSettings(external_access_max_wait_seconds=111)

def test_oauth_requires_mcp() -> None:
    with pytest.raises(ValidationError):
        ExternalAccessSettings(external_access_enabled=True, external_access_oauth_enabled=True)
```

- [ ] **Step 2: Run** — `cd apps/api && .venv/Scripts/pytest tests/unit/core/config/test_external_access_settings.py -v`.
  Expected: FAIL, `ImportError`.
- [ ] **Step 3: Implement** `class ExternalAccessSettings(BaseSettings)`:
  - every field `Field(default=<constant>, ge=, le=, description=)`;
  - a `model_validator(mode="after")` refusing MCP without the ceiling, OAuth without MCP, and a
    default wait above the maximum.

  Then the capability spec, node, families, locale keys (six languages, zh duplicated for `_one`),
  capability section pairing, and env files with the reason comment for the demonstrator:
  `# off — differs from default: a public demonstrator never opens a personal-credential door`.
- [ ] **Step 4: Run** the test, then the four guards.
  Expected: PASS. `test_demo_instance_exposed_routes.py` is unchanged (router not mounted on the demo).
- [ ] **Step 5: Checkpoint** — no git action.

### Task 1.2: Data model, migration, data map, export and deletion

**Files:**
- Create:
  - `apps/api/src/domains/external_access/__init__.py`;
  - `apps/api/src/domains/external_access/models.py`;
  - the migration `apps/api/alembic/versions/<rev>_external_access_credentials.py`, created with
    `task db:migrate:create -- "external access credentials"`.
- Modify:
  - `apps/api/src/infrastructure/database/registry.py` (`import_all_models`);
  - `apps/api/src/domains/users/models.py` (`external_access_preferences` JSONB, with a comment
    mirrored in the migration);
  - `apps/api/src/domains/users/user_column_map.py` (`_SCRUBBED_PREFERENCE`);
  - `apps/api/src/domains/users/user_data_map.py` (grants `_PURGED_FULL`, tokens `USER_PURGED` with
    `EXCLUDED` and a reason, clients global);
  - `apps/api/src/domains/account_export/builder.py` (`_DECRYPTED_COLUMNS["external_access_grants"] = {"label_encrypted"}`);
  - `apps/api/src/domains/conversations/execution_models.py` (index `ix_conversation_executions_user_run`).
- Test:
  - `apps/api/tests/integration/domains/external_access/test_models_db.py`;
  - existing `test_user_data_map_guard.py`; `task db:migrate:replay-check`.

**Interfaces:**
- Produces: `ExternalAccessGrant`, `ExternalAccessToken`, `ExternalAccessClient` (SQLAlchemy 2
  `Mapped[...]`, columns exactly as spec §4.2).

- [ ] **Step 1: Write the failing test**

```python
@pytest.mark.integration
async def test_deleting_user_cascades_grants_and_tokens(db_session, user_factory) -> None:
    user = await user_factory()
    grant = ExternalAccessGrant(user_id=user.id, kind="personal_key", label_encrypted=encrypt_data("iPhone"),
                                access_level="standard", learns=True, resources=["https://api/mcp"])
    db_session.add(grant); await db_session.flush()
    db_session.add(ExternalAccessToken(grant_id=grant.id, user_id=user.id, kind="personal",
                                       token_hash="a" * 64, token_prefix="lak_abcdefgh"))
    await db_session.flush()
    await db_session.delete(user); await db_session.flush()
    assert (await db_session.scalar(select(func.count()).select_from(ExternalAccessToken))) == 0

@pytest.mark.integration
async def test_token_hash_is_unique(db_session, grant_factory) -> None: ...  # second insert raises IntegrityError
@pytest.mark.integration
async def test_account_deletion_purges_external_access_redis_families(redis_clean, deleted_user) -> None: ...  # no external_access:* key of the user survives the deletion purge
```

- [ ] **Step 2: Run** — `.venv/Scripts/pytest tests/integration/domains/external_access/test_models_db.py -v -m integration --no-cov`
  (on the host, testcontainers; memory `reference_integration_tests_never_in_api_container`).
  Expected: FAIL, missing models.
- [ ] **Step 3: Implement** the models (with `UUIDMixin`, `TimestampMixin`, `ondelete="CASCADE"`,
  `DateTime(timezone=True)`), the migration (`upgrade` and `downgrade`; one head) and the data-map
  entries.
- [ ] **Step 4: Run** the tests, `test_user_data_map_guard.py`, `task db:migrate:replay-check`.
  Expected: PASS; `alembic heads` prints one head.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 1.3: Vocabulary, principal and the personal-key service

**Files:**
- Create:
  - `apps/api/src/domains/external_access/scopes.py`;
  - `apps/api/src/domains/external_access/principal.py`;
  - `apps/api/src/domains/external_access/credentials.py`;
  - `apps/api/src/domains/external_access/repository.py` (`BaseRepository[ExternalAccessGrant]`).
- Test:
  - `apps/api/tests/unit/domains/external_access/test_scopes.py`;
  - `apps/api/tests/integration/domains/external_access/test_credentials_db.py`.

**Interfaces:**
- Produces:
  - `AccessScope`, `AccessLevel`, `CredentialKind` (spec §4.1);
  - `scopes_for(level: AccessLevel) -> frozenset[AccessScope]`;
  - `level_for(scopes: Iterable[str]) -> AccessLevel`;
  - `@dataclass(frozen=True) ExternalPrincipal(user_id: UUID, grant_id: UUID, kind: CredentialKind,
    client_id: str | None, scopes: frozenset[AccessScope], learns: bool, resources: frozenset[str])`,
    with `has(scope) -> bool`;
  - `hash_secret(raw: str) -> str`;
  - `async issue_personal_key(db, owner_id: UUID, *, label: str, level: AccessLevel, learns: bool) -> IssuedKey`;
  - `async rotate_personal_key(db, owner_id: UUID, grant_id: UUID) -> IssuedKey`;
  - `async revoke_grant(db, owner_id: UUID, grant_id: UUID, *, reason: str) -> None`;
  - `async list_grants(db, owner_id: UUID) -> list[GrantView]`;
  - `IssuedKey(grant: GrantView, secret: str)`; `GrantView` (Pydantic, `from_attributes`, no hash).

- [ ] **Step 1: Write the failing tests**

```python
def test_levels_map_to_spec_scopes() -> None:
    assert scopes_for(AccessLevel.READ) == {AccessScope.CONVERSE}
    assert scopes_for(AccessLevel.STANDARD) == {AccessScope.CONVERSE, AccessScope.ACT}
    assert scopes_for(AccessLevel.FULL) == {AccessScope.CONVERSE, AccessScope.ACT, AccessScope.CONFIRM}
    assert level_for(["assistant:converse", "assistant:confirm"]) is AccessLevel.READ  # confirm without act grants nothing more

@pytest.mark.integration
async def test_issue_shows_secret_once_and_stores_hash_only(db_session, user) -> None:
    issued = await issue_personal_key(db_session, user.id, label="iPhone", level=AccessLevel.STANDARD, learns=True)
    assert issued.secret.startswith("lak_") and len(issued.secret) >= 47
    row = await db_session.scalar(select(ExternalAccessToken))
    assert row.token_hash == hash_secret(issued.secret) and issued.secret not in row.token_prefix + row.token_hash

@pytest.mark.integration
async def test_issue_refuses_above_max_keys(db_session, user) -> None:
    for i in range(settings.external_access_max_keys_per_user):
        await issue_personal_key(db_session, user.id, label=f"k{i}", level=AccessLevel.READ, learns=True)
    with pytest.raises(ResourceConflictError):
        await issue_personal_key(db_session, user.id, label="extra", level=AccessLevel.READ, learns=True)

@pytest.mark.integration
async def test_rotate_revokes_previous_token(db_session, user) -> None: ...  # old secret's row revoked_at set; new secret valid; same grant_id
@pytest.mark.integration
async def test_revoke_revokes_every_token_of_grant(db_session, user) -> None: ...  # grant.revoked_at and every token.revoked_at set, reason "owner"
```

- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement**:
  - the issue, rotate and revoke paths lock the owner (`lock_active_owner`-style `SELECT … FOR UPDATE`
    on `users`, as in `ingestion/authority.py`) and commit once;
  - labels go through `encrypt_data`; the label is validated (1–128 characters, no NUL) through a
    centralized `raise_invalid_input`;
  - the secret is `EXTERNAL_ACCESS_KEY_PREFIX + secrets.token_urlsafe(32)`; `token_prefix` is
    `secret[:12]`;
  - `resources` default to `[rest_resource_uri(), mcp_resource_uri()]`, built from `settings.api_url`
    stripped of its trailing slash, in a small `resources.py` helper.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 1.4: The person's switch and the settings routes for keys

**Files:**
- Create:
  - `apps/api/src/domains/external_access/preferences.py`;
  - `apps/api/src/domains/external_access/settings_router.py`;
  - `apps/api/src/domains/external_access/schemas.py` (settings view and requests).
- Modify: `apps/api/src/api/v1/routes.py` (mount under `if getattr(settings, "external_access_enabled", False)`).
- Test: `apps/api/tests/integration/domains/external_access/test_settings_router.py`.

**Interfaces:**
- Produces:
  - `ExternalAccessPreferences(enabled: StrictBool = False)`, with `from_stored(value: object)`
    (fail closed);
  - `async set_external_access_enabled(db, owner_id: UUID, enabled: bool) -> ExternalAccessPreferences`;
  - routes:
    - `GET /api/v1/external-access` → `ExternalAccessView{enabled, capability_open, rest_url, mcp_url | None, oauth_enabled, grants: list[GrantView]}`;
    - `PATCH /api/v1/external-access/preferences` `{enabled}`;
    - `POST /api/v1/external-access/keys` (step-up) → `IssuedKeyView`;
    - `POST /api/v1/external-access/keys/{grant_id}/rotate` (step-up);
    - `DELETE /api/v1/external-access/grants/{grant_id}` → 204;
  - every route uses `Depends(get_current_active_session)` or `require_recent_step_up`, has a
    response model and `Cache-Control: no-store`, and is rate-limited with
    `create_user_rate_limiter("external_access", RATE_LIMIT_PER_MINUTE_DEFAULT)`.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.integration
async def test_create_key_requires_step_up(client_with_session) -> None:
    r = await client_with_session.post("/api/v1/external-access/keys", json={"label": "iPhone", "level": "standard", "learns": True})
    assert r.status_code == 403 and r.json()["detail"]["error"] == "step_up_required"

@pytest.mark.integration
async def test_unreadable_preferences_read_as_disabled(db_session, user) -> None:
    user.external_access_preferences = {"enabled": "yes"}
    assert ExternalAccessPreferences.from_stored(user.external_access_preferences).enabled is False

@pytest.mark.integration
async def test_switch_off_keeps_grants(client_with_step_up) -> None: ...  # PATCH enabled=false; GET still lists grants (ADR-280)
@pytest.mark.integration
async def test_revoke_other_users_grant_hides_existence(client_with_session, other_grant) -> None: ...  # 404
```

- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement**, following `sms/management_commands.set_sms_preference`:
  - write a **new** dict (`user.external_access_preferences = {**old, "enabled": v}`; never mutate the
    JSONB in place);
  - capability checked with `require_capability_fresh(db, PlatformCapability.EXTERNAL_ACCESS)`;
  - ownership checked with `check_resource_ownership(..., hide_existence=True)`.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

---

## Phase 2 — Entry door

### Task 2.1: Bearer authentication and the last-used stamp

**Files:**
- Create: `apps/api/src/domains/external_access/authentication.py`.
- Test:
  - `apps/api/tests/unit/domains/external_access/test_extract_bearer.py`;
  - `apps/api/tests/integration/domains/external_access/test_authentication_db.py`.

**Interfaces:**
- Consumes: Task 1.3 (`hash_secret`, models), Task 1.4 (`ExternalAccessPreferences`).
- Produces:
  - `extract_bearer(authorization: str | None) -> str | None` (`Bearer <token>` only, case-insensitive
    scheme, trimmed);
  - `async authenticate_bearer(authorization: str | None, *, resource: str, challenge: BearerChallenge) -> ExternalPrincipal`,
    where `BearerChallenge(realm: str = "LIA", resource_metadata: str | None = None, scope: str | None = None)`
    is rendered by `raise_bearer_auth_failed_with(challenge)`, a new raiser in `core/exceptions.py`
    that keeps the `WWW-Authenticate` format of RFC 6750 / 9728;
  - `async stamp_last_used(grant_id: UUID) -> None` (best effort).

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("header,expected", [(None, None), ("", None), ("Basic x", None),
    ("Bearer lak_abc", "lak_abc"), ("bearer   lak_abc  ", "lak_abc"), ("lak_abc", None)])
def test_extract_bearer(header, expected) -> None:
    assert extract_bearer(header) == expected

@pytest.mark.integration
async def test_revoked_key_refused_on_next_call(issued_key) -> None:
    await revoke_grant(...)
    with pytest.raises(AuthenticationError) as e:
        await authenticate_bearer(f"Bearer {issued_key.secret}", resource=mcp_resource_uri(), challenge=BearerChallenge())
    assert e.value.headers["WWW-Authenticate"].startswith('Bearer realm="LIA"')

@pytest.mark.integration
async def test_switch_off_answers_403_disabled(issued_key, user) -> None: ...  # error_code external_access_disabled
@pytest.mark.integration
async def test_resource_not_in_grant_is_refused(oauth_grant_for_mcp_only) -> None: ...  # REST resource → 401
@pytest.mark.integration
async def test_expired_access_token_refused(expired_oauth_token) -> None: ...
@pytest.mark.integration
async def test_stamp_never_fails_the_request(monkeypatch, issued_key) -> None: ...  # DB error in stamp → principal still returned
@pytest.mark.integration
async def test_no_session_held_after_authentication(pg_activity, issued_key) -> None: ...  # no "idle in transaction" row for the app
```

- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement**:
  - one `get_db_context()` read joining token, grant and user (active, not deleted), and the
    preferences;
  - the session is closed before returning;
  - the stamp runs through `safe_fire_and_forget`, on its own session with `SET LOCAL lock_timeout`
    from `DATABASE_LOCK_TIMEOUT_MS`, at most once a minute per grant (Redis `SET NX EX 60` in
    `external_access:stamp`).
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 2.2: Admission — rate buckets and usage limits

**Files:**
- Create: `apps/api/src/domains/external_access/admission.py`.
- Test: `apps/api/tests/integration/domains/external_access/test_admission.py`.

**Interfaces:**
- Produces: `async require_external_admission(principal: ExternalPrincipal) -> None`. It raises:
  - `RateLimitError` with `Retry-After` when a bucket is over;
  - `ExternalServiceError("external_access", detail="admission_unavailable", headers={"Retry-After": "60"})`
    when Redis fails;
  - the usage-limit refusal through `raise_for_blocked_verdict` (429).

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.integration
async def test_grant_minute_bucket(principal, redis_clean) -> None:
    for _ in range(settings.external_access_requests_per_minute_per_grant):
        await require_external_admission(principal)
    with pytest.raises(RateLimitError):
        await require_external_admission(principal)

@pytest.mark.integration
async def test_redis_down_fails_closed(principal, broken_redis) -> None:
    with pytest.raises(ExternalServiceError) as e:
        await require_external_admission(principal)
    assert e.value.headers["Retry-After"] == "60"

@pytest.mark.integration
async def test_usage_limit_refused_before_any_turn(principal, blocked_user) -> None: ...
```

- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** with `get_rate_limiter()` and `acquire(key, limit, window, fail_open=False)`,
  for three keys: `external_access:rate:grant:{grant}:m`, `…:grant:{grant}:d`, `…:user:{user}:m`.
  Then `UsageLimitService.check_user_allowed`.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 2.3: Discussion resolution

**Files:**
- Create: `apps/api/src/domains/external_access/discussions.py`.
- Modify: `apps/api/src/domains/conversations/catalogue_repository.py`
  (`list_secondary_titles(owner_id) -> list[tuple[UUID, str, int, datetime]]`, non-deleted secondary
  discussions only).
- Test:
  - `apps/api/tests/unit/domains/external_access/test_discussion_names.py`;
  - `apps/api/tests/integration/domains/external_access/test_discussions_db.py`.

**Interfaces:**
- Produces:
  - `normalize_discussion_title(text: str) -> str`;
  - `async resolve_discussion(owner_id: UUID, reference: str | None, *, create_if_missing: bool, language: str, request_id: UUID) -> ResolvedDiscussion`;
  - `ResolvedDiscussion(ref: ConversationRef, view: DiscussionView)`;
  - `DiscussionView(id: UUID, kind: Literal["main", "secondary"], title: str | None, updated_at: datetime)`;
  - errors raised through new centralized raisers in `core/exceptions_domains.py`:
    `raise_discussion_not_found()` (404), `raise_discussion_ambiguous(candidates)` (409, with
    `detail.candidates`).

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("a,b", [("Maison", "maison"), ("  Maison   bleue ", "maison bleue"), ("ＭＡＩＳＯＮ", "maison")])
def test_titles_normalize_equal(a, b) -> None:
    assert normalize_discussion_title(a) == normalize_discussion_title(b)

def test_accents_are_kept_distinct() -> None:  # NFKC + casefold, no accent folding: « Été » ≠ « Ete »
    assert normalize_discussion_title("Été") != normalize_discussion_title("Ete")

@pytest.mark.integration
async def test_empty_reference_is_main(user) -> None: ...
@pytest.mark.integration
async def test_uuid_of_other_owner_is_404(user, other_discussion) -> None: ...
@pytest.mark.integration
async def test_placeholder_titles_are_ambiguous(user, two_untitled_annexes) -> None:
    with pytest.raises(ResourceConflictError) as e:
        await resolve_discussion(user.id, APIMessages.conversation_untitled(), create_if_missing=False, language="fr", request_id=uuid4())
    assert len(e.value.detail["candidates"]) == 2

@pytest.mark.integration
async def test_create_if_missing_is_idempotent_on_request_id(user) -> None: ...  # same request_id → same annex
@pytest.mark.integration
async def test_create_refused_when_secondary_disabled(user, monkeypatch) -> None: ...
```

- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement**:
  - `unicodedata.normalize("NFKC")`, then `casefold()`, then `" ".join(text.split())`;
  - comparison in Python;
  - creation through `ConversationCatalogueService.create_secondary(ConversationCreateRequest(request_id=…, title=…))`.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

---

## Phase 3 — Shared seams (characterize first)

### Task 3.1: The answer surface replaces `plain_surface_ctx`

**Files:**
- Modify:
  - `apps/api/src/domains/agents/api/run_origin.py` (`AnswerSurface`, `answer_surface_ctx`,
    `answer_surface() -> AnswerSurface | None`, `renders_markup() -> bool`; the old name removed);
  - `apps/api/src/domains/agents/drafts/card_html.py`;
  - `apps/api/src/domains/agents/api/turn_preparation.py`;
  - `apps/api/src/domains/agents/api/channel_gateway.py` (sets `AnswerSurface.TELEGRAM`).
- Test:
  - `apps/api/tests/unit/domains/agents/api/test_run_origin.py` (extend);
  - Telegram characterization: `tests/unit/domains/channels/…` existing suites.

**Interfaces:**
- Produces: `AnswerSurface(StrEnum)` with `TELEGRAM = "telegram"` and `EXTERNAL = "external"`;
  `answer_surface_ctx: ContextVar[AnswerSurface | None]`.

- [ ] **Step 1: Write the failing tests**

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

- [ ] **Step 2: Run** them and the existing Telegram tests. Expected: the new tests FAIL; the
  existing ones PASS (characterization).
- [ ] **Step 3: Implement** the replacement; every reader goes through `renders_markup()`.
- [ ] **Step 4: Run** `task test:backend:unit:fast`. Expected: PASS, Telegram suites unchanged.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 3.2: One answer-text door

**Files:**
- Create: `apps/api/src/domains/agents/display/answer_text.py`.
- Modify: `apps/api/src/infrastructure/channels/telegram/formatter.py` (imports
  `answer_markdown` / `strip_html_cards` from the new module; no second copy).
- Test: `apps/api/tests/unit/domains/agents/display/test_answer_text.py` (existing formatter tests
  moved or extended).

**Interfaces:**
- Produces: `answer_markdown(content: str) -> str`, `strip_html_cards(text: str) -> str`,
  `answer_plain_text(content: str) -> str`. Lazy import of the HTML door, as in `plain_text.py`, so
  infrastructure can import the module.

- [ ] **Step 1: Write the failing tests**

```python
def test_cards_are_left_out_and_prose_kept() -> None:
    content = "Demain : **réunion** à 9 h.\n\n<div class=\"lia-response-wrapper\"><div>card</div></div>"
    assert answer_plain_text(content) == "Demain : réunion à 9 h."

def test_html_document_becomes_text() -> None: ...  # an html display-mode document flattens to its words
def test_formatter_reexports_one_implementation() -> None:
    from src.infrastructure.channels.telegram import formatter
    assert formatter.answer_markdown is answer_markdown
```

- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** by moving the code (same bodies) and pointing the formatter at it.
- [ ] **Step 4: Run** the new and existing formatter tests. Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 3.3: Plain answers per interaction, and the confirmation kinds

**Files:**
- Create: `apps/api/src/domains/agents/services/hitl/plain_answers.py`.
- Modify:
  - `apps/api/src/infrastructure/channels/telegram/hitl_keyboard.py` (reads `PLAIN_ANSWERS`;
    `assert_keyboard_completeness` delegates);
  - the startup step that calls the assert.
- Test: `apps/api/tests/unit/domains/agents/services/hitl/test_plain_answers.py`.

**Interfaces:**
- Produces:
  - `PLAIN_ANSWERS: Mapping[str, tuple[str, str] | None]` (the current `_HITL_TYPE_BUTTONS` values,
    unchanged);
  - `CONFIRMATION_KINDS: frozenset[str] = {"plan_approval", "destructive_confirm", "for_each_confirmation", "draft_critique", "tool_confirmation", "edit_confirmation"}`;
  - `answers_for(kind: str) -> tuple[str, str] | None`;
  - `assert_plain_answers_complete(kinds: Iterable[str]) -> None`.

- [ ] **Step 1: Write the failing tests**

```python
def test_every_interaction_type_declared() -> None:
    assert_plain_answers_complete(t.value for t in HitlInteractionType)

def test_confirmation_kinds_are_declared_kinds() -> None:
    assert CONFIRMATION_KINDS <= {t.value for t in HitlInteractionType}

def test_draft_answers_unchanged() -> None:
    assert answers_for("draft_critique") == ("confirm", "cancel") and answers_for("clarification") is None
```

- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** the move; Telegram keeps its labels.
- [ ] **Step 4: Run** this test and the Telegram keyboard tests. Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 3.4: External access context, provenance stamp and the read-only catalogue

**Files:**
- Create: `apps/api/src/domains/agents/api/access_scope.py`.
- Modify:
  - `apps/api/src/domains/agents/api/run_origin.py` (`with_origin_stamp` adds the access stamp);
  - `apps/api/src/domains/agents/registry/catalogue.py` (`is_offerable_read_only`);
  - `apps/api/src/domains/agents/services/turn_catalogue.py` (fifth filter, documented in the module
    docstring);
  - `apps/api/tests/unit/domains/agents/api/test_archive_rows_are_stamped_guard.py` (extended).
- Test:
  - `apps/api/tests/unit/domains/agents/api/test_access_scope.py`;
  - `apps/api/tests/unit/domains/agents/services/test_turn_catalogue_read_only.py`.

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) ExternalAccessContext(grant_id: UUID, kind: str, level: str, learns: bool)`;
  - `external_access_ctx: ContextVar[ExternalAccessContext | None]`;
  - `current_external_access() -> ExternalAccessContext | None`;
  - `is_offerable_read_only(manifest: ToolManifest) -> bool`.

- [ ] **Step 1: Write the failing tests**

```python
def test_stamp_added_on_a_new_dict() -> None:
    token = external_access_ctx.set(ExternalAccessContext(uuid4(), "personal_key", "standard", True))
    try:
        original = {"run_id": "r"}
        stamped = with_origin_stamp(original)
        assert stamped is not original and stamped["external_access"]["kind"] == "personal_key"
        assert "hidden" not in stamped
    finally:
        external_access_ctx.reset(token)

def test_read_only_turn_offers_no_acting_tool(registry_snapshot) -> None:
    offered = filter_for_access(registry_snapshot, level="read")
    assert offered and all(m.mutation_policy not in ACTING_POLICIES for m in offered)
    assert any(m.name == "send_email_tool" for m in registry_snapshot) and all(m.name != "send_email_tool" for m in offered)

def test_standard_level_is_not_filtered(registry_snapshot) -> None:
    assert filter_for_access(registry_snapshot, level="standard") == registry_snapshot
```

- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement**:
  - the filter runs last in `build_turn_catalogue`, only when `current_external_access()` is set and
    its level is `read`;
  - the stamp is `{**metadata, "external_access": {"grant_id": str(...), "kind": ...}}`.
- [ ] **Step 4: Run** these and the stamped-rows guard. Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 3.5: `StreamRequest` carries position, structured decision and cancellability

**Files:**
- Modify: `apps/api/src/infrastructure/scheduler/out_of_turn_run.py` (fields `browser_context`,
  `hitl_decision`, `cancellable`; passed in `_one_attempt` and `_drive_admitted`).
- Test:
  - `apps/api/tests/unit/infrastructure/scheduler/test_out_of_turn_run_fields.py`;
  - `task test:backend:agents`.

**Interfaces:**
- Produces:
  - `StreamRequest.browser_context: BrowserContext | None = None`;
  - `StreamRequest.hitl_decision: Mapping[str, str] | None = None`;
  - `StreamRequest.cancellable: bool = False`.

- [ ] **Step 1: Write the failing test**

```python
async def test_fields_reach_stream_chat_response(fake_agent_service) -> None:
    request = make_stream_request(browser_context=BrowserContext(geolocation=BrowserGeolocation(lat=1, lon=2)),
                                  hitl_decision={"message_id": "hitl_x", "action": "confirm"}, cancellable=True)
    await _one_attempt(request, attempt=1)
    kwargs = fake_agent_service.last_call_kwargs
    assert kwargs["browser_context"].geolocation.lat == 1 and kwargs["hitl_decision"]["action"] == "confirm"

async def test_cancellable_reaches_admission(fake_internal_turn) -> None: ...  # internal_turn called with cancellable=True
```

- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** the pass-through. `internal_turn(…, cancellable=request.cancellable)`.
- [ ] **Step 4: Run** the test, then `grep -rn "stream_chat_response" apps/api/tests/agents/` to
  update the fakes' accepted kwargs, then `task test:backend:agents`.
  Expected: PASS (skill `lia-agent-tool`: the trap that struck three times).
- [ ] **Step 5: Checkpoint** — no git action.

---

## Phase 4 — Core

### Task 4.1: Handles and idempotency

**Files:**
- Create:
  - `apps/api/src/domains/external_access/handles.py`;
  - `apps/api/src/domains/external_access/idempotency.py`.
- Test:
  - `apps/api/tests/unit/domains/external_access/test_handles.py`;
  - `apps/api/tests/integration/domains/external_access/test_idempotency.py`.

**Interfaces:**
- Produces:
  - `RequestHandle(user_id, grant_id, conversation_id, revision, run_id, stream_id, issued_at)`;
  - `seal_handle(h: RequestHandle) -> str`; `open_handle(token: str, principal: ExternalPrincipal) -> RequestHandle`,
    which raises `raise_request_unknown()` (404);
  - `async claim_idempotency(user_id: UUID, key: str, payload_digest: str) -> IdempotencyClaim`,
    returning one of `NEW`, `REPLAY(handle)`, `IN_PROGRESS` or `MISMATCH`;
  - `async bind_idempotency(user_id: UUID, key: str, handle: str) -> None`.

- [ ] **Step 1: Write the failing tests**

```python
def test_handle_round_trip_and_binding(principal) -> None:
    h = make_handle(principal)
    assert open_handle(seal_handle(h), principal) == h

def test_tampered_handle_is_unknown(principal) -> None: ...      # one char flipped → 404
def test_other_grant_cannot_open(principal, other_principal) -> None: ...
def test_expired_handle_is_unknown(principal, freezer) -> None: ...  # issued_at + TTL + 1 s

@pytest.mark.integration
async def test_same_key_same_payload_replays(redis_clean) -> None: ...
@pytest.mark.integration
async def test_same_key_other_payload_mismatch(redis_clean) -> None: ...
```

- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement**:
  - handles: JSON → `encrypt_data`, then `decrypt_data` → validate; age compared on absolute UTC
    instants;
  - idempotency key: `external_access:idem:{user}:{sha256(key)}`; value JSON
    `{"digest": …, "handle": …}`; `SET NX EX` with `EXTERNAL_ACCESS_IDEMPOTENCY_TTL_SECONDS`.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 4.2: Facts and the status decision table

**Files:**
- Create:
  - `apps/api/src/domains/external_access/views.py`;
  - `apps/api/src/domains/external_access/observation.py`.
- Modify:
  - `apps/api/src/domains/conversations/message_readers.py` (declare `external_access/observation.py`
    as `VISIBLE_ONLY`);
  - `apps/api/src/domains/conversations/execution_repository.py`
    (`latest_for_run(user_id, run_id) -> ExecutionFacts | None`, using the new index).
- Test:
  - `apps/api/tests/unit/domains/external_access/test_derive_turn_status.py`;
  - `apps/api/tests/integration/domains/external_access/test_collect_turn_facts.py`.

**Interfaces:**
- Produces:
  - `TurnStatus`, `QuestionView`, `AnswerText`, `ErrorView`, `TurnView` (spec §6.4, with
    `Field(description=…)` on every field);
  - `TurnFacts(revision_now, active_run_id, active_phase, latest_end, pending, answer_row)`;
  - `derive_turn_status(facts: TurnFacts, handle: RequestHandle, *, principal: ExternalPrincipal, language: str) -> TurnView`
    (pure);
  - `async collect_turn_facts(handle: RequestHandle) -> TurnFacts`;
  - `question_view(pending: Mapping[str, Any], principal, discussion, language) -> QuestionView`
    (uses `answers_for`, `CONFIRMATION_KINDS`, `answer_plain_text`, and `confirm_url` built from
    `settings.frontend_url`).

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("facts,status,code", [
    (facts(revision_now=2), TurnStatus.UNKNOWN, "discussion_reset"),
    (facts(active_run_id=RUN), TurnStatus.RUNNING, None),
    (facts(active_run_id=RUN, active_phase="recovering"), TurnStatus.UNKNOWN, "recovering"),
    (facts(pending=pending(run_id=RUN)), TurnStatus.QUESTION, None),
    (facts(answer_row=row()), TurnStatus.ANSWERED, None),
    (facts(answer_row=row(interrupted=True)), TurnStatus.FAILED, "interrupted"),
    (facts(latest_end="interrupted"), TurnStatus.FAILED, "interrupted"),
    (facts(latest_end="unstarted"), TurnStatus.FAILED, "not_started"),
    (facts(latest_end="normal"), TurnStatus.UNKNOWN, "no_answer_recorded"),
    (facts(), TurnStatus.UNKNOWN, "not_found"),
])
def test_status_table(facts, status, code, handle, principal) -> None:
    view = derive_turn_status(facts, handle, principal=principal, language="fr")
    assert view.status is status and (view.error.code if view.error else None) == code

def test_question_is_answerable_only_with_scope(standard_principal, full_principal) -> None:
    p = pending(kind="draft_critique")
    assert question_view(p, standard_principal, DISCUSSION, "fr").answerable_here is False
    assert question_view(p, full_principal, DISCUSSION, "fr").answerable_here is True

@pytest.mark.integration
async def test_hitl_question_row_is_not_an_answer(db_with_question_row) -> None: ...  # kind decides, not run_id (ADR-276)
```

- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement**:
  - the table in rule order (spec §6.6);
  - `collect_turn_facts` uses one short session per read and the strict pending read
    `check_pending_hitl_uncached(runtime_id, raise_on_error=True)`.
- [ ] **Step 4: Run** these and the message-readers guard. Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 4.3: The runner `run_external_turn`

**Files:**
- Create: `apps/api/src/infrastructure/scheduler/external_turn_run.py`.
- Test: `apps/api/tests/unit/infrastructure/scheduler/test_external_turn_run.py`.

**Interfaces:**
- Consumes: Tasks 3.1, 3.4, 3.5; `stream_instruction`, `resolve_run_context`, `unattended_turn_seconds`.
- Produces:
  - `ExternalTurnRequest` (spec §7);
  - `async run_external_turn(request: ExternalTurnRequest) -> RunResult | None` (None means the wait
    elapsed and the turn keeps running);
  - `build_stream_request(request: ExternalTurnRequest) -> StreamRequest` (pure, tested).

- [ ] **Step 1: Write the failing tests**

```python
def test_stream_request_matches_spec(external_request) -> None:
    s = build_stream_request(external_request)
    assert s.display_mode == "markdown" and s.max_attempts == 1 and s.cancellable is True
    assert s.spoken_by_person is True and s.execution_mode == external_request.context.execution_mode
    assert s.timeout_seconds == unattended_turn_seconds(settings.external_access_run_timeout_seconds)

def test_automation_credential_runs_as_automated(external_request) -> None:
    s = build_stream_request(replace(external_request, principal=replace(external_request.principal, learns=False)))
    assert s.spoken_by_person is False

async def test_wait_elapsed_returns_none_and_turn_continues(slow_stream_instruction) -> None:
    result = await run_external_turn(replace(REQ, wait_seconds=0))
    assert result is None and not slow_stream_instruction.cancelled

async def test_surface_and_access_contexts_reset_after_run(fake_stream_instruction) -> None: ...  # inside: EXTERNAL + context set; after: both None
async def test_busy_waits_admission_then_reports_busy(busy_stream_instruction) -> None: ...  # BUSY after EXTERNAL_ACCESS_ADMISSION_WAIT_SECONDS
```

- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement**:
  - the supervised task, as in `voice_delegation.delegate`: `safe_fire_and_forget`, then
    `asyncio.timeout(wait)` around `asyncio.shield`;
  - the admission retry loop on `RunOutcome.BUSY`;
  - the ContextVars are set **inside** the supervised task and reset in `finally`.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 4.4: `ExternalTurnService`

**Files:**
- Create: `apps/api/src/domains/external_access/turns.py`.
- Test:
  - `apps/api/tests/unit/domains/external_access/test_turns.py`;
  - `apps/api/tests/integration/domains/external_access/test_turns_flow.py` (stubbed graph).

**Interfaces:**
- Consumes: Tasks 2.1–2.3, 3.3, 4.1–4.3.
- Produces: `ExternalTurnService` with `submit`, `answer`, `observe`, `cancel` and `discussions`
  (signatures in spec §6); `SubmitCommand`, `AnswerCommand`; `view_from_result(result, handle,
  principal, discussion, language) -> TurnView`.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.integration
async def test_submit_never_answers_a_pending_question(service, principal, discussion_with_pending) -> None:
    view = await service.submit(principal, SubmitCommand(text="allume la lumière", discussion=None, transport="rest"))
    assert view.status is TurnStatus.QUESTION_PENDING and view.question is not None
    assert stream_instruction_calls() == 0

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
    assert observed.status is TurnStatus.ANSWERED and observed.answer.text == "Il fera 12 °C."

@pytest.mark.integration
async def test_decision_needs_confirm_scope(service, standard_principal, pending_draft) -> None: ...  # 403 insufficient_scope
@pytest.mark.integration
async def test_second_answer_to_same_question_observes_first(service, full_principal, pending_draft) -> None: ...
@pytest.mark.integration
async def test_stale_question_id_is_expired(service, full_principal, pending_draft) -> None: ...  # 409 question_expired
@pytest.mark.integration
async def test_sync_and_observed_views_agree(scenario) -> None: ...  # view_from_result == derive_turn_status for every fixture scenario
@pytest.mark.integration
async def test_discussion_reset_between_resolution_and_admission_is_409(service, principal, reset_race) -> None: ...  # error_code discussion_changed, nothing archived
@pytest.mark.integration
async def test_cancel_signals_stop_and_observes(service, principal, slow_graph) -> None: ...  # request_cancel(stream_id) sent; observe → FAILED "interrupted" once the run closes
```

- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** the flows of spec §6.2–§6.7. Language: `resolve_language(user.language)`
  inside `language_scope`, so refusal messages speak the person's language.
- [ ] **Step 4: Run** the unit and integration suites. Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

---

## Phase 5 — REST adapter

### Task 5.1: Router, schemas, content negotiation and wiring

**Files:**
- Create:
  - `apps/api/src/domains/external_access/router.py`;
  - `apps/api/src/domains/external_access/rest_schemas.py`.
- Modify:
  - `apps/api/src/api/v1/routes.py`;
  - `apps/api/src/core/i18n_api_messages.py` (messages of every `error_code` in six languages);
  - `apps/api/tests/unit/test_demo_instance_exposed_routes.py` (unchanged list, proving the router
    is absent on the demo).
- Test:
  - `apps/api/tests/integration/domains/external_access/test_rest_api.py`;
  - `apps/api/tests/unit/domains/external_access/test_rest_status_mapping.py`.

**Interfaces:**
- Produces the routes of spec §9 and `status_code_for(view: TurnView) -> int` (pure).

- [ ] **Step 1: Write the failing tests**

```python
def test_status_mapping() -> None:
    assert status_code_for(view(TurnStatus.ANSWERED)) == 200
    assert status_code_for(view(TurnStatus.RUNNING)) == 202
    assert status_code_for(view(TurnStatus.BUSY)) == 409
    assert status_code_for(view(TurnStatus.REFUSED)) == 429

@pytest.mark.integration
async def test_plain_text_in_and_out(api, key) -> None:
    r = await api.post("/api/v1/assistant/messages", content="Quelle heure est-il ?",
                       headers={"Authorization": f"Bearer {key}", "Content-Type": "text/plain; charset=utf-8", "Accept": "text/plain"})
    assert r.status_code == 200 and r.headers["X-LIA-Status"] == "answered" and r.text
    assert r.headers["Cache-Control"] == "no-store"

@pytest.mark.integration
async def test_running_has_location_and_retry_after(api, key, slow_graph) -> None: ...
@pytest.mark.integration
async def test_token_in_query_is_ignored(api, key) -> None: ...  # ?access_token=… → 401
@pytest.mark.integration
async def test_foreign_origin_gets_no_cors_header(api, key) -> None: ...  # Origin: https://evil.example → no Access-Control-Allow-Origin
@pytest.mark.integration
async def test_unknown_field_is_422(api, key) -> None: ...
@pytest.mark.integration
async def test_answer_endpoint_decision_resumes(api, full_key, pending_draft) -> None: ...  # POST /questions/{id}/answer {"decision": "confirm"} → 200 answered
@pytest.mark.integration
async def test_delete_request_cancels(api, key, slow_graph) -> None: ...  # DELETE /requests/{handle} → 202, cancel signal sent
@pytest.mark.integration
async def test_discussions_lists_main_first(api, key, annexes) -> None: ...  # [main, then annexes by updated_at desc], titles as typed
```

- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement**:
  - authentication by a dependency that calls `authenticate_bearer(…, resource=rest_resource_uri())`,
    then `require_external_admission`;
  - body read bounded at 16 KiB through `infrastructure/multipart_upload`-style bounded reading;
  - mounted under the capability guard and the `external_access_enabled` flag.
- [ ] **Step 4: Run** these, the demo-routes guard, and `task lint:backend`. Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 5.2: Metrics, logs, dashboard and alerts

**Files:**
- Create:
  - `apps/api/src/infrastructure/observability/metrics_external_access.py`;
  - `docs/runbooks/alerts/ExternalAccessCredentialReuseDetected.md`;
  - `docs/runbooks/alerts/ExternalAccessAuthRefusalsHigh.md`.
- Modify:
  - `infrastructure/observability/grafana/dashboards/12-channels.json` (« External access » row,
    `… or vector(0)`, `"noValue": "0"`);
  - the Prometheus alert rules file (both alerts, `runbook` annotations).
- Test: existing `test_metric_coverage_ratchet_guard.py`, `test_alerted_series_exported_at_zero_guard.py`,
  `test_log_content_guard.py`, `test_alerts_core_guard`.

- [ ] **Step 1:** Add the metrics of spec §14 with bounded labels (`transport` in {rest, mcp},
  `outcome` = `TurnStatus` values, `reason`, `bucket` and `event` from closed enums), exported at
  zero. Wire them in Tasks 2.1, 2.2 and 4.4 (one counter call per outcome).
- [ ] **Step 2: Run** the guards. Expected: FAIL until the panels and alerts exist.
- [ ] **Step 3:** Add the panels, the alerts and the runbooks.
- [ ] **Step 4: Run** the guards. Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

---

## Phase 6 — Answer quality on plain surfaces (D4)

### Task 6.1: The `answer_surface` context section

**Files:**
- Create: `apps/api/src/domains/agents/prompts/v1/answer_surface_lines.txt`.
- Modify:
  - `apps/api/src/domains/agents/prompts/v1/response_context_sections.txt` (the line of spec §8,
    before `user_query`);
  - `apps/api/src/domains/agents/prompts/__init__.py` (producer `"answer_surface": answer_surface_line()`;
    `PromptName` gains `answer_surface_lines`).
- Test: `apps/api/tests/unit/domains/agents/prompts/test_answer_surface_section.py`; existing
  `test_prompt_placeholders_are_produced.py`.

**Interfaces:**
- Produces: `answer_surface_line() -> str`, empty when `answer_surface()` is None, else the lines-file
  entry for the surface.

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
    assert split_at_marker(web)[0] == split_at_marker(ext)[0]   # ADR-309: the cached prefix does not move
```

- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement**: the lines file is read through `parse_prompt_sections(load_prompt("answer_surface_lines"), 2)`.
- [ ] **Step 4: Run** these and the prompt guards. Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 6.2: Measure, then settle the wording (S5, paid, owner's budget)

- [ ] **Step 1:** With the budget approved in Task 0.3, run the corpus against the dev stack in three
  modes (`cards` + strip, `markdown`, `markdown` + section), on a test account (never the owner's).
- [ ] **Step 2:** Record, per mode, the share of expected facts present in the text, and the output
  tokens.
- [ ] **Step 3:** Keep the section if it raises completeness without exceeding +15 % output tokens.
  Otherwise adjust the wording once and re-measure. Report both runs to the owner.
- [ ] **Step 4: Checkpoint** — no git action.

---

## Phase 7 — MCP server

### Task 7.1: Verifier, app, mount and lifespan

**Files:**
- Create:
  - `apps/api/src/domains/external_access/mcp/__init__.py`;
  - `apps/api/src/domains/external_access/mcp/verifier.py`;
  - `apps/api/src/domains/external_access/mcp/app.py`.
- Modify:
  - `apps/api/src/main.py` (mount `/mcp` under the two flags; the lifespan calls the new startup
    step);
  - `apps/api/src/infrastructure/startup/integrations.py` (start and stop the SDK session manager);
  - `apps/api/src/infrastructure/startup/shutdown.py`.
- Test: `apps/api/tests/integration/domains/external_access/mcp/test_mcp_transport.py`.

**Interfaces:**
- Consumes: Lot 0 findings; Task 2.1.
- Produces:
  - `ExternalAccessTokenVerifier.verify_token(token: str) -> AccessToken | None`;
  - `build_mcp_server() -> MCPServer`;
  - `build_mcp_app() -> Starlette`.

- [ ] **Step 1: Write the failing tests** (SDK client over `ASGITransport`)

```python
@pytest.mark.integration
async def test_unauthenticated_call_is_401_with_challenge(mcp_http) -> None:
    r = await mcp_http.post("/mcp", json=modern_request("tools/list"), headers=modern_headers("tools/list"))
    assert r.status_code == 401 and r.headers["WWW-Authenticate"].startswith("Bearer")

@pytest.mark.integration
async def test_modern_tools_list_with_key(mcp_client_modern) -> None:
    tools = await mcp_client_modern.list_tools()
    assert [t.name for t in tools.tools] == sorted(t.name for t in tools.tools)  # deterministic order

@pytest.mark.integration
async def test_legacy_initialize_then_list(mcp_client_legacy) -> None: ...
@pytest.mark.integration
async def test_bad_origin_is_403(mcp_http, key) -> None: ...
@pytest.mark.integration
async def test_header_mismatch_is_32020(mcp_http, key) -> None: ...
@pytest.mark.integration
async def test_oauth_token_for_other_resource_refused(mcp_http, rest_only_token) -> None: ...
```

- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** per spec §10.1 and §10.5 (no PRM yet; PRM comes in Task 8.1).
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 7.2: The five tools

**Files:**
- Create:
  - `apps/api/src/domains/external_access/mcp/tools.py`;
  - `apps/api/src/domains/agents/prompts/v1/mcp_server_tool_lines.txt`.
- Test: `apps/api/tests/integration/domains/external_access/mcp/test_mcp_tools.py`.

**Interfaces:**
- Consumes: Task 4.4.
- Produces: tools `ask_lia`, `get_lia_result`, `answer_lia_question`, `cancel_lia_request` and
  `list_lia_discussions`, with the arguments, annotations, `outputSchema` and per-principal listing
  of spec §10.2.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.integration
async def test_read_principal_does_not_see_answer_tool(mcp_client_read) -> None:
    names = {t.name for t in (await mcp_client_read.list_tools()).tools}
    assert "answer_lia_question" not in names and "ask_lia" in names

@pytest.mark.integration
async def test_ask_returns_structured_view(mcp_client_full, fast_graph) -> None:
    result = await mcp_client_full.call_tool("ask_lia", {"message": "Quel temps demain ?"})
    assert result.structuredContent["status"] == "answered" and result.content[0].text

@pytest.mark.integration
async def test_annotations_follow_level(mcp_client_read, mcp_client_full) -> None: ...
@pytest.mark.integration
async def test_busy_is_tool_error_not_protocol_error(mcp_client_full, busy_graph) -> None: ...  # isError=True, status busy
```

- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement**:
  - the tools call `ExternalTurnService` only, with the principal built from the verified
    `AccessToken`;
  - the output schema is generated from `TurnView.model_json_schema()`.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 7.3: Confirmations through MRTR, and the scope challenge

**Files:**
- Create:
  - `apps/api/src/domains/external_access/mcp/confirmations.py`;
  - `apps/api/src/domains/external_access/mcp/scope_challenge.py` (ASGI middleware).
- Test: `apps/api/tests/integration/domains/external_access/mcp/test_mcp_confirmations.py`.

**Interfaces:**
- Produces:
  - `decide_question_result(view: TurnView, principal, capabilities: ClientCapabilities | None) -> CallToolResult | InputRequiredResult`
    (pure table of spec §10.3);
  - `answer_from_input(responses: InputResponses, state: QuestionState) -> AnswerCommand | None`;
  - `ScopeChallengeMiddleware`.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("level,caps,expected", [
    ("full", caps(form=True), "form"), ("standard", caps(url=True), "url"),
    ("standard", caps(form=True), "complete"), ("full", caps(), "complete")])
def test_question_result_table(level, caps, expected, draft_question_view) -> None:
    result = decide_question_result(draft_question_view, principal(level), caps)
    assert kind_of(result) == expected

@pytest.mark.integration
async def test_form_round_trip_confirms_once(mcp_client_full_form, pending_draft_graph) -> None:
    first = await mcp_client_full_form.call_tool_raw("ask_lia", {"message": "Envoie le mail à Paul"})
    assert first.resultType == "input_required"
    done = await mcp_client_full_form.retry_with(first, {"lia_answer": {"action": "accept", "content": {"decision": "confirm"}}})
    assert done.structuredContent["status"] == "answered"
    again = await mcp_client_full_form.retry_with(first, {"lia_answer": {"action": "accept", "content": {"decision": "confirm"}}})
    assert again.structuredContent["status"] in {"answered", "unknown"} and executed_sends() == 1

@pytest.mark.integration
async def test_tampered_request_state_refused(mcp_client_full_form, pending_draft_graph) -> None: ...
@pytest.mark.integration
async def test_insufficient_scope_403_with_challenge(mcp_http_standard, pending_draft) -> None: ...  # WWW-Authenticate error="insufficient_scope", scope="assistant:confirm"
@pytest.mark.integration
async def test_undeclared_elicitation_never_sent(mcp_client_no_caps, pending_draft_graph) -> None: ...
```

- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** with the SDK's `RequestStateBoundary` (`request_state_security`), a 600 s
  expiry, and the payload of spec §10.3. Legacy-era behavior follows the Lot 0 decision.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 7.4: Progress, long turns, cancellation and the conformance suite

**Files:**
- Modify: `apps/api/src/domains/external_access/mcp/tools.py`.
- Test: `apps/api/tests/integration/domains/external_access/mcp/test_mcp_long_turns.py`.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.integration
async def test_progress_sent_when_token_given(mcp_client_full, slow_graph) -> None:
    events = await mcp_client_full.call_tool_collecting_progress("ask_lia", {"message": "x", "wait_seconds": 12})
    assert len(events) >= 2

@pytest.mark.integration
async def test_stream_close_cancels_wait_not_turn(mcp_http, key, slow_graph) -> None:
    await mcp_http.post_and_close_after("/mcp", ask_request(), seconds=1)
    await slow_graph.finish(answer="ok")
    assert archived_answer_exists()

@pytest.mark.integration
async def test_wait_elapsed_gives_handle_then_result(mcp_client_full, slow_graph) -> None: ...
```

- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement**:
  - progress every 5 s through `ctx.report_progress`, with localized lines from
    `mcp_server_tool_lines.txt`;
  - cancellation of the wait only.
- [ ] **Step 4: Run** the whole `tests/integration/domains/external_access/mcp` suite, then check by
  hand with the MCP Inspector against the dev API: list, call, form round trip.
  Expected: PASS; Inspector observations recorded in the plan.
- [ ] **Step 5: Checkpoint** — no git action.

---

## Phase 8 — OAuth 2.1 authorization server

### Task 8.1: Discovery documents and the 401 challenge

**Files:**
- Create:
  - `apps/api/src/domains/external_access/oauth/__init__.py`;
  - `apps/api/src/domains/external_access/oauth/metadata.py`;
  - `apps/api/src/domains/external_access/oauth/well_known_router.py` (root paths).
- Modify: `apps/api/src/main.py` (well-known router at the root, under the OAuth flag);
  `mcp/verifier.py` (the challenge carries `resource_metadata` and `scope`).
- Test: `apps/api/tests/integration/domains/external_access/oauth/test_discovery.py`.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.integration
async def test_prm_document(api) -> None:
    doc = (await api.get("/.well-known/oauth-protected-resource/mcp")).json()
    assert doc["resource"] == mcp_resource_uri() and doc["authorization_servers"] == [issuer()]

@pytest.mark.integration
async def test_as_metadata_advertises_cimd_and_iss(api) -> None:
    doc = (await api.get("/.well-known/oauth-authorization-server")).json()
    assert doc["issuer"] == issuer() and doc["client_id_metadata_document_supported"] is True
    assert doc["authorization_response_iss_parameter_supported"] is True and doc["code_challenge_methods_supported"] == ["S256"]

@pytest.mark.integration
async def test_mcp_401_points_to_prm(mcp_http) -> None: ...
```

- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** with `mcp.shared.auth` models (`OAuthMetadata`, `ProtectedResourceMetadata`)
  so field names follow the RFCs. The issuer is `settings.api_url.rstrip("/")`.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 8.2: Client registration — CIMD, DCR fallback and purge

**Files:**
- Create: `apps/api/src/domains/external_access/oauth/clients.py`,
  `apps/api/src/domains/external_access/oauth/registration_router.py`.
- Modify: `apps/api/src/infrastructure/startup/schedulers.py` (purge job: ID constant, `replace_existing=True`,
  `jitter=jitter_seconds_for(...)`, feature-flag guard).
- Test: `apps/api/tests/integration/domains/external_access/oauth/test_clients.py`.

**Interfaces:**
- Produces:
  - `async resolve_client(client_id: str) -> OAuthClient`, which reads the CIMD document (cached) or
    the DCR row, or raises `InvalidClient`;
  - `async register_client(metadata: OAuthClientMetadata, client_ip: str) -> OAuthClientInformation`;
  - `redirect_uri_allowed(client: OAuthClient, redirect_uri: str) -> bool`.

- [ ] **Step 1: Write the failing tests**

```python
def test_loopback_redirect_any_port() -> None:
    client = oauth_client(redirect_uris=["http://127.0.0.1/callback"])
    assert redirect_uri_allowed(client, "http://127.0.0.1:53999/callback")
    assert not redirect_uri_allowed(client, "http://127.0.0.1:53999/other")

def test_exact_https_redirect_only() -> None: ...  # https://app.example/cb ≠ https://app.example/cb/

@pytest.mark.integration
async def test_cimd_client_id_must_match_document(fake_https_server) -> None: ...
@pytest.mark.integration
async def test_cimd_fetch_goes_through_validated_fetcher(monkeypatch) -> None: ...  # private address refused (ADR-326)
@pytest.mark.integration
async def test_cimd_oversized_document_refused(fake_https_server) -> None: ...  # > 64 KiB
@pytest.mark.integration
async def test_dcr_rate_limited_per_ip(api) -> None: ...
```

- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement**. The validated public fetcher is LIA's single door for public URLs
  (locate it with `grep -rn "pinned_stream" apps/api/src`) and is reused, not reimplemented.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 8.3: Authorization endpoint, consent API and consent page

**Files:**
- Create:
  - `apps/api/src/domains/external_access/oauth/authorization.py`;
  - `apps/api/src/domains/external_access/oauth/authorization_router.py`;
  - `apps/web/src/app/[lng]/oauth/consent/page.tsx`;
  - `apps/web/src/components/oauth/OAuthConsent.tsx`;
  - `apps/web/src/hooks/useOAuthConsent.ts`;
  - the six locales' `oauthConsent.*` keys.
- Test:
  - `apps/api/tests/integration/domains/external_access/oauth/test_authorization.py`;
  - `apps/web/src/components/oauth/__tests__/OAuthConsent.test.tsx`.

**Interfaces:**
- Produces:
  - `GET /api/v1/oauth/authorize`;
  - `GET /api/v1/oauth/consent/{ticket}` → `ConsentView{client_name, client_host, redirect_host, requested_level, levels_offered}`;
  - `POST /api/v1/oauth/consent/{ticket}` `{approve: bool, level: AccessLevel, learns: bool}` → `{redirect_to}`.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.integration
async def test_bad_redirect_never_redirects(api_session) -> None:
    r = await api_session.get("/api/v1/oauth/authorize", params=auth_params(redirect_uri="https://evil.example/cb"), follow_redirects=False)
    assert r.status_code == 400 and "location" not in r.headers

@pytest.mark.integration
async def test_resource_must_be_mcp_uri(api_session) -> None: ...      # error=invalid_target redirected with iss
@pytest.mark.integration
async def test_plain_method_refused(api_session) -> None: ...          # code_challenge_method=plain → invalid_request
@pytest.mark.integration
async def test_ticket_bound_to_session(api_other_session, ticket) -> None: ...  # 404
@pytest.mark.integration
async def test_level_cannot_exceed_requested(api_session, ticket_requesting_standard) -> None: ...  # full refused
@pytest.mark.integration
async def test_approve_redirect_carries_code_state_iss(api_session, ticket) -> None: ...
```

```tsx
it('shows the client host and asks for a level no higher than requested', async () => { /* role-based queries, fr + en names */ });
it('keeps focus on the approve button while the request is in flight', async () => { /* aria-disabled, not disabled */ });
```

- [ ] **Step 2: Run** the backend and frontend tests (frontend from PowerShell:
  `cd apps/web; pnpm vitest run src/components/oauth`). Expected: FAIL.
- [ ] **Step 3: Implement**:
  - the authorization request is stored in `external_access:oauth:request`, and the web login
    returns to it;
  - the consent ticket is stored in `external_access:oauth:consent` with the session id;
  - the page sets `noindex`, and the policy `frame-ancestors 'none'` is added for this route in
    `apps/web/src/lib/csp.ts` (pinned by `csp.test.ts`).
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 8.4: Token, refresh rotation and revocation

**Files:**
- Create:
  - `apps/api/src/domains/external_access/oauth/tokens.py`;
  - `apps/api/src/domains/external_access/oauth/token_router.py`.
- Test: `apps/api/tests/integration/domains/external_access/oauth/test_tokens.py`.

**Interfaces:**
- Produces:
  - `POST /api/v1/oauth/token` (form; RFC 6749 errors);
  - `POST /api/v1/oauth/revoke` (RFC 7009);
  - `async exchange_code(...) -> TokenPair`; `async refresh(...) -> TokenPair`; `async revoke_token(...) -> None`.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.integration
async def test_code_reuse_revokes_grant(oauth_flow) -> None:
    pair = await oauth_flow.exchange()
    second = await oauth_flow.exchange_again()
    assert second.status_code == 400 and second.json()["error"] == "invalid_grant"
    assert await oauth_flow.introspect_revoked(pair.access_token)

@pytest.mark.integration
async def test_refresh_rotation_and_reuse_detection(oauth_flow) -> None:
    pair = await oauth_flow.exchange(); new = await oauth_flow.refresh(pair.refresh_token)
    assert new.refresh_token != pair.refresh_token
    replay = await oauth_flow.refresh_raw(pair.refresh_token)
    assert replay.json()["error"] == "invalid_grant" and await oauth_flow.grant_revoked("refresh_reuse")

@pytest.mark.integration
async def test_pkce_mismatch_invalid_grant(oauth_flow) -> None: ...
@pytest.mark.integration
async def test_scope_can_narrow_never_widen(oauth_flow) -> None: ...
@pytest.mark.integration
async def test_switch_off_refuses_refresh(oauth_flow, user) -> None: ...
@pytest.mark.integration
async def test_revoke_always_200(api) -> None: ...
```

- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement**:
  - code taken with `GETDEL`, and a reuse marker kept for the code's TTL;
  - tokens: `lat_`/`lrt_` + `token_urlsafe(32)`, hashed, `expires_at` in UTC;
  - one transaction per exchange, conditioned on `consumed_at IS NULL`;
  - errors as JSON `{"error", "error_description"}` with `Cache-Control: no-store`.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 8.5: Connected applications in the settings, and the OAuth security suite

**Files:**
- Modify: `apps/api/src/domains/external_access/settings_router.py` (grants of kind `oauth` in the
  view; revoke works for both kinds).
- Test: `apps/api/tests/integration/domains/external_access/oauth/test_oauth_security.py`.

- [ ] **Step 1: Write the failing tests**, one per row of spec §15 OAuth risks:
  - open redirect (`test_bad_redirect_never_redirects` exists);
  - consent CSRF (`test_ticket_bound_to_session`);
  - clickjacking header (`test_consent_page_forbids_framing`, a Playwright header check);
  - audience (`test_oauth_token_for_other_resource_refused`);
  - `iss` on errors (`test_error_redirect_carries_iss`);
  - a revoked grant at MCP (`test_revoked_app_refused_at_mcp`).
- [ ] **Step 2: Run.** Expected: FAIL on the missing ones.
- [ ] **Step 3: Implement** what is missing.
- [ ] **Step 4: Run** the OAuth suite. Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

---

## Phase 9 — Frontend settings and guides

### Task 9.1: Section registration and the hook

**Files:**
- Modify:
  - `apps/web/src/lib/settings-sections.ts` (`'external-access'`, after `channels`, tab `preferences`,
    `declaredIn: 'components/settings/ExternalAccessSettings.tsx'`);
  - `apps/web/src/components/settings/settings-section-registry.tsx`.
- Create: `apps/web/src/hooks/useExternalAccess.ts`, `apps/web/src/types/external-access.ts`.
- Test: `apps/web/src/hooks/__tests__/useExternalAccess.test.tsx`; the existing settings-sections
  sibling test.

**Interfaces:**
- Produces:
  - `useExternalAccess()` → `{ view, refreshing, setEnabled(v), createKey(input), rotateKey(id), revokeGrant(id), secret, clearSecret }`;
  - `createKey` and `rotateKey` wrapped by `useStepUpGuard`; the secret is kept in component state
    only.

- [ ] **Step 1: Write the failing tests**:
  - the hook re-reads in place after a mutation (`refreshing`, never `loading`);
  - a step-up challenge replays `createKey` once;
  - `clearSecret` empties it;
  - the secret is never written to storage (assert `localStorage`/`sessionStorage` untouched).
- [ ] **Step 2: Run** from PowerShell (`pnpm vitest run src/hooks/__tests__/useExternalAccess.test.tsx`).
  Expected: FAIL.
- [ ] **Step 3: Implement** with `useApiQuery` / `useApiMutation`.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 9.2: `ExternalAccessSettings`

**Files:**
- Create:
  - `apps/web/src/components/settings/ExternalAccessSettings.tsx`;
  - `ExternalAccessKeys.tsx`;
  - `ExternalAccessApps.tsx`;
  - the `externalAccess.*` keys in six locales.
- Test: `apps/web/src/components/settings/__tests__/ExternalAccessSettings.test.tsx`.

- [ ] **Step 1: Write the failing tests** (role and name, in fr and en):
  - the switch is a `Switch` with a translated name;
  - the three levels are `OptionCard`s with Standard preselected;
  - creating a key shows the secret once, focused, announced;
  - rows use `RowActions` (rotate, revoke);
  - closed capability: the reason is said and the switch is not offered;
  - nothing unmounts on refresh (a typed label survives a re-read).
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** per spec §13.1, reusing `IngestionApiPanel`, `FormSection`, `SettingsSection`
  and `CopyValueField`; title icons in `text-primary`.
- [ ] **Step 4: Run** the tests, `task lint:frontend`, and `pnpm a11y:ratchet && pnpm react-hooks:ratchet && pnpm cc:ratchet && pnpm double-cast:ratchet`.
  Expected: PASS, ratchets not raised.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 9.3: Integration guides (D8)

**Files:**
- Create:
  - `apps/web/src/data/guides/external-access.{en,fr,de,es,it,zh}.md`;
  - `apps/web/src/app/[lng]/dashboard/settings/external-access/guide/page.tsx`;
  - `apps/web/src/components/settings/ExternalAccessGuide.tsx`.
- Test: `apps/web/src/components/settings/__tests__/ExternalAccessGuide.test.tsx`.

- [ ] **Step 1: Write the failing tests**:
  - the placeholders `{{API_ORIGIN}}`, `{{REST_URL}}`, `{{MCP_URL}}` and `{{APP_URL}}` are all
    replaced, and none remain;
  - every language file has the same eight section headings, in order (a structure test reading the
    six files);
  - no secret-shaped string (`lak_[A-Za-z0-9_-]{20,}`) appears in any file.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Write the guides** (spec §13.2, eight sections). The examples use
  `lak_XXXXXXXX` placeholders. The MCP client configuration lines are checked against each client's
  current documentation on the day they are written, and the guide carries that date.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Checkpoint** — no git action.

### Task 9.4: Browser journeys and the phone proof

**Files:**
- Create:
  - `apps/web/e2e/smoke/external-access-settings.spec.ts`;
  - `apps/web/e2e/smoke/oauth-consent.spec.ts`.

- [ ] **Step 1: Write the journeys**, hermetic with mocked API:
  - enable, create a key (step-up dialog), copy, revoke;
  - consent approve and deny;
  - the guide renders with the instance's address;
  - keyboard only;
  - viewport 320 px, no horizontal scroll (`expectNoZoomOnFocus` on the label field).
- [ ] **Step 2: Run** with the method of memory `reference_e2e_standalone_in_dev_container`.
  Expected: FAIL first, then PASS after Tasks 9.2 and 9.3.
- [ ] **Step 3: Checkpoint** — no git action.

---

## Phase 10 — Documentation and qualification

### Task 10.1: ADR, documents, FAQ, maps, CLAUDE.md, gitleaks

**Files:**
- Create:
  - `docs/architecture/ADR-402-External-Access-Speaks-As-The-Person-Through-One-Core.md`;
  - `docs/technical/EXTERNAL_ACCESS.md`;
  - `docs/knowledge/50_external_access.md`.
- Modify:
  - `docs/architecture/ADR_INDEX.md`, `docs/INDEX.md`, `docs/technical/CHANNELS_INTEGRATION.md`;
  - the FAQ sections in six locales, plus `FAQContent.tsx` / `faq-sections.ts`;
  - `apps/web/src/data/maps/{technical,functional,history}.json` and the six text files per map;
  - `CLAUDE.md` (at most three lines), then `task docs:sync-agents`;
  - `.gitleaks.toml` (a rule for `lak_`, `lat_` and `lrt_` tokens, with no allowlist entry).

- [ ] **Step 1:** Write the ADR (decisions D1–D8, the verified facts, what it leaves and says so) and
  the technical document (mechanism and limits).
- [ ] **Step 2:** Run `task docs:maps`, then `task lint:docs:preview`.
  Expected: PASS. A finding the preview clears is a staging matter for the owner, never a "fix".
- [ ] **Step 3:** Run `task docs:budget` (CLAUDE.md within its budget).
- [ ] **Step 4: Checkpoint** — no git action.

### Task 10.2: Final qualification and device proofs

- [ ] **Step 1:** Run, in order, recording each command, exit code and count in this plan:
  1. `task lint`;
  2. `task test:backend:unit:fast`;
  3. `task test:backend:agents`;
  4. `task test:backend:integration`;
  5. `task test:frontend:coverage`;
  6. `task test:e2e` (the two journeys);
  7. `task ci:fast`;
  8. `task db:migrate:replay-check`.
- [ ] **Step 2:** Turn the flags on in the dev `.env`, then restart and watch `lia-api-dev` boot with
  every gate open (skill `lia-agent-tool`: a family behind an off flag is in no default-catalogue test).
- [ ] **Step 3:** Owner proofs, on a test account:
  - S2 (iPhone Shortcut, waits of 30, 55 and 70 s);
  - S3 (an ESP32 user agent through the tunnel);
  - S4 (ESP32 TLS);
  - an Android HTTP Shortcuts request;
  - S10 (one OAuth MCP client and one header-based MCP client);
  - S9 (tokens per request).

  Record what each one proved, and what it did not.
- [ ] **Step 4:** Report to the owner with the evidence. No commit, no deploy.

---

## Lot 0 findings

| # | Question | Finding | Consequence |
|---|---|---|---|
| 1 | Modern request without `initialize` | — | — |
| 2 | Legacy initialize, stateless across instances | — | — |
| 3 | `InputRequiredResult` seen by a legacy client | — | — |
| 4 | 401 header with `resource_metadata` | — | — |
| 5 | Origin 403, header mismatch -32020 | — | — |
| 6 | Elicitation capabilities in both eras | — | — |
| 7 | Lifespan when mounted | — | — |

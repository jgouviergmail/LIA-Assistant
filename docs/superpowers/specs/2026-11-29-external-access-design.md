# External access to LIA — personal plain-text REST API (Siri, ESP32) and, later, an MCP server: design

**Date**: 2026-11-29 · **Version**: 4 (2026-12-11) · **Status**: Implemented 2026-12-11 (ADR-420); see « Implemented — what changed against v4 »
**ADR**: the next free number when it is written (ADR-419 on 2026-12-11; ADR-402 is taken)
**Analysis** (French): [2026-11-29-external-access-analysis.md](../plans/2026-11-29-external-access-analysis.md)
**Plan**: [2026-11-29-external-access-plan.md](../plans/2026-11-29-external-access-plan.md)
**Previous version**: `git show 09a9421e6:docs/superpowers/specs/2026-11-29-external-access-design.md` (v2; v3 was never committed)

**Relates to**: ADR-263 (effects, registers), ADR-272 (ceilings), ADR-280 (one switch per
capability), ADR-284 (a prompt states what the code enforces), ADR-301 (a request handed to LIA is
the person's turn), ADR-303 (a failure is said), ADR-304 (nothing held across a wait), ADR-309
(stable prefix), ADR-317 (no PII above DEBUG), ADR-378 (Main and annexes), ADR-384 (stop and run
ends), ADR-411 (the web reads answers at the door), ADR-414 (provider calls per trigger), ADR-418
(dispensing LIA from asking; chantier VII).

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

## 1. Goal and scope

A person lets their own devices and programs talk to their assistant from outside the app:
- an iOS Shortcut started by Siri;
- an Android automation app (HTTP Shortcuts, Tasker);
- an ESP32 with a button, a screen or a speaker;
- the **server** side of a website.

A request is a chat message of the person. It runs with their settings, memory, personality and
ceilings. It is archived in the discussion it names: Main by default, an annex by id or by exact
name. **Text goes in, plain text comes out**. A device that wants speech reads the text aloud
itself.

**Part 1 (this version, v1)** is the personal REST API. **Part 2** (MCP server, OAuth 2.1) comes
later, on the same core, under its own plan (§15).

### Owner decisions

| # | Decision (2026-11-29, refined 2026-12-11) |
|---|---|
| D1 | Each key has an **access level**: `read`; `standard` (acts; every confirmation in the app; the default); `full` (acts the person may dispense run **without asking**, the rest asks in the app). |
| D2 | A named discussion that does not exist answers 404, unless the request sets `create=1`. |
| D3 | Every request is the person's own message: it teaches LIA like a typed one. There is **no automation mode** (2026-12-11). |
| D4 | The plain-text answer directive applies to **every** plain surface, Telegram included. |
| D5 | Keys are created from the settings only. No assistant tool creates one in v1. |
| D6 | REST first (2026-12-11). The MCP server (revision 2026-07-28) and OAuth 2.1 are Part 2. |
| D7 | The person turns the feature on in their settings (off by default), inside the operator's ceiling. |
| D8 | Integration guides (six languages) live in the settings section where keys are made. |
| D9 | **Plain text both ways** (2026-12-11): the request body is the message, the response body is plain text; never markdown, HTML, JSON or audio. |

### Arbitrations (analysis §4.1)

- **A1**: one kind of key, the person speaking.
- **A2**: `full` dispenses every act the act registry (`agents/authority/acts.py`) declares
  dispensable, toward any target, for the turns the key starts. Everything else asks in the app.
- **A3**: a clarification or a choice is answered by the device's next message. A confirmation is
  given in the app; the device gets 409 `question_pending`.
- **A4**: the default wait is 25 s, with a maximum of 90 s.
- **A5**: options go in the query string; status, handle and error code go in response headers.
- **A6**: the execution mode may be chosen per request.
- **A7**: the v2 technical corrections (handle without a stream id, real cancellation, idempotency
  lease, total status table).

### Non-goals (v1), each said in the guides

- No queue when the account is busy: the answer is `busy` with `Retry-After`.
- No audio, image or file input. Files the turn produced are mentioned in the text and visible in
  the app; no URL is returned.
- No JSON, no SSE. Long turns use a handle and a long-poll.
- No discussion listing; the person sees the discussions in the app.
- No answer endpoint: questions are answered by the next message or in the app.
- No browser-side calls from third-party origins: CORS stays closed by design.
- No MCP and no OAuth (Part 2).

## 2. Verified context

The facts, with their file references, are in analysis §1.2. The production measurements are in
§1.3. Those that shape this design:

- **Engine.** `stream_instruction` runs the person's own turn (`spoken_by_person=True`), resumes a
  pending question (`resume_pending`, `original_run_id`) and returns a `RunResult`. Its `before_run`
  hook runs after admission and the question check.
- **Wiring.** `stream_chat_response` accepts `browser_context`, and `internal_turn` accepts
  `cancellable`.
- **Stream identity.** Admission mints the `stream_id`. A Stop is honoured only by a driver that
  watches the signal (`channel_gateway._StopWatch`, `_settle_stop`).
- **Native acts always ask through a draft.** Grants answer a draft before its card, in
  `nodes/draft_standing.answer_by_standing`, through the single door
  `authority/standing.standing_approval`. The act registry `authority/acts.py` declares every draft
  type dispensable (with its target reader) or never dispensed (with its reason).
- **One reader of approvals.** A draft's approval has one reader,
  `effects/draft_approval.valid_draft_approval` (kinds `draft_critique` and
  `standing_authorization`; chantier VII, in progress).
- **Durations, measured in production.** Pipeline p50 22.6 s; ReAct p50 37.2 s, with 42 % above
  45 s. A chat turn costs 0.023 € at the median and 0.071 € on average.

## 3. Architecture

```mermaid
flowchart LR
  subgraph Clients
    SC[iOS Shortcut / Siri, HTTP Shortcuts, ESP32, web server]
  end
  subgraph LIA API
    REST[REST adapter, text/plain<br/>/api/v1/assistant/*]
    AUTH[authenticate_key<br/>one verifier]
    CORE[ExternalTurnService<br/>submit · observe · cancel]
    RUN[run_external_turn<br/>supervised · bounded wait]
    OBS[derive_turn_status<br/>facts → TurnView]
  end
  SC --> REST --> AUTH --> CORE --> RUN --> SI[stream_instruction<br/>the person's turn]
  CORE --> OBS
  SI --> G[LangGraph turn · registers · archive]
  OBS --> DB[(executions · archive · pending question)]
```

- **One core, one adapter now, a second later.** The REST adapter renders a `TurnView` as plain text
  and headers. Every rule lives in `ExternalTurnService` and the modules it calls; the MCP adapter of
  Part 2 reuses them.
- **One verifier.** A personal key resolves to one `ExternalPrincipal`.
- **Nothing held across a wait.** Authentication, discussion resolution and observation each use a
  short `get_db_context()` session, closed before any Redis wait, graph run or poll (ADR-304).

## 4. Keys, principal and the person's switch

### 4.1 Vocabulary (`domains/external_access/vocabulary.py`)

```python
class AccessLevel(StrEnum):
    READ = "read"           # ask and read; acting tools withheld
    STANDARD = "standard"   # acts; every confirmation in the app (default)
    FULL = "full"           # acts; dispensable acts run without asking

class CredentialKind(StrEnum):
    PERSONAL_KEY = "personal_key"   # Part 2 adds OAUTH
```

`level_allows_acts(level) -> bool` and `level_dispenses(level) -> bool` are the only readers of what
a level means.

### 4.2 Storage (one migration)

**`external_access_grants`**: one row per key (Part 2 adds OAuth applications to it).

| Column | Type | Notes |
|---|---|---|
| `id` | UUID PK | `UUIDMixin` |
| `user_id` | FK `users.id` `ON DELETE CASCADE` | index `(user_id, revoked_at)` |
| `kind` | `String(16)` | `CredentialKind` |
| `label_encrypted` | `Text` | the person's words (`encrypt_data`) |
| `access_level` | `String(16)` | `AccessLevel` |
| `concise_answers` | `Boolean`, default false | the « concise answers » option (§8) |
| `last_used_at` | `DateTime(tz)` NULL | |
| `revoked_at` | `DateTime(tz)` NULL | |
| `revoke_reason` | `String(32)` NULL | `owner` or `rotated` |
| `created_at`, `updated_at` | `TimestampMixin` | |

**`external_access_tokens`**: secrets, stored as SHA-256 hex, never in clear.

| Column | Type | Notes |
|---|---|---|
| `id` | UUID PK | |
| `grant_id` | FK grants `ON DELETE CASCADE` | indexed |
| `user_id` | FK `users.id` `ON DELETE CASCADE` | denormalized for lookup and purge |
| `kind` | `String(16)` | `personal` (Part 2: `access`, `refresh`) |
| `token_hash` | `String(64)` UNIQUE | |
| `token_prefix` | `String(16)` | the first 12 characters, shown in the list |
| `revoked_at` | `DateTime(tz)` NULL | |
| `created_at` | `DateTime(tz)` | |

**Other schema changes**:
- `users.external_access_preferences` (`JSONB(none_as_null=True)` NULL), read through
  `ExternalAccessPreferences(enabled: StrictBool = False)`. It fails closed: an unreadable value
  reads as disabled.
- Index `ix_conversation_executions_user_run (user_id, run_id)`, used by observation (§6.6).

**Data map**:
- grants: `USER_PURGED` with a `FULL` export (label decrypted, level, dates);
- tokens: `USER_PURGED` and `EXCLUDED` from the export;
- `users.external_access_preferences`: `SCRUBBED_PREFERENCE`.

### 4.3 Personal keys

- **Format**: `lak_` + `secrets.token_urlsafe(32)`. The prefix lets the extraction refuse foreign
  tokens early, and lets secret scanners recognize the key (gitleaks rule).
- **One set of primitives.** `extract_token` and `hash_token` move from `domains/ingestion/token_auth.py`
  to `core/security/bearer_tokens.py`, and ingestion re-exports them. The extraction accepts
  `Authorization: Bearer lak_…`, or the bare key in that header. A token in the query string is never
  read.
- **Shown once**, in the answer of the request that created it.
- **Lifecycle**:
  - **issue**: step-up required; at most `EXTERNAL_ACCESS_MAX_KEYS_PER_USER` active keys;
  - **change level**: step-up required; raising a key to `full` goes through the same second step as
    creating it (§11.1);
  - **rotate**: a new token on the same grant; the previous one is revoked at once;
  - **revoke**: the grant and every token it holds.

  Each path locks the owner (`SELECT … FOR UPDATE` on `users`, as `ingestion/authority.lock_active_owner`
  does) and commits once.
- **Label**: 1 to 128 characters, no NUL, refused through a centralized raiser otherwise.

### 4.4 Verification (`authenticate_key`)

1. `extract_token(header, prefix="lak_")`; nothing → 401.
2. One `get_db_context()` read joins the token, its grant and the user. The token, the grant and the
   user must all be active.
3. The person's switch (D7) must be on; off → 403 `external_access_disabled`. The capability must be
   open; closed → 403 `capability_closed`.
4. The result is `ExternalPrincipal(user_id, grant_id, kind, level, language, timezone)`.
5. `last_used_at` is stamped on a session of its own, through `safe_fire_and_forget`, at most once a
   minute per grant (Redis `SET NX EX 60` in `external_access:stamp`). A failed stamp never fails the
   request.

A failure answers 401 with `WWW-Authenticate: Bearer realm="LIA"`, through `raise_bearer_auth_failed`
extended with an optional realm. A 401 on these routes earns no strike from the scan protection.

### 4.5 Admission and limits (fail closed)

Admission runs before any graph work. Redis buckets live in the family `external_access:rate`,
through `get_rate_limiter().acquire(…, fail_open=False)`:
- per key, per minute (6) and per day (100);
- per account, per minute (20).

Then `UsageLimitService.check_user_allowed` runs; a refusal answers 429 with
`raise_for_blocked_verdict`. If Redis is unavailable, the answer is 503 with `Retry-After: 60`.

## 5. Discussion resolution

`resolve_discussion(owner_id, reference: str | None, *, create_if_missing: bool, language: str,
request_id: UUID) -> ResolvedDiscussion`. It opens its own short sessions.

- **`None` or blank**: Main, created on first use (`ensure_primary`).
- **A UUID**: that discussion, if it is owned and not deleted, at its current revision. Otherwise 404,
  existence hidden.
- **Otherwise, a name**:
  - it is normalized by `normalize_discussion_title`: NFKC, `casefold()`, whitespace collapsed,
    stripped;
  - it is compared, in Python, with the normalized titles of every non-deleted **titled** annex. An
    untitled annex is reachable by id only;
  - zero matches → 404 `discussion_not_found`. With `create_if_missing`, the request calls
    `create_secondary(ConversationCreateRequest(request_id=…, title=…))` and respects
    `secondary_conversations_enabled`;
  - two or more matches → 409 `discussion_ambiguous`. The text body lists the candidates' titles, one
    per line.

The resolved `ConversationRef` and its revision go into the `StreamRequest`. A reset between
resolution and admission raises `ResourceConflictError`, mapped to 409 `discussion_changed`.

## 6. The core: `ExternalTurnService`

`domains/external_access/turns.py`. Every method takes an `ExternalPrincipal`.

```python
async def submit(self, principal, command: SubmitCommand) -> TurnView
async def observe(self, principal, handle: str, *, wait_seconds: int | None) -> TurnView
async def cancel(self, principal, handle: str) -> TurnView
```

### 6.1 `SubmitCommand`

| Field | Source on the wire | Type |
|---|---|---|
| `text` | the request body | `str`, 1..`CHAT_MESSAGE_MAX_LENGTH` |
| `discussion` | `?discussion=` | `str \| None` |
| `create_discussion_if_missing` | `?create=1` | `bool` |
| `wait_seconds` | `?wait=` | `int \| None`, clamped to `[0, EXTERNAL_ACCESS_MAX_WAIT_SECONDS]`; default `EXTERNAL_ACCESS_DEFAULT_WAIT_SECONDS` |
| `execution_mode` | `?mode=` | `Literal["auto", "pipeline", "react"] \| None`; default the person's chat mode |
| `location` | `?lat=&lon=&accuracy=` | `GeoPoint \| None` (all or none) |
| `idempotency_key` | `Idempotency-Key` header | `str \| None` |

### 6.2 Submission flow

1. **Admission** (§4.5).
2. **Idempotency**, when a key is given. The Redis key is `external_access:idem:{user}:{sha256(key)}`
   and its value is `{digest, owner, handle?}`.
   - Claim it with an owner token and a lease of `EXTERNAL_ACCESS_IDEMPOTENCY_LEASE_SECONDS`.
   - **Bind it to the handle once the turn is admitted** (step 6), with a compare-and-set on the
     owner, which extends it to `EXTERNAL_ACCESS_IDEMPOTENCY_TTL_SECONDS`.
   - Release it, with a compare-and-delete, on every outcome where **no turn ran**: a refusal, a
     confirmation waiting, a busy account, a question found at admission. A retry after « busy » then
     gets a turn of its own, never the observation of a run that never existed.

   On a second request with the same key:
   - same digest and a handle bound → `observe(handle, wait_seconds)`;
   - same digest, no handle yet (a live lease) → 409 `request_in_progress` with `Retry-After: 2`;
   - a different digest → 422 `idempotency_key_reused`.
3. **Resolve the discussion** (§5).
4. **Pending question** (§6.3):
   - none → a new turn;
   - a clarification or a choice → the message answers it: `resume_pending=True`, and
     `original_run_id` is the pending run;
   - a confirmation → 409 `question_pending`. The body is the question and the app's link; nothing
     runs.

   `internal_turn` checks again, atomically, at admission.
5. **Mint the run id**: `run_id = generate_run_id()`, unless the turn resumes a question, in which case
   the pending run's id is used. Seal the handle (§6.5).
6. **Run**: start `run_external_turn` (§7) in a supervised task, then wait in two bounds.
   - **Admission.** Wait for admission or a settled result: the `before_run` hook sets an
     `asyncio.Event`. This wait lasts at most `EXTERNAL_ACCESS_ADMISSION_WAIT_SECONDS` plus 1 s, and
     the waiting caller holds nothing. So a handle always names an admitted run. Once admitted, the
     idempotency key is bound; a run that settled without admission releases it.
   - **Result.** Then wait for the result for at most `wait_seconds`. The view comes from the
     `RunResult` (`view_from_result`) or, once the wait has elapsed, from `observe` (`running`).

### 6.3 Pending-question policy (`agents/services/hitl/question_kinds.py`)

- `CONFIRMATION_KINDS: frozenset[str]` holds every `HitlInteractionType` except `clarification` and
  `entity_disambiguation`. `assert_question_kinds_complete(kinds)` checks at boot that every type is
  classed.
- **A clarification or a choice** is answered by the device's next message, exactly as a typed
  message answers it in the chat: classified, or read without a model for a « which one? »
  (`_read_disambiguation`). A message that answers nothing is the person's new request, as in the
  chat.
- **A confirmation** is never answered from a device. It waits in the app at every level: the device
  gets 409 `question_pending` with the question and `{frontend_url}/{lng}/dashboard/chat?conversation=…`.
  No structured decision exists on the wire, so `confirm_always` cannot travel (ADR-418 §5).

### 6.4 `TurnView` (internal; rendered as text by REST, as structured content by MCP later)

```python
class TurnStatus(StrEnum):
    ANSWERED = "answered"
    QUESTION = "question"
    RUNNING = "running"
    BUSY = "busy"
    QUESTION_PENDING = "question_pending"
    FAILED = "failed"
    REFUSED = "refused"           # a ceiling refused the turn before it ran
    UNKNOWN = "unknown"           # nothing recorded can say (never read as success)

class TurnView(BaseModel):
    status: TurnStatus
    request: str | None           # sealed handle
    discussion: DiscussionView    # id, kind ("main" | "secondary"), title (None for Main)
    text: str                     # the answer, the question, or a status sentence; always plain text
    confirm_url: str | None       # a confirmation waiting in the app
    retry_after_seconds: int | None
    error_code: str | None
```

The status sentences (`running`, `busy`, `refused`, the failures) and the confirmation line come from
`APIMessages`, in the person's language and in six languages. Every field carries a
`Field(description=…)`.

### 6.5 Handles

- `seal_handle(RequestHandle) -> str` and `open_handle(token, principal) -> RequestHandle`, on
  `encrypt_data` / `decrypt_data`.
- Payload: `{"p": "external_access_handle", "v": 1, "u": user_id, "g": grant_id,
  "c": conversation_id, "r": revision, "run": run_id, "t": issued_at}`. There is no stream id, because
  admission mints it.
- `open_handle` refuses with 404 `request_unknown` when the token is unreadable, has another purpose
  or version, is older than `EXTERNAL_ACCESS_HANDLE_TTL_SECONDS` (compared on absolute UTC instants),
  or names another user or key.
- A handle holds no secret: it is useless without the key it names.

### 6.6 Observation: status from recorded facts

`collect_turn_facts(handle) -> TurnFacts` reads, on short sessions:

| Fact | Source |
|---|---|
| the active execution of the account, and whether its `run_id` is the handle's | `snapshot_for_owner(user_id)` → `RunBusy` |
| the latest closed execution for `(user_id, run_id)` and its `end_state` | new index, `ConversationExecutionRepository.latest_for_run` |
| the pending question, and whether it carries this `run_id` | `check_pending_hitl_uncached(runtime_id, raise_on_error=True)` |
| the answer row: assistant, visible, this `run_id`, not `hitl_question`, not `turn_note`, created after `issued_at` | a reader declared `VISIBLE_ONLY` in `conversations/message_readers.py` |
| the discussion's current revision | catalogue |

`derive_turn_status(facts, handle, *, principal, language) -> TurnView` is a **pure** table, tested
exhaustively. It is written as an ordered tuple of rules, each a small function. The rules, in order:

1. Revision changed → `UNKNOWN`, code `discussion_reset`.
2. Active execution with this run:
   - phase `running` or `draining` → `RUNNING`;
   - phase `recovering` → `UNKNOWN`, code `recovering`.
3. Pending question with this run → `QUESTION` (with `confirm_url` for a confirmation).
4. Answer row → `ANSWERED`, or `FAILED` with code `interrupted` and the partial text when the row
   says it was interrupted.
5. Latest end of the run:
   - `interrupted` → `FAILED`, code `interrupted`. A requested stop and another interruption end the
     same way;
   - `unstarted` → `FAILED`, code `not_started`;
   - `normal` → `UNKNOWN`, code `no_answer_recorded`;
   - no end declared → `UNKNOWN`, code `end_not_declared` (8 % of executions in production).
6. Nothing → `UNKNOWN`, code `not_found`.

**Agreement test**: `view_from_result` and `derive_turn_status` give the same status for every
scenario of a shared fixture.

**Long-poll**: `observe(..., wait_seconds=N)` re-collects every
`EXTERNAL_ACCESS_POLL_INTERVAL_SECONDS` while the status is `RUNNING`, up to N seconds, with no
session held between reads.

### 6.7 Cancellation

`cancel(handle)`:
1. It reads `snapshot_for_owner`. When the active run is the handle's, in phase `running`, and
   `cancellable`, it sends `request_cancel(stream_id)`, the web Stop's signal.
2. It returns `observe`.

The runner watches the signal (§7) and closes the turn `interrupted`, its question and its signal
forgotten. A client that times out does **not** cancel. The person can also stop the turn from the
app.

### 6.8 Answer shaping (`domains/agents/display/answer_text.py`)

- `answer_markdown(content)` moves from `infrastructure/channels/telegram/formatter.py`. Telegram
  imports it from there, with no second copy.
- `answer_plain_text(content) = markdown_to_plain_text(answer_markdown(content))`. It is the only form
  the API returns: line breaks kept, no mark, no link markup, no card.

## 7. Execution: `run_external_turn`

`infrastructure/scheduler/external_turn_run.py` (precedent: `voice_delegation.py`):

```python
@dataclass(frozen=True)
class ExternalTurnRequest:
    principal: ExternalPrincipal
    target: ResolvedDiscussion
    prompt: str
    run_id: str
    original_run_id: str | None
    resume_pending: bool
    location: GeoPoint | None
    execution_mode: str
    context: RunContext
    admitted: asyncio.Event

async def run_external_turn(request: ExternalTurnRequest) -> RunResult
```

It builds a `StreamRequest` with:
- `spoken_by_person = True`;
- the memory, journals and psyche flags from `RunContext`;
- `execution_mode = request.execution_mode`;
- `display_mode = "markdown"`;
- `max_attempts = 1` (ADR-221);
- `timeout_seconds = unattended_turn_seconds(settings.external_access_run_timeout_seconds)`;
- `person_waiting = True` while a caller waits;
- `cancellable = True`;
- the conversation id and revision from `target`, plus `run_id`, `original_run_id` and
  `resume_pending`;
- `browser_context = BrowserContext(geolocation=BrowserGeolocation(lat, lon, accuracy))` from
  `location`;
- `before_run = admitted.set` (as an awaitable).

`StreamRequest` gains `browser_context` and `cancellable`, both defaulting to nothing.
- `_drive_admitted` passes `cancellable` to `internal_turn` and, when it is true, arms the stop watch
  around the attempts.
- `_one_attempt` passes `browser_context` to `stream_chat_response`.
- The stop watch and the stop settlement move from `channel_gateway.py` to `agents/api/turn_stop.py`,
  and both drivers use them.
- A stop the watch honours settles `FAILED` with `error_code = RUN_STOPPED_ERROR_CODE` and declares
  the end `INTERRUPTED`.

Around the call, two ContextVars are published inside the supervised task, both reset in `finally`:
- `answer_surface_ctx = AnswerSurface.EXTERNAL` (§8);
- `external_access_ctx = ExternalAccessContext(grant_id, kind, level, concise)`.

When the account is busy, `stream_instruction` is re-tried every second while
`EXTERNAL_ACCESS_ADMISSION_WAIT_SECONDS` lasts, then the result is `BUSY` with
`retry_after_seconds = 15`.

### 7.1 `read`: the catalogue

`build_turn_catalogue` (`agents/services/turn_catalogue.py`) gains a **sixth** filter. When
`external_access_ctx` says `read`, it keeps only the manifests for which
`is_offerable_read_only(manifest)` holds:

```python
def is_offerable_read_only(manifest: ToolManifest) -> bool:
    return is_read_only_tool(manifest) and manifest.mutation_policy == "read"
```

A `read` key is therefore offered no MCP tool, no browser task and no sandbox; the settings and the
guide say so.

### 7.2 `full`: dispensable acts run without asking (chantier VII)

- **The door.** `authority/standing.standing_approval(account, draft_type, content)` gains one more
  source of approval. When `current_external_access()` says `full` and
  `settings.act_authorizations_enabled` is on, a draft whose `act_reach(draft_type, content)` is not
  None is approved, whatever its targets.
  - A non-None `act_reach` means the act registry declares the draft dispensable: mail (send, reply,
    forward, mailbox draft), SMS, call, and the creation of an event, a task, a contact or a routine,
    plus the application operations it lists.
  - The draft is confirmed before its card, in `draft_standing.answer_by_standing`, exactly as a
    person's grant confirms it.
- **What still asks in the app**:
  - every draft type the registry never dispenses: the nine deletions, a site's form, a host
    command, a script's network access, a connected (MCP) tool (it keeps its own « never ask »,
    ADR-368) and the browser takeover;
  - every type whose reach is not read yet (updates, shares, document writes);
  - a lot confirmed whole (FOR_EACH);
  - any draft while the operator's switch is off.
- **Scope.** The dispensation holds for the turns the key starts, and nothing else. A routine the key
  creates runs later under the routines' own rules.
- **The register: a third approval kind**, agreed with chantier VII on 2026-12-11.
  `standing_authorization` means « the person dispensed THIS act toward THIS target » (ADR-418 §6). A
  `full` key is another authority, and merging them would make the register wrong to read. So:
  1. a kind (working name `external_key_authorization`, fixed when the lot starts) is declared in
     `effects/draft_approval.py` and added to `DRAFT_APPROVAL_KINDS`. That is the single reader of
     « this draft is approved », and the strict families (application command, SMS, peer message)
     accept the kind without another change;
  2. `approval_ref` stays the **draft's** id. The binding of the idempotency key and the content
     fingerprint is unchanged: with the act as the reference, an authorized reminder was refused at
     execution (chantier VII's real proof);
  3. the key itself is read from the turn's origin (`external_access_ctx`, and the archive stamp of
     §7.3), never from `approval_ref`;
  4. the source is read in `draft_standing.answer_by_standing`, at the same place as
     `standing_approval`, and returns its own kind. `services/draft_executor._approval_of`, which today
     admits only `standing_authorization` and classes everything else as `draft_critique`, admits it.
- **No widening of grants.** Nothing from outside writes a grant, because no structured decision
  travels on the wire.
- **Order.** The lot comes after chantier VII's lots and with its session's agreement: the two touch
  `authority/standing.py`, `draft_standing.py` and `effects/draft_approval.py`.

### 7.3 Provenance

`with_origin_stamp` (`agents/api/run_origin.py`), called by every archive builder and by
`archive_user_message_first`, also stamps `{"external_access": {"grant_id": …, "kind": …}}` when
`external_access_ctx` is set. It returns a new dict. `test_archive_rows_are_stamped_guard.py` gains
the assertion.

## 8. Plain-text answers (D4)

- `plain_surface_ctx: ContextVar[bool]` becomes `answer_surface_ctx: ContextVar[AnswerSurface | None]`,
  with `AnswerSurface(StrEnum)`: `TELEGRAM = "telegram"` and `EXTERNAL = "external"`.
- Every reader of the old boolean reads `renders_markup() -> bool`: `card_html.card_surface`,
  `run_origin.chat_cards_reach_the_person`, `turn_preparation.notices_reach_the_person`, and the
  channel gateway, which sets `TELEGRAM`.
- A line in `prompts/v1/response_context_sections.txt`. Its place, before or after `user_query`, is
  decided by S5:

```
answer_surface|AnswerSurface|How this answer reaches the person (described in this section): as plain text and nothing else, no card, no table, no button, no markup. Write sentences; a list is short lines. State in the sentences themselves every fact the person asked for (times, dates, names, places, amounts, counts), most important first; never refer to anything shown below, above or on screen. A file you produced is in the app: say so, never give its address.
```

- The section's VALUE is the surface's line from `prompts/v1/answer_surface_lines.txt`, read by
  `parse_prompt_sections`:
  - `telegram|A Telegram chat: it shows text and links.`
  - `external|A device or program of the person's (a phone shortcut, a small screen, a server): it receives plain text, which it may read aloud.`
  - `external_concise|…the same, and the person asked for concise answers: …` (the key's « concise
    answers » option). It removes words, never a fact: no greeting, preamble, recap, offer of more
    help or filler; every value the person asked for stays, exact. The personality keeps its voice in
    the few words left. S5 measures that no expected fact is lost.
- `get_response_prompt` computes the section itself. It is empty outside a plain surface, so nothing
  is emitted (ADR-284). Zero lines are added to `response_node.py`.
- **Measurement before keeping the wording (S5)**:
  - a corpus of 20 requests;
  - run in `cards` and stripped, in `markdown`, and in `markdown` with the section before and after
    `user_query`;
  - oracle: each fact of the tool results the request asked for appears in the plain text;
  - on dev, on the proof account, under the plan's budget.

## 9. REST API (plain text)

The prefix is `/api/v1/assistant`. The router is mounted when `EXTERNAL_ACCESS_ENABLED` is set and
guarded by `capability_dependencies(PlatformCapability.EXTERNAL_ACCESS)`. It authenticates by key
only: no session, no cookie.

| Method and path | Purpose | Success |
|---|---|---|
| `POST /messages` | submit | 200 (`answered`, `question`, `failed`, `unknown`), 202 (`running`) |
| `GET /requests/{request}` `?wait=` | observe (long-poll) | 200 or 202 |
| `DELETE /requests/{request}` | cancel | 202 (signal sent) or 200 (already settled) |

### 9.1 Requests

- **Body of `POST /messages`**: the message itself, UTF-8, at most `EXTERNAL_ACCESS_MAX_BODY_BYTES`
  (16 KiB) and `CHAT_MESSAGE_MAX_LENGTH` characters.
  - It is read through `ingestion/parser.read_bounded_body`.
  - The `Content-Type` is `text/plain` (charset UTF-8 assumed) or absent.
  - JSON and forms are refused with 415, and the body says to send plain text.
  - An empty body is 422.
- **Query string**: `discussion`, `create` (`1` or `0`), `wait` (seconds), `mode` (`auto`,
  `pipeline`, `react`), and `lat`, `lon`, `accuracy` (all or none). An unknown parameter is a 422
  that names it.
- **Headers**:
  - `Authorization: Bearer lak_…`, or the bare key in that header;
  - `Idempotency-Key` (optional, 1 to 128 printable ASCII characters).

### 9.2 Responses

Every response is `Content-Type: text/plain; charset=utf-8` with `Cache-Control: no-store`, and
carries:
- `X-LIA-Status`: the `TurnStatus`, or `error` for a refusal before the turn;
- `X-LIA-Request`: the handle, whenever a run exists;
- `X-LIA-Error`: the code, on a failure or a refusal;
- `Retry-After` and `Location` where the table says so.

| Outcome | HTTP | Body | Extra headers |
|---|---|---|---|
| `answered` | 200 | the answer, plain text | |
| `question` | 200 | the question; for a confirmation, a last line with the app's link | |
| `failed`, `unknown` | 200 | a sentence that says what happened | `X-LIA-Error` |
| `running` | 202 | a sentence (« LIA is still working on it ») | `Location: /api/v1/assistant/requests/{request}`, `Retry-After: 5` |
| `busy`, `question_pending`, `discussion_ambiguous`, `discussion_changed`, `request_in_progress` | 409 | a sentence; for `question_pending`, the question and the link; for an ambiguity, the titles | `Retry-After` when meaningful |
| `refused` (account or instance ceiling), rate limit | 429 | a sentence | `Retry-After` when known |
| empty body, `idempotency_key_reused`, unknown parameter | 422 | a sentence naming the field | |
| missing or invalid key | 401 | a sentence | `WWW-Authenticate: Bearer realm="LIA"` |
| switch off, capability closed | 403 | a sentence | |
| discussion or request not found | 404 | a sentence | |
| body too large | 413 | a sentence | |
| JSON or form body | 415 | « send the message as plain text » | |
| admission store unavailable | 503 | a sentence | `Retry-After: 60` |

- The pre-turn refusals are raised by centralized raisers (`core/exceptions_domains.py`), with the
  dominant structured detail `{"error": <code>, "message": <localized>}`.
- A small exception handler, scoped to this router, renders that detail as plain text with
  `X-LIA-Error`, so the app's JSON contract for other routes is unchanged.
- The guide documents every code.

### 9.3 Settings routes (session)

These live under `/api/v1/external-access`, are mounted with the same flag, and answer JSON for the
app.

| Route | Notes |
|---|---|
| `GET /` | `ExternalAccessView{enabled, capability_open, dispensing_open, rest_url, keys: list[KeyView]}` |
| `PATCH /preferences` | `{enabled}` |
| `POST /keys` | `{label, level, concise_answers}`; step-up; answers `IssuedKeyView{key, secret}` |
| `PATCH /keys/{key_id}` | `{level?, concise_answers?}`; step-up for a level change |
| `POST /keys/{key_id}/rotate` | step-up; answers `IssuedKeyView` |
| `DELETE /keys/{key_id}` | 204 |

- `rest_url` is the one source of the address: `{settings.api_url}/api/v1/assistant`.
- `dispensing_open` mirrors `settings.act_authorizations_enabled`, so the screen can say when `full`
  behaves as `standard`.
- Each route uses `Depends(get_current_active_session)` or `require_recent_step_up`, declares a
  response model, sends `Cache-Control: no-store`, and checks ownership with
  `check_resource_ownership(..., hide_existence=True)`.
- The routes are rate-limited by `create_user_rate_limiter`.
- With the capability closed, the view lists the keys and allows revoking them; creation and level
  changes are refused (ADR-280).

### 9.4 CORS and the network

- CORS is unchanged: a third-party page cannot call the API with a key.
- The global per-address limit (300/min) and the scan protection apply as to any route. A wrong key
  or a repeated wrong URL never bans the household's address.

## 10. Configuration

`core/config/external_access.py` (`ExternalAccessSettings`, in the `Settings` MRO). The defaults
live in `core/constants.py`, and the keys are added to the five env templates and the four live env
files. The capability is off on the demonstrator.

| Setting | Default | Bound |
|---|---|---|
| `EXTERNAL_ACCESS_ENABLED` | false | |
| `EXTERNAL_ACCESS_DEFAULT_WAIT_SECONDS` | 25 | 0..max |
| `EXTERNAL_ACCESS_MAX_WAIT_SECONDS` | 90 | 1..90 (under the edge's read timeout) |
| `EXTERNAL_ACCESS_ADMISSION_WAIT_SECONDS` | 10 | 0..30 |
| `EXTERNAL_ACCESS_POLL_INTERVAL_SECONDS` | 2 | 1..10 |
| `EXTERNAL_ACCESS_RUN_TIMEOUT_SECONDS` | 300 | 60..1800, through `unattended_turn_seconds` |
| `EXTERNAL_ACCESS_REQUESTS_PER_MINUTE_PER_KEY` | 6 | 1..60 |
| `EXTERNAL_ACCESS_REQUESTS_PER_DAY_PER_KEY` | 100 | 1..10000 |
| `EXTERNAL_ACCESS_REQUESTS_PER_MINUTE_PER_USER` | 20 | 1..120 |
| `EXTERNAL_ACCESS_MAX_KEYS_PER_USER` | 10 | 1..100 |
| `EXTERNAL_ACCESS_MAX_BODY_BYTES` | 16384 | 1024..65536 |
| `EXTERNAL_ACCESS_HANDLE_TTL_SECONDS` | 86400 | 3600..604800 |
| `EXTERNAL_ACCESS_IDEMPOTENCY_TTL_SECONDS` | 86400 | 60..604800 |
| `EXTERNAL_ACCESS_IDEMPOTENCY_LEASE_SECONDS` | 60 | 10..600 |

**Capability**: `PlatformCapability.EXTERNAL_ACCESS` (`family="reach"`, `route_enforced=True`,
`service_enforced=True`, setting key `CAPABILITY_EXTERNAL_ACCESS_ENABLED`, env flag
`external_access_enabled`). It is a capability-map node `external_access` paired with the settings
section `external-access`.

**Redis families** (`key_families.py`), all `USER_RUNTIME`: `external_access:rate`,
`external_access:idem`, `external_access:stamp`.

## 11. Settings section and guides

### 11.1 Section `external-access`

The section sits in Preferences › Notifications and communication, after `channels`, in
`ExternalAccessSettings.tsx`. It is registered in the four files (`settings-sections.ts`,
`settings-section-registry.tsx`, `settings-search.ts` with its keywords in six languages,
`settings-section-icons.ts`). It holds, in order:

1. **The person's switch** (`Switch` with `busy`). When the capability is closed, the section says so
   and offers no switch.
2. **The address** (`rest_url` from the server's view) with a copy button.
3. **Keys**:
   - the list shows label, prefix, level, creation date and last use, with change level, rotate and
     revoke through `RowActions`;
   - the creation form takes a label, a level (three `OptionCard`s, Standard preselected) and a
     « Concise answers » switch, off by default and editable on each row. It is wrapped in
     `useStepUpGuard`;
   - **choosing Complete opens a second step** before the key is made or raised. It lists what LIA will
     no longer ask (mail, SMS, calls, creations), what it will always ask (deletions, site forms,
     connected tools, network access, the browser), and says that the person stays responsible and
     that a stolen key could act in their name (the ADR-418 « stop asking » pattern). When the
     operator's switch is off, the step says that Complete behaves as Standard;
   - the secret is shown once in `IngestionApiPanel`, which takes the focus, with an `aria-live`
     announcement.
4. **"Integration guide"**: a link to the guide page.

The section reads through `useApiQuery` with `decode` (ADR-411); its closed lists are declared in the
two web guards. It is mobile-first: one column, 16 px fields, 40 px controls, no horizontal scroll at
320 px. It refreshes in place and uses `aria-disabled`.

### 11.2 Integration guides (D8)

- Six files, `apps/web/src/data/guides/external-access.{en,fr,de,es,it,zh}.md`, read server-side as
  `HowContent.tsx` reads its guide.
- The page is `app/[lng]/dashboard/settings/external-access/guide/page.tsx`. A client part replaces
  `{{REST_URL}}` and `{{APP_URL}}` with the server's view. The secret is never injected.
- Sections, in order:
  1. **Principles**: key, levels (what Complete does and does not do), discussion, waiting and the
     handle, questions, limits, security rules (never in a web page; never give a Complete key to a
     program that relays someone else's text).
  2. **Siri and iOS Shortcuts, step by step**: dictate; « Obtenir le contenu de l'URL » with method
     POST, body « Fichier » holding the dictated text, headers `Authorization` and
     `Content-Type: text/plain`, URL `…/messages?wait=25`. Then, if `X-LIA-Status` is `running`,
     repeat up to 8 times a GET of `…/requests/<X-LIA-Request>?wait=25`. Speak the text on the iPhone.
     Give the Siri phrase. Explain that a clarification is answered by running the Shortcut again.
  3. **Android** (HTTP Shortcuts, Tasker).
  4. **ESP32**: an Arduino sketch with the CA bundle, NTP, `setTimeout(60000)`, a plain-text body
     read by `getString()`, and `secrets.h` kept out of git.
  5. **The server side of a website**: curl, Python, Node, and why never from the browser.
  6. **Reference**: query parameters, headers, statuses and every code.
  7. **Troubleshooting** by status and code (401 with or without `Bearer`, 403 switch, 409 busy or
     confirmation waiting, 415 JSON sent, 429 ceiling, 524 at the edge).
- Each client's syntax is checked against its current documentation when the guide is written, and
  the guide states the date of that check.

## 12. Cross-cutting

- **Observability**:
  - metrics `external_access_requests_total{outcome}`, `external_access_wait_seconds` (histogram),
    `external_access_auth_refusals_total{reason}`, `external_access_rate_limited_total{bucket}`,
    `external_access_keys_total{event}` and `external_access_dispensed_total{act}`, all exported at
    zero with bounded labels;
  - an « External access » row in `12-channels.json`;
  - alert `ExternalAccessAuthRefusalsHigh`, with its runbook;
  - logs carry ids, codes, counts and durations, never text, titles, labels or keys (ADR-317).
- **Registers and memory**:
  - every request is the person's message (source `user`); the extractions and recall run as for a
    typed one;
  - the archive is stamped (§7.3); an act the `full` level dispensed is filed under the key (§7.2);
  - no LangGraph state key is added.
- **Costs and provider calls (ADR-414)**:
  - a request costs the chat turn it starts (0.023 € median, 0.071 € mean today);
  - an observation, a long-poll, the settings screen and the key lifecycle cost zero provider calls;
  - the surface section adds about 60 to 100 prompt tokens in the dynamic tail;
  - the `full` level adds no call.
- **Privacy**: keys are exported, secrets never. Account deletion cascades and purges the Redis
  families. The switch removes the capability, never the records (ADR-280).
- **Documentation**:
  - the ADR (next free number), which also amends ADR-418 for the `full` level;
  - `docs/technical/EXTERNAL_ACCESS.md`, and `docs/technical/CHANNELS_INTEGRATION.md` for D4;
  - `docs/knowledge/51_external_access.md` and a FAQ section in six languages;
  - INDEX, ADR_INDEX, the living maps, a gitleaks rule for `lak_`, and CLAUDE.md (at most three
    lines).

## 13. Risks

| Risk | Mitigation |
|---|---|
| Stolen key | hashes only; shown once; Standard by default; rotation and revocation; last use shown; rate limits |
| Stolen `full` key | explicit second step; listed acts; deletions and payments excluded; every dispensed act filed under the key; immediate revocation |
| Someone else's text relayed by a server holding a `full` key (injection) | the guide forbids it; Standard recommended for servers; chantier VII's C3 guard will apply once built |
| Implicit answer to a confirmation | a confirmation is never answered from a device (409) |
| Unknown Siri timeout | 25 s default; handle and loop; S2 |
| Edge bot rules on non-browser clients | S3; a documented exception rule if needed |
| Telegram regression (D4, ContextVar, stop watch) | characterization tests first |
| Regression on routines, tickets, voice (shared engine) | optional fields; watch armed only when cancellable; `test:backend:agents` |
| Crossing chantier VII's writes | the `full` lot after its lots, with its session's agreement |
| Stuck idempotency key | lease, release on refusal, crash test |
| Leakage in logs | `test_log_content_guard.py` |

## 14. Test strategy

- **Unit**:
  - the level rules; key format; extraction; title normalization;
  - the pending-question policy for every `HitlInteractionType`;
  - `derive_turn_status`, exhaustive, and its agreement with `view_from_result`;
  - handle seal and open: tamper, age, other user, other key, other purpose;
  - the idempotency state machine;
  - the read-only filter over the whole registry;
  - the surface section, emitted only when set, with an identical static prefix;
  - the status → HTTP mapping, the headers, and the plain-text body of each status and refusal.
- **Integration** (PostgreSQL and Redis /15):
  - issue, change level, rotate and revoke; the `last_used` stamp;
  - no session held during the wait (`pg_stat_activity`);
  - admission failing closed; name resolution and the reset race;
  - the full REST flow with a stubbed graph: answered; running then observed; clarification then
    next message; confirmation waiting → 409; busy; ceiling; cancel; idempotent replay; crash between
    claim and bind; JSON refused;
  - `full`: a dispensable draft is confirmed without a card and filed under the key; a deletion still
    asks; the operator's switch off makes it ask.
- **Agents**: `task test:backend:agents` after the `out_of_turn_run` change.
- **Frontend**: vitest for the section's states, step-up, the second step of Complete, the secret
  shown once with the focus, i18n names, refresh in place and the decoded answers; hermetic
  Playwright for enable, create (Complete included), copy, revoke, the guide, keyboard-only use and
  320 px.
- **Guards**: demo exposed routes, env parity, key families, capability coverage, data map, log
  content, metric coverage, file size, i18n parity, web closed lists, the act registry,
  `task lint:docs`.
- **Owner proofs**: an iPhone with Siri (S2, then S6 with a `full` key), the edge with real clients
  (S3), an ESP32 (S4), Android.

## 15. Part 2 (deferred): MCP server and OAuth 2.1

The v2 design (`git show 09a9421e6:…`, its §10 and §11) stays the basis. It covers:
- a stateless MCP 2026-07-28 server built on the SDK's `MCPServer`, mounted at `/mcp`;
- tools on `ExternalTurnService`;
- confirmations through MRTR;
- an OAuth 2.1 authorization server with CIMD, DCR, PKCE, RFC 8707 and RFC 9207.

Its plan will be written after Part 1 ships. It will first apply what the 2026-12-11 validation
found:
- decide the SDK version (2.3.0 shipped on 2026-10-02, with server-side changes) and record a dated
  acceptance if the minor stays pinned (ADR-331);
- build a safe return path through the web login (today it always lands on `/dashboard`);
- keep the global `frame-ancestors 'self'` for the consent page (a `'none'` would change `csp.ts` and
  call for `task mobile:probe:{android,ios}`);
- answer MRTR questions with the same rule as Part 1: a clarification is answered, a confirmation is
  never confirmed from outside except by the `full` level's dispensation, and `confirm_always` stays
  impossible;
- add the grant's `client_id`, `client_name` and `resources` columns then, with an additive
  migration;
- register the DCR purge outside `startup/schedulers.py` (14 lines of room), with its agenda label in
  six languages;
- have the demonstrator's Caddyfile refuse `/mcp` and `/.well-known/oauth-*` explicitly;
- state that a single-origin deployment does not serve `/mcp` or `/.well-known/*`.

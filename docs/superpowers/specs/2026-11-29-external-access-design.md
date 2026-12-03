# External access to LIA — personal REST API and MCP server: design

**Date**: 2026-11-29 · **Status**: Proposed, owner decisions recorded · **ADR**: ADR-402 (to write in phase 9)
**Analysis** (French): [2026-11-29-external-access-analysis.md](../plans/2026-11-29-external-access-analysis.md)
**Plan**: [2026-11-29-external-access-plan.md](../plans/2026-11-29-external-access-plan.md)

**Relates to**:
- ADR-301 (a request handed to LIA becomes the person's chat turn);
- ADR-263 (effects claimed, registers);
- ADR-280 (one switch per capability);
- ADR-284 (a prompt states what the code enforces);
- ADR-303 (a failure is said);
- ADR-304 (nothing held across a wait);
- ADR-309 (stable prefix before volatile tail);
- ADR-317 (no PII above DEBUG);
- ADR-326 (validated URL fetched on the checked address);
- ADR-378 (Main and annexes, account-wide execution slot);
- ADR-384 (words written while LIA works);
- ADR-386 (signed routine webhooks).

## 1. Goal

A person lets their own devices and programs talk to their assistant from outside the app:
- an iOS Shortcut;
- an Android automation app (HTTP Shortcuts, Tasker);
- an ESP32;
- the **server** side of a website;
- any MCP client (Claude, ChatGPT, Cursor, VS Code, Claude Code, Gemini CLI…).

A request is a chat turn of the person. It runs with their settings, memory, personality,
confirmations and quotas. It is archived in the discussion it names: Main by default, an annex by
id or by exact name. The device receives the whole answer as text.

### Owner decisions (2026-11-29)

| # | Decision |
|---|---|
| D1 | Each credential has an **access level**: `read`, `standard` (acts, confirmations in the app; the default) or `full` (confirmations from the device). An MCP application's level is chosen at consent. |
| D2 | A named discussion that does not exist answers 404, unless the request sets `create_discussion_if_missing`. |
| D3 | External turns teach LIA like typed ones (`learns = true`). A credential marked **automation** (`learns = false`) does not teach. |
| D4 | The plain-text answer directive applies to **every** plain surface, Telegram included. |
| D5 | Personal keys are created from the settings only. No assistant tool creates one in v1. |
| D6 | An MCP server per the **2026-07-28** revision, with OAuth 2.1 for clients that need it. |
| D7 | The person turns the feature on in their settings (off by default), inside the operator's ceiling. |
| D8 | Clear integration guides (six languages) live in the settings section where keys are made. |

### Non-goals (v1), each said in the guides
- No queue when the account is busy: the answer is `busy` with `retry_after`. Section 13 gives the
  path to ADR-384.
- No audio, image or file input. Files the answer produced are named, not returned.
- No SSE streaming on the REST API.
- No MCP Tasks extension or MCP Apps until client support is measured.
- No browser-side calls from third-party origins (CORS stays closed by design).

## 2. Verified context

The facts and their file references are in analysis §2.1. Those that shape this design:
- `stream_instruction` (`infrastructure/scheduler/out_of_turn_run.py`) already runs a person's own
  turn (`spoken_by_person=True`, `resume_pending`, `original_run_id`, `person_waiting`) and returns
  a `RunResult` (`SUCCESS | WAITING | FAILED | QUOTA_BLOCKED | BUSY | PENDING_QUESTION`, `interrupt`).
- `voice_delegation.delegate` is the precedent for a bounded wait. It runs the turn in a supervised
  task under `asyncio.shield` and lets it continue after the caller's bound.
- One graph execution per **account** (`ConversationBusy`). Executions are durable rows
  (`conversation_executions`: `run_id`, `stream_id`, `phase`, `end_state`).
- HITL answers: structured decisions (`hitl_decision = {message_id, action}`) or words classified by
  `HitlResponseClassifier`. Telegram's `_HITL_TYPE_BUTTONS` declares, per `HitlInteractionType`,
  either a pair of actions or free text, and is boot-asserted.
- `mcp==2.2.0` (SDK v2):
  - `MCPServer(token_verifier=…, auth=AuthSettings(…), request_state_security=…)`;
  - `streamable_http_app(stateless_http=True, transport_security=…)` serves 2026-07-28 requests and
    the legacy handshake;
  - `RequestStateBoundary` seals MRTR state (principal, expiry, request digest);
  - `create_protected_resource_routes` serves RFC 9728.
- Its authorization-server routes support neither Client ID Metadata Documents nor RFC 9207 `iss`.

## 3. Architecture

```mermaid
flowchart LR
  subgraph Clients
    SC[iOS Shortcut / HTTP Shortcuts / ESP32 / web server]
    MC[MCP client]
  end
  subgraph LIA API
    REST[REST adapter<br/>/api/v1/assistant/*]
    MCPA[MCP adapter<br/>/mcp · MCPServer stateless]
    AS[OAuth 2.1 AS<br/>/.well-known + /api/v1/oauth/*]
    AUTH[authenticate_bearer<br/>one verifier]
    CORE[ExternalTurnService<br/>submit · observe · answer · cancel · discussions]
    RUN[run_external_turn<br/>supervised · bounded wait]
    OBS[derive_turn_status<br/>facts → TurnView]
  end
  SC --> REST --> AUTH
  MC --> MCPA --> AUTH
  MC -. consent .-> AS
  AUTH --> CORE --> RUN --> SI[stream_instruction<br/>person's own turn]
  CORE --> OBS
  SI --> G[LangGraph turn · registers · archive]
  OBS --> DB[(executions · archive · pending HITL)]
```

- **One core, two adapters.** Transports only translate. Every rule (admission, discussion, level,
  HITL, answer shaping, status) lives in `ExternalTurnService` and the modules it calls.
- **One verifier.** Personal keys and OAuth access tokens resolve to one `ExternalPrincipal`.
- **Nothing held across a wait.** Authentication, discussion resolution and observation each use a
  short `get_db_context()` session, closed before any Redis wait, graph run or poll (ADR-304).

## 4. Credentials, principal and per-person switch

### 4.1 Vocabulary

```python
class AccessScope(StrEnum):
    CONVERSE = "assistant:converse"   # ask, read the answer, list discussions
    ACT = "assistant:act"             # the turn is offered acting tools (confirmations still asked)
    CONFIRM = "assistant:confirm"     # answer a confirmation from outside the app

class AccessLevel(StrEnum):
    READ = "read"           # {CONVERSE}
    STANDARD = "standard"   # {CONVERSE, ACT}            — default (D1)
    FULL = "full"           # {CONVERSE, ACT, CONFIRM}

class CredentialKind(StrEnum):
    PERSONAL_KEY = "personal_key"
    OAUTH = "oauth"
```

`scopes_for(level) -> frozenset[AccessScope]` and `level_for(scopes) -> AccessLevel` are the only
mapping. The second takes the highest level whose scopes are all present.

### 4.2 Storage (new tables, one migration)

**`external_access_grants`** — one row per device or application the person authorized.

| Column | Type | Notes |
|---|---|---|
| `id` | UUID PK | `UUIDMixin` |
| `user_id` | FK `users.id` `ON DELETE CASCADE` | indexed with `revoked_at` |
| `kind` | `String(16)` | `CredentialKind` |
| `label_encrypted` | `Text` | the person's own words (`encrypt_data`) |
| `client_id` | `String(512)` NULL | OAuth `client_id` (a URL for CIMD) |
| `client_name` | `String(200)` NULL | from client metadata, shown at consent and in the list |
| `access_level` | `String(16)` | `AccessLevel` |
| `learns` | `Boolean` | D3, default true |
| `resources` | `ARRAY(String(512))` | canonical resource URIs the grant may reach |
| `last_used_at`, `revoked_at` | `DateTime(tz)` NULL | |
| `revoke_reason` | `String(32)` NULL | `owner`, `rotated`, `refresh_reuse`, `code_reuse` |
| `created_at`, `updated_at` | `TimestampMixin` | |

**`external_access_tokens`** — secrets, stored as SHA-256 hex, never in clear.

| Column | Type | Notes |
|---|---|---|
| `id` | UUID PK | |
| `grant_id` | FK grants `ON DELETE CASCADE` | |
| `user_id` | FK `users.id` `ON DELETE CASCADE` | denormalized for purge and lookup |
| `kind` | `String(16)` | `personal`, `access`, `refresh` |
| `token_hash` | `String(64)` UNIQUE | |
| `token_prefix` | `String(16)` | the first 12 characters, shown in the list |
| `expires_at` | `DateTime(tz)` NULL | NULL for a personal key |
| `consumed_at` | `DateTime(tz)` NULL | a refresh token's single use |
| `revoked_at` | `DateTime(tz)` NULL | |
| `created_at` | `DateTime(tz)` | |

**`external_access_clients`** (global) — clients registered through RFC 7591. CIMD clients are
never stored; their documents are cached in Redis.

| Column | Type |
|---|---|
| `id` | UUID PK |
| `client_id` | `String(64)` UNIQUE |
| `client_name` | `String(200)` |
| `redirect_uris` | `ARRAY(Text)` |
| `grant_types` | `ARRAY(String(32))` |
| `token_endpoint_auth_method` | `String(32)` (`none` or `client_secret_basic`) |
| `client_secret_hash` | `String(64)` NULL |
| `application_type` | `String(16)` (`web` or `native`) |
| `created_at`, `last_used_at` | `DateTime(tz)` |

**Other schema changes:**
- `users.external_access_preferences` (JSONB NULL), read through
  `ExternalAccessPreferences(enabled: StrictBool = False)`. Fail closed: an unreadable value reads
  as disabled.
- Index `ix_conversation_executions_user_run (user_id, run_id)`, used by observation (§6.6).

**Data map:**
- grants: `USER_PURGED` + `FULL` export (label decrypted, level, dates);
- tokens: `USER_PURGED` + `EXCLUDED`;
- clients: global;
- `users.external_access_preferences`: `SCRUBBED_PREFERENCE`.

### 4.3 Personal keys
- Format: `lak_` + `secrets.token_urlsafe(32)`. The prefix lets `extract_bearer` refuse foreign
  tokens early and lets secret scanners recognize it (gitleaks rule in phase 9).
- Shown **once**, in the answer of the request that created it.
- Default resources: REST and MCP (`{api_url}/api/v1/assistant` and `{api_url}/mcp`, canonical, no
  trailing slash).
- Lifecycle:
  - **issue**: step-up required, limit `EXTERNAL_ACCESS_MAX_KEYS_PER_USER` active;
  - **rotate**: a new token on the same grant; the previous token is revoked at once;
  - **revoke**: the grant and every token it holds.
- Label: 1–128 characters, no NUL.

### 4.4 Verification (`authenticate_bearer`)
1. `extract_bearer(header)` accepts only `Authorization: Bearer <token>`. A token in the query
   string is ignored.
2. Look up `token_hash` joined to its grant and user: token, grant and user all active, token not
   expired, and the grant's `resources` contain the resource being called.
3. Check the person's switch (D7). Off: 403 `external_access_disabled`.
4. Return `ExternalPrincipal(user_id, grant_id, kind, client_id, scopes, learns, resources)`.
5. `last_used_at` is stamped on a session of its own, under `SET LOCAL lock_timeout`, at most once a
   minute per grant (a Redis marker). A failed stamp never fails the request.

Failure answers:
- 401 with `WWW-Authenticate: Bearer realm="LIA"`. On `/mcp` with OAuth on, the header also carries
  `resource_metadata=".../.well-known/oauth-protected-resource/mcp"` and `scope="assistant:converse"`.
- Missing scope: 403 `insufficient_scope`.

### 4.5 Admission and limits (fail closed)

Run before any graph work. Redis buckets in family `external_access:rate`:
- per grant per minute (6) and per day (200);
- per account per minute (20).

Then `UsageLimitService.check_user_allowed`. Redis unavailable: 503 with `Retry-After: 60`
(precedent: `ingestion/limits.py`). Every number is a setting (§12).

## 5. Discussion resolution

`resolve_discussion(owner_id, reference: str | None, *, create_if_missing: bool, language: str,
request_id: UUID) -> ResolvedDiscussion`, which opens its own short sessions (ADR-304):
- `None` or blank: Main, created on first use (`ensure_primary`).
- A UUID: that discussion if owned and not deleted, at its **current** revision. Otherwise 404,
  existence hidden.
- Otherwise a name:
  - normalized by `normalize_discussion_title`: NFKC, `casefold()`, whitespace collapsed, stripped;
  - compared, in Python, with the normalized titles of the owner's non-deleted **secondary**
    discussions, all of them, read by one repository query that returns id, title and revision;
  - zero matches: 404 `discussion_not_found`, unless `create_if_missing` is set, which calls
    `create_secondary(request_id=<derived from the Idempotency-Key, else uuid4>, title=<as given>)`
    and respects `secondary_conversations_enabled`;
  - two or more: 409 `discussion_ambiguous`, with the candidates' `{id, title, updated_at}`.

The resolution's `ConversationRef` is passed to `StreamRequest` with its revision. A reset between
resolution and admission refuses with `ResourceConflictError`; the core maps it to 409
`discussion_changed`, and the client retries.

## 6. The core: `ExternalTurnService`

`domains/external_access/turns.py`; every method takes an `ExternalPrincipal`.

```python
async def submit(self, principal, command: SubmitCommand) -> TurnView
async def observe(self, principal, handle: str, *, wait_seconds: int | None) -> TurnView
async def answer(self, principal, command: AnswerCommand) -> TurnView
async def cancel(self, principal, handle: str) -> TurnView
async def discussions(self, principal) -> list[DiscussionView]
```

### 6.1 `SubmitCommand`

| Field | Type |
|---|---|
| `text` | `str` 1..`CHAT_MESSAGE_MAX_LENGTH` |
| `discussion` | `str \| None` |
| `create_discussion_if_missing` | `bool` |
| `wait_seconds` | `int \| None`, clamped to `[0, EXTERNAL_ACCESS_MAX_WAIT_SECONDS]`, default `EXTERNAL_ACCESS_DEFAULT_WAIT_SECONDS` |
| `location` | `GeoPoint \| None` |
| `idempotency_key` | `str \| None` |
| `transport` | `Transport` (`rest` or `mcp`, for metrics) |

### 6.2 Submission flow
1. Admission (§4.5).
2. Idempotency, when a key is given: `SET NX` of `external_access:idem:{user}:{sha256(key)}`, value
   `{payload_digest, handle?}`, TTL `EXTERNAL_ACCESS_IDEMPOTENCY_TTL_SECONDS`.
   - Key present with the same digest: return `observe(handle)`.
   - Different digest: 422 `idempotency_key_reused`.
   - Present but no handle yet (concurrent first attempt): 409 `request_in_progress` with
     `Retry-After: 2`.
3. Resolve the discussion (§5).
4. Pending question: if the discussion's runtime holds one, return status `question_pending` with
   the `QuestionView` (§6.4). Nothing runs; nothing is answered implicitly.
5. Mint the run identity: `run_id = stream_id = generate_run_id()`, then seal the handle (§6.5) and
   store it under the idempotency key.
6. Start `run_external_turn` (§7) in a supervised task. Wait at most `wait_seconds`, then build the
   view from the `RunResult` (`view_from_result`) or, if the wait elapsed, from `observe`
   (status `running`).

### 6.3 Answering a question (`AnswerCommand`)

| Field | Notes |
|---|---|
| `question_id` | the pending interrupt's `message_id` |
| `discussion` | `str \| None` |
| `decision` | one of the question's declared `answers` |
| `text` | free words |

Exactly one of `decision` and `text`.

**Rules:**
- **Staleness**: the question must be the discussion's **current** pending question with this
  `message_id`, otherwise 409 `question_expired`.
- **Scope**: kinds in `CONFIRMATION_KINDS` require `assistant:confirm`. The other kinds (`clarification`,
  `entity_disambiguation`) require `assistant:act`. Missing scope: 403 `insufficient_scope` with the
  scope named.
- **Single use**: `SET NX external_access:answer:{user}:{question_id}`, TTL 10 min. A second answer
  to the same question returns `observe` of the first.

**Execution:** `run_external_turn` with `resume_pending=True`, `original_run_id = pending.run_id`, and:
- a decision: `hitl_decision = {"message_id": question_id, "action": decision}`; no classifier call;
- words: `prompt = text`; classified exactly as in the chat.

`CONFIRMATION_KINDS` lives in `domains/agents/services/hitl/plain_answers.py`. Every
`HitlInteractionType` is classed there, and this is asserted at boot.

### 6.4 `TurnView` (shared by REST and MCP)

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

class QuestionView(BaseModel):
    id: str
    kind: str
    text: str                     # plain text; a draft's content is included
    answers: list[str] | None     # e.g. ["confirm", "cancel"]; None = free words
    answerable_here: bool         # scope check against the caller
    confirm_url: str | None       # {frontend_url}/{lng}/dashboard/chat?conversation=…&conversation_revision=…

class TurnView(BaseModel):
    status: TurnStatus
    request: str | None           # sealed handle
    discussion: DiscussionView    # id, kind ("main"|"secondary"), title (None for Main)
    answer: AnswerText | None     # {text, markdown, files: [{name, kind}]}
    question: QuestionView | None
    retry_after_seconds: int | None
    error: ErrorView | None       # {code, message (person's language)}
```

Every field carries a `Field(description=…)` for the OpenAPI schema and the MCP `outputSchema`.

### 6.5 Handles
- `seal_handle(RequestHandle) -> str` and `open_handle(token, principal) -> RequestHandle`.
- Built on `encrypt_data` / `decrypt_data` (Fernet: authenticated and timestamped).
- Payload: `{"v": 1, "u": user_id, "g": grant_id, "c": conversation_id, "r": revision,
  "run": run_id, "s": stream_id, "t": issued_at}`.
- `open_handle` refuses (404 `request_unknown`) when the token is unreadable, older than
  `EXTERNAL_ACCESS_HANDLE_TTL_SECONDS`, not version 1, or for another user or grant.
- A handle holds no secret: it is useless without the credential of the grant it names.

### 6.6 Observation: status from recorded facts

`derive_turn_status(facts: TurnFacts, handle: RequestHandle, *, principal: ExternalPrincipal,
language: str) -> TurnView` is a **pure** decision table, tested exhaustively.
`collect_turn_facts(handle)` reads, on short sessions:

| Fact | Source |
|---|---|
| active execution with this `run_id` | `snapshot_for_owner(user_id)` |
| latest closed execution for `(user_id, run_id)` and its `end_state` | new index |
| pending question with this `run_id` | `check_pending_hitl_uncached(runtime_id)` |
| answer row: assistant, visible, `run_id`, not `hitl_question`, not `turn_note`, created after `issued_at` | through a declared reader in `conversations/message_readers.py` (`VISIBLE_ONLY`) |
| the discussion's current revision | catalogue |

**Order of the rules:**
1. Revision changed: `UNKNOWN`, code `discussion_reset`.
2. Active execution: `RUNNING`; if its phase is `recovering`, `UNKNOWN`, code `recovering`.
3. Pending question: `QUESTION`.
4. Answer row: `ANSWERED`, or `FAILED` with code `interrupted` and the partial text when the row's
   metadata says `interrupted`.
5. Latest end `INTERRUPTED`: `FAILED`, code `interrupted`; `UNSTARTED`: `FAILED`, code `not_started`;
   `NORMAL` with no answer row: `UNKNOWN`, code `no_answer_recorded`.
6. Nothing: `UNKNOWN`, code `not_found`.

**Agreement test:** `view_from_result(RunResult)` (the synchronous path) and `derive_turn_status`
(the observation path) give the same status for every scenario of the shared fixture.

**Long-poll:** `observe(..., wait_seconds=N)` re-collects every `EXTERNAL_ACCESS_POLL_INTERVAL_SECONDS`
(2 s) while the status is `RUNNING`, up to N seconds, with no session held between reads.

### 6.7 Cancellation
`cancel(handle)` signals the turn's stream (`request_cancel`, the web Stop's signal). External
turns are admitted `cancellable=True`. It returns `observe`. The REST client disconnecting does
**not** cancel (§9.4); MCP is covered in §10.6.

### 6.8 Answer shaping
- `answer_markdown(content)`: an HTML document converted, cards left out. It moves from
  `infrastructure/channels/telegram/formatter.py` to `domains/agents/display/answer_text.py`, and
  Telegram imports it from there.
- `answer_plain_text(content) = markdown_to_plain_text(answer_markdown(content))`.
- Generated files: `answer.files = [{name, kind}]`, from the `done` chunk's file ids. They are shown
  in the app; no URL is returned in v1.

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
    hitl_decision: Mapping[str, str] | None
    location: GeoPoint | None
    wait_seconds: int
    context: RunContext            # resolve_run_context(...)

async def run_external_turn(request: ExternalTurnRequest) -> RunResult | None   # None: the wait elapsed, the turn runs on
```

It builds a `StreamRequest` with:
- `spoken_by_person = principal.learns` (an automation credential runs as an automated source, D3);
- the memory, journals and psyche flags from `RunContext`;
- `execution_mode = context.execution_mode`;
- `display_mode = "markdown"`: no data cards for a plain surface, and the answer is sized to what is
  shown;
- `max_attempts = 1`: a generation whose outcome is unknown is never relaunched (ADR-221);
- `timeout_seconds = unattended_turn_seconds(settings.external_access_run_timeout_seconds)`;
- `person_waiting = wait_seconds > 0`;
- `cancellable = True`;
- conversation id and revision from `target`; `run_id`, `original_run_id`, `resume_pending`;
- `hitl_decision`;
- `browser_context = BrowserContext(geolocation=…)` from `location`.

`StreamRequest` gains `browser_context`, `hitl_decision` and `cancellable`, passed through
`_one_attempt` and `internal_turn`.

Around the call, two ContextVars are published, both reset in `finally`:
- `answer_surface_ctx = AnswerSurface.EXTERNAL` (§8);
- `external_access_ctx = ExternalAccessContext(grant_id, kind, level, learns)`. It is read by the
  catalogue filter (§7.1) and by the archive stamp (§7.2).

Account busy: wait up to `EXTERNAL_ACCESS_ADMISSION_WAIT_SECONDS` (10 s) for admission, polling
every second, within the caller's budget. Then `BUSY` with `retry_after_seconds = 15`.

### 7.1 Level enforcement (one authority)
`build_turn_catalogue` (`agents/services/turn_catalogue.py`) gains a fifth filter: when
`external_access_ctx` says `read`, keep only manifests where `is_offerable_read_only(m)`.

```python
def is_offerable_read_only(manifest: ToolManifest) -> bool:
    return is_read_only_tool(manifest) and manifest.mutation_policy not in ACTING_POLICIES
```

It lives in `registry/catalogue.py`, beside `is_read_only_tool`. MCP manifests carry their derived
policy since registration. `standard` and `full` are not filtered at tool level: an act still asks.
The difference is only who may answer (§6.3).

### 7.2 Provenance
`with_origin_stamp` (`agents/api/run_origin.py`), called by every archive builder and by
`archive_user_message_first`, also stamps `{"external_access": {"grant_id": …, "kind": …}}` when
`external_access_ctx` is set. It returns a new dict. `test_archive_rows_are_stamped_guard.py` gains
the assertion. The register `source` stays `user`, or `scheduled` when `learns` is false (D3).

## 8. Plain-text answers (D4)

- `plain_surface_ctx: ContextVar[bool]` becomes `answer_surface_ctx: ContextVar[AnswerSurface | None]`,
  with `AnswerSurface = StrEnum("telegram", "external")`.
- Every reader of the old boolean reads `renders_markup() -> bool`: `card_html.card_surface`,
  `chat_cards_reach_the_person`, `notices_reach_the_person`, `channel_gateway`.
- A new line in `prompts/v1/response_context_sections.txt`, placed before `user_query` so it stays in
  the dynamic tail (ADR-309):

```
answer_surface|AnswerSurface|This answer is delivered as plain text and nothing else is shown with it: no card, no table, no button. State in the sentences themselves every fact the person asked for (times, dates, names, places, amounts, counts), most important first; never refer to anything shown below, above or on screen.
```

- Its content comes from a new lines file `prompts/v1/answer_surface_lines.txt`, read by
  `parse_prompt_sections`, one line per surface:
  - `telegram|A Telegram chat: it shows text and links.`
  - `external|A device or program of the person's (a phone shortcut, a small screen, a speaker, a server): it receives text only.`
- `get_response_prompt` reads the surface, empty outside a plain surface, so the section is not
  emitted (ADR-284). Zero lines added to `response_node.py`.
- **Measurement before keeping the wording (S5)**: a corpus of 20 requests (agenda, mail, weather,
  places, contacts, tasks, mixed) in `cards`, `markdown` and `markdown` + directive. Oracle: each fact
  of the tool results the request asked for appears in the text. Paid; the owner approves the budget
  first.

## 9. REST API

Prefix `/api/v1/assistant`. The router is mounted when `EXTERNAL_ACCESS_ENABLED` is set; guarded by
`capability_dependencies(PlatformCapability.EXTERNAL_ACCESS)`; authenticated by Bearer only (no
session, no cookie).

| Method and path | Purpose | Success |
|---|---|---|
| `POST /messages` | submit | 200 (`answered`, `question`), 202 (`running`) |
| `POST /questions/{question_id}/answer` | answer | as above |
| `GET /requests/{request}` `?wait_seconds=` | observe (long-poll) | 200 or 202 |
| `DELETE /requests/{request}` | cancel | 202 |
| `GET /discussions` | list (Main first, then annexes by `updated_at` desc) | 200 |

### 9.1 Bodies
- **`POST /messages`**:
  - `application/json` with `{text, discussion?, create_discussion_if_missing?, wait_seconds?,
    location?: {lat, lon, accuracy_m?}}`;
  - or `text/plain; charset=utf-8`, the body being `text` with every default.
  - `extra="forbid"`. Request body limit: 16 KiB.
- **`POST /questions/{id}/answer`**: `{discussion?, decision?, text?, wait_seconds?}`.
- **Headers**:
  - `Authorization: Bearer lak_…`;
  - `Idempotency-Key` (optional, 1–128 printable ASCII);
  - `Accept: application/json` (default) or `text/plain`. Plain text returns the answer, or the
    question's text, or the error message, with the same status codes; `X-LIA-Status` carries the
    `TurnStatus` and `X-LIA-Request` the handle.

### 9.2 Status codes

| Outcome | HTTP | Extra headers |
|---|---|---|
| `answered`, `question`, `failed`, `unknown` | 200 | |
| `running` | 202 | `Location: /api/v1/assistant/requests/{request}`, `Retry-After: 5` |
| `busy`, `question_pending`, `question_expired`, `discussion_ambiguous`, `discussion_changed`, `request_in_progress` | 409 | `Retry-After` when meaningful |
| `refused` (usage limit, instance budget) | 429 | `Retry-After` when the window is known |
| invalid body, `idempotency_key_reused` | 422 | |
| missing or invalid credential | 401 | `WWW-Authenticate` |
| insufficient scope, person's switch off, capability closed | 403 | |
| discussion or request not found | 404 | |
| body too large | 413 | |
| admission store unavailable | 503 | `Retry-After: 60` |

Every response carries `Cache-Control: no-store`.

Errors use LIA's single contract: `{"detail": {"error_code", "message"}}`, raised through
`core/exceptions.py`, with the message in the person's language via `APIMessages` (6 languages).
RFC 9457 was considered and set aside: CLAUDE.md integration rule 13 keeps one error contract.
The guides document each `error_code`.

### 9.3 CORS
Unchanged. `settings.cors_origins` is the app's own. A third-party page cannot call the API with a
key, by design. The guides say so and show the server-side pattern.

### 9.4 Disconnection
A REST client that times out does not cancel the turn: its answer lands in the discussion and stays
readable through the handle. `DELETE /requests/{request}` cancels explicitly.

## 10. MCP server

### 10.1 Endpoint and protocol
- `{api_url}/mcp`, mounted on the API app. It exists when `EXTERNAL_ACCESS_ENABLED` and
  `EXTERNAL_ACCESS_MCP_ENABLED` are both set.
- Built by `build_mcp_app()`: `MCPServer(name="LIA", …)` with
  `.streamable_http_app(streamable_http_path="/", stateless_http=True, json_response=False,
  transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True,
  allowed_hosts=[api host], allowed_origins=settings.external_access_mcp_allowed_origins))`.
- The SDK's session manager runs inside LIA's lifespan, as a startup step in
  `infrastructure/startup/integrations.py` with its shutdown counterpart.
- **Protocols served**: 2026-07-28 (the SDK's modern path) and 2025-11-25 and earlier through the
  SDK's legacy path, stateless (no session kept across workers). Lot 0 proves both and records what
  each supports.
- **Transport rules enforced by the SDK and asserted by our tests**:
  - `MCP-Protocol-Version`, `Mcp-Method` and `Mcp-Name` validated (`HeaderMismatch` -32020);
  - an invalid `Origin` answers 403;
  - GET or DELETE on the endpoint answers 405 for the modern path;
  - notifications are acknowledged 202.
- Body limit 64 KiB. Global rate limit as for any route, plus §4.5 admission on `tools/call`.

### 10.2 Tools

`tools/list` is deterministic and per principal: a `read` principal does not see
`answer_lia_question`. Results carry `ttlMs = 300000` and `cacheScope = "private"`.

| Tool | Arguments | Annotations |
|---|---|---|
| `ask_lia` | `message` (1..10000), `discussion?`, `create_discussion_if_missing?`, `wait_seconds?` (0..max, MCP default 25) | `readOnlyHint` = level is `read`; `destructiveHint` = level is not `read`; `idempotentHint=false`; `openWorldHint=true` |
| `get_lia_result` | `request`, `wait_seconds?` | `readOnlyHint=true`, `idempotentHint=true`, `openWorldHint=false` |
| `answer_lia_question` | `question`, `discussion?`, `decision?`, `text?`, `wait_seconds?` | `readOnlyHint=false`, `destructiveHint=true` |
| `cancel_lia_request` | `request` | `readOnlyHint=false`, `destructiveHint=false`, `idempotentHint=true` |
| `list_lia_discussions` | — | `readOnlyHint=true`, `idempotentHint=true`, `openWorldHint=false` |

- **Output**: every tool declares an `outputSchema` (JSON Schema 2020-12) that is `TurnView`'s, or a
  list of `DiscussionView`. `structuredContent` carries the view; `content` carries one `TextContent`
  in the person's language, the answer text or a status sentence from a lines file.
- **Errors**: a refusal the person can act on (`busy`, `question_pending`, `refused`) is a result with
  `isError=true` and the view in `structuredContent`. Protocol errors are JSON-RPC errors.
- **Descriptions**: technical English from a versioned lines file, `mcp_server_tool_lines.txt`. They
  state the bounds the code enforces (ADR-284).

### 10.3 Confirmations through MRTR

When a turn stops on a question, the tool decides from the question kind, the caller's scopes and
the client's declared capabilities (`ctx.client_capabilities`):

| Question | Caller | Client declares | Result |
|---|---|---|---|
| confirmation kind | `assistant:confirm` | form elicitation | `InputRequiredResult`, `inputRequests.lia_answer` = `elicitation/create`, `mode: "form"`, `requestedSchema` `{decision: {type: string, enum: answers}}`, message = question text |
| confirmation kind | no `assistant:confirm` | URL elicitation | `InputRequiredResult`, `mode: "url"`, `url = confirm_url` (the person confirms in LIA's app) |
| clarification kind | `assistant:act` | form elicitation | form with `{answer: {type: string, maxLength: 10000}}` |
| any | any | none of the above | complete result, `status = question`, the question and its `answerable_here`, telling the model to call `answer_lia_question` or to send the person to `confirm_url` |

- `requestState` is sealed by the SDK's `RequestStateBoundary` (`request_state_security`), which
  binds the principal, a short expiry (10 min) and the request digest. Payload:
  `{handle, question_id, kind}`.
- **Retry**:
  - `inputResponses.lia_answer` is mapped to `AnswerCommand` (`accept` gives the decision or the
    text; `decline` or `cancel` gives the question's second action for a confirmation kind, else
    returns `status = question` again);
  - a URL elicitation's retry calls `observe(handle)` and returns its view: the answer once
    confirmed in the app, the same `InputRequiredResult` while the question still waits.
- Single use is enforced server-side (§6.3). A state replayed after the question was answered
  returns the observed view, never a second decision.
- Never sent: an `inputRequests` type the client did not declare (spec MUST). Sampling, roots and
  logging are never used (deprecated in 2026-07-28).

### 10.4 Long turns and progress
- `ask_lia` waits at most `wait_seconds`. MCP default: `EXTERNAL_ACCESS_MCP_DEFAULT_WAIT_SECONDS`,
  25 s, below common client tool timeouts.
- If the request carries a `progressToken`, `ctx.report_progress` is emitted every 5 s with a
  localized line ("LIA is working…"). This keeps an SSE response alive behind proxies.
- When the wait elapses: `status = running` and `request = <handle>`. The model calls
  `get_lia_result`, which is the 2026-07-28 recommendation of an explicit handle passed as an argument.

### 10.5 Authentication
- `token_verifier = ExternalAccessTokenVerifier` returns `AccessToken(token, client_id = grant id or
  OAuth client_id, scopes, expires_at, resource = the canonical MCP URI, subject = user id,
  claims = {"iss": issuer})` for a personal key or an OAuth access token whose resources include the
  MCP URI.
- `AuthSettings(issuer_url=settings.api_url, resource_server_url={api_url}/mcp,
  required_scopes=["assistant:converse"], validate_token_resource=True)`.
- **Runtime insufficient scope**: a middleware in front of the app reads `Mcp-Method: tools/call` and
  `Mcp-Name`. For `answer_lia_question` with a decision on a confirmation kind and no
  `assistant:confirm`, it answers 403 with `WWW-Authenticate: Bearer error="insufficient_scope",
  scope="assistant:confirm", resource_metadata="…"` (spec §Scope Challenge). Legacy-era requests,
  which carry no `Mcp-Name`, get the same refusal as a tool result.

### 10.6 Cancellation
A closed response stream cancels the **wait** of the tool call (spec: the server stops work on the
request). The LIA turn it started keeps running, and its answer lands in the person's discussion.
This is a deliberate reading of the spec's SHOULD: the turn is the person's message, recorded like
one they typed. `cancel_lia_request` stops it explicitly. The guides say so.

## 11. OAuth 2.1 authorization server (for MCP)

Enabled by `EXTERNAL_ACCESS_OAUTH_ENABLED`, which requires the MCP flag. Issuer: `settings.api_url`
(canonical, no trailing slash). Wire models come from `mcp.shared.auth` so field names follow the RFCs.

### 11.1 Discovery
- `GET /.well-known/oauth-protected-resource/mcp` (RFC 9728): `{resource: "{api_url}/mcp",
  authorization_servers: [issuer], scopes_supported: ["assistant:converse"],
  bearer_methods_supported: ["header"], resource_name: "LIA", resource_documentation: <guide URL>}`.
- `GET /.well-known/oauth-authorization-server` (RFC 8414):

```json
{
  "issuer": "<issuer>",
  "authorization_endpoint": "<issuer>/api/v1/oauth/authorize",
  "token_endpoint": "<issuer>/api/v1/oauth/token",
  "registration_endpoint": "<issuer>/api/v1/oauth/register",
  "revocation_endpoint": "<issuer>/api/v1/oauth/revoke",
  "scopes_supported": ["assistant:converse", "assistant:act", "assistant:confirm"],
  "response_types_supported": ["code"],
  "grant_types_supported": ["authorization_code", "refresh_token"],
  "code_challenge_methods_supported": ["S256"],
  "token_endpoint_auth_methods_supported": ["none", "client_secret_basic"],
  "revocation_endpoint_auth_methods_supported": ["none", "client_secret_basic"],
  "client_id_metadata_document_supported": true,
  "authorization_response_iss_parameter_supported": true,
  "service_documentation": "<guide URL>"
}
```

Both documents carry `Cache-Control: public, max-age=3600`.

### 11.2 Client registration
1. **CIMD**: a `client_id` that is an `https` URL with a path is fetched through LIA's validated
   public fetcher (ADR-326: one validated hop at a time, the checked address pinned), with:
   - 5 s timeout, 64 KiB maximum, JSON only;
   - cache in `external_access:cimd` for `min(Cache-Control max-age, 3600)`.

   Checks: document `client_id` equals the URL exactly; `client_name` and `redirect_uris` present;
   `token_endpoint_auth_method` is `none` (`private_key_jwt` is refused in v1: `invalid_client`).
2. **DCR** (RFC 7591, kept for older clients, deprecated by MCP 2026-07-28):
   - `POST /api/v1/oauth/register`, rate-limited per IP, 10 an hour;
   - accepts `redirect_uris` (https, or loopback http), `application_type`, `client_name`,
     `token_endpoint_auth_method` (`none` or `client_secret_basic`);
   - returns `client_id` (and `client_secret` when confidential, stored hashed);
   - unused registrations are purged after 30 days by a scheduler job (jitter declared).
3. Pre-registration is not offered in v1.

### 11.3 Authorization request — `GET /api/v1/oauth/authorize`
- **Required**: `response_type=code`, `client_id`, `redirect_uri`, `code_challenge` with
  `code_challenge_method=S256`, `resource` (must equal `{api_url}/mcp`, RFC 8707), `state`.
- **`scope`**: optional, a subset of the three; default `assistant:converse assistant:act`.
- **Redirect URI**: exact string match against the registered or document list. A loopback URI
  (`http://127.0.0.1`, `http://[::1]`, `http://localhost`) matches with any port (RFC 8252 §7.3).
- **Errors**: an invalid `client_id` or `redirect_uri` is shown on an error page, never redirected.
  Other errors are redirected with `error`, `state` and `iss` (RFC 9207).
- **Session**: without a LIA session, the request is kept in `external_access:oauth:request` (TTL
  10 min) and the browser goes to the web login, which returns to it.
- With a session, a consent ticket is minted (`external_access:oauth:consent`, bound to the session's
  id, TTL 10 min), and the browser is redirected to `{frontend_url}/{lng}/oauth/consent?ticket=…`.

### 11.4 Consent (web)
- **Page** `app/[lng]/oauth/consent`: `noindex`, `frame-ancestors 'none'`. It shows:
  - the client's name, and its `client_id` **host** in full, so a name cannot impersonate;
  - the redirect host;
  - the access level the client asked for;
  - a level choice no higher than asked;
  - the **learns** switch.
- **`POST /api/v1/oauth/consent/{ticket}`** (session; the ticket must belong to the session):
  - approve: creates the grant and a code (43 random characters, hashed in
    `external_access:oauth:code`, TTL 600 s, bound to client, redirect, challenge, resource, scopes,
    grant);
  - returns `{redirect_to}` with `code`, `state` and `iss`;
  - deny: `error=access_denied`, `state`, `iss`.

### 11.5 Tokens — `POST /api/v1/oauth/token`
- Form-encoded; errors per RFC 6749 (`invalid_request`, `invalid_grant`, `invalid_client`,
  `unsupported_grant_type`, `invalid_scope`).
- **`authorization_code`**:
  - code taken with `GETDEL`; client, redirect and resource must match; PKCE S256 verified;
  - **a code presented twice** revokes the grant and every token it issued (`revoke_reason = code_reuse`);
  - returns `access_token` (`lat_…`, 3600 s), `refresh_token` (`lrt_…`, 30 days), `token_type=Bearer`,
    `expires_in`, `scope`.
- **`refresh_token`**:
  - single use (`consumed_at`) and rotated;
  - **a consumed refresh presented again** revokes the grant (`refresh_reuse`);
  - `scope` may narrow, never widen;
  - refused when the person's switch is off.
- **Revocation** (RFC 7009, `/api/v1/oauth/revoke`): revokes the token. A refresh token revokes the
  grant. Always 200.
- Rate limits per IP and per client on all three endpoints.

### 11.6 Connected applications
The settings list grants of kind `oauth`: client name and host, level, created, last used. Revoking
one revokes every token it holds.

## 12. Configuration

All settings live in `core/config/external_access.py` (`ExternalAccessSettings`, in the `Settings`
MRO), with defaults in `core/constants.py` and the five env templates plus the four live env files.

| Setting | Default | Bound |
|---|---|---|
| `EXTERNAL_ACCESS_ENABLED` | false | |
| `EXTERNAL_ACCESS_MCP_ENABLED` | false | requires the above |
| `EXTERNAL_ACCESS_OAUTH_ENABLED` | false | requires MCP |
| `EXTERNAL_ACCESS_DEFAULT_WAIT_SECONDS` | 45 | 0..max |
| `EXTERNAL_ACCESS_MAX_WAIT_SECONDS` | 90 | 1..110 (under Cloudflare's 125 s) |
| `EXTERNAL_ACCESS_MCP_DEFAULT_WAIT_SECONDS` | 25 | 0..max |
| `EXTERNAL_ACCESS_ADMISSION_WAIT_SECONDS` | 10 | 0..30 |
| `EXTERNAL_ACCESS_POLL_INTERVAL_SECONDS` | 2 | 1..10 |
| `EXTERNAL_ACCESS_RUN_TIMEOUT_SECONDS` | 300 | through `unattended_turn_seconds` |
| `EXTERNAL_ACCESS_REQUESTS_PER_MINUTE_PER_GRANT` | 6 | 1..60 |
| `EXTERNAL_ACCESS_REQUESTS_PER_DAY_PER_GRANT` | 200 | 1..10000 |
| `EXTERNAL_ACCESS_REQUESTS_PER_MINUTE_PER_USER` | 20 | 1..120 |
| `EXTERNAL_ACCESS_MAX_KEYS_PER_USER` | 10 | 1..100 |
| `EXTERNAL_ACCESS_HANDLE_TTL_SECONDS` | 86400 | |
| `EXTERNAL_ACCESS_IDEMPOTENCY_TTL_SECONDS` | 86400 | |
| `EXTERNAL_ACCESS_MCP_ALLOWED_ORIGINS` | empty | list |
| `EXTERNAL_ACCESS_OAUTH_ACCESS_TOKEN_TTL_SECONDS` | 3600 | 300..86400 |
| `EXTERNAL_ACCESS_OAUTH_REFRESH_TOKEN_TTL_DAYS` | 30 | 1..90 |
| `EXTERNAL_ACCESS_OAUTH_CODE_TTL_SECONDS` | 600 | 60..600 |

**Capability**: `PlatformCapability.EXTERNAL_ACCESS` (`family="reach"`, `route_enforced=True`,
`service_enforced=True`, setting key `CAPABILITY_EXTERNAL_ACCESS_ENABLED`). It is a capability-map
node `external_access` paired with the settings section `external-access`, and it is **off** on the
demonstrator (four demo env files).

**Redis families** (`key_families.py`):

| Family | Scope |
|---|---|
| `external_access:rate` | `USER_RUNTIME` |
| `external_access:idem` | `USER_RUNTIME` |
| `external_access:answer` | `USER_RUNTIME` |
| `external_access:stamp` | `USER_RUNTIME` |
| `external_access:oauth:request` | `USER_RUNTIME` |
| `external_access:oauth:consent` | `USER_RUNTIME` |
| `external_access:oauth:code` | `USER_RUNTIME` |
| `external_access:cimd` | `GLOBAL` |

## 13. Settings, guides and the busy path

### 13.1 Settings section `external-access`
Placed in Preferences › Notifications and communication, after `channels`, in
`ExternalAccessSettings.tsx`. It holds, in order:
1. The person's switch. When the capability is closed, it says why and is not offered.
2. The addresses (REST and MCP) with copy buttons (`IngestionApiPanel`).
3. **Personal keys**:
   - list: label, prefix, level, learns, created, last used; actions rotate and revoke (`RowActions`);
   - create: label, level (three `OptionCard`s, Standard preselected), learns switch, wrapped in
     `useStepUpGuard`;
   - the secret shown once in `IngestionApiPanel`, with the focus on it and an `aria-live`
     announcement.
4. **Connected applications** (OAuth), revocable.
5. **"Integration guide"**: opens the guide page.

Mobile-first: one column, 16 px fields, 40 px controls, no horizontal scroll. The section follows
every frontend CLAUDE.md rule (refresh in place, `aria-disabled`, `FormSection`, `RowActions`,
`OptionCard`).

### 13.2 Integration guides (D8)
- Six files `apps/web/src/data/guides/external-access.{en,fr,de,es,it,zh}.md`, app-controlled static
  content.
- Rendered by `app/[lng]/dashboard/settings/external-access/guide/page.tsx`, a server component that
  reads the file. A client part replaces `{{API_ORIGIN}}`, `{{REST_URL}}`, `{{MCP_URL}}` and
  `{{APP_URL}}` with the instance's addresses (`apiEndpointUrl`). The secret is never injected.
- Sections, in order:
  1. Principles (key, level, discussion, sync and async, questions, limits, security rules).
  2. REST reference (requests, responses, statuses, `error_code`s, idempotency, plain text).
  3. iOS Shortcuts (dictate, send, speak; the waiting loop; Siri phrase; share sheet).
  4. Android (HTTP Shortcuts, Tasker).
  5. ESP32 (Arduino sketch: CA bundle, NTP, `setTimeout(60000)`, ArduinoJson, `secrets.h` kept out
     of git).
  6. Server side of a website (curl, Python, Node; why never in the browser).
  7. MCP (address; OAuth clients; header-based clients; the five tools; confirmations).
  8. Troubleshooting by status and code.
- Client-specific syntax is checked against each client's current documentation when the guide is
  written. The guide states the date of that check.

### 13.3 Busy path (documented, not built)
A later lot may keep a busy request as a waiting message (ADR-384) and return `queued`. The release
settles it, and observation finds its turn through the waiting message's departure, which then must
record the run id it started.

## 14. Cross-cutting

- **Observability**:
  - metrics: `external_access_requests_total{transport,outcome}`,
    `external_access_wait_seconds{transport}` (histogram), `external_access_auth_refusals_total{transport,reason}`,
    `external_access_rate_limited_total{bucket}`, `external_access_oauth_events_total{event}`,
    `external_access_cimd_fetch_total{outcome}`, all exported at zero;
  - an « External access » row in `12-channels.json`;
  - alerts `ExternalAccessCredentialReuseDetected` and `ExternalAccessAuthRefusalsHigh`, each with a
    runbook;
  - logs carry ids, codes, counts and durations, never text, titles, labels, client names or tokens
    (ADR-317).
- **Registers and memory**: §7.2. No LangGraph state key is added. Memory, journals and psyche follow
  D3.
- **Costs**: an external request costs the same chat turn. The added prompt tokens are the surface
  section (about 100, dynamic tail). Structured decisions skip the classifier. Each figure is measured
  in S9 before release.
- **Privacy**: grants exported, tokens never. Account deletion cascades and purges the Redis families.
  The person's switch removes the capability, never the records (ADR-280).
- **Documentation**:
  - ADR-402; `docs/technical/EXTERNAL_ACCESS.md`; `CHANNELS_INTEGRATION.md` updated;
  - `docs/knowledge/50_external_access.md`; FAQ section in six languages;
  - INDEX, ADR_INDEX, living maps (brick `t.external_access`, functional brick, history entry, six
    languages, `task docs:maps`);
  - a gitleaks rule for `lak_`, `lat_` and `lrt_`;
  - CLAUDE.md: at most three lines, under Systemic Rules › Tools or Platform.

## 15. Risks

| Risk | Mitigation |
|---|---|
| Stolen credential | Hashes only; shown once; Standard by default; rotation and revocation; `last_used`; rate limits; reuse detection on codes and refresh tokens |
| Implicit answer to a pending question | `question_pending`; explicit answers only; single use |
| Client timeouts (Shortcuts about 60 s, ESP32 65 s, Cloudflare 100–125 s) | Defaults 45 s REST and 25 s MCP; max 90 s; handles; S2–S4 |
| Answers losing card details | Surface section and S5 |
| SSRF through CIMD | Validated fetcher, size and time bounds |
| Open redirect or phishing at consent | Exact redirect match; host shown; errors never redirected for bad client or redirect |
| SDK legacy-era gaps | Lot 0 spike; fallback tool path |
| Contention with the web chat | `busy` with `retry_after`; limits |
| Regressions on Telegram (D4, ContextVar change) | Characterization tests first |
| Leakage in logs | Guard `test_log_content_guard.py` |

## 16. Test strategy

- **Unit**:
  - vocabulary mappings; key format; `extract_bearer`; normalization;
  - `derive_turn_status`, exhaustive over the facts, plus the agreement test with `view_from_result`;
  - handle seal and open (tamper, expiry, cross-user); idempotency digest;
  - catalogue filter over the whole registry; plain answers completeness;
  - surface section emitted only when set; prompt prefix identical for web and external turns;
  - question shaping per kind and scope; MRTR decision table; tool annotations per level;
  - OAuth validators (redirect matching, PKCE, scope narrowing, metadata documents).
- **Integration** (PostgreSQL + Redis /15):
  - issue, rotate and revoke; `last_used` stamp under lock timeout;
  - no session held during the wait (`pg_stat_activity`);
  - name resolution and the reset race; admission fail-closed;
  - the full REST flow with a stubbed graph: answered, running then observed, question then
    decision, `question_pending`, busy, quota, cancel;
  - OAuth code and refresh reuse; DCR; CIMD with a local fake server.
- **Agents**: `task test:backend:agents` after the `out_of_turn_run` changes.
- **MCP conformance**: the SDK's own client over the ASGI app, in modern and legacy eras: discover,
  list, call, MRTR form and url, auth 401 with `resource_metadata`, `insufficient_scope` 403, header
  mismatch, Origin 403. MCP Inspector by hand.
- **Frontend**: vitest (section states, step-up, secret once and focus, i18n names, refresh in place),
  hermetic Playwright (create, copy and revoke; switch; consent approve and deny; guide), 320 px proof.
- **Guards**: demo exposed routes, env parity, key families, capability coverage, data map, log
  content, metric coverage, file size, i18n parity, `task lint:docs`.
- **Owner proofs**: iPhone Shortcut, Android HTTP Shortcuts, ESP32, one OAuth MCP client, one
  header-based MCP client.

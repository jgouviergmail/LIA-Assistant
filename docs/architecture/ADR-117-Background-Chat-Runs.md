# ADR-117: Background Chat Runs — Detached Execution Surviving Client Disconnects (Lots 1-3)

**Status**: ✅ IMPLEMENTED (2026-07-09) — all three lots, flag-gated OFF by
default. Lot 1: durability. Lot 2: live reattachment, 409 concurrency lock,
listener-gated voice — active-run lock (SET NX EX + heartbeat +
conditional-release Lua, POC-L2-1), `GET /runs/active` +
`GET /runs/{stream_id}/stream` (replay + `: replay-end` transport
boundary), frontend silent auto-resume with `isReplay` side-effect
suppression; E2E-proven (322-chunk backlog replayed then live tail after a
10s-detached run). Lot 3: user cancellation — stop button →
`POST /runs/active/cancel` → cross-worker cancel signal polled by a
producer-side watcher (~1s latency), terminal status `cancelled` distinct
from `killed`, synthesized `done` chunk with `metadata.cancelled` (contract
untouched), partial kept and badged `interrupted`, tokens stay billed
(E2E-proven), plus the POC-3 checkpoint sanitation:
`sanitize_stale_dangling_tool_calls` repairs unanswered `AIMessage`
tool_calls AT TURN START in router_node (never in the reducer, where they
are a legitimate mid-run state; HITL resumptions bypass the router via
`Command(resume)`). Amended 2026-09-02: the repair also purges unanswered
CALL BLOCKS from list-shaped content — see the POC-3 note below, the
original filter left them behind and the conversation stayed bricked. Full details:
[BACKGROUND_RUNS.md](../technical/BACKGROUND_RUNS.md).
**Author**: Claude Code (Fable 5)
**Related**: `apps/api/src/infrastructure/streaming/run_stream_broker.py`, `apps/api/src/domains/agents/api/background_runner.py`, [BACKGROUND_RUNS.md](../technical/BACKGROUND_RUNS.md), [ADR-092 (HITL replay-safe)](ADR_INDEX.md), [ADR-063 (cross-worker Redis pub/sub)](ADR_INDEX.md)

## Context

Chat generation was coupled to the lifetime of the HTTP connection. The SSE
endpoint (`POST /agents/chat/stream`) consumed the
`AgentService.stream_chat_response` generator inline: when the client
disconnected — SPA navigation unmounting `useChat` (which aborts the fetch),
tab close, mobile OS dropping the connection — Starlette cancelled the
generator and the LangGraph run died mid-flight. Consequences, all verified
in code before the change:

1. **The whole turn was lost.** Both the user message and the assistant
   response were archived only AFTER graph completion, inside the same
   generator. Any disconnect before that point → nothing in
   `conversation_messages` → the turn vanished on reload.
2. **Billing leak.** `TrackingContext.__aexit__` only persisted token
   records when `exc_type is None`. LLM calls already billed by the
   provider were silently dropped from `message_token_summaries` on every
   disconnect or error.
3. **Cancellation existed only as an accident.** Closing the page WAS a
   cancellation — implicit, dirty, with no finalization. No explicit
   user-facing cancel exists (that is Lot 3).

The product requirements: (a) generation must continue in the background
when the user navigates away or closes the page; (b) the user must be able
to cancel an in-flight response. Both reduce to the same architectural
change: **decouple execution from transport**.

### De-risking study (2026-07, POCs executed in `lia-api-dev`)

Four POCs on the exact production stack (uvicorn 0.48.0 / starlette 1.3.1 /
redis-py 8.0.1 / Redis 7.4 / LangGraph 1.2.4, Python 3.12.13):

- **POC-1 (target architecture)**: a detached asyncio producer publishing
  to a Redis Stream survives client disconnect (30/30 chunks + guaranteed
  finalization after the subscriber aborted at chunk 8); cross-request
  cancellation via a Redis key works from any worker; a cold subscriber
  replays the full stream contiguously from entry 0. PASS 3/3.
- **POC-2 (Redis Streams)**: XADD ≈ 0.09 ms/chunk; full replay of 2000
  chunks in 20 ms; live delivery latency median 0.4 ms; ~122 KB per 1000
  chunks; `EXPIRE` works on stream keys. **Trap proven**: a blocking XREAD
  whose block window reaches the client `socket_timeout` raises
  `TimeoutError` on redis-py 8 → subscribers must poll with SHORT block
  windows (settings-enforced: block 2 s vs socket_timeout 30 s).
- **POC-3 (LangGraph cancellation)**: cancelling mid-node leaves NO partial
  write (state stays at the previous checkpoint); cancelling between
  `call_model` and `execute_tools` leaves a dangling
  `AIMessage(tool_calls)` in the checkpoint; a NEW turn on the same thread
  restarts cleanly from START but the dangling message stays in history and
  poisons the sequence for strict providers (unique tool_call ids proven
  unanswered). The sanitation filter is Lot 3 scope (cancel feature).
- **Amendment (2026-09-02) — "the conversation is never bricked" was false.**
  A ReAct budget exit produces the same dangling state as a cancellation, and
  the Lot 3 filter repaired only half of it: under
  `output_version="responses/v1"` and on Anthropic the call ALSO exists as a
  typed block inside `content`, serialized independently of `tool_calls`.
  Stripping `tool_calls` while copying `content` verbatim left the block AND
  emptied `tool_calls`, so every later pass skipped the message as healthy —
  the conversation was bricked for good. Measured in production: one budget
  exit, eight provider calls dead on *"No tool output found for function call
  …"*, the same call id each time. Both shapes are now purged, and
  `langgraph_history_repairs_total` counts what used to be invisible.
- **POC-4 (worker recycling)**: with `--limit-max-requests` (prod: 10000)
  and NO shutdown drain, an in-flight producer was killed after 1/30 chunks
  when its worker recycled. With a lifespan drain
  (`asyncio.wait(producers, timeout)`), uvicorn waited: 30/30 chunks,
  status `completed`, across 7 worker recycles. **The drain is mandatory.**

Also load-bearing: `stream_chat_response` already had two non-HTTP
consumers running in production daily (scheduled actions executor, channels
inbound handler) — the generator was already transport-agnostic; this
change adds a third consumer, not a refactor of the pipeline.

## Decision

**Detached producer + per-run Redis Stream broker + archive-first, behind
`BACKGROUND_RUNS_ENABLED` (default false).**

1. **Broker** (`infrastructure/streaming/run_stream_broker.py`): one Redis
   Stream per invocation (`chat:run:{stream_id}`), entries = serialized
   `ChatStreamChunk` JSON in an envelope field, terminated by a
   broker-level end marker (`end=1`, `status=completed|error|killed`). The
   end marker is transport-level — **no new ChatStreamChunk type**, the
   SSE contract and its frontend symmetry test are untouched. `XADD` capped
   by `MAXLEN~`, `EXPIRE` armed at end-publish. Subscribers XREAD in a
   short-block loop; empty windows surface as keepalive events (→ SSE
   heartbeats).
2. **Producer** (`domains/agents/api/background_runner.py`): the SSE
   endpoint, flag ON, spawns a detached task that consumes
   `stream_chat_response` and publishes every chunk. The stream ALWAYS
   terminates (completed / error / killed — shielded on hard kill). On
   kill, a best-effort `finalize_partial` callback archives the partial
   assistant content flagged `interrupted` (product decision: partial
   content is KEPT, never silently dropped). Producers register in a
   module set; `drain_chat_producers(timeout)` awaits them at lifespan
   shutdown (POC-4b mitigation). Two identifiers, deliberately distinct:
   `stream_id` (transport — stream key, FRESH per POST) vs `run_id`
   (billing — reused across HITL interrupt + resumption via the new
   `run_id` kwarg on `stream_chat_response`). Reusing the billing id as
   stream key would break HITL resumptions: the interrupt phase's stream
   already carries a terminal marker, so a replay-from-0 subscriber would
   stop there and never see the resumption content (regression-guarded by
   a dedicated producer test).
3. **Archive-first** (`service.py`): the user message is archived BEFORE
   graph execution (with run_id, attachments, STT costs, and
   `hitl_response` when resuming); end-of-run HITL flags (`decision_type`,
   `hitl_interrupted`) are **patched** onto the row at finalization via the
   existing `patch_message_metadata`. Best-effort: an archiving failure
   degrades to legacy behavior, never blocks the run. Scheduled-action
   retries pass `archive_user_message=(attempt == 1)` to avoid duplicate
   user rows.
4. **Billing honesty** (`TrackingContext.__aexit__`): pending token records
   are now persisted on EVERY exit path (normal, exception, cancellation —
   shielded). Safe by construction: the UPSERT commit is incremental and
   idempotent (records cleared after persist), already exercised by
   multi-invocation HITL flows.
5. **Lifecycle**: lifespan shutdown drains chat producers
   (`BACKGROUND_RUNS_DRAIN_TIMEOUT_SECONDS`, 45 s) then generic
   fire-and-forget tasks (`SHUTDOWN_BACKGROUND_TASKS_TIMEOUT_SECONDS`,
   15 s) — wiring the previously dead `wait_all_background_tasks`
   (Systemic Rule: dead code is wired or removed; this also fixes the
   latent kill of memory-extraction tasks at every deploy). Compose
   `stop_grace_period: 90s` on the api service (docker default 10 s would
   SIGKILL mid-drain).
6. **Observability**: `chat_background_producers_active` (Gauge),
   `chat_background_runs_total{status}` (Counter); structured events
   `chat_run_producer_started/completed/error/killed`,
   `chat_producers_drain_*`. The e2e duration metric moves to the producer
   on the flag path (the endpoint no longer sees the whole run).

Multi-worker correctness (prod = 4 uvicorn workers): the producer lives on
the worker that received the POST; subscribers XREAD from any worker; Lot 2
reattach and Lot 3 cancel signal go through Redis (per ADR-063 convention).

## Alternatives rejected

- **External task queue (ARQ/Celery/Dramatiq)**: a dedicated worker process
  would survive API recycling, but adds a new process on the RPi5 (memory),
  dispatch latency, and porting of the full request context (ContextVars
  for MCP/skills, ToolDependencies). The codebase already settled this
  question for scheduled actions (in-process execution). Reconsider only if
  the in-process producer shows its limits.
- **Archive-first alone (no detached execution)**: fixes "message lost" but
  not "continue in background" — a third of the requirement.
- **Redis pub/sub (like `user_notifications:{user_id}`)**: no replay — a
  reattaching client would miss everything already emitted. Streams give
  replay + live tail for free.
- **New `cancelled`/`end` ChatStreamChunk type**: would ripple through the
  frontend symmetry test and the 6-language contract for zero user value;
  the end marker is transport, not content.

## Consequences

- **Flag ON**: navigation/tab-close no longer kills generation; on return,
  the completed turn is in history (via existing reload paths). Errors and
  disconnects always persist the user message and the token records.
- **Voice**: `voice_audio_chunk` entries flow through the stream like any
  chunk (they are NOT replayed usefully and TTS is still synthesized for
  absent listeners) — accepted Lot 1 cost, optimized in Lot 2
  (listener-presence check → skip TTS, product decision already made).
- **Lot 2 (reattach)**: active-run registry (`conversation_id → run_id`,
  TTL + heartbeat), strict one-run-per-conversation lock (409), reattach
  endpoint reading the same stream, frontend `isReplay` handler mode
  (suppress toasts/audio side effects during replay).
- **Lot 3 (cancel)**: cancel endpoint + stop button; checkpoint sanitation
  for dangling `AIMessage(tool_calls)` (POC-3 proof test first); no
  rollback of already-executed tools (documented semantics).
- **Legacy path removal**: the flag-OFF inline path (and
  `iter_with_keepalive` usage in the router) is removed in a follow-up
  release once the flag has been proven in production.
- The `hitl_user_response_archived` / `hitl_interrupted_message_archived`
  log events are replaced by `hitl_user_response_flag_patched` /
  `hitl_interrupted_flag_patched` (same signal, patch semantics).

## Verification

- TDD throughout: 5 settings tests, 5 broker envelope unit tests, 2 broker
  integration tests (real Redis: replay, live tail, keepalive, TTL), 4
  producer integration tests (completed/error/killed/content_replacement,
  real Redis), 5 TrackingContext exit tests, 4 archive-first unit tests,
  1 SSE-formatting integration test.
- Full backend non-regression: 8951 unit tests + integration suite green
  with the feature code merged (flag OFF default), ruff/black/mypy strict.
- Docker E2E (flag ON, dev): nominal streaming UX unchanged; the original
  bug scenario (send → navigate away → return → full turn present, tokens
  billed); HITL interrupt/resume with disconnects; scheduled action without
  duplicate user rows; restart mid-run drains gracefully. See
  [BACKGROUND_RUNS.md](../technical/BACKGROUND_RUNS.md) for the operational
  runbook.

## Amendment 2026-10-13 — a lease says LIA is busy, never a stream nobody writes

The active-run lock has two kinds of holder. The chat producer relays its chunks
through the run stream; a lease (`active_run_lease`: a workboard ticket, a voice
relay, a voice delegation) runs the turn itself and publishes nothing there. Both
were served alike: `/runs/active` and the 409 handed the client the lease's
stream id, the chat reattached to a stream that never received a chunk, and Stop
answered `cancelled: true` while nothing listened for the signal.

- The lock records `relayed` (false for a lease, kept by the heartbeat's re-take).
- `public_active_run` is the ONE client-facing view: `/runs/active` keeps
  `active: true` with `stream_id: null` for a lease, the 409 names no stream,
  Stop answers `cancelled: false`, the reattach answers 404. A lock written
  before the field existed reads as relayed, the behaviour it always had: a
  lease in flight at the deploy keeps it until it ends, minutes later.
- The web keeps a run without a stream ACTIVE (`fetchActiveRun`): the companion
  says LIA is working, and the chat's resume already required a stream id.
- A message sent meanwhile meets the 409 with no stream, so the chat follows
  nothing and shows `errors.chat.run_in_progress` at once. That message used to
  announce a reattachment (« reattaching to it ») it never made — it only shows
  when there is no stream to follow — and now says what happened in the six
  languages: LIA is already working on this conversation, the message was not
  sent.

Guards: `tests/unit/infrastructure/streaming/test_active_run_visibility.py`, the
`chat.test.ts` and `useChat.test.ts` cases for a run with no stream, and the
browser journey `e2e/smoke/chat-thread-held-elsewhere.spec.ts`.

## Amendment 2026-10-15 — an event stream must reach the client before it ends

The API's initial notification event was not observable within ten seconds
through the real Next.js proxy when gzip was negotiated. The same route,
identity, server and client passed with identity encoding. The pinned Next.js
compression package honors the canonical `no-transform` cache directive.

The existing pure-ASGI `SecurityHeadersMiddleware` now adds that directive to
all `text/event-stream` responses, retaining other cache restrictions and
leaving non-stream responses alone. This covers chat and run reattachment as
well as notifications, without disabling compression for ordinary web content.
See [RFC 9111 §5.2.2.6](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.2.2.6).

The HTTP replay on the disposable installation then passed with ordinary client
compression negotiation: immediate connection, continuous Redis notifications,
terminal session revocation and a 401 when reopening with the expired cookie.
`tests/unit/core/test_event_stream_headers.py` covers the first-chunk and cache
policy contract. This does not qualify every possible operator proxy or a
physical mobile device.

## Amendment 2026-11-05 — a cancelled turn writes its spend once

Production: 14 turns in 30 days exactly doubled, 0.76 € counted twice, in the usage logs, the
message summary, the instance ledger and the user statistics. Read on two of them in Loki and
reproduced on dev: `persist_to_database_node_records_snapshot` twice, 10 ms apart, the second write
reporting `node_count: 0` because the first had just emptied the list it had already read.

The pump of `_interleave_side_channel` runs the stream in a task of its own, and it cancelled that
task without waiting for it. So the stream's `finally` (`commit_tracked_spend`) and the turn's
`TrackingContext.__aexit__` ran side by side, each writing the same records: a write is additive, and
the records leave only after its commit. The comment claiming the write « cannot double-count » was
wrong.

- **The stream ends before the turn does**: `cancel_and_wait` (`infrastructure/async_utils.py`)
  cancels the task and gives it `STREAM_TEARDOWN_WAIT_SECONDS`. The wait is bounded: a stream that
  never ends holds nobody.
- **One writer at a time**, whichever door opens: `TrackingContext._write_pending` holds a lock and
  reads what is pending under it, so whoever waited finds nothing left. This holds when the bounded
  wait runs out, and for any other pair of callers.
- **A write of its own is not cut halfway**: `_persist_to_database` runs it through
  `write_through_cancellation`, because a write interrupted at its commit has an unknown outcome and
  the next door would write it again. A caller's session stays in the caller's task.

Proven on real PostgreSQL (`tests/integration/domains/chat/test_tracker_concurrent_doors.py`: 6 rows,
12 with the lock taken away) and on real cancelled turns on dev: one write, then
`tracking_context_no_pending_records`.

**What was doubled before stays as it is** (owner decision, 2026-11-05). No euro was paid twice:
only LIA's own counters read high. Over the last 30 days that is 14 turns on 2 accounts, 0.76 € of
72.68 €; over the whole history, proactive sweeps set aside, 48 turns on 4 accounts, 1.15 € of
186.99 €. Correcting it would rewrite `token_usage_logs`, which billing retains, and three
counters, on turns whose summaries are doubled, single or absent. The price is stated: those
messages keep a cost that reads too high, often double, and the doubles go on in production until
this fix is deployed. A doubled row carries the same `created_at` as its twin, to the millisecond.


## Amendment — 2026-11-10: durable account admission and explicit recovery

The secondary-discussion work separates business discussion identity, its runtime
and a graph invocation. PostgreSQL now owns account-wide graph occupancy through
`conversation_executions`; Redis carries transport, presence and cancellation.
The old `active_run_lease`/registration/heartbeat/read helpers are removed: no
production caller remains, and keeping a TTL admission alternative would permit
unsafe reuse. Their former tests are superseded by the real SQL execution,
supervision, HTTP and recovery contracts under
`apps/api/tests/integration/domains/conversations/`. Redis subscriber/replay/TTL
contracts remain tested in `apps/api/tests/integration/test_active_run_registry.py`.

An unknown stop remains occupied. An operator may quarantine it, establish the
exact worker boot's process and children exited, then close that one fenced
activity. The command is deliberately neither a scheduler nor a provider replay;
its stop attestation is explicit, not inferred from age. See
[the recovery runbook](../runbooks/CONVERSATION_EXECUTION_RECOVERY.md).

A manually launched routine waits for this account authority, including work in
another discussion, and starts independently of the graph which confirmed it.
The actual scheduler still acquires admission; a readiness read grants no lease.

## Amendment 2026-11-13 — a close says how the run ended

Every driver of a run now declares how it ended on its authority (`RunAuthority.end`:
the producer from its status and whether it published an error, the out-of-turn runner
from its outcome, the channel gateway from the stream it relayed), and the close writes it
(`conversation_executions.end_state`: `normal`, `interrupted`, `unstarted`; an undeclared end
is interrupted) under the owner lock, in the transaction that frees the account. The same
transaction settles the messages that waited for the account, and the committed release is
announced to their departure. See
[ADR-384](ADR-384-A-Message-Written-While-LIA-Works-Waits-Its-Turn.md).

## Amendment 2026-12-04 — a stopping worker closes what it holds

**Measured.** Uvicorn 0.48 re-raises the stop signal with its default handler once the
lifespan returns (`Server.capture_signals`): the process dies there, and no task still
pending runs its `finally` — asyncio's own teardown never comes. A probe in the dev image
showed it on one process (exit 143) and on four workers. The drain waited for the chat
producers, then let the worker exit: a producer still running died with its admission
`running` in SQL and no heartbeat. On 2026-12-04 in dev, a voice tail retrying a speech
provider that answered 500 met a `--reload` triggered by an edit; the account then refused
its reset (409 `conversation_busy`), every page load reattached to the dead run until the
orphan grace declared it orphaned, and only the recovery runbook freed it.

**Decision.**

- Every admission a worker reserves is HELD by one task until it is closed
  (`infrastructure/streaming/run_admission.py`): the requester, then the task it is handed
  to in the step that creates it (`hand_over_execution`: chat producers, channel turns),
  then the body that owns it (`owned_execution`). A task that ends forgets what it held.
- The lifespan calls ONE drain for every owner — chat producers, out-of-turn runs, channel
  turns — `drain_held_executions`. It waits as before, the whole
  `BACKGROUND_RUNS_DRAIN_TIMEOUT_SECONDS`, for the runs to end on their own. Then it closes
  admissions (`AdmissionsClosed`, checked again after each commit, synchronously with the
  stop's list), cancels every holder still running — as the person's Stop cancels a run:
  nothing is revoked ahead of the holder's own unwinding, which files what it would file on a
  Stop — and joins them within `EXECUTION_STOP_JOIN_SECONDS`, as the focus and training
  drains and the generic tasks (A05) already did. A run it stops closes as interrupted, its
  partial answer archived; one that never began closes as unstarted; either way the account
  is free. The stop comes after the wait, never out of it: the stop budget grows by
  `EXECUTION_STOP_JOIN_SECONDS` and by the bounded last read below, and the
  `stop_grace_period` of production, the demonstrator and dev with it, each summed by
  `test_graceful_shutdown_budget_guard.py` (the dev API's had held 90 s against a 110 s
  sum).
- Admissions close on the drain's loop only. A worker runs one loop for its life, so this is
  « the worker is stopping »; a later lifespan in the same process (a test client) admits
  again, as the first one did.
- A caller refused by a stopping worker treats it as busy: an out-of-turn run settles
  `BUSY` (for later, never a recorded failure), a waiting message keeps waiting. A channel
  message arriving once admissions are closed is answered with the channel's error, never
  kept waiting for a release that may not come.
- Nothing unknown is inferred: an owner whose writers do not join leaves its activity
  `recovering`, a worker killed outright (SIGKILL, OOM, segfault) leaves it `running`, both
  for the runbook. The shutdown names them from SQL before its pools close
  (`held_executions_left_open`), a read bounded by `EXECUTION_REPORT_TIMEOUT_SECONDS`. Voice
  reservations keep their session protocol.

**Proved** on real PostgreSQL and Redis
(`apps/api/tests/integration/infrastructure/streaming/test_held_execution_drain.py`), and on
a real uvicorn process stopped by a real signal, with a negative control that leaves its
account occupied without the drain (`test_held_execution_drain_process.py`). The order is
held by `test_shutdown_order.py`, the budget by `test_graceful_shutdown_budget_guard.py`.

## Amendment 2026-12-26 — a worker says it is stopping the moment the stop is decided

**Measured** in production, on the deployment of 2026-12-26. Uvicorn stops a worker in two
phases: it waits for the open connections, bounded by `--timeout-graceful-shutdown`, then runs
the lifespan shutdown. Two notification streams (`/api/v1/notifications/stream`), which never
end on their own, held two workers for the whole wait; uvicorn then cancelled them
(`Cancel 1 running task(s)`, then `Exception in ASGI application`: two ERROR lines each).
Meanwhile a worker already stopping won the scheduler's lease and started jobs: the pause
written so that a dying worker never takes them ([ADR-046](ADR-046-Background-Job-Scheduling.md),
amendment 2026-10-13) only ran in the lifespan shutdown, after the wait.

**Decision.**

- ONE door says « this worker is stopping », the moment the stop is decided
  (`infrastructure/startup/draining.py`), armed first in the lifespan (`arm_for_this_worker`).
  It chains the handler uvicorn installs for `SIGTERM` and `SIGINT` and never replaces it:
  uvicorn still decides the stop. The production launcher's server (`DrainingServer`,
  `src/serve.py`) opens it too, before its connection wait, which covers a worker recycled by
  `--limit-max-requests`, where no signal is ever sent. uvicorn spawns its workers, which load
  the launcher again as `__mp_main__` to unpickle the server: the launcher registers itself
  under its canonical name, so the application's hook reaches the server that reads it
  (measured: without it, the hook registered in a spawned worker never ran). A stop the
  server decided before the door existed is read from the server when arming: uvicorn
  installs its handlers before it imports the application, and a signal during that
  import only sets `should_exit` (measured in dev: a worker asked to stop while it
  started was elected, and its stop cancelled the job the election had started).
- What must not outlive the decision reads it there and nowhere else. The scheduler's election
  pauses (`on_draining`, ADR-046 amendment 2026-12-26). A notification stream ends at once
  (`wait_until_draining`, raced against its Redis read, which is cancelled and awaited within
  `SSE_DRAIN_READ_CANCEL_SECONDS`), and the page reconnects to a worker that lives
  (`useNotifications`, its own backoff).
- The state never goes back: a worker that starts to stop does stop. The drain of held
  executions (amendment 2026-12-04) is unchanged and still runs in the lifespan.

**Guards.** `tests/unit/infrastructure/startup/test_draining.py` (the chained handler, the
launcher's hook, the wiring in the lifespan and the scheduler, a failing callback that stops no
other), `tests/unit/domains/notifications/test_stream_drain.py` (an open stream ends and frees
its subscription; a stream opened while its worker stops ends at once), and
`TestTheServerSaysTheStopBeganBeforeWaiting` (`tests/unit/test_serve_launcher.py`). Not yet seen
in production: a deployment stops the release it replaces, so the first stop this code runs is
the deployment after the one that ships it.

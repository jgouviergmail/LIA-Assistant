# Debug observation architecture

The diagnostic pipeline is optional and independent of the business chat transport.
This document supersedes the former end-of-stream aggregate and reducer-owned panel.
See [the user contract](DEBUG_PANEL.md) and
[the qualification record](../superpowers/plans/2026-12-03-debug-panel-implementation-evidence.md).

```mermaid
flowchart LR
  V[Effective UI visibility] --> C[Authenticated reserve / attach / renew]
  C --> R[Atomic Redis lease]
  R --> W[Wake-only worker owner]
  B[Business producers] --> G[Local presence gate]
  G --> P[Lazy bounded immutable projection]
  P --> Q[Bounded fair queue]
  Q --> F[Lease-fenced Redis feed]
  F --> S[Private diagnostic SSE]
  S --> U[Scoped timeline and lazy details]
  U --> H[Explicit read of existing durable facts]
  V --> X[Unmount / abort / close]
  X --> R
  B --> T[Unchanged chat / accounting / registries]
```

## Ownership and seams

| Owner | Responsibility |
|---|---|
| `core/debug_observation.py` | Strict versioned envelope, immutable admission context, lazy observer port; no infrastructure dependency. |
| `core/debug_projection.py` | Two-pass bounded copy: it measures every text, then gives each the same character allowance within the event bound, cutting a longer one in its middle. Every loss is written in place as a marker (`__cut__`, `__omitted__`, `__redacted__`, `__opaque__`); a producer's deliberate summary is `__summary__`, not a loss. Standard scalars (enumerations, instants, UUIDs, decimals, text and integer subclasses) are read through their base classes; a live arbitrary object is never serialized. |
| `infrastructure/debug_observation/presence.py` and `_scripts.py` | Account-scoped capability nonce, atomic admission/renew/close, rate/capacity limits, event fencing, deduplication and exact loss accounting. |
| `infrastructure/debug_observation/control.py` | One temporary worker owner, targeted control reads, conservative local deadlines, fair drain, task/pool teardown. |
| `infrastructure/debug_observation/feed.py` | A streaming pool owned by one feed; bounded reads, loss notices, close on disconnect. |
| `domains/agents/api/debug_router.py` | Existing session auth, permission and target checks; independent control/stream/history routes with `no-store`. |
| `domains/agents/api/debug_history.py` | Existing repository queries with a proven run target, exact totals and scalar allowlists; short sessions only. |
| `domains/agents/services/streaming/observation.py` | Passive actual graph/chunk facts, with no end-of-chat diagnostic wait or additional model call. |
| `domains/chat/observation.py` | Copies records already produced by the accounting owners; never reprices or files a new charge. |
| `infrastructure/observability/debug_callback.py` | Visibility-gated node, model and tool starts and outcomes. The observer keeps bounded coordinates. Runnable parents and LangGraph task UUIDs identify the node even when an adapter flattens callbacks. |
| `infrastructure/observability/debug_values.py` and `domains/agents/observation_values.py` | Bounded adapters: a message's role, text, reasoning, tool calls and provider stop reason (never a signature or an image's bytes); a node's entry state as an index; every data contract declared under `src.domains.agents` by its declared fields, a planning result summarised. Any other object stays opaque and is named by the projection. |
| `components/debug/` | Visibility-owned transport, bounded state/archive, chronology, disclosure, history read and separate native view. |

Source paths in the table are relative to `apps/api/src/`, except the last row,
which is relative to `apps/web/src/`.

## Protocol and lifecycle

`POST /debug/observations` reserves an account-bound viewer but captures nothing.
The private token subsequently travels in the declared observation header, never a URL.
An idempotent creation identity prevents a lost reply from allocating another viewer.
Pending reservations count against capacity.

`GET /debug/observations/{viewer}/events` authorizes and activates once. The UI starts
its owner only after attachment. `PATCH /debug/observations/{viewer}` renews with a
strictly increasing sequence; replayed renewals do not extend expiry. `DELETE` is
idempotent and can still close after permission withdrawal. A closed viewer cannot
be resurrected; reopening gets a new identity.

Control mutations, event admission and native writes recheck authority atomically in
Redis. Watermarks survive event eviction for the lease lifetime. Each accepted
frame carries a lease-local ordinal. The reader counts skipped ordinals and explicit
admission losses. Trimming a frame already delivered adds no transport loss.
The browser keeps a separate count of entries discarded by local retention.

The existing cache invalidation bus carries only a coalesced synchronous wake, before
the normal PID filter. It never waits for observer I/O. The temporary owner subscribes
before taking its bounded snapshot and then reads only changed lease identities.
Lost control cannot extend a locally sampled deadline. No observer means no diagnostic
poll or persistent pool. See [ADR-063](../architecture/ADR-063-Cross-Worker-Cache-Invalidation.md).

The frontend owns one abort generation. Every late callback checks that generation;
close cancels fetches, renewal, persistence and disclosure reads. A close request has
its own short cleanup bound. World occlusion and document visibility use this same
lifecycle without canceling the conversation's independent execution owner.

## Producer rules

1. Read the immutable conversation, run and invocation identity already owned by the
   admitted producer. Passive observation receives only these coordinates. It allocates
   its sequence state on the first visible fact. The bounded replay window rotates out
   the oldest producer when admitting newer turns. A retransmission older than the
   window cannot displace a fresh producer. An unseen late fact newer than the window can.
2. Offer a factory after business work produces its result. Check presence before
   building details, and again after any earlier business wait.
3. Freeze under budgets before enqueueing. Retain neither a mutable source nor its
   factory. A projection exception or full queue cannot escape into business work. The
   factory runs once; a copy whose envelope still overflows the event bound is copied
   again with half, then a quarter, of the budget rather than dropped. When the scope's
   viewer is an administrator, scripts are copied and the fact is published to
   administrator leases only; credentials are never copied.
4. Publish observations of native outcomes, including explicit tool failure, waiting
   HITL, cancellation and closed transport. Never change those outcomes for the UI.
5. Add no provider call, prompt, SQL lookup, checkpoint field or background replay
   exclusively to populate a panel section. Unknown remains unknown.

Memory/journal revisions, normal extraction work, accounting completion, message traces,
confirmation gates and the three business registers retain their original owners.

The existing token callback inherits the passive observer. It supplies the actual
messages and returned values; an optional graph adapter stays in the agents domain.
The existing accounting path carries the exact model callback ID through a scoped
context variable. It remains the only writer of spend. The human view groups by
invocation, family and operation ID, including interleaved calls, and treats legacy
delivery metadata as technical-only to avoid showing a second execution.
Flattened callback managers lose their parent in the production response and
ReAct paths. The visible observer also reads the opaque UUID at the end of the
LangGraph task namespace. Direct billing reads the current runnable's task.
The client uses this coordinate only within the same invocation and only when
exactly one captured node owns it. The archive keeps the UUID. Neither the
checkpoint path nor an appointment label is required for this join.

The provider-free fixture `apps/api/tests/fixtures/debug_execution.json` is produced
by a real LangGraph graph, LangChain tool/model and LIA token callback/accountant.
Its contract test compares every payload field, normalizing only opaque IDs and
clocks. Browser tests consume that same fixture; they do not invent richer inputs.
Native JEV decisions keep their operational statistics and spend; only the detailed
encrypted trace depends on the native lease owned by the visible debug panel. Discussion
and native leases and reads remain active together; selecting a tab changes presentation
alone. The native writer publishes the same encrypted call to the bounded stream of
each attached viewer of that account in the history write's Redis transaction. Its
delivery ordinal exposes gaps to a slow reader. History and live updates converge by
call ID and stage. A delayed pending update cannot undo a settled action. Both owners
are unmounted when the panel's effective visibility ends.

Classification cache explanations are passive snapshots from
`domains/agents/services/qualification/observation.py`. The final cache lookup is
observed once, after claim coalescing and before remaining native work. Lazy factories
copy source titles and retained annotations only while the matching discussion is
observed. These snapshots are not billing events. Native batches separately publish
their exact submitted question count and lazily attach source labels to answer keys;
neither change alters classification policy, batching, cache validity or spend.

## Read models and safety

The browser orders received facts and groups by invocation. Sequence numbers are
local to a producer; UTC display times do not manufacture a distributed total order.
Wall duration is shown only when its bounds have actually been observed. Model work
is a different quantity. Technical session archives and exports use an allowlist;
the full live details never become persistent browser history.

`GET /debug/observations/{viewer}/runs/{run_id}` checks active authority and the exact
conversation/runtime before querying existing ledgers. Every family publishes its
count and declared truncation. Authority is rechecked after the SQL session closes.
Concurrent reset/revocation therefore refuses stale history instead of leaking it.

The Redis key-family registry declares account runtime keys and instance-wide admission
keys. Settings compose into the existing configuration MRO. Startup installs the observer
port without I/O; shutdown disposes it before stopping the shared invalidation bus.
There is no new database table, scheduler, model slot, prompt or package dependency.

## Verification

Unit tests exercise inactive factories, malformed payloads, stale callbacks, bounded
projections, identity/sequence errors and costs. Disposable Redis tests cover atomic
leases, full-buffer churn, process death, lost control, client closure and expiry.
PostgreSQL tests use committed targets, rollback and late bills; `pg_stat_activity`
is inspected during SSE waiting with an intentionally open transaction as counterexample.
Hermetic browser tests use actual SSE sockets, translated content and the application's
real components. Evidence and limits live in the lot journal, not in an assertion of
universal correctness or a provider benchmark that was not run.

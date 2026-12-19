# Execution diagnostics

The optional chat panel explains execution from facts observed while it is visible.
It uses its own transport and never drives a model, tool, confirmation or extraction.
Qualification and material limits live in the [lot journal](../superpowers/plans/2026-12-03-debug-panel-implementation-evidence.md).

## Opening and reading

Open **Execution diagnostics** from the chat toolbar. The operator controls administrator
access and whether ordinary accounts can opt in; an account preference grants no
administrator privilege. Permission alone never opens the panel.

Desktop uses a resizable side panel. Narrow viewports use the application's dialog,
with Escape and focus returned to the opener. The interface follows the selected theme,
language and account timezone. The chat continues while the panel is closed.

The **Execution** tab shows:

- Connection and coverage status. Opening partway through a turn provides a partial
  observation, not a reconstruction of everything that happened before opening.
- A run selector naming each execution by its start time, captured events, observed
  cost and outcome; an explicitly selected past run stays selected during new work.
- A summary of the selected run, each figure on its label's line: observed model work,
  observed cost, input, output, cache read and cache written tokens, steps and events.
- Five views: **Steps**, **Durations**, **Tokens**, **Euros** and **Events**. A step card
  names its step, its technical node, tool or call name, its kind, time and outcome; a
  model call names its provider, configured model and reported revision. Its measures
  stand one per line (short name, value, bar on the run's scale). Opened, its details
  read as a property sheet grouped into inputs and context, choices, outputs, model and
  settings, other facts and technical markers. A short value stands on its label's
  line; a long text, a model conversation, a list or a nested record stands under its
  own heading. Labels read in the interface language (a unit guard holds every key of
  the agents' state to one); a field nobody labelled reads as its own key, in code
  type, never as English invented from it. A model conversation reads as messages (role, first words, size); the
  last one opens on arrival, the others on demand. Reasoning, tool calls and the
  provider's stop reason are shown with the message; an answer cut at its output
  budget is marked. **Durations**, **Tokens** and **Euros** rank the captured
  operations. **Events** exposes every captured fact with its coordinates. The views
  derive only from captured facts, without another request or model. Invocation wall
  time keeps its value, never a bar competing with individual operations.
- A chronology grouped by invocation, with local filters and progressive disclosure.
  Repeated tool attempts remain separate. A waiting confirmation, cancellation,
  failed act and clean transport closure are different facts.
- Details on demand: routing and requested/resolved engine, catalogue and planning
  facts, validation, execution, effective ReAct budgets, context sources, extraction
  outcomes and recorded model work, when their producers supplied them.
- **Read recorded facts**, an explicit server read of the selected run's invocations,
  model calls, decisions, effects, consultations and billing. Each family states its
  exact total and any cut; a refresh preserves the displayed result while loading.

Each duration, token and euro comparison has an independent **All / Nodes / Models**
filter. Its selection survives switching comparison tabs while the overview remains
open. Filtering precedes ranking and pagination, and the bars use the largest
displayed value as their scale. Execution totals and captured measurements stay
unchanged. This is a local presentation control: it creates no read, subscription
or stored preference. Closing the panel discards the selection with the view.

Each model row names the provider and the model requested for that invocation.
When the provider reports a different revision, it appears underneath. A node lists
each model reached through its captured parent links, including nested tool calls.
When a callback loses its parent, the same LangGraph task UUID can still identify
the node. Repeated and concurrent visits have separate identities. An ambiguous
task or a call outside the graph contributes to the run total alone.
A missing link or model identifier is shown explicitly. Reopening uses the recorded
identifiers, so changing a slot later cannot rewrite a past execution.

The visible panel owns two leases of the discussion it shows, its events and its native
decisions, and follows both feeds whichever tab is selected. Switching tabs neither closes
capture nor clears the in-memory discussion trace. The **JEV calls** view shows bounded native
decision traces, including context limitations and omitted batch items, of that discussion
alone: the calls its turns make and those its turns launch after the answer (extraction
observers, the psyche appraisal). Work bound to no discussion — a meeting, the radio, the
news categories, an interest sweep — is captured nowhere; its statistics stay on the JEV
administration screen ([ADR-325](../architecture/ADR-325-JEV-Bounded-Decisions-With-Hot-Switches-And-Accounted-Fallbacks.md),
amendment 2026-12-16). The view groups them by chat turn, as **Execution** groups its own:
one list names each turn (its run), newest first, dated as **Execution** dates it when the
panel saw it start, with its call count and, when every call's cost is known, its cost; the
turn chosen shows its calls and the cache reads it made (`components/debug/jev-turns.ts`).
On attachment the
panel reads recent history and receives each native attempt and its updates over the live
feed. It merges both by call ID. A temporary history failure keeps the authorized
calls on screen and the live feed can still add calls. Revoking access clears the
private results. Bursts can exceed the history page size while **Execution** is open.
Separate notices count missed delivery and local history eviction. Closing the whole panel
stops both owners; native business decisions, accounting and statistics continue normally.
The two leases share the existing account/instance capacity limits. A denied native
lease is indicated on its tab and exposes a retry; it is never reported as an empty feed.

## What the chronology proves

An event names its conversation, revision, run, invocation, producer and local sequence.
Arrival order is explicit. Producers do not share a global sequence or a monotonic
clock. An unavailable start time remains unavailable. Parallel call durations describe
model work; adding them does not measure total wall time. A plan describes intended
work, not proof that its steps ran.

Missing data is not zero, an empty result or success. Malformed/future events, sequence
gaps, queue pressure and retention cuts are signalled. A real `null` reads « — »; it is
never presented as uncaptured.

Each fact is copied within the event bound declared in `apps/api/src/core/constants.py`.
Every text receives the same share of it, so a question or an answer stays whole beside a
long prompt or tool result, which is cut in its middle: its beginning and its end are
kept, and the number of characters left out is shown exactly where the cut happened.
Members beyond the traversal budget are counted, a credential is always masked, a script
is masked from a viewer who is not an administrator, and an object the copy cannot read
is named by its type. Each loss is marked in place, and the step states one summary of
them. A step whose detail was not kept after the panel closed says so.

A node's input is shown as an index of the state it ran with: the message count, the last
message, every scalar value and the size of each collection. Each of those values is shown
whole where an earlier step produced it. The analysis, routing decision, plan and its
validation verdicts (with their issues), registry items and tool outputs read by their
declared fields. A planning result names its catalogue's tools; their manifests are in the
planner's prompt.

**Completed** describes a closed transport or completed node, not proof of a successful
business act. **Not used** requires explicit disabled/not-requested evidence. **No results**,
**Unavailable**, and **Outcome unknown** stay distinct. An unmatched operation still running
when its invocation closes becomes **End not observed**, never a fabricated success.
The legacy node execution-step metadata is emitted after completion; the observation
adapter corrects its diagnostic status without changing that business SSE payload.

Live call cost is provisional. The recorded bill comes from the existing
`MessageTokenSummary.billed_cost_eur` owner, including its modality totals. Failed paid
calls remain paid; cache reads/writes and extended cache writes are not counted twice.
No current tariff is applied to an old call. The snapshot's read time does not promise
that late charges have finished arriving. The panel adds no model call or paid token,
and changes no prompt, quota, provider routing or billing ledger.

Input tokens follow the existing accountant: cache reads are excluded, cache writes
are included. Cache writes must never be added again. Subtotals on parent steps follow
explicit operation parents or the exact graph task and include their captured children. They are labelled
and never added a second time to the overall total. Unlinked calls remain unlinked.
Model work uses one measured duration per operation, even when both its result and
its accounting event carry a duration. Observed model work sums the measured calls; a
call without a measured duration is counted apart and never blanks the others. Missing
measurements remain absent.

## Visibility and inactivity

Effective visibility requires user intent, permission, the displayed discussion,
the active application/World surface and a visible browser document. A hidden panel
has no mounted diagnostic owner: no diagnostic fetch, parsing, timers, storage writes
or JEV polling. The panel also releases its viewport listener. Closing invalidates callbacks before aborting requests and closes the
private lease. Late responses cannot update the old scope. Chat SSE is independently owned.

Server producers use a cheap local presence check before evaluating any diagnostic
factory. With no observers they create no diagnostic payload, queue, subscription or
Redis connection. Existing business metrics, ledgers and background work keep running.

Distributed closure cannot be instantaneous through a partition. Normal close purges
the lease's buffer; if close/control is lost, the server stops at the conservative
lease deadline and Redis independently fences publication. Cleanup is bounded by the
configured transport timeouts. Lease and renewal values are declared in
`apps/api/src/core/config/debug_observation.py`; capacity, projection and transport
bounds are centralized in `apps/api/src/core/constants.py`. Do not describe a hidden
browser as proof that an unreachable server has already received its close.

## Retention and access

### JEV calls, batches and cached results

A source item is not a network call. Classification sends uncached observations in
batches; previously accepted classifications are read from their existing cache.
The JEV view therefore shows the number of retained native calls separately from
cached results observed in the current discussion. Each native attempt keeps its
own identity, even when several concurrent calls have the same usage and run.

A call states its exact submitted question count when recorded by the current
producer. Each retained answer names its source appointment or email when a title
exists. Duration, tokens and euros belong to the whole call, never to each answer.
Historical traces without a question count keep that value unknown.

Cache reads show the source title, retained category, original classification stamp,
input and retained result. They incur no new JEV call or tokens; the original call
is not billed again. A cache read is not proof that its enclosing tool succeeded.
These facts use the already-owned discussion stream and are captured whichever tab
is selected. They create no new reader, poller, model call or durable record. Private
details are excluded from browser archives, hidden on a refused feed read and removed
with the visible panel. Reopening restores a timestamped receipt for every retained
cache hit, preserving the count without retaining appointment titles or categories.

Live buffers, deduplication watermarks and leases are ephemeral, bounded and scoped to
their owner. The history endpoint authenticates the account and checks conversation,
revision, runtime and run ownership before reading any bill. It rechecks authority
after the read. No SQL session is held during streaming or Redis waits.

Session history contains an allowlisted technical projection keyed by account,
conversation and revision. It is read/written only by the visible owner. Corrupt,
oversized or unavailable storage cannot break chat. Old scoped history is labelled
legacy and is never assigned an invented execution identity. The archive records the
last displayed batch before a quick close. On reopening, a start with no observed end
reads **End not observed**. An explicit unused source keeps its verdict. Native inputs
and answers stay out of this archive. No global legacy key is read.

Native JEV trace bodies remain encrypted and expire by call age; their retention
authority is `apps/api/src/infrastructure/llm/jev_debug_models.py`. Closing stops new
capture but does not erase already captured historical records. Durable business
ledgers retain their existing lifecycle; the panel neither writes nor purges them.

Sandbox source is administrator-only, checked locally and again atomically at
publication. User/model content is rendered as text, never executable HTML. Technical
export is explicit, bounded and limited to the already loaded allowlisted snapshot;
it excludes private contexts, source code and capability tokens, and performs no fetch.

## Compatibility and troubleshooting

The refactored server no longer emits legacy diagnostic chunks through chat. An old
client keeps its chat but receives no new legacy panel aggregate. A new client facing
an older server reports diagnostics unavailable and never enables permanent capture
as a fallback. The full inactivity contract applies to the refactored client/server pair.

If the panel is unavailable, check access, the current discussion revision and Redis
availability. Retry explicitly from the panel. A gap means observation was incomplete;
use the recorded facts for durable outcomes, without treating those records as a replay
of unseen live events. Resetting/deleting a discussion invalidates old observation scope.

See [transport and ownership](DEBUG_PANEL_ARCHITECTURE.md),
[ADR-209](../architecture/ADR-209-Debug-Panel-Ordre-D-Execution-Et-Chronologie-Ancree.md)
and [the debugging guide](../guides/GUIDE_DEBUGGING.md).

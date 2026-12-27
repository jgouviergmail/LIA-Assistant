# ADR-272 — Every platform-paid token answers to both ceilings

**Status:** Accepted — 2026-09-07
**Amends:** ADR-270 (spend roads, cost bearers, register authorship), ADR-248
(one predicate, never two copies), ADR-085 (a registry gets a completeness
assert)

---

## Context

ADR-270 settled **where** each module's model spend is recorded. It did not
settle **whether anything bounds it**, and the two are not the same question:
a euro can be perfectly accounted and still be spent past a ceiling nobody
asked.

The rule this ADR applies is a product one: *every token cost borne by the
platform is subject to the quotas — the per-account one and the global one.
Only what a person pays with their OWN connector key is outside them.*

`cost_bearers` already says which is which. The `llm` family bears
`CostBearer.INSTANCE`: model calls run on the keys in `provider_api_keys`, a
table with no `user_id`. **The deployment pays for every model call**, so every
model call is in scope. Perplexity, Brave, the weather connector and telephony
are not — those run on the person's own credential.

`LLM_SPEND_ROADS` names all 46 modules that obtain a model. Measured against
the guarded doors on 2026-09-07:

| | |
|---|---|
| Declared spend sites | **46** |
| Passing through a guarded door | 17 |
| Bounded upstream, at a turn's entrance (`TURN` road) | 21 |
| Bounded by a named accountant (`CALLER` road) | 7 |
| **Bounded by nothing at all** | **5** |

The five: `evaluation_pipeline` spent for the operator with no ceiling;
`open_loop_extractor`, `briefing/llm`, `user_mcp/description_generation` and
`reminder_notification` spent against a real account without asking it.

Three structural defects produced them.

### 1. The registry named a wrapper, not the door

`LLM_CHOKEPOINTS` declared `get_structured_output_with_retry`. That function is
a retry wrapper: it delegates to **`get_structured_output`**, which is public,
unguarded, and called directly by nine modules. One of two sibling functions in
the same file was guarded, and the guard's own completeness test could not see
it — it only checks that *declared* doors ask.

### 2. The shared gate returned before asking

`enforce_usage_limit` had two early returns:

- on `usage_limits_enabled` being false — which switched off the **instance**
  ceiling too, although `check_user_allowed` deliberately keeps that ceiling
  *outside* the flag ("bounding what ONE account consumes and bounding what the
  INSTANCE spends are two different protections"). An operator who set a daily
  budget while leaving per-user limits off got enforcement at the chat router
  and none at the chokepoints;
- on the call having no owner — true for the per-account ceiling, and beside
  the point: the deployment's key still paid.

### 3. One refusal, two answers

The chat router answered an instance pause with a stable error code and a
computable `Retry-After`; the shared gate answered with neither. A caller
blocked at a chokepoint could not tell "the deployment is paused until
tomorrow" from "you are over your own limit", and had nothing to wait on.

---

## Decision

**One verdict, asked at the real door, answered the same way everywhere.**

### 1. The chokepoint is the innermost door

`LLM_CHOKEPOINTS` now names `get_structured_output`. The retry wrapper keeps
its `user_id` parameter and threads it down — it is a *bounded caller*, not a
door. Moving the declaration closed two of the five holes on its own, because
`evaluation_pipeline` and `open_loop_extractor` were already calling the real
door.

### 2. The gate asks both ceilings, always

`enforce_usage_limit` no longer returns early. With an owner it asks
`check_user_allowed`, which asks the instance ceiling first and the account's
after. Without an owner it asks the instance ceiling directly. The feature flag
keeps governing exactly what it is named for — the per-account bound — inside
the one implementation that owns it.

### 3. One raiser — `usage_limits/enforcement.py`

`raise_for_blocked_verdict` counts the enforcement metric and raises, adding
the instance error code and the seconds until the UTC day rolls over when the
deployment is paused. The chat router and the shared gate both call it.

### 4. Two shapes to receive a refusal, never two ways to compute it

How a caller receives the verdict follows its **transport**, not its opinion of
the rule:

- a request path **raises** — `enforce_usage_limit`;
- a background path **degrades** — `spend_blocked`, the non-raising sibling of
  the existing `is_instance_spend_blocked`, so a reminder still fires with its
  written sentence, a dashboard still renders with its written greeting, and an
  MCP server can still be registered with its deterministic description.

And it says **skipped**, not failed. Logging a quota refusal as a generation
failure describes something the code did not do.

### 5. A refusal is never a measurement

Making `get_structured_output` a chokepoint put a ceiling in front of the
retrieval-evaluation harness — which already carried a written exemption
(`INSTANCE_GATE_EXEMPT`) arguing that *"an evaluator must produce a measurement
or fail; skipping the call would hand back a fabricated score an operator would
then read as real"*. Its `except Exception` returns `score=0.5`, so the ceiling
arriving **through** the gate produced exactly the harm the exemption was
written to prevent by keeping it **around** the gate.

Both principles hold at once: the evaluators now let `UsageLimitExceededError`
propagate instead of scoring it. Bounded, and honest — the harness stops rather
than inventing a number.

### 6. The CALLER road is FOLLOWED, never assumed

`CALLER_ROAD_ACCOUNTANTS` names the module that **accounts** for a caller's
spend. That says nothing about whether it **bounds** it, and the first version
of the completeness test exempted the whole road on that assumption: measured,
two of the seven accountants asked no ceiling at all. The test now follows the
edge — a `CALLER` module is bounded if it asks itself, or if the accountant it
names does.

Measured after the change, every one of the 46 sites is bounded by something
nameable: **25 by a turn entrance, 21 by a door they call directly**. None
relies on the accountant fallback today; it exists for the next one that does.

### 7. What the layers below decide, they keep deciding

`spend_blocked` wraps nothing in a rescue of its own, and that is deliberate.
The per-account check fails **open** — a database outage must not lock everyone
out of their assistant. The instance budget fails **closed**, with its own
written argument: a deployment that cannot tell whether it is over its daily
bound must not keep spending. A fail-open swallow in the shared helper would
quietly overturn the second, which is why a test pins it.

### 8. A completeness test over the existing registry

`test_every_spend_site_is_bounded` walks `LLM_SPEND_ROADS` and requires each
module to reach a ceiling — through a declared chokepoint, by asking one
itself, or by running inside a turn whose **entrance** asks (the entrances are
named, and asserted to ask). A new spend site that skips this fails the build,
which is what ADR-270's own registry was built to make possible.

---

## Consequences

- The five unbounded sites are closed, and the shape that produced them cannot
  return silently.
- An instance with a daily budget is now bounded at every door, not only at the
  chat router — including with per-user limits switched off.
- A blocked account keeps a working product: the reminder fires, the dashboard
  renders, the server registers. What the quota bounds is what LIA may
  **compose**, never whether the person is served.
- The refusal reads the same whichever door said no.

---

## What this does NOT solve

- **A ceiling is asked before the call, not during it.** A single very long
  generation can carry the instance past its budget; the next call is refused,
  that one is not. Bounding mid-stream would mean cancelling a partial answer,
  which costs the tokens anyway.
- **The `TURN` road is bounded once per turn, at the entrance.** A turn that
  runs many nodes is checked once. That is deliberate — a check per node would
  be a database round trip per node — and it is why the entrances are named and
  asserted rather than assumed.
- **Nothing here bounds a connector the person pays for themselves.** By the
  rule's own terms; `cost_bearers` is where that line is drawn, and it stays.

---

## Verification

- `tests/unit/infrastructure/llm/test_every_spend_site_is_bounded.py` — all 46
  declared sites, the CALLER road followed edge by edge, the wrapper's
  obligation to thread the owner it is trusted for, and the turn entrances
  asking **unconditionally**: a ceiling nested inside a branch bounds only the
  turns that take it, and matching the NAME alone would have read as guarded
  (the trap this codebase already paid for with `require_superuser`).
- `tests/unit/infrastructure/llm/test_usage_guard_at_every_chokepoint.py` —
  both ceilings at the gate, the flag governing only the account's, and an
  instance pause saying so and saying when it lifts.
- `tests/unit/domains/usage_limits/test_enforcement_shapes.py` — the two shapes
  agree on the verdict, and the three background surfaces really do skip the
  model rather than merely call the gate.

---

## Amendment 2026-09-20 — the rule is not the model's alone

**Amends:** ADR-290 (the phone's live lookups), ADR-300 wave 4 (the direct
session's lookups), ADR-263 (the register is fed around the whole run),
ADR-185 (a count is exact or does not exist).

The owner's rule, stated in full on 2026-09-19: *whatever the modality or
the path, a euro the platform pays for a person is traced, displayed,
attributed and counted for that person, because it is re-billed — an
absolute principle with no holes.* This ADR had applied it to model tokens.
`cost_bearers` names four other instance-paid families, and one of them —
Google Maps Platform — had holes in every direction the audit looked.

### What was measured

- **The persistence gate counted the model's records alone.** Both doors of
  `TrackingContext` — `__aexit__` and `commit()` — decided on
  `len(_node_records)`; `commit()` had learnt TTS one incident later,
  `__aexit__` never did, and Google API and image generation were in neither.
  A phone-call or live-session lookup on Places or Routes runs under its own
  tracker with no model call (`agents/telephony/live_tools.py`), so the
  tracker held one Google record and wrote nothing: no `google_api_usage_logs`
  row, no summary row, no `user_statistics` increment, no instance ledger.
  Reproduced on the real class: 0,029 € of Places held in memory, 0 persisted,
  by both doors.
- **The counter failed open.** `track_google_api_call` « did nothing » without
  an ambient tracker — by design, said its docstring. Dev held 3 020 Google
  usage rows and **not one outside a chat turn**, while the heartbeat computed
  departure advice on Routes, the briefing read Google Weather, a meeting
  reverse-geocoded its place and the image proxies served billed maps. One
  forced refresh of the briefing's weather card, measured on dev once the
  tracker was there: **8 billed calls** (air quality 0,0044 €, pollen
  0,0087 €, six weather calls), 0,0139 €, previously unrecorded every time.
- **Counts that were claims.** The route map and the place photo were
  pre-counted when the tool built the URL — a fetch that may never happen,
  re-fetched past the browser cache without a count, the carousel's other
  photos never counted; the location map was never counted at all; and
  `routes_tools._resolve_destination` made a raw Places Text Search — the
  dearest call of the family — that nothing counted.
- **The direct recorder was half a ledger.** `GoogleApiUsageService.record_api_call`
  (the profile's geocoding) wrote the usage log and the user statistics but
  neither the run's summary row nor the instance's daily ledger — a second
  implementation of the statistics increment, and one the ceiling could not see.
- **Displayed wrong.** The phone bill (`GET /telephony/calls`) and the live
  closing card read `total_cost_eur` — the model column alone — where the chat
  meter consolidates every family.

### Decision

1. **One persistence predicate, every door.** `TrackingContext.pending_families()`
   counts the model's records, billable Google calls, generated images, paid
   TTS and the unfiled message count; `__aexit__` and `commit()` read it and
   nothing else. A guard enumerates every `_<family>_records` bucket the
   constructor creates and refuses one the predicate does not read — the list
   is the guard, so a sixth family cannot be found one incident later.
2. **The counter fails CLOSED.** A billed Google call with no ambient tracker
   is counted (`google_api_calls_unaccounted_total{api_name}`) and named in the
   logs; the alert `GoogleApiCallsUnaccounted` holds it at zero, the pendant of
   `LLMCallsWithoutUsage`. A cache hit is not counted: Google billed nothing.
3. **Every out-of-turn surface opens its own accounting, around the WHOLE
   act** — the doctrine ADR-263 wrote for the consultation register — through
   ONE door, `infrastructure/proactive/tracking.out_of_turn_spend` (in
   infrastructure because the briefing, which the chat already reads, cannot
   import the chat's tracker without closing a cycle): the
   proactive runner (heartbeat, interests) beside its `treatment_recorder`,
   the briefing's `build_cards` beside its `consultation_collector`, the
   meeting's enrichment under the run id the minutes already file under, the
   profile's geocoding on its own session (Google bills a search that finds
   nothing, and the request that then answers 400 rolls its session back).
   An embedding made during such a run now lands on the run too, where it
   used to reach no ledger at all.
4. **A billed image is counted where Google bills it, on the turn that asked.**
   The four image proxies go through ONE helper (`serve_billed_image`) that
   counts on the 200 under a `TrackingContext` of its own; the URL the tool
   built carries the turn's run id SIGNED with the instance secret over
   (run id, account) — a bare run id in a URL would let any signed-in caller
   file a fetch under another account's run and, before that turn's summary
   row exists, create the row under the wrong `user_id`. An unsigned or
   foreign id falls back to a fresh `media_<hex>` run: exact, attributed to
   the caller, merely not joined to a message. The pre-counts are gone.
5. **The road is declared, never inferred** — `domains/google_api/spend_roads.py`,
   the sibling of `LLM_SPEND_ROADS`: every module importing a paid Google
   entry names `TURN`, `ACCOUNTED` or `CALLER` (or says why it makes no paid
   call), the guard walks the import graph, refuses an omission and a stale
   entry, and checks that an `ACCOUNTED` module and every `CALLER`'s accountant
   actually open an accounting door as an AST call.
6. **One figure for what a run cost.** `MessageTokenSummary.billed_cost_eur`
   (and `billed_cost_sql` for aggregates) replaces four hand-written sums with
   three different subsets; the phone bill and the live card now show the
   Maps Platform euros they were counting as requests.

### What this does NOT solve

- The other instance-paid families were checked, not changed: TTS and STT
  already record through the tracker or `record_remote_stt`, image generation
  only through a tool. Their persistence shared the predicate of point 1 and
  is repaired by it.
- A proxied image re-fetched inside the browser's 24-hour cache costs nothing
  and is counted nothing — correct by construction, and the only reason the
  pre-count could ever have looked exact.

### Verification

- `tests/unit/domains/chat/test_tracking_context_exit.py` — each non-model
  family alone, through each door; the bucket guard.
- `tests/unit/domains/connectors/clients/test_google_api_tracker.py` — counted
  and named without a tracker, filed with one, a cache hit neither.
- `tests/unit/domains/google_api/test_google_spend_road_completeness.py` —
  the import graph, the doors, the accountants.
- `tests/unit/domains/connectors/test_media_attribution.py`,
  `test_media_proxy_billing.py` — the signature binds one account; the 200
  counts, the refusal does not; persisted before the bytes return.
- `tests/unit/domains/meetings/test_enrichment_accounting.py`,
  `tests/unit/domains/users/test_geocoding_accounting.py`,
  `tests/unit/domains/live/test_summary_usage.py`.
- Measured on Docker dev against the real database (2026-09-20): a
  phone-call lookup filed 0,034904 € of Places under `phone_call_<hex>` in
  all four ledgers (usage log, summary row, `user_statistics` 273 → 274
  requests, instance ledger 0,520804 → 0,555708 €); a forced briefing weather
  refresh filed its eight calls under `briefing_cards_<hex>`.

## Amendment 2026-09-27 — a euro is billed once, and whatever happened next

**Amends:** decision 1 (every platform-paid token answers to both ceilings);
measured with ADR-263's amendment of the same day, which joined the ledger to the
decision register by run on dev.

- **Billed once.** An interest's `llm_reflection` content source billed its tokens
  under a run of its own while both of its callers — the interest sweep and the
  heartbeat's enrichment — add the content's tokens to what they hand the runner:
  every reflection counted twice against the person's ceilings (a 1 992-token
  reflection inside the 4 143-token row of the sweep that used it; 49 in twelve
  days). The source bills nothing itself; its road is `caller`, accountant the
  runner.
- **Billed whatever happened next.** The runner billed a sweep after a successful
  dispatch only. A notification that reached nobody, and a generation that failed
  after its model call, are now billed all the same under the sweep's run and filed
  `failed`; the heartbeat's message failure hands back the decision's and the
  enrichment's tokens it would have taken with it.
- **Billed under the act.** The heartbeat's skip is billed under the sweep's run
  (the accounting the runner publishes), and a journal consolidation bills its model
  call and every embedding it writes under ONE run.

## Amendment 2026-10-24 — a call's report shows the bill it ran up

The owner rule « every euro the platform pays for a person is traced, displayed,
attributed and counted » had a hole on the DISPLAY side: a phone call's report
archived without the call's run id showed no cost although its synthesis was on
record (production, 2026-10-24: 0,01026 € on a call that relayed nothing). Every
call notification now leaves through one door that stamps the run id (ADR-290
amendment 2026-10-24), and the Live closing card is restated once its learning
spent (ADR-301 amendment 2026-10-24). Nothing new is recorded; what was recorded is
now shown.

## Amendment 2026-11-06 — a text read aloud answers before a paid voice speaks

[ADR-372](ADR-372-What-LIA-Does-From-The-Tools-A-Click-A-Call-A-Proposal.md) reuses the readout behind the briefing, and that readout asked no ceiling.
`synthesize_user_text` (`domains/voice/text_readout.py`) now asks both before a paid voice speaks,
on every surface that reads a text aloud; a free engine answers to neither, since nothing is spent.
A closed ceiling reaches the caller as a refusal, never as an internal error.

## Amendment 2026-11-21 — RAG embeddings ask, account and survive cancellation

Every actual asynchronous Gemini embedding request now asks the existing usage
guard at `_attempt`, declared in `LLM_CHOKEPOINTS`. The account and instance
bounds both apply to account-owned work; FAQ indexing asks the instance bound.
Cached vectors and single-flight joiners send
no provider request and add no charge. The initiating producer retains its
accounting identity even if a waiter cancels.

A document refused by the budget is deferred under its current live job token,
without consuming a provider retry or destroying its served passages. The FAQ
startup classifies a refusal as skipped; its admin route preserves the typed
quota refusal. Its SQL lease and atomic publication are described in
[ADR-162](ADR-162-System-Knowledge-Indexation-Single-Writer.md).

`persist_embedding_tokens` files a paid response in the active tracker, else
in an account-owned tracking context, else in the instance ledger. No account
is fabricated for a system embedding. The provider call's start instant and
duration reach accounting; the call belongs to its start day in UTC. Known
usage is settled through cancellation. Incremental tracker commits file a
single-flight result that arrives after the initiating tracking scope has
exited, without charging a joiner or committing the same record twice. Nested
embedding scopes restore the caller's exact context.

### Approved request boundary

An offline probe against the installed SDK reproduced a second defect: one
outer call produced several HTTP requests; five passages succeeded before the
next request refused, and no accounting write was made. Retrying the outer
call could also resend its successful prefix. The owner explicitly approved
moving the boundary to each actual request while retaining the same SDK.

`embedding_batches.embedding_document_batches` reuses the SDK's existing
count/token partition. Each asynchronous batch now has its own quota check,
retry and accounting settlement. The FAQ's longer retry policy uses that same
partition, so its outer retry cannot replay a successful prefix either. The
public embedding signatures, vector order, task types, model/dimension identity
and key resolution remain the same.

This relies on a private helper of the pinned SDK. A transport test runs the
real SDK and refuses any tracked attempt that emits multiple HTTP requests;
dependency upgrades must retain this contract. Nominal provider request counts
are unchanged. Accounting and quota checks increase to one per actual request;
partial failures avoid replaying already successful requests. Replacing the
whole adapter with a native Google client was considered but not justified by
this correction; retaining the old outer-call accounting would preserve the
reproduced missing expense.

The existing burst shaper now also counts each actual request. Under sustained
load it can therefore wait more often than the old outer-call wrapper, within
`embedding_rate_limit_wait_seconds` for each attempt; its policy and settings
are unchanged. This is separate from the ledger overhead. A local probe on
2026-11-21 used 18 synthetic passages, five immediate SDK HTTP responses and
real disposable PostgreSQL/Redis. Six alternating samples per implementation,
with burst shaping disabled only in the probe, measured medians of 114.6 ms
for one outer settlement and 534.5 ms for five request settlements. Both sent
five requests and recorded the same 22,703 estimated input tokens; the latter
created five detailed billing rows. These figures describe this local fixture,
not provider latency, production latency or a throughput guarantee. The extra
settlements make a completed bill visible before the next admission.

The native proofs use real PostgreSQL and Redis, and synthetic provider prices:
`test_embedding_spend_bounds.py`, `test_embedding_accounting.py` and
`test_system_index_boundaries.py` under
`apps/api/tests/integration/domains/rag_spaces/`. They cover a bill closing the
next call's account or instance allowance, denial before a later batch,
cancellation, late completion and the absence of a fabricated account ledger.
The request contract is also held by
`apps/api/tests/unit/infrastructure/llm/test_embedding_request_accounting.py`,
using the real installed SDK over `tests/helpers/embedding_transport.py`.

The embedding wrapper still estimates input tokens; this amendment does not
claim exact provider-invoice reconciliation. The existing quota check is an
admission check, not an atomic reservation of in-flight spend. Concurrent
already-admitted calls, and calls whose remote outcome is unknown, retain those
existing limits. No new pricing policy or budget-reservation architecture is
introduced here.

The no-replay guarantee concerns retries inside one embedding operation. This
change does not persist a partially computed candidate across a failed job or
process restart: a later rebuild can legitimately request and pay for those
passages again. Retaining partial candidates durably would be a separate
architectural decision, not part of this amendment.

## Amendment 2026-12-22 — two spends of a turn reached no ledger, and a ceiling met during the turn keeps its name

- **Traced and attributed.** The reading of the person's reply to a confirmation
  (`hitl_classifier`) and the choice of the items it leaves out (`item_filter`) are `TURN` spends,
  and both ran without the turn's configuration: neither the ledger nor the account ever saw them.
  Read that day: no row for either, in development and in production, beside 501 and 252 draft
  questions. They now carry it.
- **Asked.** The classifier's second, raw request went around `get_structured_output`, where both
  ceilings are asked: a reply was read for an account over its limit. That request is gone
  ([ADR-153](ADR-153-HITL-Action-Taxonomy.md), § 5).
- **Named.** A ceiling met DURING a turn was told as « the provider is overloaded ».
  `stream_gates.failed_turn_chunk` is the one author of what a failing turn says (AST guard), and
  names the ceiling as the gate at the turn's entrance does. A run outside a conversation is filed
  `QUOTA_BLOCKED`, no longer `FAILED`.
- **Worded, on every surface.** A ceiling's refusal travels as a CODE; the text beside it is
  technical (the limit's name, or an administrator's free text of up to
  `USAGE_LIMIT_BLOCKED_REASON_MAX_LENGTH` characters). Three readers showed or sent that text.
  The page's error event put it in the toast and in the thread (« Usage limit exceeded:
  absolute_cost »), where a refused POST already read the translated sentence: both now ask
  `lib/spend-ceiling.ts` (guard `spend-ceiling.guard.test.ts`). Telegram sent nothing at all:
  the channel words the ceiling itself ([ADR-303](ADR-303-Tool-Failure-Restitution.md), amendment
  of the same day). The dictation's socket closed with it as its reason, which a close frame
  refuses beyond 123 bytes (measured on the installed `websockets`: `ProtocolError`): it closes
  under the code, named by `usage_limits/enforcement.verdict_ceiling_code`, which the chat's gate
  reads too, and the page words that code where it said « dictation failed »
  (`voice-input-service.VoiceInputRefused`, told before the lost connection).

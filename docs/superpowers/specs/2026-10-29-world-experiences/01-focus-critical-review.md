# Focus design and B0–B6 — critical review

**Date:** 2026-11-16. **Scope:** source inspection and documentation corrections
only, inline. No business code, migration, feature test, service, paid call,
subagent or Git command was used in this review.

[Detailed design](01-focus-design.md) ·
[Implementation plan](../../plans/2026-11-16-world-focus-lounge.md) ·
[Source assessment](01-focus-source-refresh.md) · [Handoff](handoff.md)

## Verdict and evidence boundary

The original framing was not yet a sufficient implementation contract. It named
the right native authorities but left material gaps between those authorities
and the proposed guarantees. The findings below are corrected in the design
and B0–B6; the corresponding implementation and runtime proofs remain future work.

No accepted D01–D11 decision or FOC acceptance row changed. P1–P9 remain proposed
implementation choices. No new owner arbitration is required by these corrections.
The paid offer now has an explicit native accounting prerequisite; it cannot
pass review by reporting avoidable accounting loss as an acceptable limitation.

Evidence is the current local source, not deployment behavior. Conditional
failure paths inferred from that code are identified as such; no fault was
injected into a running application. Read-only document content/checksums captured
the starting documents so preservation and changes can be checked without Git.

## Findings and corrections

Priorities describe the defect the original plan could ship, not an incident in
an implemented focus feature. **Corrected** means corrected in documentation.

| ID | Priority | Finding and consequence | Correction and implementation owner |
|---|---|---|---|
| C01 | P2 | `/current` described unfinished work only, so reload after completion could lose the unsaved recap. Coaching purposes were not tied to interval states, and start/input edits did not explicitly invalidate earlier answers. | Corrected: current/history recovery DTO and native retained-results entry; explicit prepare/help/recap state matrix, content/phase generation and due-time settlement before publication. B1/B2/B4/B5. |
| C02 | P2 | One private interval did not bound joined lobbies, total invitation churn or deterministic command storage. Pending-invitation limits alone can be bypassed by decline/resend. | Corrected: one joined rhythm and one lobby per preparation, organizer-only invitations, incoming/outgoing/lifetime bounds, unique grant consumption, SQL creation/edit budgets and reserved lifecycle receipts. Stop/delete remain available. B1/B3. |
| C03 | P1 | Account pair fences were treated as sufficient for every peer change; native removal does not acquire the block path's fence. A generic invalidation could reveal a silent block, and the existing peer-release sink swallows failures. | Corrected: lock accepted connection rows too; define full lock-family order and bounded retries; separate fail-closed SQL revocation; no block-triggered focus event; bounded roster freshness rather than impossible immediate browser erasure. B0/B3. |
| C04 | P1 | Saying “short transactions” did not stop a route or its limiter from using request-scoped authentication and holding a DB session through the paid call. | Corrected: detached authentication for route and limiter, explicit own-session phases, no `Depends(get_db)` around the call, native cookie/origin/body/error contracts, and `pg_stat_activity` proof. B4. |
| C05 | P2 | “Server time after locks” could be implemented with transaction-start `now()`, backdating a stop that waited past the deadline. | Corrected: `clock_timestamp()` after lock acquisition; test transaction start and command transition on opposite sides of the deadline. B1. |
| C06 | P1 | Fresh booleans before/after a call miss off/on or deactivate/reactivate. Existing native setting metadata has no monotonic generation; old work could publish or sharing reappear. | Corrected: native setting revision/write fence, per-work permission snapshots, account pre-commit revocation and deployment withdrawal procedure. Retained results are not gated by coaching admission. B1/B3/B4/B6. |
| C07 | P1 | One attempt row mixed erasable words and an execution that might still run. The proposed conditional USER_PURGED/OPERATIONAL_RETAINED classification is impossible in a table-wide registry; a purge could free unsafe capacity. | Corrected: separate FocusAttempt payload and content-free FocusExecution authority; explicit soft-delete purge, no cascading execution loss, stable owner/run attribution and safe closure before retirement. B1/B4. |
| C08 | P1 | A local task registry cannot cancel another worker; disconnect policy was left as “finish or cancel”. Acknowledged stop and actual executor closure were underspecified. | Corrected: SQL revocation, owning-worker bounded watch, optional boot-addressed hint, explicit disconnect cancellation/join, pending closure and operator-attested unknown-worker recovery. B4/B5/B6. |
| C09 | P1 | A one-attempt SDK clone does not prevent a wrapper issuing a second call. Not every factory adapter fits the helper, and the ordinary HTTP timeout can expire before the configured slot. | Corrected: one raw invoke/local validation, explicit direct spend door, actual-adapter eligibility, immutable native config snapshot and published HTTP wait bound verified through the transport path. B4/B5/B6. |
| C10 | P1 | `commit(strict=True)` and a local lock were insufficient evidence for once-only accounting after a lost commit acknowledgment. Pending increments can remain and be written again on context exit. | Corrected: mandatory native persistence-batch identity/receipt, atomically covering logs, summary, statistics and instance ledger; duplicate readback, native recovery and decision availability. Paid coaching stays unavailable until this passes. B4a. |
| C11 | P1 | Clearing a ticket FK could erase the fact that an answer depended on a source. No complete set of native source writers was assigned responsibility for revoking pending/retained transient output and exports. | Corrected: explicit source provenance survives FK nulling; source invalidation joins reassignment/release/delete/account-purge transactions; current source ACL gates projection/export/save. Previously saved authorized copies remain independent. B0/B1/B4. |
| C12 | P1 | Calling export invalidation did not make the generic exporter filter transient/source-bound fields. Native finalization writes the normal export lifetime and could overwrite a shorter source deadline. | Corrected: allowlisted focus export, earliest included expiry through build/publication/finalization, in-progress invalidation, both download doors and native step-up. Bytes already authorized cannot be recalled. B1/B4/B6. |
| C13 | P1 | Owner-keyed state alone did not cover cached HTTP/SW responses, retained mutation data, or an older success arriving after a newer denial. Offline wording also risked bypassing the native identity guard. | Corrected: no-store/private transport, no persistent private browser caches, request/identity generations, explicit reset, native failure withdrawal and inert rendering. B2/B5. |
| C14 | P2 | B4 was independent of B3, native recovery was deferred as optional later evidence, and the FOC matrix lacked the new adversarial boundaries. | Corrected: B3→B4 dependency, B4a accounting prerequisite, exact review-to-FOC oracles below, native regression gates and operator prerequisites. B0–B6. |
| C15 | P1 | Native tariff calculation returns zero on missing pricing as well as a valid zero price. Calling the display an “actual bill” could turn a metering gap into a free-call claim or a vendor invoice claim. | Corrected: known native tariff/unit before dispatch, callback snapshot, returned-model verification, unavailable cost on missing price, and distinct estimate/accounted cost/invoice meanings. B4/B6. |

## Current native evidence

These links are source owners, not newly implemented focus interfaces.

| Contract | Inspected source and decisive behavior |
|---|---|
| Authentication lifetime | [session_dependencies](../../../../apps/api/src/core/session_dependencies.py): ordinary authentication receives a request DB dependency; the `_for_stream` door closes its own session and returns a detached user. [tool_assists/router](../../../../apps/api/src/domains/tool_assists/router.py) already uses it for both Person and `create_user_rate_limiter`. |
| Peer serialization and silence | [peers/service](../../../../apps/api/src/domains/peers/service.py): `block_peer` calls `lock_peer_pair` and deliberately emits no event; `remove_connection` transitions the connection without that account fence. [pair_fence](../../../../apps/api/src/domains/peers/pair_fence.py) explains the native lock mode. [peer_release_sink](../../../../apps/api/src/domains/shared/peer_release_sink.py) catches release failures, so it is not a privacy revocation guarantee. |
| Capabilities | [guard](../../../../apps/api/src/domains/feature_switches/guard.py) reads current values; [admin_service](../../../../apps/api/src/domains/feature_switches/admin_service.py) delegates to [system_settings/service](../../../../apps/api/src/domains/system_settings/service.py), which writes/audits/commits before cache invalidation. [SystemSetting](../../../../apps/api/src/domains/system_settings/models.py) has no monotonic policy revision. The proposed revision is new native work. |
| Account lifecycle | [users/service](../../../../apps/api/src/domains/users/service.py) locks the account, writes activation and commits before session/cache invalidation. [account_deletion_service](../../../../apps/api/src/domains/users/account_deletion_service.py) stages cleanup and explicitly purges data while retaining the users row. A users FK does not run on this soft deletion. |
| Table classification | [user_data_types](../../../../apps/api/src/domains/users/user_data_types.py) defines table-wide classes; [user_data_map](../../../../apps/api/src/domains/users/user_data_map.py) already has content-free account-file-writer debt as OPERATIONAL_RETAINED. Focus payload and uncertain-worker ownership need distinct table responsibilities. |
| One request and transport | [single_attempt](../../../../apps/api/src/infrastructure/llm/single_attempt.py) bounds specific transports and rejects unsupported ones. [structured_output](../../../../apps/api/src/infrastructure/llm/structured_output.py) contains tool/stream/fallback branches; it is not evidence of one wire request in every mode. [world/translation](../../../../apps/api/src/domains/world/translation.py) demonstrates a raw single invocation and local validation. |
| Quotas and authority | [usage_guard](../../../../apps/api/src/infrastructure/llm/usage_guard.py) enforces native ceilings and calls graph authority; it does not create a focus execution. [owner_lock](../../../../apps/api/src/infrastructure/database/owner_lock.py) supplies transaction-scoped owner/instance locks, not a lasting worker lease. |
| Accounting acknowledgment | [TrackingContext](../../../../apps/api/src/domains/chat/service.py): `_write_pending` serializes local writers; `_do_persist` commits before clearing pending records; `__aexit__` can persist remaining records. [chat/models](../../../../apps/api/src/domains/chat/models.py): the summary's unique run ID does not deduplicate additive usage/statistics writes. The lost-ack duplicate is a source-derived failure hypothesis requiring the planned real DB proof. |
| Decision and run cleanup | [record_decision_once](../../../../apps/api/src/domains/agents/effects/decision_recorder.py) is once-only but best-effort. [translation_register](../../../../apps/api/src/domains/world/translation_register.py) files USER authorship; the translation runner also clears run records. Neither a swallowed exception nor an absent usage row proves success/zero. |
| Pricing | [pricing_cache](../../../../apps/api/src/infrastructure/cache/pricing_cache.py) captures published price snapshots and returns zero on specified lookup/unit failures. [callbacks](../../../../apps/api/src/infrastructure/observability/callbacks.py) carries the call's pricing snapshot. Reuse those sources and surface absence; do not copy their arithmetic into focus. |
| Native ticket visibility | [WorkboardService](../../../../apps/api/src/domains/workboard/service.py), [board_queries](../../../../apps/api/src/domains/workboard/board_queries.py) and [release_adapter](../../../../apps/api/src/domains/workboard/release_adapter.py) own visibility, mutation and peer release. A focus/source identifier grants no additional access. |
| Export publication and lifetime | [builder](../../../../apps/api/src/domains/account_export/builder.py) selects generic table rows; [publication](../../../../apps/api/src/domains/account_export/publication.py) fences owner/revision/status; [executor](../../../../apps/api/src/domains/account_export/executor.py) computes normal completion-relative expiry. [invalidation](../../../../apps/api/src/domains/account_export/invalidation.py) expires pending/running/done jobs. The new source deadline must reach all of these. |
| Export access | [router](../../../../apps/api/src/domains/account_export/router.py) requires native step-up for creation and has an authenticated download; [downloads](../../../../apps/api/src/domains/account_export/downloads.py) and [gateway](../../../../apps/api/src/domains/account_export/gateway.py) provide the native archive path. Changes must cover both entry surfaces. |
| Browser ownership and timeout | [useApiMutation](../../../../apps/web/src/hooks/useApiMutation.ts) retains responses unless reset/disabled; [api-client](../../../../apps/web/src/lib/api-client.ts) combines caller cancellation and a timeout from [constants](../../../../apps/web/src/lib/constants.ts). [WorldAccountGuard](../../../../apps/web/src/features/world/WorldAccountGuard.tsx) withdraws failed/different identity. These are integration obligations, not automatic focus guarantees. |

## Additional acceptance oracles

These extend the planned evidence; the ten accepted criteria themselves are
unchanged. They are not tests executed during this review.

| Criterion | Added adversarial proof |
|---|---|
| FOC-01 | Reload an ended interval with models denied; recover/edit/save its recap. Exhaust creation/edit budgets and still stop/delete. |
| FOC-02 | Transaction began before deadline but waited past it; the deadline wins. Replay a creation grant with a different command ID; no second interval. |
| FOC-03 | Invitee has lost a pair permission before preview; no roster leaks. Source FK becomes NULL; derived text stays source-bound and unreadable. Cache/out-of-order responses cannot restore withdrawn data. |
| FOC-04 | A native commit lands but its reply is lost; context exit and identical batch recovery leave every amount/count unchanged. Distinguish known-zero tariff, missing tariff, missing usage and missing decision. |
| FOC-05 | SQL/global capacity remains occupied after payload/account deletion while the executor is unknown. Rate, edit/storage and invitation churn caps cannot disable retained stop/delete controls. |
| FOC-06 | Count wire sends across offered adapter families and malformed/truncated output. Browser HTTP timeout and server cancellation produce receipt lookup, never another paid request. |
| FOC-07 | Block/removal races join; inspect every event sink for a silent block. Exercise capability off/on, deactivate/reactivate and cancel from another worker. Restore neither old membership nor output. |
| FOC-08 | Start/finish/report/save never changes a ticket; reassignment/release during a selected-source call invalidates the transient answer without erasing an already authorized saved copy. |
| FOC-09 | Retained navigation remains reachable with creation disabled. An older success after a newer denial, keyboard-open viewport, background return and active higher-priority audio preserve identity/focus/control rules. |
| FOC-10 | Account soft-delete purges words while keeping unknown execution debt. Export is building when content expires/gets erased; finalization cannot extend it. Check both download doors and state the already-authorized-byte limit. |

## Plan completeness after correction

- **B0:** enumerate actual native writers and their lock graph, freeze concrete
  authority/DTO contracts, preserve concurrent work. No architecture inferred
  from a helper name or a single happy path.
- **B1:** deterministic state/time, replay/storage bounds, native policy revisions,
  account lifecycle and complete export plumbing. No paid capability needed.
- **B2:** solo/history/retained navigation, account lifetime, cache and accessibility.
- **B3:** bounded invitations/memberships, real peer-row serialization, silent
  fail-closed revocation and measured stale-view limits.
- **B4:** first native idempotent accounting, then separate execution ownership,
  explicit source provenance, one-call adapter support, cancellation, timeout and
  native ledger/decision availability. Depends on B3's revocation contracts.
- **B5:** complete UI state/purpose/uncertainty, inert output and native audio rules.
- **B6:** actual SQL/Redis/wire/browser/device evidence, native regression gates,
  operator recovery and bounded pilot. No documentation-only gate can pass G1.

## Limits that remain deliberate

Native quota failure semantics and bounded exposure remain D09's policy; no
cross-platform monetary reservation was added. A provider may continue after
local cancellation. Usage never received, or lost before durable local
acceptance, may be unrecoverable. No provider request is replayed to discover
its cost. A delivered/downloaded copy cannot be retracted. Shared roster
freshness is bounded, not instantaneous remote-memory erasure.

Numbers remain measurement candidates. Unsupported adapter/provider/device
combinations remain unavailable until evidence exists. Ordinary Live, training,
camps, memory, chat reset and native Workboard actions keep their own contracts.

## Documentation verification

Final verification is recorded in the
[critical-review handoff](handoff.md#critical-review-update--2026-11-16).
Checks use the filesystem and read-only documentation parsers without invoking
Git. The earlier `lint:docs:preview` record belongs to the initial framing, not
this corrected snapshot. No runtime or feature test was executed here.

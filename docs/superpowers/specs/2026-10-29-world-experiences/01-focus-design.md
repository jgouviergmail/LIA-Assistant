# Accompanied focus lounge — detailed design

**Design date:** 2026-11-16. **Status:** implemented locally; B6 qualification in progress.

[Brief and FOC criteria](01-focus.md) · [Source refresh](01-focus-source-refresh.md) ·
[Accepted D01–D11](decisions.md) ·
[Implementation plan](../../plans/2026-11-16-world-focus-lounge.md) · [Handoff](handoff.md)

**Critical review, 2026-11-16:** [findings and native contracts](01-focus-critical-review.md).
The corrections below supersede the initial framing where they differ.
D01–D11 and the FOC acceptance criteria remain the shared foundation. The owner
authorized implementation after review. The 2026-11-17 journey amendments are
recorded in [ADR-392](../../../architecture/ADR-392-Focus-Keeps-Time-Private-And-Execution-Owned.md):
one unified History, explicit session lineage, and a pause distinct from a finish.

D01, D02, D07, D09, D10 and D11 are accepted. The implementation choices marked
**P** below are recommendations within that scope, not additional owner approvals.
The source baseline is the local checkout recorded in the source refresh, not
production. This design does not authorize deployment or an enabled pilot.

## 1. Product contract and first release

Help a person begin one concrete step, spend a bounded interval on it, optionally
alongside consenting peers, and leave with a private next step. The useful
deterministic product must remain complete when every model is unavailable.

The first release includes solo and shared intervals, explicit private intention,
optional native Workboard reference, start/stop/end controls, an editable private
recap, explicit saving, and optional written private coaching. Preparation help,
help during work and recap help are separate explicit requests to the same
bounded coach. None is a condition of starting or finishing.

No paid group facilitation, monitoring, productivity inference, automatic
coaching, recurring interval chain, voice room, screen sharing, microphone capture,
new task system, camp entity or payment system. No auto-created reminders,
notifications outside the open interface, habits, memories, journal entries or
ordinary chat messages. Existing radio and Live remain independent products.

Three facts must never collapse into a single “completed” status:

| Fact | Authority | Visible meaning |
|---|---|---|
| Interval ended | Server deadline or explicit owner finish/stop | The time boundary was reached, or the person ended participation. |
| Progress reported | The person's optional private self-report | Advanced / unchanged / changed direction / prefer not to say. No model grade. |
| Ticket completed | Existing Workboard mutation and status | Real work changed through its own permissions and action path. Focus never infers it. |

### Approach and alternatives

**P1 — choose a small `focus` domain with SQL-owned intervals and shared rhythms.**
World and a native page host the same private component. Redis carries only
expiring connection hints and request throttles. A bounded isolated paid runner
composes native accounting and model configuration. This keeps acknowledged
work recoverable when World or a browser disappears.

The other plausible choices do not satisfy the accepted lifetime equally well:
extending World CAS would tie private work and recovery to a shared scene;
implementing the lounge as an ordinary chat/Live session would inherit context,
learning and graph execution semantics the deterministic product does not need.
A universal activity engine has no second concrete consumer yet. Reuse contracts
and small native primitives; do not introduce one here.

## 2. Solo journey

1. **Enter.** Open the lounge from a labelled World control, the activity list,
   or the proposed native `/{lng}/dashboard/focus` route. Precise avatar movement
   is optional. Entry reads availability and the account's current interval;
   it neither starts a timer nor calls a model. A recoverable current interval
   takes precedence over a blank form.
2. **Prepare privately.** Write one intention and optionally select a ticket from
   the native visible board. Show who can see what: only this person sees the
   intention, ticket, coaching, result and usage. Ticket selection is not consent
   to send its contents to a model. An acknowledged preparation draft resumes;
   a failed save leaves a visible unsaved marker.
3. **Choose duration.** Offer server-published presets and a bounded custom value.
   Show the prospective end in the person's display timezone. The actual deadline
   is assigned by the server at Start; no client timestamp can backdate it.
4. **Start.** One explicit click submits a stable command ID and revision. The
   acknowledgment fixes `started_at` and `deadline_at`. A lost acknowledgment
   triggers a read/replay of that command, not creation of a new interval.
5. **Work.** Keep the clock, intention and stop control available in a compact
   private view. Collapsing the panel, opening the selected ticket or leaving
   World preserves the interval. The timer uses a clock anchor, not a counter
   incremented by callbacks. No per-second network write or model work.
6. **Optional help.** “Help with this step” opens a private input and a cost/limits
   notice. The person chooses exactly which current words to include and presses
   the paid request control. The answer is a suggestion, never a ticket change.
7. **Interruption.** Close/minimize to keep the deadline. “Stop my interval” ends
   it now and offers a recap; “Finish my interval” also ends it early but records
   the person's intention to finish, not successful work. Neither reopens this
   interval; starting again creates a new interval and keeps this receipt intact.
8. **End.** At the deadline display “Interval ended”. If the server cannot be
   reached, say the last acknowledged deadline has passed and confirmation is
   pending. A visible cue is sufficient; sound is optional. No automatic recap
   generation or new interval.
9. **Recap.** Show known timing facts, optional self-report and editable next step.
   The default recap is a deterministic form. Saving creates an explicit private
   outcome; closing does not save it indefinitely. Display its transient expiry.
10. **Return.** “Open selected ticket” reopens `WorkboardPage`/the native ticket
    route with current permission checks. The user uses existing ticket controls
    to change real work. A deleted/inaccessible ticket shows a neutral unavailable
    reference; the person's own recap remains readable.

**Recovery includes ended work.** The native page lists recent unexpired intervals
and saved outcomes, not just the unfinished interval. After a deadline, reload
must still find the unsaved recap. An unclosed coaching execution remains
discoverable by its owner even if its transient input was erased. When creation
is disabled, a retained-results entry remains reachable in native navigation;
the creation destination's capability filter cannot hide the only way back.

**P2 — no solo pause in V1.** A pause would add a second time budget, indefinite
draft lifetimes and cross-tab resumption rules. Stop plus a new interval already
supports an interruption without misrepresenting elapsed time. Measure demand
for pause in the pilot. A later pause needs an explicit extension of the time
contract; it must not silently change this deadline rule.

### Private panel sketch

```text
Focus                                      [Collapse] [Close panel]
Only you can see your work and result.
Intention: [Draft the introduction                              ]
Ticket:    [Choose a visible ticket]          (optional)
Duration:  [server-published choice]
[Start alone] [Work alongside peers]

Active: 18:42 remaining · ends at 15:30
Private intention: Draft the introduction
[Open ticket] [Ask LIA privately] [Finish my interval] [Stop]

Interval ended — this has not completed your ticket.
Progress: [optional self-report]
Next step: [                                                   ]
[Save private result] [Open ticket] [Close]
Temporary content expires: [localized date and time]
```

Copy is illustrative English, not final interface text. All labels, accessible
names, errors and backend messages use the native six-language mechanisms.

## 3. Shared journey and consent

**P3 — invitation-only, small cohorts; a shared rhythm is not a shared task.**
An organizer prepares a duration and invites existing accepted, unblocked peers.
There is no public room browser, shared task title, free-text invitation, group
chat, productivity status or spectators. Ordinary World presence consent does
not accept a focus invitation. Focus membership does not require World to remain
open and confers no new peer-domain, Workboard or assistant permission.

The invitation discloses its inviter, the proposed duration/deadline, current
consenting participants and the admission rule. Unaccepted invitees are not
listed to others. The notice explicitly covers showing the current roster to
eligible invitees while they decide, as well as sharing the native display name,
membership and clock with admitted participants. Creating a lobby records the
organizer's own acceptance of that same notice. Later invitees/arrivals are
eligible **only if each is currently an accepted unblocked peer of every current
participant**. These preview and future-admission clauses are visible before joining;
it is not inferred from accepting the inviter's peer request. A person can
instead start alone. Consent is recorded by account, rhythm and notice version.

Before issuing an invitation or showing its roster, the server checks the
recipient against the complete bounded participant set. A later membership or
peer-policy change can make an outstanding invitation unavailable; its preview
must then hide the roster. On join, the server rechecks the complete bounded
pair set, not just the inviter.
Failure returns a neutral “interval unavailable” without identifying a block,
another person's invitation or a hidden participant. Every participant must
consent for themselves; the host cannot spend, accept or save for anybody else.

An account can hold at most one joined lobby/active rhythm, including organizer
membership. A preparation can back at most one open lobby. Starting solo from
a joined lobby explicitly withdraws that membership in the same transaction;
starting elsewhere never silently displaces it. Invitations are not memberships:
cap incoming and outgoing pending invitations separately, deduplicate each
rhythm/recipient invitation, and do not extend expiry by resending it. Only the
organizer invites in V1, including after start; their departure closes further
invitations without changing existing members' deadlines. Capacity is checked
again at acceptance, with neutral refusal and no disclosure of hidden invitees.
Also bound distinct invitees across the rhythm's lifetime, not only pending rows.
Multi-recipient submission is bounded and atomic; failed/duplicate submissions
do not consume new rows, and invitation edits share the rhythm's command budget.

| Situation | Proposed behavior |
|---|---|
| Lobby | Organizer selects the shared duration; invitees can accept membership and prepare privately. Nobody's timer starts from an invitation. The organizer may withdraw the lobby before it starts. |
| Start | Organizer explicitly starts the rhythm and their own interval. Joined members see the fixed deadline and each explicitly starts their own participation. No automatic timer/coaching for an absent invitee. |
| Start with no other participant | Works normally; it is a useful solo interval with an invitation still open. No fake attendance. |
| Late arrival | Explicitly join/start for the remaining time; show that duration before consent. Never backfill attendance or grant a full fresh interval against the same rhythm. A completed rhythm cannot be joined. |
| Already active alone | Do not replace an acknowledged deadline. Offer to keep working alone, or explicitly stop and then start a new participation in the shared rhythm. |
| Host leaves after start | Treat as one person's withdrawal. The shared deadline is immutable; other participants and their private records survive. No host transfer is needed because there are no privileged active-time controls. |
| Host leaves before start | Close that lobby and its invitations; retain each person's private preparation. They can start alone or explicitly create another rhythm. |
| Member leaves co-presence | Withdraw shared membership; keep the individual's existing deadline and private interval as solo. “Stop my interval” additionally ends their own time. Neither action affects another person's clock. |
| All members withdraw | Close sharing and invitations. Each detached private interval can continue to its own acknowledged deadline. No background facilitator. |
| Rejoin | Requires fresh explicit consent and current admission. If the person's original interval still has this deadline, reattach it; no second interval or reset attendance. Stopped/ended participation is not restarted in that rhythm. |
| Invitation expiry/decline | No public failure signal; no automatic resend. The owner can dismiss the private invitation. A retry is another deliberate invitation under limits. |
| Block, removed peer link or revoked peer capability | Hide unauthorized membership immediately on fresh projections; remove the affected sharing relation. For a pair conflict, detach both affected memberships to private solo continuation; unaffected members retain their rhythm. No reason naming the blocker is emitted. |
| Account deletion/deactivation | Remove its membership and invitations and fence its pending work. Other members keep their own interval, saved outcomes and deadline. |

**Deadline ownership:** the rhythm sets one immutable `starts_at/deadline_at`
pair. Every individual start copies that deadline as its personal time boundary
and records its own `started_at`. This is a frozen allocation, not another writer
of the shared deadline. After detachment the copy deliberately survives. A late
arrival's available time is therefore less than the organizer's; neither value
is labelled productive time. Preset/custom minimums bound the creation of a new
rhythm or solo interval, not a late participant's remaining allocation: any
positive remaining duration is shown explicitly before participation, and zero
or negative remaining time is refused.

**Co-presence, not monitoring:** shared views show consenting names and the end
time, with a coarse connection hint only while a fresh lease exists. They never
say “working”, expose keystrokes or idle activity, reveal coaching status, or show
another participant's completion reason, self-report, cost, ticket or recap.
On lost connection, say presence unknown; a socket lease cannot stop a personal
interval. V1 adds no focus gestures: existing World gestures remain separate.

## 4. Three lifetimes and one authority per fact

```mermaid
flowchart LR
  W[World entry] --> P[Private Focus panel]
  N[Native Focus page] --> P
  P --> I[Owned individual interval: PostgreSQL]
  P --> R[Optional shared rhythm: PostgreSQL]
  R --> M[Consented membership: PostgreSQL]
  M -. connection hint only .-> C[Expiring Redis presence]
  I --> A[Explicit private coaching attempt]
  A --> L[Native usage and decision registers]
  I --> O[Explicit saved private outcome]
  I -. optional reference .-> T[Native Workboard ticket]
  O -. explicit open only .-> T
```

| Fact | Sole authority | Other representations |
|---|---|---|
| Current account/session | Native cookie/session and active account | Browser caches cannot grant access. |
| Entry/scene position | Existing World service | Focus stores no actor position, controller or scene epoch. |
| Interval state, deadline, revision | Focus SQL row and pure transition policy | Local countdown is a projection; expired time is derived from the acknowledged deadline until SQL settlement. |
| Shared timing | Focus rhythm SQL row | Personal deadline is immutable at attachment, retained on departure. |
| Shared permission | Membership plus fresh native peer/account policy | Redis hints and World presence grant nothing. |
| Coaching dispatch/outcome | Content-free `FocusExecution` with token and generation; separate erasable attempt payload | A reconnect only reads it; erasing words never releases a running executor. |
| Accounted usage and tariff-based cost | Native usage/accounting records keyed by run | Focus shows a native DTO and its availability; no copied monetary balance or claim of vendor-invoice reconciliation. |
| Native decision/effect/consultation | Their existing registers | Focus cannot synthesize a missing row from a successful HTTP response. |
| Ticket truth | Workboard row and service | Only an optional reference in focus; no shadow status, assignment or category. |
| Saved outcome | Explicit owner-created focus outcome | A copy with provenance; never a memory or a ticket mutation. |

### Individual state transitions

```mermaid
stateDiagram-v2
  [*] --> prepared: explicit preparation save
  prepared --> active: owner Start / shared Start participation
  prepared --> discarded: owner discard / preparation expiry
  active --> ended: server deadline reached
  active --> paused: owner interrupts
  paused --> active: owner resumes remaining time
  paused --> discarded: owner deletes or pause retention expires
  paused --> stopped: owner finishes
  active --> stopped: owner finishes before deadline
  ended --> [*]: transient content expires or is deleted
  stopped --> [*]: transient content expires or is deleted
```

`end_reason` distinguishes `deadline`, `finished_by_owner`, `stopped_by_owner`
and `account_revoked`. “Finished by owner” is not an achieved-goal claim. A
membership withdrawal is orthogonal and does not move this state. `saved` is
not an interval state: zero or one saved outcome may reference a terminal interval.
`content_deleted_at`/expiry and the publication generation are also orthogonal.

The transition function first settles a due deadline using the original instant.
Thus Stop racing the deadline yields one terminal result: deadline wins if the
authoritative transition time, read after the locks, is at or after it;
otherwise explicit stop wins. A request queued earlier is never backdated.
A pause racing the deadline follows the same rule: an already due running
interval opens its recap, while an earlier pause preserves its exact remaining
time and creates no recap. A resume is revisioned and replay-safe; it neither
starts a new session nor changes the common rhythm. Existing stopped records
keep their original terminal meaning.
A delayed cleanup sweep cannot extend time or reset retention. Terminal state
never returns to active; new work has a fresh interval identity.

Preparation expiry records no work. Account deactivation terminates that
account's interval and removes sharing; loss of the Focus capability closes new
acts and sharing but preserves a bounded already-started solo clock and its
stop/recap/read/save controls. Account authentication failure is different: no
server write may be promised until the account is authenticated again.

### Shared state transitions

`lobby -> active -> ended`; `lobby -> cancelled`. An active rhythm can close
admission early when empty or revoked, without changing the frozen deadlines
already held privately. Membership follows `invited -> joined -> left/revoked`;
`declined/expired` terminate an invitation. Rejoin is an explicit new consent
revision, not re-use of an old socket lease. Only a lobby organizer starts or
cancels the lobby. There is no active “end for everyone” control.

## 5. Minimal documented data and API contracts

These are proposed types, not existing code. UUIDs identify durable resources;
all instants are timezone-aware UTC; constrained vocabularies are enums. API
objects reject extra fields. The server supplies owner, payer, timestamps,
generation, attempt tokens and run identity; none is accepted as client authority.

| Proposed record | Essential fields and invariant | Storage / visibility |
|---|---|---|
| `FocusInterval` | `id`, `owner_id`, `revision`, `generation`, state/reason, `created_at`, `started_at?`, `deadline_at?`, `ended_at?`, `ticket_id?`, encrypted private draft/recap, `content_expires_at`, `content_deleted_at?` | SQL; owner only. One unfinished (`prepared` or `active`) interval per account, enforced by partial uniqueness and owner fencing. FK ticket `SET NULL`; never cascade deletion from a ticket. |
| `FocusRhythm` | `id`, `revision`, state, configured duration, `starts_at?`, `deadline_at?`, `admission_closed_at?`, expiry | SQL; no personal content or creator identity in this row. Organizer authority lives in membership. No row deletion cascades to personal intervals. |
| `FocusMembership` | `rhythm_id`, `account_id`, membership revision/state, organizer flag, `invited_by?`, accepted notice version/time, joined/left instants, `interval_id?` | SQL; private invitation or current authorized participant projection. Unique account/rhythm; FK erasure must be selective. |
| `FocusAttempt` | `execution_id` (PK/FK), `interval_id?`, `owner_id`, purpose, submitted-input/source digests, explicit source kind and nullable source ticket reference, source authorization snapshot, encrypted bounded request/result, expiry | SQL; owner-only, erasable one-to-one payload. A missing source FK never turns source-derived content into self-authored content. Execution identity/phase comes from `FocusExecution`, never a duplicated field. |
| `FocusExecution` | `id` (the public `attempt_id`), immutable `run_id`, `owner_id`, interval identity/generation, execution token, worker boot ID, native capability-generation snapshot, phase, dispatch/settle instants, `executor_closed_at?`, revocation marker, usage/decision availability, bounded error code | SQL; content-free dispatch/capacity authority. One reserved/producing/unclosed execution per owner and interval. Survives payload deletion and an unknown worker; no CASCADE from interval/attempt. Native bills remain outside it. |
| `FocusOutcome` | `id`, `owner_id`, `source_interval_id?`, revision, saved time, encrypted approved recap/next step, self-report, optional `ticket_id?` | SQL; explicit independent copy. Source/ticket FKs `SET NULL`; deleting an interval does not delete a saved result. |
| `FocusCommandReceipt` | `owner_id`, `command_id`, operation, target ID, keyed input digest, resulting revision/status/IDs, issued time/expiry | SQL; no prose or bill. Unique owner/command. A digest mismatch is conflict, not replay. Retain through the documented replay window; grants and quotas cannot be reset by content deletion. |

All text payloads use native `encrypt_data` and are decrypted only for their
owner's permitted response/export or one authorized model call. Do not store
the same private input in receipts, logs or a Redis event. Use fresh JSON values
for JSONB updates. Models register once in `import_all_models`. No two-column
CHECK depends on independently ordered FK nulling.

### Request and response shapes

```text
FocusCommand = { command_id: UUID, expected_revision: int, payload: typed operation }
CreationGrant = signed { owner_id, resource_kind, nonce, issued_at, expires_at }
CreateInterval = { command_id: UUID, creation_grant: string, intention: string,
                   duration_seconds: int, ticket_id: UUID | null }
CreateRhythm = { command_id: UUID, creation_grant: string,
                 interval_id: UUID, expected_revision: int, duration_seconds: int }
StartParticipation = { command_id: UUID, interval_id: UUID,
                       expected_revision: int, membership_revision: int }
RequestCoaching = { command_id: UUID, expected_revision: int,
                    purpose: prepare | help | recap,
                    selected_text: bounded string,
                    include_ticket: boolean, ticket_revision_hint: string | null }
OwnerView = { interval, server_now, revision, allowed_actions, availability,
              content_expires_at, attempt_summaries, ticket_availability }
CurrentFocusView = { unfinished_interval?, latest_unexpired_terminal?,
                     unclosed_execution?, history_available, server_now }
SharedView = { rhythm_id, revision, server_now, starts_at, deadline_at,
               valid_until, membership_generation, policy_generations,
               participants: [{ consented_display_name, participant_token,
                                connection: present | unknown }], expires_at }
CommandResult = { command_id, applied: boolean, replayed: boolean,
                  resource_id, revision, server_now, status_code }
```

`ticket_revision_hint` is a freshness hint from the native ticket view, not an
authorization or a new Workboard revision system. A changed ticket is re-read
and shown for reconfirmation before including it. Keep the submitted-input digest
separate from the actual bounded source snapshot's digest: an identical replay
finds the existing receipt before acquiring source content again. Current ACL
and expiry still govern whether its retained result can be shown. A client
supplies no arbitrary document,
memory, contact, transcript or peer context identifier in V1.

`SharedView` is built by an allowlist serializer, never by removing keys from an
owner model. It contains no stable private account/interval IDs, pending invitee
list, ticket, coach state, usage, work status or private timestamps. An authorized
member's short-lived participant token supports only membership presentation.
The generic World snapshot contains no focus membership at all in V1.

| Proposed route (under `/api/v1/focus`) | Purpose and authority |
|---|---|
| `GET /availability`, `GET /current` | Effective offer/limits and the owner's current acknowledged interval; no side-effecting model call. |
| `GET /intervals` | Owner-paginated unexpired preparation/terminal history, exact filtered totals if shown, stable primary-key tie-breaker; supports recap recovery after current work ends. |
| `POST /intervals`, `PATCH /intervals/{id}` | Save preparation/private fields under owner, revision and bounds. Active edits do not change the deadline. |
| `POST /intervals/{id}/start`, `/stop`, `/finish` | Typed deterministic commands with durable deduplication. Finish is an explicit early end only. |
| `GET /intervals/{id}`, `GET /commands/{command_id}` | Owner reattachment and lost-ack recovery; no dispatch. A read may invoke the idempotent deterministic due-time settlement. |
| `POST /rhythms`, `/rhythms/{id}/start`, `/rhythms/{id}/cancel` | Create a lobby, start it once, or cancel before start. Organizer authority is current membership, never World host identity. |
| `POST /rhythms/{id}/invitations`, `/accept`, `/decline`, `/leave`, `/participate` | Explicit invite/admission/withdrawal and personal start; fresh accepted-peer policy, membership revision and rate bounds. |
| `GET /invitations`, `GET /rhythms/{id}` | Private pending invites; current authorized shared projection. Pagination has exact accessible totals where a count is displayed. |
| `POST /intervals/{id}/attempts`, `GET /attempts/{id}` | Explicit bounded paid request / read-only recovery. Duplicate POST returns existing phase and never launches again. |
| `POST /attempts/{id}/cancel` | Revoke publication and request local cancellation; no claim of reversing provider cost or terminating an unknown remote call. |
| `POST /intervals/{id}/outcome`, `GET/PATCH/DELETE /outcomes/{id}`, `GET /outcomes` | Explicit save, read, edit, selective delete; one copy per source interval by uniqueness, edited by revision. |
| `DELETE /intervals/{id}/content` | Erase transient content, detach ticket and fence all earlier replies; active deletion also explicitly stops that owner's interval. Saved copies are listed for separate deletion. |

Route names are proposals. Return native typed refusal shapes and localized
messages; non-owners receive the same not-found response as an absent object.
`stale_revision`, `busy`, `unavailable`, `expired` and `uncertain` are distinct
machine codes, never inferred from an exception's text. Retained-record, stop,
delete and export routes stay mounted independently of the creation ceiling.

`GET /current` returns CurrentFocusView. `GET /attempts/{id}` can return an owned
content-free execution view after its payload expires: the public attempt ID is
the surviving execution ID, so lookup/cancel never requires its payload row.
Deletion does not make an occupied producing slot invisible. Save/edit operations have typed schemas
and revisions too. Deleting a saved outcome does not silently recreate it on a
replayed save: preserve its source save receipt until that source can no longer
be saved; a deliberate new save needs a new command and current unexpired content.

### Coaching purpose and invalidation matrix

| Interval state | New paid purpose | Mandatory invalidation |
|---|---|---|
| Prepared | `prepare` only | Starting, discarding, source change or relevant text edit revokes the pending preparation's publication. |
| Active | `help` only | Stop, finish, due deadline, source change or relevant text edit revokes the pending help's publication. |
| Ended/stopped, content still readable | `recap` only | Erasure, expiry, source revocation or editing selected recap input revokes its pending publication. |
| Discarded/expired/deleted | None | Only retained-record/lifecycle controls remain. |

Use an interval content/phase generation distinct from its general UI revision.
Model-visible edits advance that generation; ticks, receipt reads and harmless
presentation changes do not. Settle a due deadline before admission/publication,
even if no scheduler ran. A result cannot apply to a different state or input.
Known usage is still filed for a discarded response; a new request waits for
the old local executor's closure. Rendering retained text is not a paid request.

### Event contract and tabs

**P4 — no new focus WebSocket protocol in V1.** Reuse the account channel for
content-free invalidation hints: `focus_changed {resource_kind, id, revision}`
and `focus_attempt_changed {attempt_id, phase}`. A lost hint is harmless: fetch on
entry, reconnect, visibility return and a bounded visible-only poll. If the
existing channel's owner fanout cannot honor the new ACL, omit that hint and use
polling until proven; the SQL response is the authority in both cases.

Shared invalidations contain no participant names or payloads and target only
current authorized memberships. Fresh projection reads revalidate policy.
Deduplicate and ignore older revisions, key all state by account plus resource,
and abort/discard callbacks from a prior account generation. BroadcastChannel
may convey an invalidation only, never private prose or credentials.

A block is silent in the native peer contract: send no focus notification,
push, targeted invalidation or changed-reason event caused by that block,
including through a generic membership listener. Ordinary authorized polling
observes the neutral loss of sharing. Each shared view includes a short
`valid_until` and membership/policy generations, distinct from data-retention
expiry; hide the roster when that freshness expires or a newer read refuses.
No system can retract a roster already delivered before a block. Publish and
measure the maximum stale-view window rather than promising instantaneous
browser erasure. Connection hints have per-tab lease tokens, bounded cardinality
and compare-and-delete; a stale tab cannot clear its successor's lease.

Private responses use native authenticated API transport and `private, no-store`
cache policy; exclude focus data from service-worker/offline response caches,
browser storage, analytics payloads and URL parameters. A tab keeps a monotonic
read/identity generation: an older success cannot overwrite a newer refusal or
restore an erased view. Route/hook cleanup aborts reads and resets retained hook
responses; it does not treat an aborted paid POST as proof of no dispatch.

Two tabs may inspect the same interval; there is no World controller takeover.
Revision checks arbitrate editing; the same command ID handles transport retries.
On conflict keep local unsaved text visible for manual reconciliation, then read
the latest revision. Never automatically resubmit a changed payload or merge two
paid requests. Lists/read endpoints are bounded, owner-scoped and ordered with
the primary key as final tie-breaker.

## 6. Time, transactions and recovery

Read PostgreSQL `clock_timestamp()` after locks are acquired as the domain's
clock; `now()`/`CURRENT_TIMESTAMP` are transaction-start time and can precede a
long lock wait. Responses return UTC `server_now` with the deadline. The browser derives
an offset using request/response timing and advances display with a monotonic
clock; wall-clock edits and timezone/DST changes affect display only. Re-anchor
on foreground/reconnect. Do not compare a World Redis epoch with a focus SQL
deadline or let a client's late tick establish completion.

Commands take short transactions. Applicable lock order is: native policy
generation fences; involved account rows in canonical UUID order; accepted peer
connection rows in canonical ID order; selected Workboard source rows in canonical
ID order; focus owner locks in canonical UUID order; optional instance capacity
gate; rhythm/membership/interval/execution rows in stable ID order; receipt/write.
An operation skips inapplicable families and never returns to an earlier one.
Do not lock the requester first and later acquire a lower-ordered peer.

The account fences use native `FOR NO KEY UPDATE` semantics. They alone do not
serialize native `PeersService.remove_connection`, which updates the connection
without taking `lock_peer_pair`: admission must also lock/revalidate the accepted
connection rows, so the remover's UPDATE cannot pass an old policy check. Read a
bounded candidate member set, acquire its fences, then recheck the membership
revision; changed membership requires rollback and a fresh bounded retry.

Paid reservations additionally take a transaction-scoped instance capacity gate
through `hold_owner_lock(..., INSTANCE_OWNER)`, after the earlier fences and
before focus resource rows. Count and reserve under that gate in the same transaction;
counting does not lock other owners' attempt rows. Include reserved, dispatching
and unknown-local-executor attempts. Settlement only reduces capacity and needs
no global gate. No code may acquire an earlier fence after a later one. Verify
this order against actual peer/Workboard/account deletion writers in B0/B3.
Native account deletion additionally owns its conversation fence before the user
row; focus never acquires that graph fence. A revocation callback inherits its
caller's transaction and touches only subsequent focus/export rows; it must not
acquire third-party account/source locks backwards. The native peer-release sink
is best-effort and cannot host this privacy-critical callback: its failure must
roll back the enclosing revocation, never be swallowed as successful cleanup.
SQL rollback leaves neither a partial join nor a moved deadline.
No SQL transaction/lock is held during a Redis wait, model call or socket send.

The route and its rate-limiter dependency use
`get_current_active_session_for_stream`, as native tool assists already do for
long non-streaming calls. No request-scoped `get_db` dependency surrounds this
route: each phase opens/closes its own session, and the detached authenticated
user is an identity snapshot, not fresh mutation authority. Preserve native
cookie, origin/CSRF, request-size and error contracts. This requirement also
applies to hidden authentication dependencies on the throttle.

An owned local coaching task runs only from the initiating request. It is not a
periodic/background model job. A receipt is committed before provider dispatch;
the request task owns cancellation, client lifetime and finalization. If the
HTTP transport disappears, the chosen V1 policy is cancellation followed by an
owned join/finalization; do not silently turn it into a detached background job.
GET/reconnect never starts it again. The final SQL phase
and publication are conditional on token, owner, account status, content generation
and expiry. Billing finalization is independent of content publication.

Cancellation can arrive at another worker. Commit revocation in FocusExecution
first; the owning worker observes it through a bounded SQL cancellation watch
on short independent sessions, optionally accelerated by a content-free internal
hint addressed to its boot identity. The caller's local task registry cannot
cancel a remote worker and a hint/timeout never proves closure. Watch failure
requests local cancellation; uncertain closure retains capacity. Stop/delete
acknowledges the SQL revocation immediately and reports cleanup as pending.
The owner closes `executor_closed_at` only after the provider awaitable, watcher,
and finalizer have actually ended; process death requires operator attestation.

Publish the effective HTTP wait bound with availability, from the immutable
slot/run bound plus bounded finalization/network allowance. The frontend must
override `api-client`'s ordinary timeout for this request. Check proxy/server
limits in B4/B6; if they cannot carry it, refuse that configuration before paid
dispatch. Client timeout means outcome unknown, never automatic resubmission.

| Failure or boundary | Required behavior |
|---|---|
| Refresh, background/sleep, slow client clock | Keep the acknowledged deadline. Derive remaining time, re-read on return. No attendance or paid-work reconstruction from missing callbacks. |
| World socket/controller lost | World may suspend movement/presence. Focus remains account-owned and can reopen natively; no interval reset or coach replay. |
| Lost deterministic command reply | Read its receipt or replay identical command ID. Same ID/different payload is conflict. Terminal interval cannot be reopened. |
| Redis unavailable | Native session validation may itself be unavailable. Preserve state only during same-owner pending revalidation as the native account guard allows; a failed identity check withdraws the private surface and audio. A pending stop is not a server acknowledgment. Where native auth still succeeds, SQL deterministic commands remain valid; no private process-local authority substitutes for Redis. |
| Paid rate service unavailable | Proposed paid admission fails closed with unavailable, distinct from quota exhaustion. Native account/instance quota semantics are unchanged. The ordinary route throttle retains its native fail-open behavior. |
| PostgreSQL unavailable | No start, join, save, claim or acknowledged stop. Display the last confirmed clock and clearly pending changes; no new paid work. On recovery reconcile the original IDs. |
| Worker crash before dispatch fence | The reserved request cannot be replayed as new work. A proven unused, fenced reservation can close `not_sent`; uncertainty is conservative until proven. |
| Worker crash after dispatch fence | Mark outcome uncertain; do not launch again. A missing heartbeat is not proof of local executor death. Keep its producing slot occupied until owned-task join or operator-attested worker stop, using boot identity. |
| Timeout/cancellation with executor joined | Remote result may remain unknown; record uncertain/cancelled and usage known so far. New explicit attempts require the earlier local executor closed and a notice that prior spend may exist. |
| End/stop while help runs | End/stop remains immediate in SQL, revokes that attempt's publication, requests cancellation and preserves incurred usage. A new explicit recap request uses a new attempt only after the old local executor closes. |
| Capability loss | Refuse new preparation/start/join/paid requests as applicable. Withdraw sharing, fence in-flight coaching publication, keep the bounded personal deadline and authorized records/stop/recap controls. Restoring the switch does not resume any attempt or membership automatically. |
| Account change/revocation | Hide and clear private browser state, portals and audio; cancel/ignore old callbacks. Server checks native ownership at every command and publication. Do not dispatch an old account's pending mutation with the new cookie. |
| Peer policy changes | Revalidate on every shared read/write; no cached ACL fallback. A read failure hides the shared projection as unavailable. A successful block/removal cannot be overtaken by a later join committed under stale policy. |
| Late response after content deletion/expiry | Record any native bill that can still be recorded, but reject content publication by generation and expiry. Never recreate a deleted row or extend the content clock. |
| Replayed command after receipt expiry | Old IDs are not creation tickets. Client IDs carry a server-issued bounded creation grant, or the remaining interval/attempt tombstone rejects reuse. No fresh execution from an aged request. |

The last row requires a concrete creation-grant implementation in batch B1/B3:
an account-bound, resource-kind-bound, signed short-lived server nonce returned
with the offer, consumed atomically by `POST /intervals` or `POST /rhythms`, and
stored with its command receipt. It contains no private content. Authenticate
and check an existing owner/command receipt before deciding whether a grant has
expired: a lost acknowledgment can still recover its original result. Only an
unseen command must present a valid unconsumed grant. Subsequent mutations target
an existing resource; after its tombstone retires, they return absent/expired
and never recreate it. The grant lifetime is a proposed published limit, not
authentication; receipt retention must exceed the grant's maximum validity.

Enforce uniqueness of the consumed grant nonce as well as owner/command ID;
changing only command_id cannot spend the same grant twice. Successful creation
receipts also carry the creation-rate count, retained longer than that rolling
window. Refused/duplicate requests create no unbounded receipt stream. Bound
successful ordinary edits per interval or rhythm, including invitation changes
and rejoin admissions. Reserve lifecycle receipts for start/terminal/save/erase
and one leave/revocation per admitted membership revision; their number is bounded
by the admitted transitions. Exhausted edit capacity never prevents stop, leave
or delete.
Repeated no-op terminal controls read the existing terminal fact. Editing an
already saved outcome is revision-CAS plus readback, without an ever-growing
command receipt per keystroke. Saves are deliberate, not automatic on each key.

## 7. Optional paid coaching, records and uncertainty

### Context and learning boundary

The coach sees only the current request's selected private text, the chosen
purpose, language and deterministic interval facts. Ticket content is excluded
unless the person explicitly selects it for this request. If selected, read a
bounded title/description through Workboard under current authority; show what
will be included, refuse oversized/stale/unavailable context, and never silently
substitute an older ticket snapshot. No memory, psychological profile, history,
contacts, relation dossier, peer intention or background document retrieval.

Treat every selected field as untrusted data under the versioned prompt layout.
No tools are bound. The structured result contains suggestion text and an optional
next-step proposal, with no action command or executable markup. A claim that
work was completed must not be inferred from time. The user edits/adopts the
suggestion; the model cannot change interval or ticket state.

Neither transient nor saved focus text is added to LangGraph messages, ordinary
conversation archives, memory/interest/journal/portrait/habit extraction, RAG
projection, prompt traces or a training corpus. Saving is a separate owner action
to feature data. This is a structural route/storage boundary, not a prompt-only
or `memory_enabled=False` promise. A later deliberate transfer to ordinary chat
would need an explicit preview and target; it is deferred from this release.

### Identities and native accounting

`interval_id` names work, `rhythm_id` names timing, `attempt_id` names one explicit
paid request, `command_id` deduplicates its submission, and `run_id` joins the
native ledgers. Proposed run spelling is `focus_<attempt UUID hex>`, minted once
by the server. The benefiting/paying account is the authenticated requester;
the model credential is the platform's. It is not the organizer's bill, an
ownerless instance task, a shared amount or a personal Live bill.

```mermaid
sequenceDiagram
  participant U as Requester
  participant F as Focus authority
  participant Q as Native limits
  participant P as Provider
  participant L as Native ledgers
  U->>F: Explicit request + command ID + revision
  F->>F: Validate ownership, context, bounds and SQL reservation
  F->>Q: Current account and instance verdict + paid rate admission
  Q-->>F: Allow or typed refusal
  F->>F: Commit dispatch fence with stable attempt/run/token
  F->>P: One bounded invocation, selected context only
  P-->>F: Answer / known failure / uncertain transport outcome
  F->>L: Account known usage; file actual decision and source reads
  F->>F: Conditional result publication, then close local executor
  F-->>U: Result or honest uncertainty; private usage state
  U->>F: Reconnect / GET attempt
  F-->>U: Existing state only
```

Quota is rechecked immediately before each paid act, including a new recap.
`enforce_usage_limit` keeps its native instance/account verdict and refusal
shape. Authorization and a durable claim still require the database even when
the native account quota lookup fails open. No fallback model starts on quota,
malformed output, truncation, timeout or reconnect.

**P5 — one transport attempt for this short coach**, through the native
`single_async_attempt` context manager, with the effective slot timeout. No caller retry
loop. This is stricter than the ordinary safe transient retry allowance and
matches the existing bounded World translator. A new deliberate request has a
new attempt/run and clearly says it may incur another charge.

Use that translator's **single raw `ainvoke` plus local validation** shape for
V1, not `get_structured_output_with_retry`. The ordinary structured-output door
can choose tools, streaming or a second invocation on some paths; a one-attempt
SDK copy alone does not prevent a caller making two calls. Include the bounded
response schema in the versioned prompt, reject tool calls/truncation/invalid
JSON locally, and never repair through another model. Declare this direct paid
door in `LLM_CHOKEPOINTS` and enforce native usage limits at its innermost call.
No raw reasoning or executable HTML is returned to the interface.

The offer checks the **actual factory adapter** as well as model metadata.
`single_async_attempt` currently accepts specific chat-model transports and
rejects others; in particular a dedicated Responses adapter is not automatically
covered by the BaseChatOpenAI branch. Refuse unsupported combinations before
claim/dispatch. Extend the native one-attempt helper only with real wire-count,
borrowed-client ownership and concurrent-caller evidence; do not mutate cached
clients or advertise every configured model as usable.

Resolve one immutable native configuration snapshot for the attempt: effective
model/provider, reasoning, output/window, timeout, prompt version and pricing
reference. Client construction and every bound use that snapshot; a mid-flight
admin edit applies to the next request. Compose/extend native configuration
resolution for this purpose, not repeated helper reads that can mix two versions.

Native `TrackingContext`/`TokenTrackingCallback` own token accounting, including
reasoning and cache writes, with `conversation_id=None`. Pass the same server
`run_id` and authenticated `user_id` through `RunnableConfig.metadata`; readers
use the native `run_id_of` door. Use the native pricing
of the effective model, not a price in this document. Usage DTOs are references
to those native records, never a new focus balance. Estimated input/cost is
labelled estimated; no estimate becomes a billed receipt.

Distinguish an input-cost estimate, received usage priced by LIA's native tariff,
and the vendor's invoice. Native pricing can return zero on a missing cache/tariff;
that fallback is not evidence of a free call. Require a usable native pricing
snapshot before dispatch, including the token unit and configured model mapping.
Use native name resolution/arithmetic. If an unexpected returned model cannot be
priced, retain known usage, mark cost unavailable and raise the native metering
signal; do not show zero, invent a tariff or send the generation again.

The runner closes the collector, accounting and decision recorder through
cancellation on their owning loop. It then calls native
`TrackingContext.cleanup_run_records(run_id)` in `finally`: focus has no debug
surface that needs those process-local run records. Disable implicit LangSmith
tracing as well as factory content callbacks; native spend callbacks remain.

Record one USER decision via the native once-only recorder and declare its filer.
Map usable retained answer to ANSWERED, explicit provider/validation failure to
FAILED, cancellation/unknown interruption to INTERRUPTED; focus retains its
more specific phase/error code. No new decision enum is needed. An early quota
refusal before any model/source read is an admission receipt and operational
counter, not a fabricated answered decision or zero-token model invocation.
If a source was read before a later refusal, its real consultation still closes.

Open a consultation collector around actual coach source acquisition. Declare
`focus:ticket` through `consultation_surfaces` and `user_data_readers` only for
the native ticket read that really happens; user-entered words, timer ticks,
manual ticket selection and re-reading a retained answer open no source. No V1
connector import means no invented `direct_client_callers` entry. An entry is
required if that boundary changes.

Coaching and deterministic focus changes have no external effect. A real ticket
write remains in the native manual Workboard service, or later in its registered
assistant tool/HITL path. Do not invoke a tool directly from the focus endpoint,
fabricate approval, or label manual data edits as model effects.

### Receipt and outage honesty

Proposed attempt phases: `reserved`, `dispatching`, `succeeded`, `failed`,
`cancelled`, `uncertain`, `not_sent`. Only the reservation owner can move to
dispatching; only the same fenced executor can publish. Terminal phases never
dispatch. Retain whether the local executor actually closed separately: an
uncertain remote result and an unknown local worker are different hazards.

Native tracker/decision writes are not a cross-provider distributed transaction.
The current tracker serializes local writers, but `_do_persist` clears its pending
records only after `db.commit()` returns. Lost commit acknowledgment can leave
already-written increments pending; `__aexit__` may try them again. A strict
commit and a unique summary run ID do **not** prove idempotent accounting.

**Mandatory B4 native prerequisite:** add a content-free native ingestion receipt
for a stable persistence batch, committed atomically with token logs, summary,
account statistics and the instance ledger. Allocate its identity before the
first persistence attempt and preserve it on all retries; a replay verifies the
same payload digest and adds nothing. A reused identity with different usage is
a conflict. This belongs in native chat/accounting persistence, not in focus
tables or a second monetary balance. Preserve other callers' incremental commits
and all pending modalities. Prove rollback, lost commit acknowledgment, context
exit, cancellation and recovered identical batch with actual PostgreSQL.

Query confirmed native receipts before claiming persistence. Keep
`usage_state = recorded | pending |
unavailable`, distinct from provider-outcome certainty. A model success can have
unavailable accounting; surface that gap, emit a bounded operational signal and
keep it out of “fully accounted” pilot totals. A hard crash before receiving
provider usage may remain irreconcilable: never replace it with zero or resend
the generation to discover the price. This is an explicit qualification limit
of native accounting, not a second ledger to build in focus.

Recovery of received usage during an outage uses that native ingestion identity;
it never calls the model again. Durable recovery data contains native usage facts,
not prompts or answers. Until this path is qualified, paid coaching stays
unavailable. A decision uses `record_decision_once` and a readback/availability
state of its own; best-effort recorder return is not delivery proof. A failed
known decision can be refiled by its stable identity without adding a segment.
Provider usage never received remains irreconcilable and explicitly unavailable;
no design can turn that absence into an exact measured bill.
The same limitation applies to usage received but lost in a crash before any
durable local acceptance. The ingestion receipt proves no double application of
a retained batch; it cannot prove atomic delivery from a provider into a database.

## 8. Retention and account lifecycle

**D07 fixes the new default resume duration at 24 hours.** It does not establish
an existing setting or provider retention guarantee. **P6 chooses its anchor:**
the effective terminal instant of the individual interval. The server stores
the configured retention duration with the interval so later configuration
changes cannot silently extend a previously promised expiry.

While prepared, expire after `created_at + resume_window`. Starting before that
expiry fixes `deadline_at + resume_window` as the maximum content expiry. An
early stop shortens it to `ended_at + resume_window`. Due-time settlement uses
the original deadline, even after a long outage. Recap edits, reads, reconnects,
new coach attempts and late responses never move this expiry. The owner's pause
amendment fixes a pause expiry at `paused_at + resume_window`; a paused read never
moves it and an expired pause cannot resume. Explicit resume continues only the
unspent duration and reanchors ordinary running retention. Repeated resumes
consume the native bounded edit allowance. A new interval cannot silently copy
old content.

| Resource | Retention/clock and delete rule | Export/reset rule |
|---|---|---|
| Private intention, unsaved recap/next step and interval ticket reference | Encrypted; active work plus the fixed resume window above. Explicit content deletion earlier. Clear content and ticket reference at expiry. | Owner export while unexpired; discussion reset does not touch it. |
| Coach input, selected ticket snapshot, output and temporary context | Same interval content expiry, never an attempt-relative sliding TTL. Also gate source-bound transient projection/publication on current ticket visibility; remove inaccessible captured context and the transient answer derived from it. | Owner export while authorized/unexpired; never ordinary conversation export/history. |
| Browser unsaved input | In memory for the verified owner only; preserve during same-account refresh; clear on sign-out/account change. No private plaintext in localStorage. | Not a server save; explicitly show unsaved/lost status. |
| Shared rhythm, invitations, memberships | Content-free social metadata, still personal through membership. Expire no later than the rhythm's effective end plus resume window; lobby expiry is bounded separately. Erase departing account links selectively. | Export only the requester's own membership/timing, not others' attendance or invite list; no chat-reset effect. |
| Presence hints / invalidations | Short bounded TTL; no transcript or private text. Expiry says unknown, not stopped. No sliding extension past the rhythm end. | USER_RUNTIME family, selective account cleanup, never discussion inventory. |
| Saved outcome | Explicit independent owner copy; no default transcript TTL. Keep until edited/deleted/account purge, subject to a published saved-result capacity. Saving does not copy the entire coach transcript. | Export readable approved fields. Survives transient expiry, ticket deletion and chat reset. |
| Interval/command receipts | Content-free replay/publication fences, separately bounded after content expiry; keyed request digests are erased when replay protection retires. Account erasure may remove these once execution authority is held separately. | USER_PURGED; expose useful owner receipts, omit tokens/grants/digests. They cannot delete or release an unclosed execution. |
| FocusExecution | No intention, source snapshot, prompt, answer or keyed private-input digest. Unknown local executors remain capacity debt; safe closure permits bounded settled retention. | OPERATIONAL_RETAINED, export-excluded with a specific rationale. Payload erasure and soft account deletion do not remove this fence; the native billing path keeps its run attribution. |
| Native tokens, summaries, statistics, decisions, effects, consultations | Their existing native retention/classifications; not subject to the focus transcript TTL. Focus deletion must not silently delete the bill. | Existing account export/purge policy. In particular BILLING_RETAINED is not USER_PURGED. |
| Raw audio / provider trace | No raw audio or content trace created by focus. Vendor retention is outside local purge. | No claim that LIA's expiry removes vendor copies, infrastructure backups or third-party observations. |

Saving a result copies only reviewed recap/next-step/self-report fields under
the owner's consent, not an entire ticket or transcript. The copy is independently
owned like other explicitly kept outcomes; an optional ticket remains a live
reference with current ACL. Before saving, source-dependent transient content
must still be readable; a revoked source cannot be copied via a stale client.
Later loss of that ticket does not delete an already authorized personal copy.

Every new table needs **one** `TABLE_RULES` classification: native classification
is table-wide, not conditional on a row's current phase. Intervals, outcomes,
memberships, attempt payloads and command receipts are USER_PURGED. The separate
content-free FocusExecution table is OPERATIONAL_RETAINED. Rhythms are bounded
shared coordination with no personal columns, classified GLOBAL with that
audited rationale; all organizer/inviter links live in purged membership rows.
Do not hide a creator field behind that exemption.

Native account deletion is a soft deletion: users-row FK CASCADEs do not run.
Add explicit purge statements and scrub both sides of `invited_by`. Deactivation
first commits revocation of this account's focus publications/sharing; deletion
then removes its encrypted payloads and outcomes without waiting for an unknown
model worker to die. Keep the content-free execution and native billing identity
until their separate closure/retention rules allow removal. Never cascade from a
deleted host/rhythm to another person's interval or saved outcome.

Register encrypted export columns and parent/owner paths in the native exporter.
Account export must filter expiry at read time even when the cleanup job is late.
A hosted export containing transient focus text must expire no later than the
earliest included source expiry, even if the ordinary export lifetime is longer.
Early content deletion or source-permission withdrawal invalidates exports that
can still serve that content through the existing export invalidation mechanism.
Download authorization checks that bound immediately; physical file cleanup may
lag and is measured. Verify that lifecycle integration rather than promising
secure erasure of backups or already downloaded user copies.

This is a native export extension, not just a call to `invalidation.py`:
`builder._table_query` currently exports generic owner rows; `_finish_job` sets
the ordinary expiry at completion. Add an explicit focus field projection,
current source/expiry filters and the minimum included transient deadline to the
build result. Publication and finalization must retain that minimum and refuse
an already-expired build. Invalidation must cover pending, running and completed
jobs in the same source-erasure transaction. Wire both the HTTP download and the
native archive gateway; preserve the native step-up on export creation. Download
authorization is the cutoff: bytes already released cannot be revoked mid-flight.

Source provenance is not inferred from a nullable FK. A source-derived attempt
retains its source kind even after ticket deletion nulls its reference, then
refuses projection/publication/export/save. Ticket reassignment, peer release,
deletion and relevant account purge invoke a typed source invalidation path in
their transaction; permission restoration never resurrects a revoked answer.
Native Workboard ownership remains the ACL authority. User-authored text and
already explicitly saved authorized copies have their separately stated lifetime.

A bounded deterministic cleanup job runs under the existing scheduler leader,
with jitter, batch limits, indexed expiry and resumable progress. It invokes no
model. Reads refuse expired content immediately; physical cleanup may lag and
must expose lag/backlog through an existing observability surface or a declared
metric/panel pair. Account purge and explicit delete increment the publication
generation before removing content. Late callbacks update only surviving native
billing receipts, never upsert deleted feature content.

## 9. Configuration, capability and implementation boundaries

**P7 — two native capabilities:** `focus` (deterministic activity and co-presence)
and `focus_coaching` (optional paid written help). The child requires focus for
new calls; disabling it leaves the useful interval intact. Focus is independent
of future theatre/language/camps. World is required only to enter through World;
the native focus page works without it. Sharing additionally requires native
peers availability and current consent. No personal Live credential is needed.

Publish a server-derived offer with independent `can_start`, `can_share`,
`can_request_coaching`, `can_read`, `can_save_existing`, `can_delete`, plus bounded
reason codes and effective limits. A preflight offer is not authorization for a
later paid act. Read current policy at mutation/dispatch/publication. Keep
retained-record routes mounted even if the deployment ceiling is later disabled;
do not put all routes behind one capability dependency.

### Revocation must survive off/on transitions

Current `require_capability_fresh` reads booleans, and `write_setting` has no
monotonic policy generation. Fresh checks at dispatch and publication would both
see true after an intervening off/on cycle. B1 therefore extends the **native
settings write/read contract** with a monotonic revision for relevant capability
changes, including an explicit absent-row/default baseline. Every writer uses
the same atomic increment/fence; an `updated_at` comparison or Redis invalidation
is not a substitute. This is a native metadata extension, not a focus-owned
second enabled/disabled setting.

Memberships snapshot focus/peers generations; executions snapshot focus/coaching
and any required source-capability generations. Any relevant intervening change
invalidates the old permission snapshot. A restored capability offers new
explicit admission, not restoration of old sharing/dispatch/publication.
Policy reads and the SQL dispatch fence serialize with settings writes before
owner/resource locks. A call whose dispatch fence committed earlier may already
leave: cancellation is best-effort at the provider, its publication is fenced
and its spend still recorded. No promise of recall after authorization.

Coaching-policy generations fence new/in-flight work; they do not hide or delete
an already retained owner result merely because coaching was switched off.
That result remains governed by its own content expiry and actual source ACL.

Account deactivation uses a typed pre-commit lifecycle callback to revoke that
account's memberships and execution/content generations while the native user
lock is held. Re-activation never reverses that transition. Register lifecycle
handlers even when creation is off, since retained records remain. For an env
ceiling withdrawal, the operator procedure first persists the corresponding
revocation and quiesces old workers; a rolling mixed configuration is not proof
of withdrawal. Never borrow `extraction_revision` or a conversation-reset epoch
as focus authority: chat reset must preserve independent focus work.

**P8 — one native `focus_coach` model slot**, independently configurable for short
private proposals. Three purposes share it; a group/facilitator slot is absent.
The separate slot avoids changing all workbench assists to tune focus costs and
context. Use native slot registry/defaults, database overrides, capability
metadata, output cap, reasoning intent and slot timeout. A model without the
required structured-output capability makes coaching unavailable. No specific
provider/model is selected by this document or assumed installed in production.

Prompts live in the existing versioned prompt store, with `PromptName`
completeness and a real version-setting reader. A core loader avoids a
focus-to-agents dependency merely to read text. All context/output/duration
bounds are configuration/constants with the same published values the API
enforces. A work bound uses `run_bound_seconds`; a model-call bound uses
`llm_call_timeout_seconds`. Never shorten an admin-configured slot timeout by
copying a translator constant. A request with insufficient content lifetime
left for its bound is refused before dispatch.

### Proposed initial limits — not approved numeric defaults

| Setting family | Proposal for measurement | Validation before adoption |
|---|---|---|
| Interval duration | Presets 15/25/50 minutes; custom 5–90 minutes | Solo/shared usability, late arrivals, interrupted work; server/browser agreement at min/max. |
| Concurrent private work | One unfinished interval and one producing/unknown-local-executor coaching attempt per account | Two tabs/workers, preparation cleanup, no lock on ordinary manual ticket access. One producing attempt per session is already D09. |
| Shared size | At most 4 admitted members; one joined lobby/active rhythm per account; at most 8 distinct invitees per rhythm and 8 outstanding outgoing/incoming invitations per account | Pairwise-policy query/lock cost, capacity races and bounded revocation fanout; neutral refusal must not expose another invitation. |
| Preparation/lobby/creation grant | Preparation uses D07 window; lobby and creation grant 10 minutes | Abandoned preparations/invites, clock skew and lost-ack handling; publish separately from personal work duration. |
| Text | Intention 500 characters; coach selected text 4,000; next step 1,000; complete prompt additionally bounded by slot window | Six-language scripts, multibyte bytes, token estimates versus actual use and schema overhead. Never silently truncate selected context. |
| Persistent churn | At most 64 successful interval/rhythm creations per account per rolling day, and 120 successful ordinary edits per interval or rhythm, plus bounded reserved lifecycle receipt slots | SQL-enforced, settings-relative; deletion does not refund the rolling allowance. Measure legitimate rapid restarts, invitation/rejoin churn, storage and cleanup; stop/leave/delete always remain available. |
| Paid attempts/rate | At most 6 dispatches per interval; at most 3 new submissions per minute per account; one producing attempt as above | Explicit preparation/help/recap use, repeated failures and abuse; quotas remain authoritative. Count a possibly dispatched attempt, not only successes. |
| Instance parallel coaching | 2 producing slots, no waiting queue in V1 | Measured provider latency, DB/pool capacity and deployment concurrency. Unknown executors continue occupying capacity until resolved. |
| Presence refresh | Visible poll 15 seconds, hint lease 45 seconds | Mobile background throttling, cross-worker fanout and privacy freshness; stale roster hides rather than remains authoritative. |
| In-flight cancellation | Owning-worker SQL watch every 1 second while an invocation exists; optional internal hints | Measure cancellation latency and DB load; no session across the wait, no proof of closure from a missed poll. |
| Settled operational receipts | 7 days after settlement; never an age limit for an unclosed executor | Long-delayed HTTP replay and deletion races; creation grant and non-recreating endpoints remain necessary after pruning. |
| Saved results | 200 per account, paginated | Storage/export measurement and practical retrieval; at capacity refuse new save without deleting existing results. |
| Cleanup | Batches of 100, sweep every 5 minutes with native jitter | Expiry backlog under outage/restart, lock duration and actual storage lag. Read-side expiry remains immediate. |

These values are a starting envelope for qualification, not a cost guarantee.
Output tokens, context window and model time use the native effective slot; their
candidate defaults must be measured with all offered model families before B4
ships. No exact euro cap is promised: concurrent calls elsewhere can consume the
same account/instance room and unknown provider usage can remain unavailable.

Text character limits count Unicode code points on both sides, with separately
published byte/request bounds. The final assembled prompt includes schema,
instructions and every selected source in its token/window check. Resource-rate
and storage refusals use a feature-limit code distinct from monetary quota.
Capacity admission counts unclosed executions even after their payload/account
is erased. All limits have configuration readers, published bounds and boundary
tests; no proposed number here is an approved runtime default.

### Domain and ownership map

- `domains/focus` owns typed records, pure time/state policy, private/shared
  projections, short repositories, routes, bounded context selection and lifecycle.
  It may read native users/peers/Workboard services in short sessions; those domains
  must not import focus back. No LangGraph, provider or renderer in its state machine.
- Proposed `infrastructure/focus/coaching.py` composes the focus dispatch contract
  with native model/accounting/register modules. A narrowly typed `FocusCoachPort`
  installed at startup keeps the domain from importing the agents register.
  This is one concrete integration boundary, not an activity plugin framework.
- A small shared lifecycle port is justified only for peer/account revocation
  callbacks that otherwise introduce a reverse import. It carries IDs and the
  caller's existing SQL transaction for atomic membership revocation, never a
  provider call. Boot completeness must fail loudly where focus is mounted.
- World has only entry/rendering adapters and no focus database ownership.
  The native page and World share the same hook/component and owner lifetime.
  Workboard remains the source of tickets and its own writes/notifications.
- Each provider/client/task has one owner; borrowed factory clients follow
  `single_async_attempt` lifetime rules. No shared AsyncSession across concurrent
  tasks, no transaction around paid work, no per-user singleton state. A bounded
  task registry exists solely to cancel/join already-requested attempts at shutdown;
  it does not dispatch a queue or become execution authority.

## 10. Accessibility, mobile and audio

**Owner correction, 2026-11-17 — authoritative interaction flow.** With no
unfinished interval, the session tab opens on **Prepare a new session**, not a
previous completed session. Preparation can be cancelled and its duration edited
before Start. History provides a separate **View recap** recovery control and
**Resume**, which seeds a new preparation from the next step without restarting
the previous clock. Saved recaps display their date/time and next step.

All deletion controls belong to History; the confirmation names the joint removal
of the session and its associated saved recap. This is an explicit combined
deletion, not a cascade on expiry. The native board ticket list is reused.
The extra paid-consent checkbox, privacy/deletion section and completed-proposal
history are removed. **Ask LIA** after context review is the explicit consent;
**Use this next step** adopts only that field, preserving the person's notes.
These owner corrections supersede earlier panel sketches and separate proposal
copy controls; API retention and accounting obligations remain unchanged.

Use native DOM buttons/forms/dialogs and the same private component outside the
scene. Named start, stop, finish, save and help controls are reachable by keyboard
and touch at every size. Escape closes the panel, not the interval; announce that
distinction. Restore focus to the opener or a stable native destination. Pending
controls preserve focus and entered text using the existing busy/aria-disabled
pattern; guard repeated handlers. Never announce each timer second to a screen
reader: announce start, meaningful state changes and end once; the clock is
readable on demand.

On narrow screens the clock, intention and stop remain visible, secondary help
and optional ticket selection use a disclosure, and the recap fits the visual
viewport with the keyboard open. Honor native touch field sizing, zoom/reflow,
safe areas and orientation. No required drag, hover, precise scene hit or Canvas
text. Reduced motion uses a static scene indicator and textual state; animation
does not communicate an otherwise invisible state.

Audio defaults to silent for focus. An explicitly enabled local completion cue
uses existing priority arbitration: Live microphone, radio, meeting capture,
dictation and assistant speech win. Do not pause those activities, acquire a
microphone, pay for TTS or replay a missed cue after a long background interval.
If a common priority predicate must be extracted from `useWorldSound`, keep one
reader for both surfaces and qualify both; do not maintain a copied boolean list.
Identity change, hidden document and disposal stop focus audio. Native WebViews
and phone sleep offer no guaranteed background alarm; completion remains visible
on return, without requiring push or a service worker.

## 11. Outcome measures and pilot

Content-free counters/events describe deliberate actions and technical results:
interval start, deadline reached, explicit early end, co-presence accepted/left,
reattachment, failed/refused command, self-report submitted, next step saved,
ticket reopened, coaching requested/refused/uncertain and accounting unavailable.
Use bounded dimensions such as entry surface, solo/shared and outcome; no free
text, account/ticket/peer IDs in metric labels, group graph or inferred productivity.
Personal analytics remain permission-scoped and have a declared retention; do not
create a durable behavioral event lake merely to evaluate a pilot. Aggregate from
minimal existing receipts where possible. Ask usefulness separately from a
completion event and never use an LLM score as its substitute.

**P9 — bounded opt-in pilot after every relevant FOC gate passes.** Compare the
same tasks through native non-spatial and World entry, and solo versus voluntary
co-presence. Record whether the person began the intended work, reports a useful
next step and can resume/leave safely. Report denominators and missing responses;
attendance, elapsed time and tokens are neither productivity nor success targets.

Before examining pilot outcomes, agree cohort size, observation period and
usefulness/adoption thresholds using a baseline. Do not invent them here. Technical
launch gates are invariant-based: no cross-account disclosure, no implicit paid
dispatch, no duplicate dispatch on replay, no inferred ticket completion and no
late recreation after erasure. Any violation stops expansion. Test offered
provider/device combinations before claiming them; failure of optional coaching
does not invalidate the deterministic product but prevents claiming FOC-04–06
qualified for that offering.

## 12. What is reusable later, and what remains to review

Theatre can reuse proven identity/command/attempt conventions, private result
projection, content-expiry anchor documentation, native accounting integration,
audio priority and fault fixtures. It cannot inherit focus's `prepared/active`
time machine, assume one fixed deadline fits rehearsal, or use ordinary Live
closing without training isolation. Language extends qualified training, not
focus. Camps may later link saved outcomes and native tickets; no camp ACL,
project status or training model is introduced now.

No contradiction with an accepted D decision was found. The recommended P1–P9
choices, numeric envelope, slot defaults and pilot thresholds remain reviewable.
The implementation plan must resolve the native accounting recovery evidence,
atomic peer-revocation integration and physical mobile checks before claiming a
release. These are stated dependencies and qualification limits, not completed
work. Business implementation starts only on a subsequent explicit request.

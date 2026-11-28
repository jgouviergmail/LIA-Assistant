# Focus: personal intervals and optional private coaching

Focus is an opt-in workspace at `/{lng}/dashboard/focus` and in the World lounge.
Both entrances mount `FocusWorkspace`; the native workboard remains the authority
for referenced tickets. The feature makes no claim that elapsed time completed a
task. Ending time, reporting progress, keeping a recap and changing a real ticket
are separate acts. See [ADR-392](../architecture/ADR-392-Focus-Keeps-Time-Private-And-Execution-Owned.md).

## Runtime ownership

`apps/api/src/domains/focus/` separates pure timing policy, private commands,
shared membership, paid ownership, export projection and retention. The API
authenticates through the native cookie dependency which releases its session
before work begins; no database connection is held across a model call or poll.
All Focus responses declare private/no-store caching. Private frontend state is
owned by the mounted account lifetime and is never persisted in browser storage.

An explicit preparation allocates an interval without starting its clock. Start,
pause, resume, finish, edit, save and erase are commands against an observed revision.
Uncertain responses retain the original command for explicit recovery; they never
automatically repeat a write or model request. The server clock and monotonic
browser elapsed time determine the displayed timer; returning to the page rereads
the server. History pages publish their exact total and keep the unfinished
interval available separately.

## Owner journey

With no unfinished session and none opened from the history, **My session**
opens on a new preparation (owner rule 2026-11-18). The header's **Prepare a new
session** stays disabled while that form is open, and a blank preparation has no
Cancel: only a seeded one (the next step of a history entry) can be cancelled,
back to a blank form. Preparation groups the session title and optional native Workboard ticket beside
the planned duration. Each field explanation precedes its control. Visiting
**History** and returning to **My session** preserves the unsaved preparation;
an explicit cancellation discards it.
It can be cancelled before or after it is saved. The title and duration remain
editable until Start; a running deadline cannot be edited. **Interrupt** pauses
the same interval without a recap. Its exact remaining duration is persisted as
the difference between its deadline and pause instant; reloads and time away do
not consume it. **Resume** sets a new deadline from that remaining duration,
without restoring spent time. Only the deadline or **I'm done for now** opens
the recap. A paused interval waits beside a new one (owner rule 2026-11-19): it
shows first on **My session**, yet **Prepare a new session** stays available, and
the new session is prepared while the paused one keeps its remaining time. What
stays unique is the open clock: at most one prepared or running session per
account (`uq_focus_open_clock_owner`, `OPEN_CLOCK_PHASES`, the web's
`holdsOpenClock`). Resuming a paused session needs that clock free; while another
session is prepared or running, its **Resume** is unavailable and the server
refuses it (`focus_already_open`).
The ticket picker uses the
same `/workboard/tickets` door as the native board.

**History** is the only record list. It groups the current page **By day**, using
the account timezone and native SMS timeline presentation, or **By session**.
Each entry shows its own title, timestamp, optional personal assessment badge and
next step. **View recap** opens a kept recap; **Complete recap** opens an unkept
completed entry. **Prepare the next step** starts a new preparation from the
written next step, falling back to the previous title, without starting a clock.
An unfinished entry offers **Continue preparation**, **Return to session**, or
**Resume session** according to its state. Resume from History starts the paused
clock in one explicit click. There is no separate recaps tab.

**Duplicate this session** runs a finished session again: from a History entry,
from a kept recap, or at the end of a session (once its recap is kept, or while
nothing was written in it, so typed words never leave with the click). It opens
a new preparation with the session's own title, planned time and ticket, every
one editable, and nothing starts. Unlike **Prepare the next step** it names no
`resume_from`: the server creates a new, independent session
(`lib/focus/history.duplicateSeed`). The planned time is settled on whole
minutes inside the published bounds. Each preparation opened is a fresh form,
so a seed chosen while another draft is open never files that draft's words
under the new seed's lineage.

A continuation keeps the original session identity and title and has its own
step title. The server checks the source's owner, revision, lifecycle and content
lifetime; the client cannot supply lineage in personal content. Matching words
never merge unrelated sessions. Existing records without explicit lineage remain
independent. Titles can change during preparation only; editing a later recap
does not rename its session or step.

Lineage lives inside the existing encrypted content envelope and follows its
retention, export and erasure rules. No additional database table is needed.
Deleting one entry and its recap is atomic and keeps other steps, including
their explicit copy of the original title. A saved recap remains readable after
its source interval expires. The server pages a single deduplicated history and
publishes `history_total`, `history_offset` and `history_limit`; a kept recap
replaces its interval and uses the saving timestamp consistently. Groups can
continue on another page, which the interface states. The unfinished interval is
available separately from pagination.

Record presentation separates the title, dated metadata and assessment from the
next-step block. Native row actions sit beside the title, with a named menu on
phones. Closing a recap returns keyboard focus to its opening action or menu.
Recap details use the same labelled fields
and native icon facade. A pause has a visible remaining-time label and no recap
or next-step preparation action.

The shared presentation and browser evidence are described in the
[Focus and Theatre UI alignment plan](../superpowers/plans/2026-11-17-focus-theatre-ui.md).

AI help is optional at each stage. The person reviews the context and clicks
**Ask LIA**; that click is the request consent, without an additional paid-consent
checkbox. Only the latest requested suggestion is shown, with actual usage when
known. **Use this next step** updates that field alone; the person's recap is
preserved. Generating a suggestion never saves a recap or starts another session.
Completed proposals have no separate history. Unclosed requests remain cancellable.

The authoritative limits and defaults are `core/constants.py` and
`core/config/focus.py`. The server publishes enforced form bounds. Deployments
configure `FOCUS_ENABLED` and `FOCUS_COACHING_ENABLED`; native administrator
capability settings may further withdraw them. Private reads, withdrawals and
deletions remain mounted independently. Optional sound starts only on a click and
uses the existing ambient renderer and voice/radio/meeting priority owners.

Creation grants use a dedicated HMAC purpose, separate from the keyed content
digests exposed by ticket previews. Existing command receipts still replay before
grant validation. Grants signed with the former content-digest purpose are
refused; an unsubmitted preparation must obtain a fresh creation grant.

## Shared rhythm

`shared_repository.py` orders account/pair/resource locks before checking current
membership and policy revisions. A rhythm carries a common deadline and bounded
participant identities only. Invitations require pairwise accepted connections;
each admission explicitly consents to the current and future admitted cohort.
Starting the organizer's rhythm does not start anyone else's interval. A late
participant starts only the remaining time. Blocking and connection removal
withdraw affected sharing with no notification or explanatory hint.
An individual's pause/resume never changes the shared deadline or another
participant's clock. Membership describes consent to sharing, not activity.

The shared projection has a finite validity deadline. The browser stops showing
participant names after it, including during a network outage. An invitation can
be declined before any personal interval exists. Revoked or expired consent never
reappears after a capability off/on cycle.

The client presents sharing as a numbered guide read from one seat: the host
opens the session, invites, then starts; a guest prepares their own session,
joins, then starts their timer. The consent is asked right above the act it
belongs to, once per act, and an act asked for too early says what is missing
instead of staying silent. Because the projection omits pending invitees, each
row of the host's connections states what became of its own invitation from the
command's answer: sent, already used, not connected to every participant, or
limit reached. That memory is the screen's own. After a reload the server answers
`focus_invitation_already_used` when the person is asked again, and the row says
so. `rhythmCommand` lets its caller own a refusal, so one explained on its row is
not repeated by the page's generic notice. No notification reaches an invitee:
the guide tells the host, and the invitation appears on the invitee's Focus
screen, where it can be declined before any session is prepared. Only the
organizer starts a lobby, so one whose organizer has left never will: a guest
still in it reads that, with the way out, instead of « not started yet ».

## Coaching and native accounting

The coach accepts only explicitly selected text and, optionally, a currently
visible native ticket preview bound to its digest. The `focus_coach` slot and
versioned prompt drive one raw native invocation through `single_async_attempt`.
The result is checked locally; an invalid, tool-calling or truncated answer is
refused without a repair call. No chat transcript, assistant tools, hidden user
records, LangGraph run or Live session are supplied.

`FocusExecution` is the operational obligation; `FocusAttempt` is erasable private
content. Erasing content does not release a still-running producer. The worker
joins cancellation and the usage finalizer; a later response must pass current
generation, capability revision, source and expiry checks before publication.
The latest retained proposal remains readable while coaching is off. Older
explicitly kept proposals remain part of their saved records; the current UI
adopts a proposed next step into the person's own recap instead.

The initiating HTTP request owns the invocation through provider cancellation,
observer shutdown and accounting finalization. Its timeout comes from the native
slot and is published only when it fits the proxy ceiling. An uncertain client
submission is recovered through a GET by its original command identity, never a
second POST. Cancellation before producer entry closes as not sent.

Native `UsagePersistenceBatch` envelopes are durably accepted before ledger
ingestion. Each batch is consumed once in the same transaction as detailed usage,
the native run summary, account statistics and the instance daily budget. Recovery
re-ingests received facts only. A pending batch is visible as pending; unknown
usage is not displayed as zero. Model, Google, image and speech families retain
their native columns and billing predicates. Concurrent model and dictation
statistics use a shared atomic SQL update. Recovery retains the original billing
day and cannot move a newer account cycle backwards.

The coach files a native USER decision once its call was sent (route
`focus_coach`), verifies its persisted presence and collects actual native ticket
consultations (`focus:ticket`): the selected ticket read for the model, filed as
failed when it can no longer be read, never the manual preview. A textual
proposal produces no action effect and never updates a ticket.

## Retention, export and operations

History and both recap states show active time beside the originally selected
duration. Active time is measured by `focus/duration.py`: each active segment is
banked at the same atomic timing transition, pauses add no work, and late shared
participation counts only the time actually worked. The encrypted content
envelope retains the server-owned measurement and current segment anchor. A
saved copy keeps the settled measurement independently of its source, including
after expiry, deletion or editing the recap's words. No new column is needed.
Older records without a measurement explicitly show it as unrecorded; elapsed
wall time is never substituted for active work. The live display advances from
the server sample and stops at the existing deadline.

Since 2026-11-18 ([ADR-392 amendment](../architecture/ADR-392-Focus-Keeps-Time-Private-And-Execution-Owned.md)),
a retention of `0` (the default) keeps a record until its owner deletes it:
`expires_at` holds the one instant `core/retention.KEPT_UNTIL_DELETED`, clients read
`null`, and no sweep ever matches the row. A positive retention keeps a deployment's
shorter promise exactly as before. Because no clock removes a kept row, a deletion
lapses its row at once, and the next sweep removes it.

A view reconciles and locks only the rows that can still change (unfinished, or
lapsed with words left), so the history may grow without costing a poll. A
coaching proposal is kept with its session and listed with the history page that
shows it; a proposal withdrawn by a change of its session loses its words at once
and its content-free trace is listed one more day (`FOCUS_WITHDRAWN_TRACE_SECONDS`).
`POST /focus/bulk-delete` deletes the entries selected on one page, each through
its own single delete in a savepoint, every entry answered (ADR-259).

With a finite retention, private interval/attempt retention is fixed when its
original timing transition occurs. Saved copies survive interval expiry and an interval-only API erasure.
A pause fixes its retention deadline at the pause instant using the existing
retention allowance. Reading it cannot extend that deadline; an expired pause
cannot resume. Explicit resume restores the ordinary running/terminal retention.
Migration `0b6a17f2c4d8` adds nullable pause timing, extends the unfinished-owner
index and checks the paused state. Existing stopped records retain their meaning.
Downgrade refuses while paused intervals exist rather than discarding their time.
The History deletion command explicitly includes the associated saved copy.
Native account purge,
source withdrawal and selective export rules are declared in the existing user
data map. Execution obligations and native billing have separate retention.

The export builder reads only declared portable fields, filters expired content
and checks current source visibility. It carries the earliest transient deadline
through publication and finalization; download rejects expired/invalidated jobs.
Early erasure and source withdrawal invalidate both pending and ready archives.
Cleanup is a bounded leader job and never invokes a model.

The Conversations/Users dashboard includes Focus operational panels. Follow
[FOCUS_RECOVERY](../runbooks/FOCUS_RECOVERY.md) for an unknown executor; never free
capacity by age. The qualification ledger is the source for measured behavior and
remaining limits. Physical devices, assistive technologies, actual provider probes
and an enabled pilot are distinct evidence and are not implied by local checks.

## What LIA's context may know

The week (seven days) of started sessions, as counts, measured active time and
session titles, identical titles told once: `focus/session_reader.py` offers it
to `domains/shared/private_sessions`, which renders one block for every surface
(proactive notifications, proactive discussions, personal radio, dashboard text,
owner's call and direct Live). Notes, recaps and coaching never leave the domain;
the portrait is not fed.
The exact count and the bounded list share one SQL snapshot, including when
another connection erases a session while the context is being read.

## Verification entry points

- Pure and transport behavior: `apps/api/tests/unit/domains/focus/`.
- Real PostgreSQL lifecycle and races: `apps/api/tests/integration/domains/focus/`.
- Native account purge with peer isolation: `apps/api/tests/integration/domains/focus/test_account_erasure.py`.
- Standalone operator recovery after a real worker stop: `apps/api/tests/integration/domains/focus/test_recovery_cli.py`.
- Native replay/concurrency/cycles: `tests/integration/domains/chat/test_usage_batch_replay.py`
  and `test_cycle_reset.py` beneath `apps/api/`.
- Account lifetime and explicit recovery: `apps/web/src/hooks/__tests__/useFocus.test.tsx`.
- Hermetic browser journeys: `apps/web/e2e/smoke/focus.spec.ts`, with the repository's
  API interception and transport guard on Chromium, Firefox and WebKit.
- The ledger also records the local three-engine journey against real Focus,
  Workboard and cookie-authentication HTTP routes on disposable PostgreSQL/Redis,
  plus Redis restart/re-authentication and bounded concurrent-read evidence.
- [Implementation and qualification ledger](../superpowers/plans/2026-11-16-world-focus-lounge-progress.md).

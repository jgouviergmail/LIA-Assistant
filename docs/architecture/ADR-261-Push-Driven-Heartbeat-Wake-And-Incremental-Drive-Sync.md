# ADR-261 — Push-driven heartbeat wake and incremental Drive sync

**Date**: 2026-09-03
**Status**: Accepted
**Context**: Lot H (2026-08) opened Google push channels — Calendar
`events.watch`, Drive `changes.watch`, Gmail `users.watch` through Pub/Sub —
and the audit of 2026-09-03 measured them alive (802 Gmail notifications
processed in 15 days, 0 bad tokens, channels renewed) and functionally
inert: their only consumer was `invalidate_for_provider`, which drops the
matching briefing section and the Gmail search caches. Nothing event-driven
followed. The heartbeat kept reading mail on its own 30-minute tick through
`history.list`; the Drive `page_token` stored at channel opening was never
read; a changed agenda never refreshed the departure advice. A push that
buys freshness for a card the user may not open is a push that changes
nothing the user notices.

## Decision

1. **A processed notification queues a wake, and the webhook stays dumb.**
   After the existing invalidation, `PushChannelService` enqueues
   `(user, provider)` with what it already holds (the Gmail history id it
   just saw, the Drive page token) — `SET NX EX` on
   `heartbeat:wake:payload:{user}:{provider}` (a storm is ONE wake, dated by
   the first) plus `SADD heartbeat:wake:pending` — and answers 200. Flag
   `PUSH_WAKE_ENABLED` (OFF by default); failures cost a wake, never a
   webhook.
2. **A short leader-elected sweep serves the queue under the FULL
   eligibility checker.** Every `PUSH_WAKE_SWEEP_INTERVAL_SECONDS` (120,
   jittered per ADR-254), `heartbeat_wake_sweep` pops users (`SPOP`: two
   workers never serve the same one), then in order: staleness bound, wake
   cooldown (`SET NX`), the user's source preference (`source_policy` — a
   refused source never wakes), the fresh delta, the deterministic
   pre-filter, and finally the heartbeat task **for that user only** through
   the existing `ProactiveTaskRunner`. The runner gains `user_ids` and
   `skip_probabilistic_gate`: a wake answers an event, so the "guaranteed
   minimum" smoothing is bypassed — and nothing else. Notification window,
   daily quota, global and cross-type cooldowns, activity cooldown all
   apply. Measured before deciding: without the bypass, a legitimate wake
   was refused at random by `probabilistic_skip`.
3. **The Gmail delta is previewed, never consumed, until the wake is
   served.** The sweep reads `history.list` from the heartbeat's own
   consumption anchor WITHOUT storing anything; a refused wake therefore
   leaves the mail for the next tick. When the wake is served, the payload
   carries the metadata the pre-filter fetched into the aggregator, which
   uses it instead of the delta fast-path and advances the anchor on the
   tick's behalf. The two anchors stay distinct on purpose: the channel's
   `last_history_id` is the last event *seen*, the heartbeat's is the last
   mail *consumed*; merging them would drop every mail between a consumed
   tick and a later push. The heartbeat anchor is a `USER_LEARNING` key
   (ADR-260), so a conversation reset no longer erases it.
4. **The pre-filter is deterministic and published.** Mail wakes only when a
   new INBOX message carries a required label (Google's own `IMPORTANT` by
   default), none of the excluded categories (promotions, social, forums)
   and is not list mail (`List-Unsubscribe`, bulk/list `Precedence`). A
   calendar change wakes only for an event starting within the lookahead,
   updated in the last minutes, by someone other than the user or with the
   user's answer still pending. Every rule is a `PUSH_WAKE_*` setting, every
   verdict a bounded reason. **No "favourite sender" rule**: neither
   `relation_favorites` nor `relation_aliases` carries an e-mail address
   (measured), so the rule would have been improvised; it is a stated
   evolution, not a silent approximation.
5. **The decision knows why it was woken.** `HeartbeatContext.wake_trigger`
   renders a FRESH line at the top of the decision prompt; the audit row
   persists `trigger = push | tick` and the API publishes it, so the
   timeline can say a notification answered an e-mail or an invitation
   rather than a clock.
6. **Drive push reindexes exactly what changed.** A Drive wake is not a
   decision: the sweep drains `changes.list` from the channel's token, keeps
   the changes whose file sits directly under a linked folder
   (`rag_drive_sources`), and — per source, under the same sync lock the
   manual sync uses — ingests the changed files and removes the trashed
   ones, then advances the token. The per-file ingestion was extracted from
   `drive_sync.py` into `drive_ingest.py` so the full sync and the push
   reindex share ONE implementation (ADR-255: two readings diverge).
7. **A changed agenda invalidates the departure advice** (`heartbeat:
   departure:{user}:*`), so the next pass recomputes it from fresh events.

## Alternatives rejected

- **Deciding in the webhook.** It must answer 200 fast and reveal nothing;
  a decision there would also run outside the leader election and the
  eligibility checker.
- **A separate "urgent" notification path bypassing the heartbeat budget.**
  The owner's budget (window, quota, cooldowns) is the contract; the wake
  only changes WHEN a decision is taken, never how many may fire.
- **Merging the two Gmail anchors.** Explained above: different meanings.
- **An LLM pre-filter.** The point of the pre-filter is to avoid spending a
  decision on noise; spending an LLM call to decide whether to spend an LLM
  call is the noise.

## Consequences

- A notification can now follow an important mail or a fresh invitation
  within minutes instead of "≤ 30 min if the tick falls well" — at a lower
  cost per decision (a smaller, fresher context) and under the same budget.
- New metrics, all on the proactive dashboard: `push_wakes_total{provider,
  outcome}`, `push_wake_latency_seconds`, `rag_drive_push_reindex_total
  {outcome}`.
- New settings block `PUSH_WAKE_*` in `.env.example`; production ships with
  the flag OFF until the first served wake is read on the dashboard.
- Startup: the push jobs (sync + sweep) live in
  `infrastructure/startup/scheduler_push.py`, listed in the jitter guard and
  the first-run guard next to `schedulers.py` (frozen file).

## Amendment 2026-10-01 — nothing left to bypass (ADR-328)

The heartbeat has no daily quota and no probabilistic pacing any more, so a wake
runs under exactly the checker a tick runs under, and `skip_probabilistic_gate`
is gone. In point 2, « daily quota » leaves the list of gates; the notification
window and the global, cross-type and activity cooldowns still apply.

## Amendment 2026-11-11 — a mail wake announces unread mail only

**Finding.** The pre-filter asked whether a new inbox message was important, never
whether it was still unread, and the aggregator listed every message of a wake or of
a Gmail delta under « UNREAD EMAILS ». A message the person had opened, and answered,
between its arrival and the sweep could therefore wake the decision and be announced
with an offer to reply. Proved on 2026-11-11 by running the real aggregator against a
mailbox holding one opened message: it was listed on both roads.

**Decision.** Unread is the DEFINITION of the heartbeat's mail source, not a tunable,
so point 4's « every rule is a setting » does not extend to it. `mail_passes` refuses
an opened message last, under the bounded reason `already_read`; the aggregator keeps
only the messages the mailbox still marks unread on its three roads (search, delta,
wake). What a decision looks at is bounded apart from what it lists
(`PUSH_WAKE_MAIL_MAX_MESSAGES` new messages, `HEARTBEAT_CONTEXT_EMAILS_MAX` listed), so
an opened message never takes the place of an unread one behind it. The verdict reads
each message FRESH at the sweep and on the delta: a copy cached when the mail arrived
would still say « unread » of a message opened since. The label has one reading
(`core.mail_vocabulary.is_unread`), fail-closed: a message carrying no labels is not
unread. A mail watch is untouched: it waits for an arrival, and still arms on an
opened message.

**Proof.** `tests/unit/domains/heartbeat/test_mail_context.py`,
`tests/unit/domains/push_channels/test_wake_filter.py`,
`tests/unit/infrastructure/scheduler/test_wake_mail_watches.py`.

**Since.** Unread is not unanswered either: the same source now leaves out a mail the
person already answered and says when an answer sits unsent in their drafts
([ADR-379](ADR-379-A-Listed-Mail-Says-Whether-It-Was-Answered.md)). The source lives
in `domains/heartbeat/mail_context.py`.

## Amendment 2026-11-21 — handing over a window is not successful indexing

The wake still hands work to the durable source claim outside the bounded sweep.
Its handover verdict is distinct from the source's result: a returned ingestion
or embedding failure closes that source as `error`, never `completed`. Targeted
original restoration also reports partial work as failure while retaining its
successful documents. The source's error remains visible for an explicit retry;
a handover does not promise that every changed file is already searchable.

A completed window reads its ready-document count from PostgreSQL. Adding the
number embedded to the previous count counted replacements twice and retained
deleted documents in the displayed total. Failed windows retain their prior
routing set. Failure settlement refreshes ORM state after rollback and still
requires the exact live source owner.

Proof: `test_drive_push.py`, `test_drive_restore_files.py` and PostgreSQL
`test_drive_window_outcome.py`, over Google Drive and OneDrive routing identities.
Provider responses are controlled doubles; no real provider qualification is
claimed by these tests.

## Amendment 2026-12-08 — the departure advice is a kept plan, said inside its window, once

Point 7 still holds: a changed agenda deletes `heartbeat:departure:{user}:*`.
What that key family holds has changed (`heartbeat/departure.py`).

It held the advice itself for fifteen minutes, which was shown to the decision
from the moment its event entered the lookahead — up to 150 minutes before the
time to leave — and after that time had passed; the DRIVE request carried an
`arrival_time` the Routes client reads for TRANSIT alone; a video link was sent
as a destination, and a route nobody could compute was asked again at every
pass (measured 2026-12-08). It now holds a **plan** — the travel time, when it
was asked, and whether it was told — kept until the event starts, refreshed with
the traffic of the moment once its window is open. The advice is shown from one
global cooldown and one pass before the time to tell (the time to leave, or the
start of whatever fills the calendar until then) until the time to leave — two
passes were one cooldown wide, and a notification sent just before the window
refused both — and a notification that cited it marks the plan told.

**An interaction this point keeps, deliberately.** A calendar push deletes the
told mark with the plan: after any change of the agenda the advice may be shown
once more. The event itself may have moved — its key would then change anyway —
and the decision still reads the notification it already sent in its recent
window, which its rules forbid repeating. Keeping the mark under a key the push
does not reach would be a second family for one fact.

A notification about the advice no longer outlives it on an offline device: its
app push (Firebase) expires when the event starts (`ProactiveTaskResult.delivery`,
`HEARTBEAT_AUTONOME.md`, « What a notification tells its transport »).

## Amendment 2026-12-08 (b) — the advice passes while the person writes, and its route is asked with coordinates

**What a long conversation took.** The activity cooldown — no notification within
fifteen minutes of the person's last message — refused every pass of the
advice's window while the person kept writing: in a simulation of the real
gates, 27 to 29 % of the advices were lost at four messages an hour, 66 % at
eight, under 0.2 % once the advice passes. The owner decided that it passes, and
it alone.

**How the exception is held.** The activity cooldown is the checker's last gate
(pinned by test), so a refusal for it means every other gate passed. A task
DECLARES an exemption by inheriting `ExemptsActivityCooldown`
(`infrastructure/proactive/admission.py`); the runner asks it for that refusal
only, inside the pass's accounting and consultation register, because answering
reads the calendar and may call Routes. The heartbeat answers for a tick only
(`departure.departure_due`, which reads the calendar where the pass reads it,
`heartbeat/calendar_context.py`): a wake or a moment carries a reason of its
own, and the next tick carries the advice. The pass it admits is told so — its
context says the person is writing and that only the advice may be told — and
the decision door withholds any notification that does not cite
`DEPARTURE_ADVICE` (`withhold_beyond_departure`, outcome
`withheld_while_writing`). Measured on five model families, two runs each: ten
notifications of the advice alone, an urgent-looking mail beside it never
mentioned (0.0197 €).

**The route had never been computed.** The origin was sent as a « lat,lon »
string, which the Routes client turns into an ADDRESS waypoint — and Routes
refuses a coordinate written as an address (400 `INVALID_ARGUMENT`, one real call
on the proof account, 2026-12-08). Production billed no Routes call in ninety
days, and one notification ever cited the advice. The origin now travels as
coordinates, like every other caller's, and the client's docstring no longer
shows the refused form. A drive request asks for tolls, so it is billed at the
Enterprise tier (0.0138 € for the proof's call); asking for the duration alone
is a change of the shared client, not made here.

## Amendment 2026-12-27 — a delta names what arrived, never the saves of a draft

**Finding.** The delta asked Gmail for the messages added to the inbox and opened every one it
named. `history.list` filtered on `INBOX` lists the changes of the inbox's THREADS: a reply
being written there is saved as a new message that deletes the one before, and each save is
named, labelled `DRAFT`. On a real mailbox, a week named 250 messages; 65 answered 404, all of
them drafts, no received mail among them (2026-12-26). Each refusal was logged as an error, and
each took one of the places a decision looks at: ten saves hid the mail that arrived before them.

**Decision.**

- **Only what a record says is in the label the read was asked for is an arrival**
  (`gmail_history.HistoryRead.added_message_ids`); the wake's reading, which the mail watches
  share, is wider (amendment (b) below). No other question is put to Gmail: asked for the
  deletions too, the same filter named those same drafts and no other.
- **A message gone before it is opened is an answer.** The caller that named it earlier says so
  (`get_message(may_be_gone=True)`, the same parameter on every mail provider): its 404 is
  raised, never logged as an error nor counted as one
  (`base_oauth_client._make_request(expected_refusals=...)`). Any other refusal, and a 404 nobody
  expected, keep their `api_client_error`.
- **It takes no place** (`readable_mail.MessageGone`), and the number of openings stays bounded by
  what a decision looks at plus `MAIL_PASSED_OVER_MAX`.

Outlook and iCloud have no such history: their unread mail is listed whole, from the inbox
folder, and no message is opened by its id.

**Proof.** `tests/unit/domains/heartbeat/test_gmail_named_mail.py` (the real client over a mailbox
that answers as Gmail does), `tests/unit/domains/connectors/clients/test_gmail_history.py`,
`tests/unit/domains/connectors/test_readable_mail.py`,
`tests/unit/connectors/test_connector_client_error_contract.py`.

## Amendment 2026-12-27 (b) — mail put away is announced no more

**Finding.** Unread was the one condition read at the opening. A mail archived, filed under a
label, put in the trash or reported as spam keeps its unread mark, so the three roads announced
it: the delta and the wake because it had arrived in the inbox, the search because
`is:unread after:<day>` names no place, which Gmail reads as every place but the trash and the
spam. Each such message also took one of the places a decision looks at.

The filter on the label, added the same day, had a second effect: the wake's reading is the one
the mail watches use ([ADR-281](ADR-281-Anticipated-Moments-And-Mail-Watches.md)), so a reply a
rule filed as it arrived was no longer shown to the watch that awaited it.

**Decision** (owner's rule).

- **The heartbeat's mail source is the unread mail of the INBOX**, a definition like « unread »
  and not a setting. A message has one reading of it, `core.mail_vocabulary.is_in_inbox`, beside
  `is_unread`. A tab of Gmail's inbox is the inbox, and so is a note the person sent themself.
- **The rule holds at the verdict and at the announcement, never in the shared reading.**
  `wake_filter.mail_passes` refuses under the bounded reason `not_in_inbox`: a push whose every
  message left the inbox wakes nobody. `mail_context` leaves them out of what it lists. The
  wake's own reading names every message received, wherever it is kept
  (`gmail_history.HistoryRead.received_message_ids`, still without drafts and without what was
  only sent), and hands the watches the ones put away too.
- **A message put away takes no place** (`readable_mail.latest_readable_mail(takes_a_place=…)`):
  it is read, handed, and the reading goes on past it.
- **Where a provider does not say it, the query does.** Microsoft Graph never names the inbox in
  a message, so no Outlook message is judged on that silence. The search names the inbox
  (`is:unread in:inbox after:<day>`) for the three providers; Outlook and iCloud already read
  that folder for a search naming none, so their request is the one it was.

**Cost in provider calls.** None more for a mailbox nobody tidies. On Gmail, a wake or a tick
opens one more message for each one put away among the latest, `MAIL_PASSED_OVER_MAX` at most
beyond `PUSH_WAKE_MAIL_MAX_MESSAGES`; the search lists fewer. A push that wakes nobody still
consumes no anchor, so the next one reads the same messages again until a tick does.

**Not changed.** Being shown a mail only brings a watch's own check forward: the executor then
reads the unread mail of the inbox (`briefing/fetchers.fetch_mails`), so a reply put away before
that check settles the watch as « not met », as it did before this amendment. *(Amended the
same day by [ADR-322](ADR-322-One-Clock-Per-Routine.md), amendment 2026-12-27: the check now
reads the last days' unread mail of every folder, `briefing/awaited_mail`. The heartbeat's rule
above is untouched.)*

**Not measured.** Whether the labels of a history record are the message's present ones or those
of its arrival. The rule reads the opened message, never the record alone, and the tests play
both.

**Proof.** `tests/unit/domains/heartbeat/test_gmail_named_mail.py`: the three roads, the push
through the sweep that serves it, and the mail watch that still sees the mail put away.

# ADR-392: Focus keeps time private and execution owned

**Date:** 2026-11-16  
**Status:** Accepted. Shipped in v6.0.0 behind `FOCUS_ENABLED` and `FOCUS_COACHING_ENABLED`, both off by
default; physical-device and pilot checks remain qualification steps

## Context

The accepted [Focus design](../superpowers/specs/2026-10-29-world-experiences/01-focus-design.md)
and [B0–B6 plan](../superpowers/plans/2026-11-16-world-focus-lounge.md) require a
personal timer in both native navigation and World. Shared time must disclose no
private work, and optional coaching must obey native accounting, privacy and
execution authority. A lost acknowledgment must never become another paid call.

## Decision

The `focus` domain owns deterministic private intervals, explicitly saved copies,
command receipts, shared rhythms, memberships, operational executions and erasable
coaching attempts. The native page and World mount the same workspace. Timing,
notes and shared participation call no model and acquire no conversation execution.
Focus and its paid coaching have independent deployment ceilings and native
capability switches; both default off. Reading and erasing retained records remain
available with these switches off.

An invitation admits only accepted peers connected to every current participant.
Admission includes explicit consent to future admitted peers. Each person starts
their own clock; a late start adopts the common deadline, and an organizer leaving
a running rhythm does not stop others. Blocking withdraws sharing silently. Shared
responses contain timing, consent state and bounded current participant names;
they carry no private intention, ticket content, recap, outcome or coaching answer.

Native setting writes carry a monotonic revision, fenced even when the key has no
row yet. A capability off/on cycle cannot restore old membership or publication
authority. Locks follow policy keys, ordered accounts, ordered peer pairs, source
tickets, Focus owner locks, optional instance capacity, then ordered resources and
receipts. The database clock is sampled after those locks.

Creation uses a signed account/resource-bound grant and an immutable command id.
A committed receipt is read before grant expiry or source reacquisition. Exact
replay acknowledges the original act; another payload is refused. Retention stays
anchored to the original preparation/end. An explicitly saved copy is independent.
Owner history is paginated with an exact count from its filtered SQL statement;
the unfinished interval is projected separately and remains reachable on every page.

The owner's 2026-11-17 UX correction makes a new preparation an explicit screen,
with cancellation and duration editing before Start. History is the deletion
surface: its confirmed command erases the session and associated saved outcome
in one transaction. This explicit combined act does not change independent copy
retention on ordinary interval expiry. Resuming a terminal record creates a new
preparation seeded by its next step; it never restarts the old clock.

The owner's subsequent 2026-11-17 clarification supersedes the initial no-pause
proposal: Interrupt pauses the same interval and stores `paused_at`; its exact
remaining duration is `deadline_at - paused_at`. Resume sets the deadline from
that duration under the native account/revision fence. Reads and reloads cannot
consume paused time or reset retention. Only natural expiry of the running timer
or an explicit finish opens a recap. A paused interval occupies the unfinished
owner index, retains its original start/title and cannot be saved as a recap.
An individual pause/resume changes no shared deadline. Existing stopped records
are not reinterpreted. Migration `0b6a17f2c4d8` preserves these SQL invariants and
refuses downgrade while paused work remains.

Coaching has one native slot, one versioned prompt, one transport attempt and no
tools, repair pass, conversation, Live session or content tracing. The person's
explicit selected text and optional exact ticket preview are the only context.
Configuration, context window, timeout and pricing are retained for that call.
Native account and instance spending limits are enforced at its invocation door.
Missing usage or tariff information is unavailable, never a known zero.
The selected-context **Ask LIA** click supplies explicit request consent; there
is no separate paid-consent checkbox or completed-proposal history. Adoption of
the latest proposed next step preserves personal recap text and requires a click.

`FocusExecution` contains no private prose and has no cascading account foreign
key. Its capacity obligation outlives its erasable `FocusAttempt`. A cancellation,
policy change, source permission loss or erasure withdraws publication. Only the
joined producer, or an operator attesting that exact worker boot has stopped,
closes the obligation. Age, a client disconnect and a missing heartbeat authorize
no successor. Shutdown joins invocation, observer and accounting finalizer before
their database/client owners close. A proposal files a native USER decision and
actual source consultations; it files no action effect.

Native received usage is accepted as an immutable content-free
`UsagePersistenceBatch`. Detailed logs, run summary, account statistics and the
instance ledger are ingested atomically once, then acknowledged. The native pump
replays that envelope and cannot reach a provider. External rollback preserves the
tracker's pending slice; an unrelated later commit cannot acknowledge it. Account
statistics use one SQL UPSERT for model and speech writers, including cycle
rollovers. Late recovery increments lifetime totals without moving an already
newer cycle backwards. The obsolete in-memory cycle mutation path is removed.

Transient exports use explicit allowlists, current source visibility and lifetime
predicates. The earliest transient deadline survives archive publication and job
finalization. Erasure or source withdrawal invalidates in-flight and ready hosted
archives. Already authorized downloaded bytes cannot be recalled. Native billing
retention remains independent of private content retention.

## Consequences and qualification

### Owner refinement — 2026-11-17

History is the sole list of personal records, grouped by account-local day or by
explicit session identity, with an assessment badge, a kept-recap dialog and a
next-step preparation. The original session title and each step's title have
different roles. A continuation supplies an owner-scoped source reference and
observed revision; the server copies its lineage into the existing encrypted
content envelope. No plaintext title index, new table or inferred title matching
is introduced. Legacy records remain standalone. Preparation may rename its own
title; started records and recap edits preserve it. An absent continuation keeps
the earlier creation-command fingerprint for safe replay.

A retained recap replaces its interval in one SQL history page with one exact
total. A source's expiry does not change the saved entry's date or lineage.
Deleting an entry and its recap leaves sibling steps and their explicitly copied
session title intact; account erasure still owns the complete private record.
Day/session grouping is bounded to the published page, with visible pagination.

The owner also requires spent/planned duration in history and recaps. Its one
producer is the native interval transition: measured active segments are stored
inside the existing encrypted content envelope, with no pause time added and no
work credited before a late shared start. The retained recap copies that settled
measurement; editing words preserves it and removing the source cannot remove it.
Client content cannot supply the measurement. Legacy missing measurements remain
unknown rather than being reconstructed from elapsed wall time. The browser
projects the server sample up to the existing deadline and cannot persist time.

There is no lease-based automatic recovery for unknown executions. Operators must
follow the [recovery runbook](../runbooks/FOCUS_RECOVERY.md); deployment must withdraw
new coaching before replacing workers. Operational panels expose held capacity,
oldest ownership, pending native batches and the last successful retention sweep.

The [technical guide](../technical/FOCUS.md) describes runtime doors and retention.
The [progress ledger](../superpowers/plans/2026-11-16-world-focus-lounge-progress.md)
records fresh commands, failures, corrections and limits. Local SQL, synthetic
provider transport and hermetic browser results do not establish actual provider
billing behavior, physical-device accessibility or pilot outcomes. No deployed
instance is enabled by this decision.

### Owner amendment — 2026-11-18: kept until deleted, and what LIA's context may know

**Retention.** Focus sessions and Theatre rehearsals are no longer purged on a
clock: « c'est l'utilisateur qui gère les suppressions ». Both retention settings
stay (`FOCUS_RESUME_SECONDS`, `TRAINING_RETENTION_SECONDS`); `0`, now the default,
keeps a record until its owner deletes it, and a positive value (60 s to the
seven-day receipt life) keeps a deployment's shorter promise. *Kept* is ONE named
instant (`core/retention.KEPT_UNTIL_DELETED`) in the `NOT NULL` `expires_at`
columns, so every lifetime predicate, `min()` of two deadlines and sweep works
unchanged; clients read no deadline (`published_deadline` → `null`). Because a
sweep never reaches a kept row, what the person deletes now lapses AT ONCE: an
erased session, the retries withdrawn with a deleted rehearsal and a withdrawn
coaching proposal (its content-free trace listed one more day). A view reads only
the rows that can still change, so a growing history costs a poll nothing.
Coaching proposals are kept with their session and listed with the page that
shows it. Rehearsal words are durable data: `training_payloads` left the backups'
transient list. Migration `a3c7e5f91b24` accepts a frozen retention of `0` and
lifts the living records where the deployment keeps; one stating a deadline
keeps its promise. The person deletes several entries at once from a history
page: one request per page (`POST /focus/bulk-delete`, `POST /training/bulk-delete`),
each entry through its own single delete in a savepoint of its own, every entry
answered (`deleted`/`skipped` with its refusal code, ADR-259), a batch replayed
after a lost answer replaying what it deleted.

**Context.** LIA's own context may know that the person practised — how many
sessions or rehearsals, how long, under which titles, over ONE WEEK, identical
titles told once — and never a word written, said or reviewed there. The boundary
is a type (`domains/shared/private_sessions.SessionItem`: a title, an instant,
seconds); each workspace offers its reader, the boot installs both and refuses an
incomplete registry; one rendering (`private_sessions_lines.txt`) serves every
surface; a source says `used | empty | disabled | unavailable`. Surfaces: the
proactive notifications (two sources, each switchable), the proactive discussions
(two sources, each consented), the personal radio (the corner), the dashboard
greeting and synthesis (one read for both, part of the text's identity) and the
owner's call and direct Live session. A rehearsal's title never reaches a surface
announced by a push (notifications, discussions); on the radio it is a sensitive
fact. The portrait is not fed. Every read is filed in the consultation register
under domains `focus` and `theatre`, which have no agent tool by design.

## Amendment — a paused session waits beside a new one (2026-11-19, owner)

« If a session is paused, it is shown by default, but it must not block preparing
a new one. » The unfinished-owner index made a paused session the account's one
unfinished session, so a pause blocked every new preparation. The invariant becomes
ONE OPEN CLOCK: at most one prepared or running session per account
(`uq_focus_open_clock_owner`, migration `c5a8e2f71d34`), any number of paused
sessions beside it, each keeping its exact remaining time. A preparation is refused
only while the clock is held; resuming a paused session needs it free
(`FocusService._require_free_clock`, `focus_already_open`); nothing pauses or
settles a session on the owner's behalf. The current session is the open clock,
otherwise the one paused last. The downgrade refuses while an account holds more
than one unfinished session.

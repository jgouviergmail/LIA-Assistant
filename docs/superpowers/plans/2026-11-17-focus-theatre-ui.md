# Focus and Theatre native UI alignment

The owner requested implementation on 2026-11-17: both workspaces must follow
the existing application's presentation and interaction conventions. The active
Theatre implementation chat handed over frontend ownership; its backend work
continues independently. No Git operations are part of this work.

## Source and scope

The actual primitives in `apps/web/src/components/ui/`, the frontend guidance
in `apps/web/CLAUDE.md`, and `.claude/skills/lia-design/readme.md` govern this
correction. Meetings, knowledge spaces and the native timeline are references.
The dashboard already owns the page rail: no additional page-width wrapper or
global theme change is needed.

- Keep one visible creation action in the page header and one History entry.
- Use bordered native panels, title/body separators and semantic form groups.
- Place field explanations between the label and the control. Group rehearsal
  settings separately from the exercise; reveal optional context progressively.
- Keep drafts mounted when visiting History; an explicit Cancel discards them.
- Share the identical three-step presentation between the two workspaces.
- Distinguish the person's words from the simulated counterpart. Coaching stays
  in its own panel and usage remains attached to the individual attempt.
- Retain documents for arbitrary situations, editable preparation, pause/resume,
  exact history totals, deletion, account ownership and existing backend contracts.
- Integrate the concurrent Theatre research contract through its owning hook:
  independent opt-ins, inspected results and source links, no automatic continuation
  after an uncertain request. Pause and Stop stay available during the model call.
- Correct the shared dark active-tab contrast at the primitive, and keep the
  published World directory and capability-door guards complete for Theatre.

## Implementation and evidence

1. Capture scoped preimages and coordinate ownership before editing.
2. Align workspaces, preparation, session/review panels and history controls.
3. Cover draft preservation, document preview/removal/submission and keyboard use
   with hermetic browser journeys; inspect desktop, narrow and dark screenshots.
4. Run static frontend gates, locale parity, frontend coverage and the affected
   browser suite against a fresh Docker-built application. Record failures and
   any limits in `.tmp/ui-harmonization-20261117/verification.md`.

This change establishes no provider, microphone or physical-device qualification.

## Theatre review readability follow-up

The owner requested a clearer review layout after the initial alignment. The
review now starts directly after the attempt summary. The most recent report is
visible; earlier reports and the completed dialogue use native disclosures.
Private notes remain mounted outside those disclosures.

Each report separates the overall assessment, proposed wording, next practice
goal, and detailed observations. An observation labels the person's exact words
separately from LIA's commentary. Wide containers use paired columns; narrow
containers stack them in reading order. Dates use the account's display timezone.
Older reports with no overall assessment retain their original content.

The concurrent Theatre implementation owns the overall-assessment backend
contract and retention features; its retention panel is integrated below the
review. This pass owns the report presenter, review layout and focused browser
fixtures. Its evidence is recorded in
`.tmp/theatre-review-readability-20261117/verification.md`.

## Readability and practicality pass

The owner then asked for both screens to be more pleasant, readable and practical
while staying within the application's conventions. Thirty hermetic captures
(desktop, phone, light, dark, every state) showed what the alignment had left:
fields and bubbles stretched across the whole rail, a phone's first screen spent
before the clock, history rows near 300 px each, a clock printed as a bare figure,
and two acts of the review card touching.

- **Focus.** The time stands on a ring (`FocusDial`): the lit arc is the share of
  the planned time still ahead, hidden from the ear, the figure and the timer's
  role unchanged. The task, the clock and its acts read as one object. Common
  durations (15, 25, 45, 60 minutes, filtered by the published bounds) fill the
  minutes field in one tap. The rain toggle wears a glyph and its pressed state.
  A shared rhythm states its common end in the account's time zone, which it read
  from the browser before.
- **Theatre.** The choices of a preparation (situation, resistance, who starts,
  mode) are restated beside the rehearsal under the form's own labels. The
  dialogue keeps the reading width; the counterpart's bubble takes a tint, where
  it shared the card's ground. In a wide frame the person's notes and what they
  keep stand beside the review; the acts closing a card take equal tracks.
- **Both.** History rows state the hour alone under a day heading, the phase as a
  `status-tone` badge and the measurements on one line with their terms kept.
  What accompanies the work stands in a second column in a wide frame, by
  container query: both workspaces also open in a panel of the World, where the
  window's width says nothing of the room left to them. Page-level notices are
  bordered panels on the card ground.

The single creation action stays in the page header, as decided above: a first
draft of this pass hid it while it could not act and repeated it in the empty
state, and was brought back to the rule.

Not touched: the Live voice panel (`TheatreVoice`, `TheatreLiveUsage`,
`useTrainingVoice`, `lib/live/*`), which the Theatre implementation was writing
during this pass.

Evidence, on the development server with hermetic HTTP (2026-11-17): the twenty
existing journeys of `focus.spec.ts`, `theatre.spec.ts`, `theatre-review.spec.ts`
and `theatre-retention.spec.ts` pass, with seven new ones in
`focus-session-layout.spec.ts` and `theatre-layout.spec.ts`; their axe scans
caught one defect of this pass before delivery (a wrapper between a definition
list and its groups). Failures seen along the way were pages left on « Loading… »
while the development server recompiled under concurrent edits; each such journey
passed when replayed. A fresh production build was not used: the concurrent work
did not type-check at the time.

## Shared session guide

The owner found inviting a peer hard to understand and to read. The captures
showed why: a legal-sounding checkbox near « open a session » that also gated
« accept the invitation » in another frame, the start button standing before the
invitation, a column of full-width « Invite … » buttons, and no trace of an
invitation once sent, since the projection omits pending invitees; a second
click on the same person came back as the page's generic failure.

Sharing is now a numbered guide (`FocusTogetherSteps`) read from one seat, in the
order the acts happen. `FocusInviteList` lists the host's connections as people
(initials, name, one act) and states on each row what became of its invitation,
from the refusal's code (`lib/focus/refusal.ts`); loading, failure and « no
connection yet » use the words every surface listing connections uses. An
invitation names who asks, comes before the reader's own offer, which waits in a
fold, and can be declined with no session prepared. A guest in a lobby its
organizer has left is told it will never start, with the way out. Wording drops « rhythm » and
« peer » for « shared session » and the locale's word for a connection.

`useFocus` gained two additive members: `lastRefusal()`, the code of the last
write's refusal, and an optional flag on `rhythmCommand` by which a caller owns a
refusal it explains itself. The server contract is unchanged.

One limit is the server's and is stated in the guide rather than hidden: nothing
notifies an invitee, and the host cannot be shown who was invited after a reload.
Publishing the host's own pending invitations would close the second; it is a
contract change, proposed and not made.

Evidence (2026-11-18, development server, hermetic HTTP): `focus-together.spec.ts`
plays the host and the guest with axe scans in light, dark and on a phone; the
seventeen Focus journeys pass in one run; `task test:frontend` on the Focus,
primitive, guard and hook suites passes (285 files).

## Running again, the language of the exchange, one gesture for the voice

Four owner requests of 2026-11-18, each stated in the technical page of its
workspace ([FOCUS](../../technical/FOCUS.md), [THEATRE](../../technical/THEATRE.md)):

- **Duplicate.** A finished Focus session and a finished rehearsal can be run
  again from the end of the work or from the history: a new, independent
  preparation opens with the same settings, every one editable, and nothing is
  created or started until the person submits. Focus names no `resume_from`;
  the Theatre names no checkpoint and no saved goal.
- **The language of the exchange** (Theatre). `Preparation.exchange_language`
  is the counterpart's alone, in writing and aloud; the coach keeps the
  person's language and suggests wording in the exercise's.
- **One gesture for the voice.** Start and Resume connect the microphone; the
  voice panel lost the paragraph explaining a second step.
- **A provider's close pauses.** Only the person's Stop finishes a rehearsal.

Each preparation opened is a fresh form in both workspaces: a seed chosen while
another draft is open no longer lands on that draft's fields (in Focus it filed
the old words under the new seed's lineage).

Evidence (2026-11-18, development server, hermetic HTTP): thirty-seven Focus and
Theatre journeys pass in one run, among them `focus-duplicate.spec.ts`,
`theatre-duplicate.spec.ts` and the two journeys of `theatre-live.spec.ts`
(a simulated provider socket: one-gesture start, resume, a provider close that
pauses).

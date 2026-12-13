# Inbox analysis

The inbox analysis qualifies every mail of the person's inbox once — urgent, action,
important, information, billing or noise —, summarises it with what LIA knows of its sender
and of what it changes, and offers the gestures worth making. It is shown above the mailbox
of « Tools › Mail », and every other surface that shows a mail reads the same judgement: the
list's sort chip, the assistant, the settings. Decision record:
[ADR-399](../architecture/ADR-399-The-Inbox-Analysis-Judges-Each-Mail-Once.md).

## At a glance

```mermaid
flowchart LR
    sweep[Sweep<br/>scheduler leader] --> read[Read of the mailbox<br/>sync.py]
    read --> rows[(mail_analysis_items)]
    sweep --> run[Run of a person<br/>executor.py]
    run -->|claims due rows| rows
    run --> sort[Sort call<br/>mail_analysis_sort slot]
    sort --> brief[Brief call<br/>mail_analysis_brief slot]
    brief --> rows
    rows --> panel[Panel above the mailbox<br/>GET /mail-analysis]
    rows --> marks[List's sort chip<br/>GET /mail-analysis/marks]
    rows --> tool[Assistant<br/>get_inbox_analysis_tool]
    prefs[(mail_analysis_preferences)] --> settings[Settings section<br/>GET /mail-analysis/settings]
```

## The domain (`apps/api/src/domains/mail_analysis/`)

| Module | Holds |
|---|---|
| `models.py` | `mail_analysis_preferences` (the person's switch, the start day, the read's state), `mail_analysis_items` (one row per mail), `mail_analysis_sender_rules` (a category given to a sender). |
| `vocabulary.py` | The two axes a model answers (`MailNature`, `MailPriority`), the six categories shown (`MailCategory`), the row's statuses (`MailAnalysisStatus`), the needs, the proposals, the money's vocabulary. |
| `sync.py`, `inbox.py` | One read of the mailbox: the inbox's ids since the start line, the new mails read at the metadata level, each given its row (due, set aside, answered already, classed by a rule); a mail that left the inbox leaves the panel. |
| `executor.py` | One run of a person: the due rows claimed, each mail read whole, sorted, then briefed where it applies, settled from an explicit result. |
| `sort.py`, `brief.py`, `brief_block.py`, `mail_block.py`, `thread.py`, `context.py` | What each call is sent: the mail, the earlier messages of its conversation, the reader's own records the mail may concern, what is known of its sender — every third-party word wrapped as external content, a link written as its host (`link_hosts`: a tracking address never fills the read, ADR-399 amendment 2026-12-03). |
| `rules.py`, `items.py`, `proposals.py`, `appointment.py` | The rules no model enforces: the category derived at reading (`displayed_category`, `pressing`), the money kept only where the mail writes it, a start that cannot be refused, the creations a mail brings, a proposal kept only on a listed record. |
| `record.py`, `privacy.py` | What a row keeps, encrypted and versioned; a sender found again through a keyed digest of its address. |
| `source.py` | Which mailbox a row belongs to (the provider and the account its client read), and the ONE opening of the person's mailbox (`opening`): a grant the provider revoked, raised by the connectors' door when the token is freshened, is named « your connection expired » like the door's other refusals. |
| `panel.py` | The panel's reading (`read_panel`, `read_marks`): every visible row judged at that reading, counted whole, paged, the page's reply states asked of the one door. |
| `service.py` | The person's acts by hand: the switches, a mail removed, a category given (for its sender too), the whole inbox, stop and resume. |
| `inbox_moves.py` | The listener of the shared inbox-moves port, installed with the routes: a mail an act moved out of the inbox leaves the panel (by its old id), a mail brought back returns with its analysis where its id held (Gmail; Graph and IMAP give it a new one). |
| `spend.py` | What an analysed mail cost lately and what the analysis cost today, read from the billing ledger. |
| `availability.py` | Whether the instance offers the analysis now (the deployment's ceiling and the operator's switch) and whether a person turned theirs on. |

The sweep is `infrastructure/scheduler/mail_analysis_runs.py`, registered by
`infrastructure/startup/scheduler_mail_analysis.py` (job `mail_analysis_sweep`, jittered,
leader-owned).

## What a mail goes through

1. **Read.** A read of the mailbox is due when the person opened the panel, when a Gmail push
   arrived, or when the last read grew older than `MAIL_ANALYSIS_POLL_MINUTES`. It reads the
   inbox's ids, then the mails the rows do not know, the newest first, at most
   `MAIL_ANALYSIS_NEW_PER_SYNC` per read (the next read is then due at once). The analysis
   covers the newest `MAIL_ANALYSIS_TRACKED_MAX` mails of the inbox; the cut is said. A read
   that cannot happen — no mailbox connected, a grant revoked, the provider out of reach — is
   recorded by its code on the person's preferences, its claim given back, no row touched;
   the panel then says the mailbox must be connected again, and the run stops there. What the
   panel says of the CONNECTION is true at that reading (`panel.read_state`): a recorded
   « not connected » or « connect it again » is no longer said once a mailbox is connected,
   without waiting for the next read to succeed, and a mailbox that cannot be opened now is
   said before any read fails. A refusal of another kind (the provider out of reach, a limit)
   is said as the read recorded it.
2. **Sort.** A due row is claimed; its mail is read whole, with the earlier messages of its
   conversation, and the first document's text when allowed
   (`MAIL_ANALYSIS_ATTACHMENT_TEXT_ENABLED`, and the person's own switch). The sort answers
   the two axes, the summary, the deadline, the needs, what the mail brings, the appointment
   and the money — and the person's own label it belongs under (`labels.py`, owner request
   2026-12-12): the labels (Gmail) or folders (Outlook, iCloud) the person made are asked once
   per run that sorts a mail and kept an hour per mailbox (`labels_cache.py`, family
   `mail_analysis:labels`), read through the Tools' own reading (`workbench.mail_folders.own_folders`),
   the first `MAIL_ANALYSIS_LABELS_MAX` by name listed below the prompt's marker (past them, the
   sort is told how many were left out, never a silent cut), and the rule
   keeps the answer only when it is one of them, folded the same, and not one the mail already
   wears (its `labelIds`). The record keeps its name and the reference the Tools' door takes
   (version 3).
3. **Brief.** Only for a mail worth reading about which something is known: what LIA knows of
   the sender (the relationship overview, ADR-269) and the reader's events, tasks and
   reminders the mail may concern. Its proposals name a listed record by reference.
4. **Shown.** At every reading the category is derived again from the two axes and the day:
   the person's correction wins, then the analysis' judgement of today.

A mail the person answered is never sent to a model; a sender the person called noise is
never sent to a model again; a mail removed keeps no words and is never analysed again.

## What the person does from the panel

Nothing here is an act of LIA's: each gesture is the person's own, through the Tools' doors
([ADR-369](../architecture/ADR-369-Workbench-The-Persons-Own-Door-To-Their-Services.md)).

- **A row's own actions** (`AnalysisRowParts.rowGestures`, ONE list: icons in the table, whose
  « Actions » heading and gestures start at the column's left; `RowActions` on a card, a « ⋮ »
  at the end of its head on a phone): open the mail, class it, unsubscribe where the mail gives
  a way out, say it is dealt with, put it in the trash; « analyse again » on a failed row.
  Classing has two entries that open the same dialog — the category at the head of the row, and
  this action — for the mail alone or for every mail of its sender.
- **A card's head** (below `lg`, owner adjustments 2026-11-27): the category's icon, as tall as
  the sender's two lines beside it (the name over the address; an address alone centred on
  it), its words said to a reader only; a bill's amount on a badge beside the icon, signed and
  green coming in, red going out (on a phone the bill's sender then takes the line under the
  head: beside a long amount it had no width left, measured at 320 px); when the mail arrived;
  the gestures. Who the sender is to the
  reader (a contact, a borrowed name) follows under the head, and the day the mail asks
  something by opens what to remember. The panel and its folded bar are headed « LIA », their
  name for the ear « LIA, inbox analysis ».
- **A label proposed** is a chip naming it — « Apply the label “Invoices” » (Gmail) or « File
  in “Invoices” » (a folder) — whose press files the mail through the Tools' own act: Gmail's
  labels act (`POST /workbench/mail/labels/apply`), or the move into the folder, which takes
  the mail out of the inbox and the panel. A label put on a mail by LIA's hand — the panel, the
  mailbox, the assistant's labels tool — is told through the shared port
  (`shared.inbox_moves.labelled_with`), and the analysis settles its proposal by rewriting the
  sealed record conditioned on the one it read (`settle_labels`). A label put outside LIA (in
  Gmail itself) is not seen: the chip stays, and pressing it is harmless.
- **A proposal** opens one of the Tools' forms prefilled, and writes nothing
  (`lib/workbench/mail-analysis-gestures.ts`). An appointment made from a mail opens with who
  wrote it as its first guest, by their address: the calendar sends its invitation when the
  person saves the event, and the guest can be removed before. Never the reader themselves,
  nor a mailbox whose address says it reads no answer (`no-reply`, `ne-pas-repondre`…, read
  as whole words: « bruno.reply » is a person).
- **A mail deleted or moved anywhere** — the panel's trash, the mailbox list's trash, delete
  for good, archive, move or spam, the assistant's confirmed delete or organise — leaves the
  panel at once, told by the act itself; brought back to the inbox, it returns with its
  analysis where its id held (Gmail) — Outlook and IMAP give a moved mail a new id, a new
  mail to the analysis (ADR-399 amendment 2026-12-03).
- **A read that was refused** is said in two lines above the rows: what happened (the mailbox
  could not be read), then why, in the refusal's own sentence.

## API (`/api/v1/mail-analysis`)

| Route | Is |
|---|---|
| `GET ""` | The panel: switches, the read's state, today's count and cost, every count, one page of rows. |
| `GET /marks` | The category of each listed mail of the mailbox read now, for the list's sort chip. |
| `GET /settings`, `PATCH /settings` | The person's switches, read without opening the mailbox; turning on is refused while the instance does not offer it, turning off never is. |
| `POST /read` | Ask a read of the mailbox now. |
| `GET /whole-inbox`, `POST /whole-inbox` | What analysing the whole inbox would take (count, price), then the request. |
| `POST /stop`, `POST /resume` | Stop the analysis under way, resume it. |
| `POST /items/dismiss` | Remove mails from the analysis (« dealt with »). A mail that leaves the inbox is told by the act that moved it, through the shared inbox-moves port (`domains/shared/inbox_moves.py`, ADR-399 amendment 2026-12-03); no route of its own. |
| `POST /items/{row_id}/retry` | Analyse again a mail whose analysis failed. |
| `PUT /items/{row_id}/category` | Give a mail a category, for its sender too when asked. |
| `GET /rules`, `DELETE /rules/{rule_id}` | The categories given to senders; forget one. |

The routes are mounted where `MAIL_ANALYSIS_ENABLED` is on; the operator's switch
(`PlatformCapability.MAIL_ANALYSIS`) closes the acts that start work (a read, the whole inbox,
a retry, a resume) — the record stays readable.

## Where else a mail's judgement is read

- **The list's sort chip** (`apps/web/src/components/workbench/assist/useMailTriage.tsx`)
  reads `GET /marks` where the analysis covers the inbox: no model asked, no cost shown.
- **The assistant** (`agents/tools/mail_analysis_tools.py`, manifest
  `agents/emails/inbox_analysis_manifest.py`) reads the panel's own reading, at most
  `MAIL_ANALYSIS_TOOL_MAX_ROWS` rows, the cut said, the mail's words as external content; it
  is offered to an account whose analysis is on (`agents/emails/inbox_analysis_availability.py`).
  Its manifest publishes the leaves the projection writes, each with its meaning (native
  semantics lot 5c): `thread_id` is the conversation `get_emails_tool` names; `deadline` is a
  civil day (`Date`), the mail's own whatever the person's zone; an appointment is either an
  instant on the person's wall (`appointment.start`, an event start) or a whole day
  (`appointment.day`), never one read as the other; `bill.amount` is the total as the mail
  writes it, beside the `bill.currency` the mail states and absent when it states none;
  no `answered` is not « unanswered »; `proposed_label` is the person's own label the
  analysis proposes, never applied by itself. Proven by
  `tests/unit/domains/agents/emails/test_inbox_analysis_contract.py`.
- **The settings** (`apps/web/src/components/settings/MailAnalysisSettings.tsx`, section
  `mail-analysis`) are the one door to the person's switches
  (`components/workbench/mail/analysis/AnalysisSettingsForm.tsx`): the panel's own
  settings dialog is gone (owner request 2026-11-25), an analysis turned off there reads
  one line above the mailbox, which turns it on again. On a phone the panel's bills and
  unneeded mails fold as the table's sections do.

## What the registers hold

A run is the person's own deferred instruction (they turned the analysis on), so
its rows carry the `scheduled` authorship and stay in the two main lists, never
under « LIA's own initiative » ([traceability](AI_ACT_TRACEABILITY.md)):

- **Consultations**, one per source the run opened, in its own collector
  (`mail_analysis_runs._record`): the mailbox when new mail was read or a mail
  analysed (`mail_analysis:mail`), then what a brief read around a mail — the
  address book, the calendar's days, the tasks, the reminders, and the sender's
  overview section by section. A source that did not answer is filed as failed;
  a source with no connector, and an address book its cache served, opened
  nothing and file nothing.
- **A decision**, once per run that opened something (route `mail_analysis`):
  answered when it read new mail or analysed one, interrupted when a ceiling or
  the mailbox stopped it first, failed otherwise. A run that opened nothing files
  nothing, and neither does a read the mailbox refused: that refusal is said on
  the panel.
- **No action**: the analysis writes its own record and nothing else. Every
  gesture of the panel is the person's own, by hand, and writes no row.

The assistant reading the analysis (`get_inbox_analysis_tool`) is a tool: the
gate records it like any other.

## Spend

The label proposal adds no model call: it rides on the sort, whose prompt grows by the listed
labels (at most `MAIL_ANALYSIS_LABELS_MAX` short lines). Its provider calls are the listing of
the person's labels, at most once an hour per mailbox (`MAIL_ANALYSIS_LABELS_CACHE_SECONDS`):
one request for Gmail and for iCloud, about ten for Outlook, which walks its folders level by
level and reads each well-known folder. A label or folder made, renamed or deleted through LIA
(the Tools or the assistant) forgets that listing at once (`shared/inbox_moves.relabelled`, every
writer held to it by `test_label_writers_guard.py`), and a run that read the old listing before
the act cannot keep it after (a short mark, a write only where none is); one changed in the
mailbox itself is seen within the hour. A Redis that cannot answer reads them live; a listing that
failed is never kept. Mails analysed before 2026-12-12 carry no proposal: nothing analyses
them again by itself.

Both calls run outside any turn, on the instance's keys, recorded on the person
by the run's own accounting (`out_of_turn_spend`, which the two calls name as
their accountant: road `CALLER`). Both ceilings are asked before every call
([ADR-272](../architecture/ADR-272-Every-Platform-Paid-Token-Answers-To-Both-Ceilings.md));
a ceiling reached pauses the analysis and the panel says when it lifts. The panel shows what
the person's analysis analysed and cost since their day began.

## Observability

| Signal | Says |
|---|---|
| `mail_analysis_steps_total{step, outcome}` | Each step of a mail: sort and brief succeeded or failed, a read failed or gone, a defect. |
| `mail_analysis_reads_total{outcome}` | Each read of a mailbox: new mail listed, nothing new, or the connectors' refusal code. |
| `MailAnalysisModelFailing` | The slots answered nothing usable for hours: [runbook](../runbooks/alerts/MailAnalysisModelFailing.md). |

## Privacy

Who wrote, the subject, the summary, the money and the proposals are a third party's words:
they rest encrypted (`encrypt_data`), are never logged above DEBUG and never reach a metric
label. A sender is found again through a digest of its address keyed by the instance's secret
and scoped to its owner. The person's rows are purged with the account and exported readable.

## Tests and bench

- Unit: `apps/api/tests/unit/domains/mail_analysis/`, the tool and its published contract
  `tests/unit/domains/agents/tools/test_mail_analysis_tools.py`,
  `tests/unit/domains/agents/emails/test_inbox_analysis_contract.py`.
- PostgreSQL: `apps/api/tests/integration/domains/mail_analysis/` (claims with two actors, the
  lifecycle of a row, the panel, the assistant's reading).
- Browser: `apps/web/e2e/smoke/mail-analysis.spec.ts` (the panel above the mailbox, and the
  « Source » badge with `workbench-calendar.spec.ts`) and `settings-mail-analysis.spec.ts` (the
  settings' section), hermetic, on a production bundle.
- Bench: `apps/api/scripts/mail_analysis/` — the rule, the acceptance and the measured rounds
  (`task emails:analysis:measure`). Since 2026-12-12 the sort is shown each reader's own labels
  (`label_corpus.py`: sixteen concepts named in six languages) and its proposal is judged
  `right`, `wrong` (a label that does not fit, a phishing mail filed under the name it usurps),
  `missed` or `spared` against what was declared before measuring: at most one wrong proposal
  in ten, at least seven fitting labels in ten where one is expected.
  Measured 2026-12-12 (sort only, every mail twice, no reasoning as in production, €0.14 in
  all): the slot's family 187 right, 4 wrong, 0 missed, 9 spared out of 200; a second family
  178, 2, 8, 12 — both passing every criterion of the sort, the labels listed changing none of
  them; a third, older one 72, 6, 95, 27, failing (it rarely proposes, and filed a phishing
  mail under the bank it usurps). Five expectations were corrected from the mails' text after
  the first reading and are dated where they stand; a fourth family's model was refused by its
  vendor (HTTP 404) and is said as a failure, never as a pass. A clause refusing a label to
  « a message that imitates an organisation to make the reader click, pay or give their
  credentials » was measured the same day (€0.08) and NOT kept: no phishing mail was labelled
  any more, but both families read promotions as covered and stopped proposing the newsletter
  label (10 and 14 more misses in 200, the categories unchanged).

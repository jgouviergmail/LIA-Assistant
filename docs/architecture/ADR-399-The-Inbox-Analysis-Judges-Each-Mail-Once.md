# ADR-399: The inbox analysis judges each mail once, and everything that shows a mail reads that judgement

**Date:** 2026-11-25  
**Status:** Accepted. Implemented; proven by pure, executor and PostgreSQL integration tests
(claims with two actors, the lifecycle of a row, the panel's reading), by hermetic browser
journeys of the panel and of the « Source » badge, by a calibration bench of three measured
rounds, and by a paid proof that every output schema is accepted by every grammar-compiling
provider family.

## Context

« Tools › Mail » ([ADR-369](ADR-369-Workbench-The-Persons-Own-Door-To-Their-Services.md)) lists the person's mailbox and
lets them act on it by hand. The question people ask of a mailbox is not « list it », it is
« what in it needs me? »: what is urgent, what asks something of me, which bill arrived, which
appointment moved. LIA answered it in pieces, each with a judgement of its own:

- the chat's mail tool could summarise messages on demand (`get_emails_tool`, `detail=summary`,
  [ADR-287](ADR-287-Email-Content-First-Detail-Levels-Digests-And-Neutral-Message.md)), a paid call per message
  per question;
- the list's sort chip asked a model to weigh the page it shows
  ([ADR-372](ADR-372-What-LIA-Does-From-The-Tools-A-Click-A-Call-A-Proposal.md));
- the chat cards carried the e-mail classification badge
  ([ADR-374](ADR-374-JEV-Retirements-Declared-Thresholds-And-Durable-Statistics.md)).

Three judgements of the same mail can disagree, and each is paid again. The owner asked for
one panel above the mailbox that qualifies every mail of the inbox once, says what it is,
what it asks and what it changes, and offers the gestures worth making — and for that one
judgement to be the one every other surface reads.

A calibration bench was written BEFORE the feature (`apps/api/scripts/mail_analysis/`):
sixty-nine fictional mails in the six languages, the rule and the acceptance declared before
measuring, three measured rounds over several model families. Its rounds decided the design
below; its docstring holds the measurements.

## Decision

### 1. Two calls per mail, on two slots any provider may serve

A mail is **sorted** — what it is to its reader (action, billing, information, noise), how
much it presses (urgent, important, normal), a summary, a deadline, what it calls for (reply,
event, task, reminder), what it brings (each appointment, task and thing to remember it
holds), the appointment it sets or moves, the money it states — then, only when it is worth
reading AND something is known around it (its sender is a contact, the reader's own events,
tasks or reminders it concerns), **briefed**: what LIA knows of the sender and of what the
mail changes, with proposals bound to a listed record. The sort reads the earlier messages of
the mail's conversation (fifth round of the bench, 2026-11-25): a reply is judged as a reply.
The two calls run on the slots `mail_analysis_sort` and `mail_analysis_brief`, which any
provider may serve; one model answering everything in one call was measured and rejected
(the brief's context bloats the sort of every mail that needs none).

### 2. One row per mail of the mailbox read now, claimed, encrypted

`mail_analysis_items` holds one row per mail of the mailbox the Tools open — its provider and
the binding of the account that read it (`core.content_source`): a mailbox switched never
sees the rows of the first. A read of the mailbox lists the inbox's ids, reads only the mails
the rows do not know, and gives each its row: due for its sort; set aside wordless when it is
one of LIA's own SMS command e-mails ([ADR-394](ADR-394-An-SMS-Leaves-Through-The-Person-s-Own-iPhone.md));
ready with nothing to judge when the person already answered it (the one reply-state door,
[ADR-379](ADR-379-A-Listed-Mail-Says-Whether-It-Was-Answered.md)); classed by the person's rule
on its sender. A row whose mail leaves the inbox leaves the panel. A sweep claims due rows
with an owner token and settles each from an explicit result
([ADR-263](ADR-263-Execution-Authority-Chain-And-Effect-Register.md)); a failure is counted on the
row, never retried for ever. Who wrote, the subject and everything a model said of the mail
rest encrypted; a sender is found again through a keyed digest of its address, scoped to its
owner.

### 3. The category is judged at every reading, the person's word wins

The six categories shown (urgent, action, important, information, billing, noise) are DERIVED
from the two axes a model answers, so a mail sits in ONE place (`rules.displayed_category`).
How much a mail presses is settled at every reading (`rules.pressing`): an action whose date
came inside the urgent window is urgent whatever a model wrote, an appointment that moves
inside it presses, nothing stays urgent past its date — a table read on Wednesday never shows
Monday's judgement. A category the person gives is that mail's; given « for its sender » it is
a rule every mail of that sender takes, and a sender called noise is never sent to a model
again. The rules no model enforces (an amount kept only where the mail writes it, a start that
cannot be refused, a record reference kept only on a listed record) moved from the bench to
`src/` with the defects that justified them.

### 4. The panel reads the record, by hand, every count exact

The panel above the mailbox reads the rows of the mailbox open now, judges each at that
reading, counts them whole ([ADR-185](ADR-185-Exact-CRM-Counts-And-Readable-Relayed-Messages.md)) and pages
them, the most pressing first; only the page's words are decrypted, and whether the page's
mails were answered is asked of the one door without a session held meanwhile
([ADR-304](ADR-304-No-Transaction-Across-A-Network-Call.md)). Its gestures (reply, create the
appointment or the task a mail brings, change the record it moves, unsubscribe, trash, remove,
correct) go through the Tools' own doors and handoffs: nothing is sent, created or saved
without the person's click, and a gesture by hand writes no register row (ADR-369, D5). What
the person's analysis did and cost since their day began is shown beside it. An appointment
made from a mail opens with who wrote it as its first guest (owner, 2026-11-25), removable
before the event is saved — never the reader themselves, nor a mailbox whose address says it
reads no answer. What the panel says of the mailbox's connection is true at that reading
(`panel.read_state`): a recorded refusal about the connection is not repeated once a mailbox
is connected again, and a mailbox that cannot be opened now is said before any read fails.

### 5. One judgement, read everywhere a mail is shown

What the analysis says of a mail is the answer every surface gives (owner, 2026-11-25):

- **the list's sort chip** reads it where the analysis covers what the list shows
  (`GET /mail-analysis/marks`: the category of each listed mail of the mailbox read now): no
  model is asked and no cost shown; a mail not analysed yet ranks after information, never
  under noise. Elsewhere — another folder, the analysis off — the chip weighs the page as
  before;
- **the assistant** reads the same rows (`get_inbox_analysis_tool`): the panel's own reading,
  in its order, with its categories, exact counts and the cut said, the mail's words carried
  as external content. The tool is registered where the analysis ships, removed by the
  operator's switch, and offered to an account whose analysis is on — off, the mail tools
  answer as they did before it;
- **the settings** offer the panel's own switches and senders' rules (one form behind two
  doors), read without opening the mailbox (`GET /mail-analysis/settings`).

### 6. Every euro is the person's, under the ceilings that already exist

The calls run outside any turn, on the instance's keys, recorded on the person
by the run's own accounting (`out_of_turn_spend`, which the two calls name as
their accountant: road `CALLER`): both ceilings of
[ADR-272](ADR-272-Every-Platform-Paid-Token-Answers-To-Both-Ceilings.md) are asked before
every call and the run reads them again after each mail. The feature has no ceiling of its own
(owner decision); a ceiling reached pauses the analysis — the panel says so and says when it
lifts — and never fails it. Analysing the whole inbox is an explicit request, after its count
and its price (what an analysed mail cost lately, billed, never re-priced) were shown.

### 7. The switches remove the acts, never the record

The deployment's ceiling (`MAIL_ANALYSIS_ENABLED`) mounts the routes, the sweep and the
assistant's tool; the operator's switch (`PlatformCapability.MAIL_ANALYSIS`) closes the acts
that start work — a read of the mailbox, the whole inbox, a retry, a resume — while the record
stays readable and turning the analysis off is always possible
([ADR-280](ADR-280-Complete-Capability-Control.md)). The person's own switch starts the
analysis on that day in their zone; a first document's text is read with its mail unless the
person or the operator says otherwise.

### 8. Seen when it fails

`mail_analysis_steps_total{step, outcome}` and `mail_analysis_reads_total{outcome}` feed the
proactive dashboard; `MailAnalysisModelFailing` fires when the slots answered nothing usable
for hours, with its runbook and its evidence recipe for the self-diagnosis
([ADR-266](ADR-266-Diagnosis-Evidence-At-Diagnosis-Time-And-Exact-Str-Embedding-Inputs.md)).

## Consequences

- One paid judgement per mail, read by the panel, the chip, the assistant and the settings;
  a question about the inbox costs a database read.
- A mail is analysed after it arrives, not when it is asked about: the panel can show « being
  analysed », and a mailbox read for the first time fills in a few passes.
- What a record of the Tools was created or changed from is kept by LIA (the « Source »
  badge, [ADR-369 amendment 2026-11-25](ADR-369-Workbench-The-Persons-Own-Door-To-Their-Services.md)), so a gesture of
  the panel leaves a way back to its mail.
- Every output schema now inherits `OutputSchema` and is sent in the form its provider reads
  ([ADR-306 amendments 2026-11-24 and 2026-11-25](ADR-306-Claude-Request-Surface-And-Billed-Prompt-Cache.md)):
  the analysis' slots, like every other, may run any provider.

## Alternatives rejected

- **One call per mail, the brief's context always read**: measured; the context of the few
  mails that need it bloated every sort.
- **A spending ceiling of the feature's own**: two ceilings already bound every euro; a third
  would be a second answer to « may this person spend now? ».
- **The chip and the assistant judging again**: two judgements of one mail disagree, and each
  is paid; the owner made the analysis authoritative where it covers what is shown.
- **The assistant offered the tool while the analysis is off**: it would answer « off » to a
  question the mail tools answer.

## References

- Plan of record: `docs/superpowers/plans/2026-11-24-mail-analysis-inbox.md`
- Technical description: [MAIL_ANALYSIS.md](../technical/MAIL_ANALYSIS.md)
- The Tools: [WORKBENCH.md](../technical/WORKBENCH.md), [TOOL_ASSISTS.md](../technical/TOOL_ASSISTS.md)
- Bench: `apps/api/scripts/mail_analysis/corpus.py` (rule, acceptance, measured rounds)

## Amendment 2026-12-03 — a mail leaves the analysis by the act that moved it

- **One door, told by every act (owner request: « deleting a mail in the Tools must remove it
  from the analysed mails »).** Until now only the panel's own « trash » told the analysis
  (`POST /items/left`, posted by the browser after the move); a mail trashed, deleted for good,
  archived, moved or reported as spam from the Tools' mailbox, or by the assistant, stayed in the
  panel until the next read of the inbox. Every act on the mailbox now tells the analysis what
  left the inbox and what came back, through ONE shared port (`domains/shared/inbox_moves.py`,
  `note_inbox_moves`): the Tools' `move_messages` and `delete_forever`
  (`workbench/mail_acts.py`), the assistant's confirmed trash (`email_draft_execution.py`) and
  its organise tool (`email_organize_tools.py`, every action but the star). The analysis
  installs itself as the listener when its routes are mounted
  (`install_inbox_listener(apply_inbox_moves)`, `mail_analysis/inbox_moves.py`): `workbench`
  and `agents` never import `mail_analysis`, and with the analysis unmounted nothing listens.
- **What a move says.** A mail moved anywhere but the inbox leaves (`mark_left`, by its OLD id:
  Graph and IMAP give a moved message a new one); a mail moved to the inbox comes back
  (`bring_back`, by the id the move gave it, its old one where the provider names none), its
  analysis kept and billed again by nothing — where that id is the one its row holds: Gmail's
  ids hold, while Graph and IMAP give a mail brought back yet another id, so the analysis
  meets a new mail there, as its next read of the inbox always did (a match by `Message-ID`
  would need the rows to keep it: left out of this change). The rows
  are the mailbox read now's (the provider and the account its client read), never another
  account's. A listener that fails is logged (`inbox_moves_not_noted`) and never fails the act:
  the sweep's read of the inbox (`sync.py`) stays the net.
- **A read never undoes an act it did not see.** A read lists the inbox, then reads its rows:
  a mail the person moved out in between is still in its listing while its row is already
  marked left, and the read gave it back — in the panel again until the next read. A read now
  gives back only the rows left no later than the instant it started
  (`bring_back(..., left_by=now)`); a read started after the act still gives back a mail it
  finds in the inbox.
- **`POST /items/left` is withdrawn**, its last caller gone: the panel's trash goes through the
  Tools' door like any other, then reads the panel again; the mailbox list reads the panel again
  after each of its acts (`MailTool`, `refresh({ unasked: true })`).
- **A bill's amount is read past its tracking links.** Measured on the owner's Bouygues Telecom
  bill (2026-12-03, development, the real mail): the body written by `html_to_text` carried each
  link as `text [link](url)`, and the tracking addresses filled the 600 tokens the sort reads
  (`MAIL_ANALYSIS_BODY_TOKENS`) — the amount, at character 1 638, was cut away, and the sort
  answered no amount. What a model reads of a mail now writes a link as its host (`link_hosts`,
  the html-text door, [ADR-287](ADR-287-Email-Content-First-Detail-Levels-Digests-And-Neutral-Message.md)
  amendment 2026-12-03): that bill reads in 2 166 characters, its amount inside the read. A mail
  analysed before keeps its judgement (one paid judgement per mail, §2); « analyse again »
  serves a failed row only.

Guards: `tests/unit/domains/shared/test_inbox_moves.py`, `tests/unit/domains/workbench/test_mail_acts.py`
(`TestTheInboxIsTold`), `tests/unit/domains/agents/tools/test_email_organize_tools.py`,
`test_email_draft_sources.py`, `tests/unit/domains/mail_analysis/test_router.py` (the listener
installed with the routes, no `/items/left`), `test_sort.py::test_a_bill_s_amount_is_read_past_its_tracking_links`,
on PostgreSQL `tests/integration/domains/mail_analysis/test_service_pg.py` (a mail moved out
leaves the panel, its analysis kept, then comes back; another account's row untouched) and
`test_sync_pg.py::test_a_mail_moved_out_while_the_inbox_was_listed_is_not_given_back_by_that_read`,
and the
hermetic journey `e2e/smoke/mail-analysis.spec.ts` (a mail deleted from the list leaves the
analysed mails at once, 1440 and 390 px).

## Amendment 2026-12-12 — the person's own label a mail belongs under

Owner request: « la section "LIA" dans outil - emails -> recherche pour chaque email le label le
plus pertinent parmi les labels existants puis un bouton proposer d'appliquer le label en
indiquant son libellé ».

### Decision

1. **The sort proposes, the rule decides.** The labels (Gmail) or folders (Outlook, iCloud) the
   person made are asked once per run that sorts a mail and kept an hour per mailbox
   (`labels_cache`: one request for Gmail and iCloud, about ten for Outlook, which walks its
   folders) — forgotten at once when LIA makes, renames or deletes one, every such writer held
   to it by a guard —, read through the Tools' own reading, and
   listed below the sort prompt's marker (at most `MAIL_ANALYSIS_LABELS_MAX`, by name; past them
   the sort is told how many were left out). The
   sort answers one of them or none (`MailSort.label`); `labels.OwnLabels.chosen` keeps it only
   when it is one of theirs, folded the same, and not already on the mail. A model never names
   a label into being. No call is added: the proposal rides on the sort.
2. **The record keeps it as the Tools take it**: its name and its reference (a label's id, a
   folder's path), sealed with the rest (record version 3), read back with the sort when a brief
   is due.
3. **The person files, through the Tools' door** (ADR-369): the panel's chip names the label —
   « Apply the label “X” », « File in “X” » — and its press is the Tools' act: Gmail's labels act,
   or the move into the folder (out of the inbox, out of the panel). LIA never applies it.
4. **A label put through LIA settles the proposal.** The panel, the mailbox's labels and the
   assistant's labels tool say it on the shared inbox-moves port (`labelled_with`); the analysis
   rewrites the sealed record without the proposal, conditioned on the record it read, so a run
   writing the row meanwhile is never overwritten. A label put in the provider's own screen is
   not seen: the chip stays, and pressing it again is harmless.
5. **The assistant reads the same proposal** (`proposed_label`, published in the manifest).

### What is not done

- No backfill: mails analysed before the change carry no proposal, and nothing sorts them again
  by itself (a whole-inbox analysis, which the person asks for, does).
- The quality of the choice was not measured on real models: the bench
  (`task emails:analysis:measure`) costs provider calls and waits for the owner's go.

### Proofs

`tests/unit/domains/mail_analysis/test_labels.py` (the rule), `test_sort.py::TestTheLabel` (the
prompt lists the labels only when some exist; the rule at settlement), `test_record.py` and
`test_executor.py` (round trip), `tests/integration/domains/mail_analysis/test_executor_pg.py`
(labels read once per run, none for a brief alone, the proposal kept),
`test_service_pg.py::test_a_label_put_by_lias_hand_settles_the_label_proposed` (PostgreSQL),
`tests/unit/domains/workbench/test_mail_folders.py` and
`tests/unit/domains/agents/tools/test_labels_tools.py` (both doors say it),
`tests/unit/domains/agents/emails/test_inbox_analysis_contract.py` (the assistant's leaf), and
the hermetic journey `e2e/smoke/mail-analysis.spec.ts` (the chip, its act, the proposal settled,
1280 light and 390 dark).

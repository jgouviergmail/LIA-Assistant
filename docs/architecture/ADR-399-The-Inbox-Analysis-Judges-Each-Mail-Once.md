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

# ADR-412: Who the person is, and which side of a record they are on

**Status:** Accepted, 2026-12-09. Owner request of 2026-12-08 and 2026-12-09: a proactive
discussion told the owner about a mail they had sent as if a friend had sent it to them; then
« the application must know my identity — e-mail, phone number if set — and have the most
information to reason with, in every context », approach B chosen.

Spec: [owner identity and authorship](../superpowers/specs/2026-12-09-owner-identity-and-authorship-design.md).
Applies [ADR-184](ADR-184-Published-Bounds-And-Non-Prescriptive-Verdicts.md) (what the code
knows is told to whoever decides) and [ADR-287](ADR-287-Email-Content-First-Detail-Levels-Digests-And-Neutral-Message.md) (one mail
vocabulary). Amends [ADR-379](ADR-379-A-Listed-Mail-Says-Whether-It-Was-Answered.md) (every mail
lister also declares how it tells who wrote each message),
[ADR-358](ADR-358-Independent-Proactive-Discussions-And-Native-Delivery.md) (the interpretation signature carries the identity)
and [ADR-369](ADR-369-Workbench-The-Persons-Own-Door-To-Their-Services.md) (iCloud's `self` on every calendar read).

## Context

On 2026-12-08 at 20:44, a proactive discussion opened with « X sent you the landing page of his
side project and asks for a call ». The owner had sent that mail that day. Read in production
(read-only):

- **The side was dropped.** Gmail's window search covers the Sent folder (ADR-379 §15, on
  purpose: the person's reply is evidence). The discussion's e-mail projection kept `from`,
  `to`, `subject` and the body, and threw away `labelIds`, so the `SENT` label, the only
  structural word for the side, never reached a model.
- **Nobody said who the person was.** None of the three discussion calls (context, decision,
  wording) was told the person's name, addresses or number. The decision read « From: <the
  owner's own name> » and stored « a friend shared the landing page ». A memory had held the
  owner's full name for months: retrieval is not a declaration.

The inventory of 2026-12-09 found the same gap everywhere: the answer, ReAct, the planner, the
analyzer and every background reader received no name; the name reached the briefing, the
debrief, the mail writer, the inbox analysis and the radio, as a greeting; no call received the
person's address as « you », none their phone number. Outlook and iCloud said `SENT` on a
conversation re-read and nowhere else.

## Decision

Two facts, two doors, complete lists held by guards.

**1. One door for who the person is.** `infrastructure/owner_identity.py` holds the value
(`OwnerIdentity`: full name, the display name every surface already uses, the login address and
every connected account's address, the declared phone number and whether LIA verified it) and
its one renderer (`owner_identity_block`, words in `prompts/v1/owner_identity_lines.txt`).
`owner_identity_reader.py` reads it from the database, never from a provider:
`read_owner_identity(db, user_id)` on a caller's session, or on a short session of its own,
closed before any model call (ADR-304), through one of two doors that differ only by what a
failed read does. `load_owner_identity(user_id)` leaves the caller with the empty identity,
said in the log: a turn's prompts or a notification's words are then told less, as for an
account that states nothing. `require_owner_identity(user_id)` raises, for work KEPT under the
identity it read: a discussion's evidence is interpreted once and reused while the identity's
fingerprint holds, so its mail source stops (the gateway says the source `unavailable`) rather
than mark the person's mail as nobody's under a signature claiming their identity. Nothing of
it is logged (ADR-317).

- A chat run reads it once, when its context is built (`runtime_context_builder.with_owner_identity`,
  called where every run's context is made), and carries it in `LiaRuntimeContext.owner_identity`
  ALONE: never in the graph state, so never in a checkpoint. A checkpoint is written in clear,
  while the phone number is encrypted at rest in `users`; the ReAct loop's context blocks are
  state (`react_system_blocks`, ADR-169), so the loop places the identity block at each model
  call, right after the rendered prompt (`react_context.with_owner_identity_block`), never among
  the blocks its setup stores. Its readers are ONE function each: `runtime_owner_identity()` for
  the turn's nodes and services, `tool_owner_identity(runtime)` for a tool.
- The block's rule states facts, never a register — a memory is written in the person's own
  first person, an answer speaks to them: what comes from their addresses or number is theirs,
  never presented as someone else's nor as sent to them, and never passed on unless they ask.
- Its header names « the account owner », never « the person »: the relationship debrief calls
  its contact so.

**2. Every model call declares what it is told of the person.**
`infrastructure/llm/identity_roads.py` (`OWNER_IDENTITY_ROADS`) is keyed exactly like
`LLM_SPEND_ROADS` — every module that calls a model — with a road and a reason one can check:

- `STATED` — the block reaches the prompt through the builders `via` names, each calling the
  renderer: the answer (first of « SYSTEM GOVERNANCE & IDENTITY »), ReAct (first setup block),
  the planner, the analyzer, the validator, the initiative, the memory and interest
  extractions, the HITL questions and filter, the compaction, the discussions (each phase's
  instructions, identity read with the run's setup), the heartbeat (in `HeartbeatContext`), the
  interest writer, the reminders, the relayed messages, LIA's journal, the open loops, the
  briefing, the debrief, the call and meeting syntheses, the contract judge, the style learner.
- `PROJECTED` — the side reaches the model by a projection of the module's own: the mail
  digest (the annotation on its `From` line), the inbox analysis (its reader), the radio (its
  facts), the Tools' assists (their « Written by » line).
- `OUTWARD` — the model writes to someone else, or acts on untrusted ground: the mail, reply and
  SMS writers, the draft modifier, documents and pages, and the sub-agent runner (the browser's
  pages, an MCP server, a skill). It is never told the block: what the act needs reaches it in
  a told step's instruction, and what it is never told a planted page cannot draw out of it.
- `UNNEEDED` — nothing it reads or writes depends on who the person is.

`test_owner_identity_roads.py` refuses an undeclared or stale module, a `STATED` builder that
never renders the block, an `OUTWARD` or `UNNEEDED` module that renders it, a module rendering
it that no road names, a reason too thin to check, and the identity declared in the graph state
or keyed into one — each check proven on a failing fixture. `test_react_owner_identity.py` holds
the one place a rendered block is stored: the ReAct setup's blocks never carry the identity.

**3. Which side of a mail the person is on, on every provider.**
`core/mail_authorship.py` decides once: the mailbox's word first (`DRAFT`, then `SENT`), then
the sender's address among the person's own. The client boundary says `SENT` wherever the folder
tells it without a request: Gmail natively; Graph on a search routed to `sentitems`; IMAP on any
read of its `\Sent` folder (`apple_imap.reads_sent_folder`, the INBOX ruled out without a
command); conversation re-reads as before. ONE door annotates
(`connectors/mail_authorship.attach_mail_authorship`), the annotation projection words it
(`mail_authorship` first among a message's annotations, « written by the account owner, who
sent it »), and every mail lister declares how the side reaches what it tells
(`MAIL_LISTERS[...].authorship`: `ANNOTATED`, `OWN_PROJECTION`, `SENT_ONLY`, `BY_QUERY`,
`SHOWN`, guarded). Readers annotated: the chat's mail tool, the Tools' assists, the briefing,
the heartbeat, the relations fallback, the discussions (a draft is words never sent: never
evidence), the radio, and the e-mail a reply answers. The reply writer is `OUTWARD` (its words
reach the recipients: never the block), but it reads the mark: an e-mail the person sent is
told as theirs, with its recipients, and the reply follows it up — told it as received, the
writer answered and thanked the person in their own follow-up (found 2026-12-09). The one
external rendering of an e-mail (`received_as_external`) carries the `Written by` line, so the
Tools' event and task forms read the person's own e-mail as theirs too.

**4. Events.** iCloud marks `self` on the organizer AND the attendees, on every read (window,
listing, by id, after an answer), from the addresses its server knows the account by, read once
per client; a bounded read sends no request a mark alone would need — the sign-in answers. The
discussion event keeps its organizer, and a nuance says which side the person is on. Google says
`self` natively; Graph its organizer, and the person's own answer (`myResponse`) where it marks no
attendee: whether they are invited is read through `calendar_answers.own_answer`, the one door
for every provider's form, and the evidence carries `myResponse` where a calendar states it.

**5. Proactive discussions repair themselves.** The identity's fingerprint enters the
interpretation signature (`interpretation-v2`): every fact interpreted without knowing who the
person was is interpreted again, once; verifying a phone number changes nothing. The authorship
enters the version of the person's own mails only, so a received fact keeps its version and is
not paid again.

## What it does not hold

- **A forged `From` naming the person's own address reads as theirs.** The normalised
  vocabulary carries no authentication result (SPF, DKIM); the provider's DMARC filtering is
  the guard. The `SENT` label, where a provider gives one, is the mailbox's own word.
- **Addresses a provider would have to be asked for**: Gmail send-as aliases (the Sent folder
  covers them on Gmail), Graph proxy addresses, an iCloud address other than the Apple ID in a
  bounded read. Elsewhere the address match covers the accounts the person connected.
- **A Graph read by id or across folders** says no `SENT`: resolving the Sent folder's id would
  cost a request every bounded read counts. The address match decides there.
- **Graph attendees** carry no `self`: whether the person is invited is read from Graph's own
  answer (`myResponse`); which attendee entry is theirs, the block lets a model match by address.
- **A voice model LIA does not call** (a phone vendor's agent, a live session in the browser) is
  told the person's first name by its mandate, not the block. What it reads through LIA's tools
  carries the mail marks (`mail_authorship` survives the voice projection); an event's `self`
  does not reach it, since a voice reads no nested record.
- **The person's own contact card** is not marked structurally; the block lets a model
  recognise it.

## Measurements

- 68 model-calling modules declared: 28 `STATED`, 5 `PROJECTED`, 7 `OUTWARD`, 28 `UNNEEDED`.
- Full fast unit suite, 2026-12-09: 74 672 passed; every remaining failure belongs to other
  work in the tree, or to new files not yet indexed by git.
- The unit suite reads no database for the identity
  (`tests/unit/conftest.py::_owner_identity_reads_no_database`); the reader is proven on
  PostgreSQL in `tests/integration/infrastructure/test_owner_identity_read.py`.
- **The reader selects its own columns, never the account instance.** The discussions'
  integration suite found it on 2026-12-09: on the context store's session the account was
  already held with columns expired, and touching one through `db.get` loaded it lazily,
  which an async session refuses (`MissingGreenlet`): every context publication would have
  failed. A regression test expires the columns on purpose.
- **Paid replay of the incident**, 2026-12-09, dev API, the slots production used that day
  (`discussion_context` on deepseek-flash, `discussion_decision` and `discussion_message` on
  claude-haiku-5-5), on fictional data: a mail the owner sent a friend, sharing a landing
  page and asking for a call. Before, the decision read « a fresh email asking the owner to
  review a project page and maybe call », and the wording, handed an engagement, wrote
  « Robin shared the landing page of his side project [...] did you have a chance to look
  at it? » — the incident's own shape. After, the decision read « Robin recently sent a
  project email with no reply yet » and deferred, and the wording asked Robin how their own
  project was going. Whole replay: 0.0028 USD.

## Amendment 2026-12-26 — sending and receiving are two facts

« My 5 latest received e-mails » showed 4 in production: the fifth was a note the owner had sent
themself (Gmail keeps it once, labelled `SENT` and `INBOX`), annotated « written by the account owner,
who sent it » and nothing more. The response model, applying « received » after the count, left it out,
in its own words because it was a note to oneself and « so not counted as received ». The owner's
rules: the number asked is the number shown; a message they send themselves is important and never
set aside; only what was exchanged with LIA's mailbox is.

1. **One more side.** `core/mail_authorship` gains `SENT_TO_SELF`: the person wrote the message (the
   mailbox says `SENT`, or the sender is one of their addresses) AND one of their addresses is among its
   recipients (`To`, `Cc`, `Bcc`). Gmail's single message and the copy Outlook and iCloud file in the
   inbox say it alike. The two sides are read through `owner_sent` and `owner_received`, never by
   comparing one member: the discussions' sent nuance holds for a note to oneself too.
2. **The rule rides with the fact, and with the selection.** The record's words say it is e-mail the
   person received, counted with their received mail; the response prompt's selection heuristic says it
   beside the rule that narrows a selection to the request's criteria
   (`response_system_prompt_base.txt`).
3. **Measured** on the production response slot's model, fixed in the bench process (fictive corpus
   shaped like the turn, six runs per arm, alternated, « reçus »): the production words left the note out
   6 times in 6; « who sent it to themselves » alone, 6 in 6; the record's rule alone kept it 5 times in
   6, the selection rule alone 6 in 6; both, as shipped, 6 in 6, and 6 in 6 on « my 5 latest e-mails ».
   The ReAct loop reads the record's words; its own prompt was not changed, and nothing was measured
   there.

Changing the stored value moves, once, the version of a discussion's fact that holds a note to oneself:
its excerpt carries the value.

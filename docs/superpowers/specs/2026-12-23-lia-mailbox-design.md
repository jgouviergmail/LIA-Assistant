# LIA's own mailbox — design

Date: 2026-12-23. Status: awaiting the owner's approval. Nothing is implemented.

Marks: **(owner)** is a decision the owner took; *(call)* is a choice made while writing this
document, open to correction.

## Intent

A person gives LIA a mailbox of its own: a Gmail account they create by hand and connect once.
That mailbox is a private line between the two of them. The person writes to it and LIA answers
within a few minutes, as it would have in the discussion. LIA writes from it to the person: an
e-mail the person asked for, or a notification. Nobody else is ever read, and nobody else is ever
written to.

Why: the person's mail client becomes one more place to talk to LIA, with nothing to install, and
what LIA sends no longer leaves from the person's own mailbox.

## Goals

- A connector « Google Gmail for LIA » in the Google services group, activated by OAuth.
- An e-mail from the person becomes a turn in their main discussion; the answer leaves by e-mail
  and shows in the chat. Target: answered within about five minutes.
- LIA sends an e-mail to the person from that mailbox when the connector is active.
- A fourth notification channel, « e-mail », off by default, offered only while the connector is
  active.
- Every e-mail that a model run produced ends with that run's tokens and cost.

## Non-goals

- Another provider than Google for LIA's mailbox. The door stays provider-neutral so a second
  client can be added later; nothing is built for it.
- Gmail push for this mailbox: it needs a Pub/Sub topic and a public webhook per instance. The
  sweep below meets the target.
- A notification of its own for a refused message. Refusals are counted and shown on the
  connector's card.
- Attachments, in either direction, in the first slice (lot 4 adds them).

## Anti-goals

- LIA answering, or a model reading, a message that is not provably the person's.
- LIA writing to any address but the person's.
- Anything destructive on mail that was in the mailbox before it was connected.
- LIA reading its own e-mails back in the person's mailbox and reacting to them.

## Owner decisions (2026-12-23)

1. **(owner)** The only authorised address is the account's verified e-mail address. A reply is
   sent to that address, never to the one a received message names.
2. **(owner)** An e-mail a tool sends in the middle of a turn states « the turn's consumption when
   this e-mail was sent », with one short sentence saying the turn went on afterwards and that the
   whole cost is in the discussion.
3. **(owner)** An act that needs a confirmation is asked by e-mail and answered in that thread.
4. **(owner)** LIA answers the person's e-mails only and deletes every other one. *(call, presented
   to the owner on 2026-12-23)* « Delete » is Gmail's trash, which Gmail empties after thirty
   days: deleting for good needs the full-mailbox scope, which LIA does not request.

## What the code already gives, and where it stops

| Existing piece | What it gives | Where it stops |
|---|---|---|
| The out-of-turn engine (`infrastructure/scheduler/out_of_turn_run.py`), as the external access uses it (`infrastructure/scheduler/external_turn_run.py`) | A message that is the person's own words runs as their own turn: one attempt, a pending question resumed, both spend ceilings, a typed outcome | Its request carries no attachment and its reader keeps no generated file |
| The Gmail client and the history reader (`domains/connectors/clients/gmail_history.py`) | Incremental reading from an anchor, a reply in its thread with a chosen recipient | The client lifts eight headers only: the authentication verdict is not read today |
| Grants (`OAuthGrant` in `domains/connectors/models.py`) | Several Google accounts for one LIA account; mail caches partitioned by grant | The grouped consent takes every Google type (`domains/connectors/oauth_bulk.py`) |
| The exclusive « email » category | — | Activating a member switches the others off: LIA's mailbox must stay out of it |
| The turn's scopes (`domains/agents/services/conversation_orchestrator.py`) | — | They are the union of every active connector's scopes: LIA's mailbox would read as the person's Gmail being granted |
| `send_email_to_me_tool` (ADR-314) | No recipient parameter, no confirmation, usable in a routine | Two routes today: the person's mailbox, then the instance's relay |
| The notification grid (ADR-406) | One registry, one policy door, one decision per notification | One default for every channel, and it is « on » |
| Gmail trash | Thirty days in the trash | Deleting for good needs the full-mailbox scope, which LIA does not request, by decision |
| The turn's cost row (`domains/chat/repository.py`, rendered by `domains/bookmarks/answer_cost.py`) | The figures the chat bubble shows | Known only once the turn ended |

## Measured facts (lot 0, 2026-12-23)

Read through LIA's real Gmail client on a real mailbox, read-only, about fifty `GET` requests.

- The API returns a message's headers in the order of the raw message (four of four).
- Every message that arrived over the network starts with the same block, written by Google:
  `Delivered-To`, `Received`, sometimes `X-Forwarded-Encrypted` or `X-Google-Smtp-Source`,
  `X-Received`, `ARC-Seal`, `ARC-Message-Signature`, `ARC-Authentication-Results`, `Return-Path`,
  `Received`, `Received-SPF`, `Authentication-Results`. Google's verdict is the last header of
  that block, and the `ARC-Authentication-Results` above it states the same verdicts (fifteen
  messages; the agreement checked on six).
- A verdict another server wrote stays lower in the message: one from Microsoft's service at
  index 14, one with no service identifier at index 30, Google's at index 10.
- Gmail to Gmail reads `dkim=pass`, `spf=pass`, `dmarc=pass` with `header.from=gmail.com`.
- SPF alone is not the answer: a forwarded message carried `spf=fail` and `dmarc=pass`.
- Gmail delivers a `dmarc=fail` message when the sender's domain publishes `p=NONE` (one case).
- Automatic messages say so: `Auto-Submitted: auto-replied` or `auto-generated`, an empty
  `Return-Path`, `Precedence: bulk`, `List-Id`.
- A received reply's `In-Reply-To` is the `Message-ID` of a message the mailbox sent, as its sent
  copy carries it, and the last item of `References` (three replies of one thread).
- Sent through the API with no `Message-ID`, a message gets one from Gmail.
- A message a mailbox sends to itself never crosses the network and carries no verdict.
- A person's own Gmail can hold LIA's address as a « send mail as » identity. With « treat as an
  alias » checked, Google's help states that replying to a message from that address addresses
  the original recipients, not the sender, and that such a message also carries the « Sent »
  label where it is received. Both break this feature: the connector must detect it and say so.

Not measured yet, left to lot 1 through the new connector: whether Gmail keeps a `Message-ID` and
an `Auto-Submitted` a caller supplies; where a verdict a sender planted ends up; how Google treats
a new account that sends automatically.

## Approaches

**A. A dedicated connector, the out-of-turn engine, a swept mailbox (chosen).** LIA's mailbox is a
connector of its own with its own grant. A scheduled sweep reads what arrived, a ledger claims each
message, the existing engine runs the person's words as their turn. Cost: breadth — the mail
readers and the delivery chains each learn about it.

**B. A channel like Telegram.** The channels domain already runs turns from outside the browser,
but its handler is written against Telegram (its formatter, its keyboards, its bot messages), its
binding is a row LIA's mailbox does not need (the connector is the binding), and its gateway has no
retry rule, no time bound of its own and no typed outcome. Reusing it means generalising Telegram
first, with a regression risk on a working channel, to reach what the engine of approach A already
gives.

**C. The person's own mailbox sending under LIA's address** (a « send mail as » identity). No
second grant, but every message leaves from and is stored in the person's mailbox — the opposite of
the request — and a reply is addressed back to the person themselves (measured above).

A is chosen: it is the only one that meets the request, and it rests on doors that already hold
the properties needed (one attempt, claims, ceilings).

## Design

### 1. The connector

- A new Google connector type *(call: `google_lia_mailbox`)*, outside every functional category
  and outside the grouped consent, held by a grant of its own. It asks for the three Gmail scopes
  LIA already asks for, so nothing new is to be reviewed at Google.
- Its authorisation reuses the grouped flow's return address with a mode of its own *(call)*, so
  a self-hoster adds no redirect URI in their Google console. Google is asked to show the account
  chooser. The identity token gives the account's stable subject and its address.
- Its client is the Gmail client under the new type, registered in the client registry and opened
  by type (`domains/connectors/active_client.py`). Token refresh, health, the « reconnect » notice
  and revocation come with the Google family.
- **Its scopes and its type never enter a turn's scopes or active connector types**: they describe
  the person's services.
- A platform capability and a deployment flag switch it; the administrator's per-type switch of
  connectors applies as to any type.

### 2. Guards at connection

The connection is refused, with a reason the settings show, when:

- the account's e-mail address is not verified;
- the Google account authorised is the account's own address, or the account behind a mailbox the
  person already connected;
- the person's own Gmail holds LIA's address as a sending identity (read through their own
  connector when they have one; unknown otherwise, and said as unknown).

- the mailbox carries the marker of another LIA instance *(call)*: at activation LIA writes a
  Gmail label naming its instance, and two instances sweeping one mailbox would both answer.

The connection asks for an explicit confirmation when the mailbox already holds messages: it does
not look like a mailbox made for LIA.

A **reconnection** (the connector exists and its grant expired) must name the same Google account
as before; the « already holds messages » question is not asked again, and the sweep's anchor is
kept, so what arrived meanwhile is read. The health notices reconnect this connector as they do
the others.

**Nothing that was in the mailbox before the connection is ever touched**: the sweep's anchor is
the mailbox's history position at activation.

### 3. Receiving

- A leader-only interval job with jitter sweeps every active mailbox *(call: every two minutes, a
  setting)*. It reads the history since the anchor through the existing reader; an expired anchor
  falls back to a bounded listing of what arrived since the last sweep, never further back.
- Each new message is read at the `metadata` format first: enough to decide who wrote it.
- No session is held across a provider call; the client is opened by type on a detached service.
- Accounts are swept one after the other, one message answered per account per sweep *(call)*.
  Under load the delay grows past the target; the delay is measured (section 12), and a bounded
  concurrency is the answer if the measure asks for it — not built first.
- Mail Gmail files as spam never reaches the inbox, so it is never read, nor counted.
- Provider calls: an idle sweep is one `history.list` (2 units); a message answered is one
  `metadata` read, one `full` read, one send, one label change (about 185 units); a message set
  aside is one `metadata` read and one trash (40 units). The limit is 6,000 units a minute per
  Google user.

### 4. Who wrote it

A message is the person's when **all** of this holds; otherwise it is not, and no model reads it:

1. It has exactly one `From` header naming exactly one address, the account's verified address.
   For Gmail's own domains the comparison ignores dots and a `+suffix`, as Gmail does *(call)*.
   Beyond ASCII, two spellings are one mailbox only when no reading could tell them apart
   *(found by the lot 2 review, 2026-12-23)*: what Unicode declares one text is one (NFC), case is
   folded on ASCII letters only — a wide folding reads « ß » as « ss » and takes the mailbox next
   door, or another registrable domain, for this one — and a domain is compared in its ASCII
   form (« bücher » is `xn--bcher-kva`, as mail headers carry it); a Unicode spelling that form
   does not read back as names no domain. The same holds for every token of Google's stamps.
2. Google's verdict is read **where only Google can write**: in the leading block of the message.
   The block must have the measured shape — only trace headers, exactly one `Return-Path`, an
   `ARC-Authentication-Results` of `mx.google.com` above it and the first `Authentication-Results`,
   of `mx.google.com`, below it. Any other shape is refused and counted by reason.
3. Both stamps say `dmarc=pass` for the domain of that `From` address. Where the sender's domain
   publishes no DMARC policy and the stamps carry no DMARC verdict, a `dkim=pass` signed by
   exactly that domain stands in *(call)*; SPF alone never does.
4. It is not automatic: no `Auto-Submitted` other than `no`, no bulk `Precedence`, no list
   header, a `Return-Path` that is not empty.

What this proves, stated plainly: DMARC authenticates the sender's **domain**. That the exact
address is the person's is enforced by their provider (Gmail, Outlook and iCloud verify a sending
identity before allowing it); a personal domain on a careless host does not. Confirmations bound
to their thread (section 6) are the second line.

Where LIA's address stands in the message (To, Cc, Bcc) changes nothing: the author decides, and
the answer goes to the person alone.

A message that is not the person's — an automatic one from their own address included — is moved
to the trash and leaves a row with a reason and no sender. A message that names the person's address and fails the proof is counted apart: the
connector's card shows that count, so a silence can be explained.

### 5. The ledger

Two tables, both cascading on the account, both without any message content.

- **Received**: one row per Gmail message id, unique per account. A message of the person's goes
  `pending` → `running` → settled as `answered`, `asked`, `refused` (a ceiling, a size bound) or
  `failed`; anything else is `discarded` with its reason. A message is claimed before any effect,
  under an owner token and the worker's boot, and settled from an explicit result. A claim whose
  holder died is released as `failed` with the code « interrupted »: a turn whose outcome is
  unknown is never run again, and the person is told by e-mail.
- **Sent**: one row per e-mail LIA sent — its kind (answer, question, notification, tool, notice),
  the run it belongs to, and the `Message-ID` Gmail gave it, read back after the send. The words
  of an e-mail a reply answers are read back from LIA's mailbox, never copied here.

One message per account is claimed per sweep. An account that is busy leaves its message `pending`
for the next sweep. A settled message is marked read and leaves the inbox *(call)*; it stays in
the mailbox, which is the person's to read. Rows are removed when the mailbox is disconnected *(call)*; the discussion
keeps what was said.

### 6. The turn

- The engine runs the message as the person's own words: one attempt, not automated, their
  preference flags, their execution mode, the main discussion, nobody waiting on it (it feeds no
  latency measure), stoppable from the chat.
- A new answer surface, « e-mail », draws no card. The response prompt gets one versioned line for
  it, emitted on that surface only.
- **What the person said** is the subject and the body for a new thread, the body alone for a
  reply (the existing trimmer removes the quoted history and never trims a forward). A reply is
  read under the words of LIA's message it answers, found through the « sent » row — as a Telegram
  reply already is — so that « yes, do it » is never ambiguous.
- A message past the chat's own length bound is refused by e-mail, with the bound; it is never cut
  in silence.
- A forward is the person's message; what it forwards is someone else's words, quoted literally
  under theirs so the model reads it as material. It is no stronger a guarantee than text pasted
  into the chat: the acts it could lead to meet the same confirmations.
- **A question** (a confirmation, a clarification) leaves as an e-mail of kind « question »: the
  question alone, as the engine wrote it for a surface that draws no card — the card of what it
  asks to confirm included, as Markdown. A question with no words is never asked by e-mail.
  The person's reply is its answer only when its `In-Reply-To` or `References` names that
  e-mail's `Message-ID`, which only its recipient knows, AND the discussion still waits for
  that very question — read before anything runs, never learnt from an attempt that failed.
  The answer reaches the turn as the person's own words alone: the question frames them, and a
  quote of it would read as part of the answer. A message that is not such a reply, while a
  question waits, runs no turn: LIA answers that a question is waiting and where to answer it.
  A reply to a question already settled elsewhere is an ordinary message. A resumed turn that
  fails is said, like any other: a turn is run once.
- A ceiling's refusal is answered in the person's language, with no model call. A failed turn is
  said.
- The archived rows carry a mark saying the turn came by e-mail.

### 7. The answer and its cost

- What leaves is the answer's WORDS, read through the one door of the surfaces that draw no card
  (`agents/display/answer_text.answer_markdown`): the blocks the host writes into an answer for
  the web — the cards under it, the map before a place list, a medium where the model placed it
  — are left out wherever they stand, and code is shown as typed.
- The answer's Markdown is rendered to simple, single-column HTML with a plain-text alternative,
  through one renderer *(call: a CommonMark library added to the manifest, its output rebuilt
  through the allowlist of `infrastructure/email/html_body.py`, extended for tables and code)*.
  The two bodies say the same lines: a newline ends a line in the HTML body too, and so does a
  `<br>` tag, which the engine ends a question's lines with.
- In the text body the footer stands under the signature separator (RFC 3676): what a reader of
  LIA's own e-mail leaves out, so a reply is read under LIA's words, never under their cost.
- The footer reads the run's cost row — the one the chat bubble reads — once the turn ended:
  tokens in, tokens out, cost. When no model ran, or when the row is not there, there is no footer:
  a figure is exact or absent.
- For an e-mail a tool sends inside a turn, the footer states the turn's consumption at that
  moment, read from the turn's live accounting, and the sentence of owner decision 2. A question
  is sent before its turn ends too, and carries the same form.
- Six languages, in a backend i18n data module.

### 8. Sending

- **One door, with no recipient parameter.** It takes the account, a subject, a body, a kind. It
  reads the account's verified address at every send, and refuses when that address is the
  mailbox's own. A structural test refuses any other caller of this client's send methods.
- An e-mail is sent once: a send whose answer was lost is a failure, never sent again. When Gmail
  keeps a `Message-ID` its caller supplies (lot 1 measures it), the « sent » row is written
  before the send with that identifier; otherwise after, read back.
- Every e-mail LIA sends declares itself automatic *(to be confirmed by the lot 1 measurement)*,
  so that a vacation responder does not answer it.
- A daily cap of sent e-mails per account and an hourly cap of e-mail turns, both settings. Past a
  cap, what waits stays `pending` and the person is told once.
- `send_email_to_me_tool` takes LIA's mailbox as its first route while the connector is active,
  then its two existing routes. Its recipient is then the account's verified address.

### 9. The notification channel

- A fourth member of the channel vocabulary, with **a default per channel**: push, toast and
  banner stay on, e-mail is off.
- It is offered when the connector is active and the capability on; the grid says so to the page
  and to the assistant's tools, which switch it like the three others.
- One delivery door, called by the six chains where they decide their push (the dispatcher, the
  reminders, the proactive discussions, the routines, the SMS, the peers). An e-mail sent counts
  as a durable delivery.
- The e-mail carries the notification as the chat shows it, its title as the subject, and the
  footer when the notification belongs to a run.
- A reply to a notification is a message of the person's: it opens a turn, read under the words of
  that notification.

### 10. LIA never reads its own mail back

LIA's e-mails land in the person's mailbox, which LIA also reads: thirteen modules read it
through the set-aside door below (the heartbeat, the briefing, the inbox analysis, the proactive
discussions, the chat tool and others).
Left alone, the heartbeat would notify the arrival of LIA's own e-mail, by e-mail.

The door that already sets LIA's SMS command e-mails aside (`domains/shared/sms_command_mail.py`)
is generalised to « LIA's own traffic »: the same callers, one more shape (a message from the
account's LIA address). Each lister declares what it does with it (`domains/connectors/mail_listers.py`):
dropped wherever a model reads on its own, shown and named as LIA's in the person's own views.
The two change together (lot 5): the channel never ships without it.

### 11. The pages

- The connector's card, in the Google services group: what it is, the button, then its state —
  the connected address, a reconnection to make, a refused connection and why, and three exact
  counts (received, answered, set aside).
- The notification grid gains the e-mail column when the channel is offered. On a phone a row then
  holds four switches: to be checked at 320 px, by image.
- Six languages; the web's closed lists follow the server's in the same change.

### 12. Observability

Counters by outcome and by refusal reason, the delay from arrival to answer (the five-minute
target is a measure), the sweep's duration, sends by kind and result. Each is read by a panel or
an alert; a stalled sweep and a rise of « unknown block shape » refusals alert. No address, no
subject and no body above debug level.

## What is left to the builder

Exact names (type, tables, settings, metrics); the claim's SQL on the workboard runner's pattern;
the place of the per-account address lookup the mail listers need, without a new import cycle; the
account export's stance on the two tables; the dashboard panel.

## Tests

- **Unit**: the authorship verdict as a table of cases built from the measured messages (the
  person, another sender, a failed proof, a planted verdict, an automatic reply, two `From`
  headers, an unknown block); what the person said (subject, reply, forward, quote); the renderer;
  the footer; the send door; the per-channel defaults; the exclusions from the grouped consent and
  from the turn's scopes.
- **PostgreSQL**: the claim with two workers, a dead holder, a late settle, the uniqueness per
  message.
- **The real Gmail client on a mocked transport**: the sweep, an expired anchor, paging, the
  trash, the reply in its thread.
- **Web**: the card's states, the grid with three and four columns, keyboard and focus, six-locale
  parity.
- **End to end**: the Docker dev stack on the proof account, with the real mailbox.
- **Simulations**: a flood of a hundred messages from others; the same message seen twice; a busy
  account; a ceiling; a « yes » outside its thread; a token revoked during a sweep; the account's
  address changed; the connector switched off during a turn; a shutdown in the middle of a turn; a
  cancellation.

## Lots

0. Measurements on a real mailbox — done on 2026-12-23.
1. The connector, its guards, its client, the scopes kept out of the turn, the capability, the
   card. The three remaining measurements are taken here.
2. The ledger, the sweep, the authorship verdict, the trash — no turn yet.
3. The turn by e-mail, the answer, the footer, questions, the busy, ceiling and failure paths.
4. The send door, the third route of the self-send tool, attachments both ways.
5. The notification channel, and LIA's own traffic set aside — together.
6. Metrics and alerts, account export and deletion, the documentation (an ADR, the living maps,
   the FAQ, the environment templates), a cold adversarial review, the end-to-end proof.

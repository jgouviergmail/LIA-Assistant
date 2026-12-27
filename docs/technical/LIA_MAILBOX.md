# LIA's own mailbox

A person gives LIA a mailbox of its own: a Gmail account they create by hand and connect once.
It is a private line between the two of them. The person writes to it and LIA answers within a
few minutes, as it would have in the discussion; LIA writes from it to the person — an e-mail
they asked for, a question to confirm, a notification. Nobody else is ever read, and nobody else
is ever written to. Decision record:
[ADR-427](../architecture/ADR-427-LIA-Has-A-Mailbox-Of-Its-Own-A-Private-Line-With-One-Person.md).

## At a glance

```mermaid
flowchart LR
    person[The person's mail client] -->|writes to LIA's address| box[(LIA's Gmail mailbox)]
    sweep[Sweep<br/>scheduler leader] -->|history since the position| box
    sweep --> judge{Whose is it?<br/>authorship.py}
    judge -->|the person's, proven| ledger[(lia_mailbox_messages)]
    judge -->|anything else| trash[Mailbox's trash<br/>row with a reason]
    ledger -->|one claim per account and pass| turn[The person's own turn<br/>out-of-turn engine]
    turn --> door[One send door<br/>sending.send_to_owner]
    notify[Notification chains] --> door
    tool[« Send it to me » tool] --> door
    door -->|to the account's verified address only| person
    door --> sent[(lia_mailbox_sent)]
```

## The pieces

The domain, `apps/api/src/domains/lia_mailbox/`:

| Module | Holds |
|---|---|
| `capability.py` | `mailbox_offered`: the deployment's ceiling AND the operator's switch, read at every act. |
| `accounts.py` | Which mailboxes a sweep serves (`swept_accounts`, `mailbox_of`: a whole mailbox or the reason it is not swept), whether a notification may leave by e-mail, and the reader of LIA's address the shared port installs. |
| `mailbox.py` | The provider reads of a sweep: what arrived since a position, one message as its headers, one message whole with its files. |
| `authorship.py` | `judge_author`: whose message it is, read from the headers alone. Pure. |
| `words.py` | What the person said: subject and body, a reply under what it answers, a forward quoted as someone else's words. Pure. |
| `files.py` | The files of an exchange, both ways: received all or nothing, sent while they fit. |
| `models.py`, `repository.py` | The two tables of the ledger, their claims and their exact counts; `forget_exchanges`. |
| `sending.py` | `send_to_owner`, the one door out. |
| `usage_footer.py` | The cost sentence of an e-mail, and which of four it is. |
| `view.py`, `schemas.py`, `router.py` | `GET /lia-mailbox`: what the connector's card shows, with no provider call. |
| `disconnection.py`, `ports.py` | What leaves with the mailbox, and the two ports the domain installs at startup. |

Beside it:

| Module | Holds |
|---|---|
| `domains/connectors/lia_mailbox_connection.py`, `lia_mailbox_router.py`, `lia_mailbox_anchor.py` | The connection: its guards, how it is stored, the instance's label, the sweep's position. |
| `domains/connectors/clients/google_lia_mailbox_client.py` | The Gmail client under the mailbox's own connector type, with ONE sender. |
| `infrastructure/scheduler/lia_mailbox_sweep.py`, `lia_mailbox_answers.py`, `mailbox_turn_run.py` | The sweep, the answering step, and the turn an e-mail starts. They live outside the domain because they call the agents' engine, which the domain must not import. |
| `infrastructure/email/markdown_email.py`, `mailbox_identity.py` | An answer's Markdown as an e-mail's two bodies; when two addresses are one mailbox. |
| `infrastructure/proactive/notification_email.py` | The one door a notification leaves by e-mail through. |
| `domains/shared/lia_own_mail.py`, `domains/shared/connector_unlink.py` | The two kernels the domain is read through without being imported. |
| `domains/agents/tools/email_self_tools.py` | « Send it to me »: LIA's mailbox is its first route while the connector is active. |

## Connecting a mailbox

The connector's card (Settings › Connectors, its own group) starts
`GET /connectors/lia-mailbox/authorize`. The authorisation reuses the grouped flow's return address
under a mode of its own, so a self-hoster adds no redirect URI at Google, and asks for the Gmail
scopes LIA already asks for.

On the way back, the provider is read first — the mailbox's own address, size, history position
and labels, then the person's own Gmail settings through their own connector — and only then one
transaction judges and stores (`judge_connection`, `activate_lia_mailbox`). A connection is
refused, with a code the card translates, when:

- the account's address is not verified;
- the Google account is the person's own, or a mailbox they already use for their services;
- the person's own Gmail treats LIA's address as an alias of theirs (their replies would come
  back to them);
- the mailbox carries the label of another LIA instance: two instances sweeping one mailbox would
  both answer;
- the scopes granted do not cover the mailbox;
- it is a reconnection and names another Google account than the one connected.

A mailbox that already holds messages asks for an explicit confirmation: it does not look made for
LIA. Once stored, the instance writes its label in the mailbox (`mark_instance`).

**Nothing that was in the mailbox before the connection is ever touched**: the sweep's position is
the mailbox's history position at activation. A reconnection of the same account keeps the
position, so what arrived while the grant was expired is read.

The connector belongs to no functional category and its scopes never enter a turn's: it is not one
of the person's services, and no tool of the assistant reads it.

## A sweep

`run_lia_mailbox_sweep` runs on the scheduler leader, at an interval that is a setting, one mailbox
after the other. For one mailbox:

1. its position and the account's verified address are read, in one short session — an account
   with no verified address is not swept at all (nothing is read, so nothing is discarded while
   an address waits for its verification);
2. the mailbox says what arrived since the position; the ledger says which of those it already
   holds, so nothing is read twice. Only what the history says is IN THE INBOX is an arrival:
   asked for the inbox, the provider also lists what the mailbox sent in one of its threads,
   labelled `SENT` alone (measured 2026-12-24) — LIA's own reply is never read as an e-mail,
   recorded, counted or moved to the trash;
3. each new arrival is read as its headers and judged; the person's own waits for its turn,
   anything else is recorded with a reason and no sender;
4. the rows and the new position are written in one transaction — the position only when
   everything the read listed is recorded or gone;
5. what was set aside is moved to the mailbox's trash, after its row is committed;
6. the account's oldest waiting e-mail is answered.

No session is open while the provider is asked. A mailbox whose token is refused is left exactly
as it was found: its connector waits for its reconnection.

Provider calls, per pass and per mailbox: one history read when nothing arrived; one read per new
arrival; one call per e-mail moved to the trash; for an e-mail answered, one whole read, one send,
one read of the message just sent and one label change. A position the provider no longer keeps
adds its profile and the pages of a bounded listing.

## Whose message it is

A message is the person's when all of this holds (`authorship.judge_author`); otherwise no model
reads it:

1. it has exactly one `From` naming exactly one address, the account's verified one;
2. the block the provider writes above the message at reception is there, in the order measured on
   a real mailbox, with nothing in it the provider never writes there — a verdict a sender planted
   sits lower in the message and is never reached;
3. both of the provider's stamps prove the domain of that `From` address (DMARC; where the domain
   publishes no policy, a DKIM signature of exactly that domain; SPF alone never). A stamp is read
   clause by clause and not at all when it holds a quote, a backslash or a comment that does not
   close — a quoted envelope sender can hold a whole forged clause — with the two values the
   provider itself quotes as bare words (measured on 300 real messages, 2026-12-24): the first
   characters of a DKIM signature that hold a « / », and an envelope sender whose local part
   holds a « = ». Each is a whole word with no blank, « ; », parenthesis or quote in it;
4. it is not automatic (no auto-submission, bulk or list header, a return path that is not empty).

What this proves is the sender's DOMAIN. That the exact address is the person's is their mail
provider's doing. A message that names the person's address and fails the proof is counted apart:
the card says so, so a silence can be explained — an e-mail sent through another service than the
one of the person's address can end there.

The author is judged twice: when the e-mail arrives, and again when its turn is about to run,
against the address the account holds then.

## The turn an e-mail starts

The answering step (`lia_mailbox_answers.answer_one`) claims the account's oldest waiting e-mail,
reads it whole, and runs it through the agents' out-of-turn engine as the person's own words: their
discussion, their preferences, their confirmations, both spend ceilings. The turn is run once: a
claim whose worker died is closed `interrupted` and the person is told, never run again.

- **What the person said** is the subject and the body for a new thread, the body alone for a
  reply, read under the words of LIA's e-mail it answers. A forward is the person's message, and
  what it forwards is quoted as someone else's words.
- **A question** (a confirmation, a clarification) leaves by e-mail, alone. Its answer is the
  reply that names that e-mail's `Message-ID`, while the discussion still waits for it — read
  before anything runs. While a question waits, any other e-mail is answered « a question is
  waiting », and runs no turn. It waits as long as the engine keeps any pending question
  (`mailbox_turn_run.question_wait_seconds`), and an application act asked there holds at least
  as long (`application/action_preparation`). An act may end first — a reminder ends with the
  hour it is asked for —: the e-mail says the shorter wait (`answer_wait_seconds`), in the
  largest unit that says it whole, or that the time allowed has run out when it already has. A
  reply that comes after the question's wait — or once the question was answered in the app —
  is an ordinary message, read under the question's words: nothing it would have confirmed is
  done, and LIA's e-mail says first that the question had stopped waiting, before the turn's own
  words (played on a real mailbox: the turn proposed the act again, with a fresh question).
- **Files** the person attached reach the turn as an upload does, all or nothing; files the turn
  made leave attached to its answer while they fit.
- **Refusals** are said in the e-mail's thread with no model call: an e-mail that says nothing,
  one longer than a chat message may be, a ceiling reached, files that cannot all be received.

Two ceilings are settings: turns started by e-mail per hour, and e-mails sent per day. Past the
first, e-mails wait and the person is told once.

## What leaves

Everything leaves through `sending.send_to_owner`. It takes an account, a kind, a subject and the
body's Markdown — and no recipient: it reads the account's verified address at every send, and
refuses when that address is the mailbox's own. The send is claimed before it leaves
(`lia_mailbox_sent`) and closed from what came of it; a send whose answer was lost is `unknown`
and is never sent again. The mailbox's client offers one sender and every sender it inherits from
the Gmail client refuses, which a structural test holds.

The body is the answer's WORDS, as every surface that draws no card reads them
(`agents/display/answer_text.answer_markdown`), rendered to a single-column HTML body and a
plain-text one that say the same lines (`infrastructure/email/markdown_email.py`).

An e-mail a model run produced ends with that run's tokens and cost, under the signature separator
of the text body, so a reply is read under LIA's words and never under their cost. The figure is
exact or absent, and its sentence says which figure it is (`usage_footer.UsageSentence`): an
answer's turn; a turn still running when the e-mail left (a question, or an e-mail a tool sent);
a notification's message; a message whose accounting was not closed when it left.

What the provider does to an e-mail on its way, measured on a real mailbox (2026-12-24): it gives
the message a `Message-ID` of its own, which is why the door reads the message back once sent and
keeps THAT identifier, the one a reply names; it keeps `Auto-Submitted`; and whoever receives it
gets a text body rebuilt from the HTML one (lines folded, the rule drawn as dashes), cost line
included. The copy kept in LIA's mailbox stays as it was written, and that copy is the one LIA
reads to quote what a reply answers.

## Notifications by e-mail

« E-mail » is a fourth channel of the notification grid, off by default for every kind of message,
offered only while the mailbox is active and the capability on
(`accounts.email_channel_available`). The page and the assistant's tools are told so by the grid
itself, and asking for it without a mailbox is refused where the request is prepared. Every
delivery chain reaches it through `infrastructure/proactive/notification_email.py`; an e-mail that
left is a durable delivery. A reply to a notification is a message of the person's.

## LIA never reads its own mail back

LIA's e-mails land in the person's mailbox, which LIA also reads for them. One rule says which
messages are LIA's traffic (`domains/shared/lia_own_mail.is_lia_traffic`): what LIA sent from its
mailbox, and what the person wrote to that mailbox alone. It only removes — the sender is a header
nothing in the person's mailbox proves — and each lister declares what it does with that traffic
(`connectors/mail_listers.py`, `own_mail`): dropped wherever a model reads on its own, shown in the
person's own views.

**What is set aside takes nobody's place.** A module that lists the mailbox for a model asks
`domains/connectors/readable_mail.py` for the NUMBER of messages it wants, and that door reads on
past LIA's until it holds it. It never filters a page it listed itself: done that way, « my last
3 e-mails » answered one, because LIA had written twice since (2026-12-25). A search of the
person's RECEIVED mail says whose (`received_by`): what they sent to others alone is passed over
the same way, never a note they sent themselves — of their mail, only LIA's exchanges are ever
set aside (ADR-427 amendment 2026-12-26).

| | Gmail, iCloud | Outlook |
|---|---|---|
| What a listing costs | one read per message | one request, whatever its size |
| The first page asked | the number wanted | as many heads as one request may answer |
| Read whole | every message of the page | the messages handed, alone |

- A mailbox LIA never wrote to is listed once per search, as if the rule did not exist.
- The reading is bounded by what it costs: `MAIL_SEARCH_PAGES_MAX` pages everywhere, and
  `MAIL_PASSED_OVER_MAX` messages passed over where each is a whole read. Where it stops short of
  the number, the chat tool says so (`search_truncated`, and a token that continues), in its
  message too: never « there is no other e-mail ».
- A token never counts places: what was archived since the last page hides nothing. A page read to
  its end hands its provider's, which says where it ended (Gmail names a message, the iCloud client
  the last message listed, the Outlook client the instant all the rest came before); one stopped
  inside a page names the messages done with. Copied short, it is refused.
- A word search on Outlook is the one Microsoft Graph continues by counting places alone: a later
  reading reads its last page again, or the last two, before it goes on (one request, then two,
  then three). What several earlier readings handed and leaves at once can still hide some there.
- The end of a search is a page that names no next one. An empty page is not: Microsoft documents
  pages that hold nothing and still name a next one.
- A message listed and not read keeps its place and is counted: a mailbox that refuses its reads is
  asked for no more.
- LIA's address is never excluded in the provider's query: a provider matches a piece of an
  address, which is wider than the rule and would hide the person's own mail.

`tests/unit/domains/connectors/test_readers_past_lia_mail.py` runs every such lister through its own
entry point, on the three mail clients, over a mailbox where LIA wrote last; the registry's guard
refuses a lister that filters a page of its own or continues one itself, unless it says why it pages
the mailbox itself (`own_pages`). The person's mail screen turns its pages through the same door,
LIA's e-mails shown (`search_shown_mail`).

**Nor do LIA's words answer for anybody.** Copied on a mail to a friend, LIA answers the person in
the same conversation. The door that says where a mail stands (`connectors/mail_reply_states.py`,
[MAIL_REPLY_STATE.md](MAIL_REPLY_STATE.md)) leaves LIA's words out before it decides: the mail still
awaits the friend's reply.

## Disconnection, deletion, export

- **Disconnecting** removes the rows of both tables in the transaction that unlinks the connector
  (`disconnection.leave_mailbox`, offered through `domains/shared/connector_unlink.py`), with the
  position, which lives on the connector's own row. Once that transaction is committed, the
  instance's label is removed from the mailbox, best effort and within a bound: a label left (the
  provider out of reach, a token that expired) refuses the next instance, which is told how to
  remove it by hand. The mailbox keeps its messages and the discussion what was said.
- **Nothing is written behind an unlink.** The two transactions that add a row — the sweep
  recording what it read, a send being claimed — first hold the account's row, then the connector's
  (`connectors/lia_mailbox_anchor.hold_connection`): the order the unlink and the account's
  deletion take them, so neither waits for the other in a circle. A mailbox disconnected meanwhile
  is written nothing, and a disconnection waits for the rows being written, then removes them with
  the rest.
- **Deleting the account** purges both tables with the account's other rows, after the connector.
- **The account's export** carries both tables, without the server's own fencing of a turn.
- **Switching the capability off** stops the sweep and the sends and removes nothing (ADR-280).

## Settings

`apps/api/src/core/config/lia_mailbox.py` holds every setting with its bounds, and the two
environment templates state each default: `LIA_MAILBOX_ENABLED` (the deployment's ceiling, off by
default), `LIA_MAILBOX_SWEEP_INTERVAL_SECONDS`, `LIA_MAILBOX_RUN_TIMEOUT_SECONDS`,
`LIA_MAILBOX_TURNS_PER_HOUR`, `LIA_MAILBOX_SENT_PER_DAY`, `LIA_MAILBOX_MESSAGES_PER_SWEEP`,
`LIA_MAILBOX_HISTORY_PAGES_MAX` and `LIA_MAILBOX_NEW_MAILBOX_MAX_MESSAGES`. The operator's switch
is the platform capability `lia_mailbox`.

How long a question waits for its answer is no setting of the mailbox: it is the engine's,
`HITL_PENDING_DATA_TTL_SECONDS`, shared with the chat's cards. A waiting question holds its
discussion — unattended turns stand aside —, so lengthening it for e-mail lengthens that too.
The validity of an application act (`APPLICATION_COMMAND_TTL_SECONDS`) is lifted to it by e-mail,
never shortened, and only for what a reply can finish.

## Measures, alerts and logs

`apps/api/src/infrastructure/observability/metrics_lia_mailbox.py` states each counter and its
vocabulary: the sweep's ticks and the mailboxes it served, the arrivals by verdict and reason, the
e-mails closed by status and reason, the delay from an arrival to LIA's reply, the sends by kind
and result. They are drawn on the dashboard « 13 - Proactive & Heartbeat », row « LIA's own
mailbox ». A tick's duration is the scheduler's own measure, by job name.

Two alerts, one runbook ([LiaMailbox.md](../runbooks/alerts/LiaMailbox.md)): a sweep that no longer
runs, and an e-mail naming its owner's address whose block, or a stamp in it, could not be read —
the sign that the provider writes its verdict another way than measured. Each has its evidence recipe for the diagnosis
(`apps/api/src/domains/diagnostics/evidence_recipes.py`): the censuses of ticks, of mailboxes served
and of arrivals by verdict, read before any log line.

No address, no subject and no word of an e-mail is logged above debug level: a line carries an
account's id, a code, a count.

## Turning it on

1. Set `LIA_MAILBOX_ENABLED=true` in the deployment's environment and restart the API: the job is
   registered and the card appears. The image must hold the Markdown renderer the answers go
   through (a dependency of the manifest): rebuild it when it predates this feature.
2. The person creates a Gmail account for LIA and connects it from the card, choosing THAT account
   in Google's window, never their own.
3. One instance per mailbox: disconnect it on an instance before connecting it on another.

## Tests

- Pure: `tests/unit/domains/lia_mailbox/` (the proof of authorship as a table of cases, the words,
  the files, the footer), `tests/unit/domains/shared/test_lia_own_mail.py`,
  `tests/unit/domains/shared/test_connector_unlink.py`.
- PostgreSQL, the real Gmail client on an in-memory mailbox (`tests/helpers/gmail_mailbox.py`):
  `tests/integration/domains/lia_mailbox/`, `tests/integration/infrastructure/test_lia_mailbox_sweep.py`,
  `tests/integration/infrastructure/test_lia_mailbox_answers.py`,
  `tests/integration/test_lia_mailbox_connection.py`,
  `tests/integration/test_lia_mailbox_disconnection.py`, and the sweep against an unlink as two
  connections in `tests/integration/domains/connectors/test_lia_mailbox_anchor.py`.
- The alerts: `infrastructure/observability/prometheus/tests/alerts_core_test.yml`, and
  `tests/unit/infrastructure/observability/test_lia_mailbox_alerts.py` for the window.
- The wait a question's e-mail states: `tests/unit/infrastructure/scheduler/test_mailbox_question_wait.py`
  holds every store of pending questions to the one setting the e-mail reads, and the e-mail to
  the end of the act it asks. How long an act holds:
  `tests/unit/domains/agents/application/test_action_preparation.py`.

# ADR-427: LIA has a mailbox of its own, a private line with one person

**Status:** Accepted, 2026-12-24. Owner request (2026-12-23): a mailbox of LIA's own, kept for its
exchanges with the person and nothing else — a Gmail account the person creates by hand and
connects once, which LIA reads on its own to answer, and writes from. Two rules, in his words: « LIA
ne répond que aux emails provenant de l'utilisateur et supprime tous les autres », and « LIA
n'envoie des emails qu'à l'adresse email de l'utilisateur », to no other (« AUCUNE autre », his
capitals). Three decisions the same day: the only
authorised address is the account's verified one; an e-mail a tool sends in the middle of a turn
says « the turn's consumption when this e-mail was sent »; an act that needs a confirmation is asked
by e-mail and answered in that thread.

Applies [ADR-263](ADR-263-Execution-Authority-Chain-And-Effect-Register.md) (an effect is claimed
before it happens and closed from an explicit result),
[ADR-304](ADR-304-No-Transaction-Across-A-Network-Call.md) (nothing is held across a provider call),
[ADR-280](ADR-280-Complete-Capability-Control.md) (a switch removes the capability, never the
record), [ADR-406](ADR-406-Each-Event-Has-Its-Channels-And-A-Banner-Keeps-The-Unread.md) (one
registry and one door for a notification's channels),
[ADR-314](ADR-314-An-E-Mail-To-Oneself-Needs-No-Confirmation.md) (an e-mail to oneself),
[ADR-378](ADR-378-Permanent-Main-And-Isolated-Discussion-Runtimes.md) (a dead holder is freed on
the server's word, never on age), [ADR-379](ADR-379-A-Listed-Mail-Says-Whether-It-Was-Answered.md)
(every mail lister declares itself), [ADR-119](ADR-119-Alerting-Reactivation-Minimal-Core.md) (an
alerted series exists from boot) and
[ADR-317](ADR-317-A-Log-Line-Carries-Facts-Never-The-Words.md) (a log line carries facts).

Technical document: [LIA_MAILBOX.md](../technical/LIA_MAILBOX.md). Design:
[2026-12-23-lia-mailbox-design.md](../superpowers/specs/2026-12-23-lia-mailbox-design.md), with the
measurements on a real mailbox it rests on.

## Context

LIA already reads the person's mailbox for them and can write from it. What it lacked was a line of
its own: a place the person writes to as they would in the discussion, with nothing to install, and
an address LIA writes from that is not the person's.

A mailbox is the most hostile surface LIA has: anybody can write to it, a sender's name is a header
anybody sets, and whatever LIA reads there would run as the person's own turn, with their
connectors and their confirmations. And LIA empties what it does not answer: connected to the wrong
account, the same rule would empty somebody's real inbox. Every decision below is one of those two
risks closed where it enters, not checked afterwards.

## Decision

**1. A connector that is none of the person's services.** The mailbox is a Google connector type of
its own (`ConnectorType.GOOGLE_LIA_MAILBOX`), alone on a grant of its own, outside the grouped
consent and outside every functional category. Its type and its scopes never enter a turn's active
connectors or scopes: they would read as the person's Gmail being granted. A deployment flag and a
platform capability switch it (`lia_mailbox/capability.mailbox_offered`, read at every act).

**2. A connection is judged before anything is stored.**
`connectors/lia_mailbox_connection.judge_connection` refuses an account whose address is not
verified, the person's own Google account or a mailbox they already use, an address their own Gmail
treats as an alias of theirs, a mailbox that carries another instance's label, scopes that do not
cover the mailbox, and a reconnection that names another account than the one connected. A mailbox
that already holds mail asks for an
explicit confirmation. The sweep starts at the mailbox's history position AT ACTIVATION: nothing
that was there before is ever read, judged or moved.

**3. Whose message it is, is read where only the provider writes.** A message is the person's when
it has one `From` naming one address, the account's verified one, AND the block the provider writes
above the message at reception proves that sender's domain (`lia_mailbox/authorship.judge_author`).
The block is read by position, in the order measured on a real mailbox; a verdict a sender planted
lower in the message is never reached. Anything else fails closed: it is recorded with a reason and
no sender, never read by a model, and moved to the mailbox's trash. Two addresses are one mailbox
only when no reading could tell them apart (`infrastructure/email/mailbox_identity.same_mailbox`):
case is folded on ASCII letters alone and a domain is compared in its ASCII form, because a wide
folding takes the mailbox next door for this one.

**4. A swept mailbox and a ledger with no content.** A leader-only job sweeps every connected
mailbox (`infrastructure/scheduler/lia_mailbox_sweep.py`); two tables record what arrived and what
LIA sent, neither holding a word of an e-mail. A message is CLAIMED before any effect, under an
owner token and the worker's boot, and settled from an explicit result; a claim whose worker died
is closed `interrupted` and said to the person, because a turn whose outcome is unknown is never run
again. One e-mail per account is answered per pass; the two ceilings (turns per hour, e-mails per
day) are counted in the database, the daily one under a lock.

**5. The e-mail runs as the person's own turn, once.** The words are the subject and the body, a
reply is read under the words of LIA's e-mail it answers, a forward is quoted as someone else's
words. A question (a confirmation) leaves by e-mail, alone, and its answer is the reply that names
that e-mail's `Message-ID` while the discussion still waits for it, read before anything runs. It
waits as long as the engine keeps any pending question, an application act asked there holds at
least as long, and its e-mail states the shorter of the two when the act ends first
(`scheduler/mailbox_turn_run.answer_wait_seconds`;
[ADR-339](ADR-339-Application-Commands-With-Current-Authority-And-Secure-Continuations.md),
amendment 2026-12-25). The answer leaves as the words every surface that draws no card reads
(`agents/display/answer_text.answer_markdown`).

**6. One door out, and it takes no recipient.** `lia_mailbox/sending.send_to_owner` is given an
account and reads its verified address at every send; nothing accepts another, the mailbox's client
offers one sender (`send_owner_mail`) and every sender it inherits refuses, held by a structural
test. A send is claimed before it leaves and never sent twice: an answer that was lost is `unknown`.

**7. A cost that is exact, or absent.** An e-mail a model run produced ends with that run's tokens
and cost, read from the row the chat bubble reads; no figure, no footer. Four sentences say which
figure it is (`lia_mailbox/usage_footer.UsageSentence`): an answer's turn, a turn still running
when the e-mail left, a message, a message whose accounting was not closed.

**8. A fourth notification channel, off by default.** « E-mail » joins push, toast and banner with
a default per channel, and is offered only while the mailbox is active and the capability on; every
delivery chain reaches it through one door (`infrastructure/proactive/notification_email.py`), and
an e-mail that left is a durable delivery.

**9. LIA never reads back what it exchanged by e-mail.** Its e-mails land in the person's mailbox,
which LIA also reads. `domains/shared/lia_own_mail.py` sets that traffic aside for every lister that
a model reads on its own, in both directions: what LIA sent, and what the person wrote to LIA's
mailbox alone. The door only ever REMOVES: the sender is a header nothing in the person's mailbox
proves, so a forged one can only hide the forger's own e-mail, where a label « from LIA » would vouch
for it. Each lister declares what it does (`connectors/mail_listers.py`, `own_mail`), and what
is set aside takes nobody's place (amendment 2026-12-25).

**10. What leaves with the mailbox leaves with it.** Disconnecting removes the rows of both tables
in the transaction that unlinks the connector, and then the label naming this instance, once that
transaction is committed. `connectors` cannot import the domain that imports it: the part is offered
through a port (`domains/shared/connector_unlink.py`) installed at startup. Nothing is written
behind an unlink: the sweep that records and a send that is claimed first hold the account's row,
then the connector's (`connectors/lia_mailbox_anchor.hold_connection`), the order the unlink and the
account's deletion take them — a mailbox gone since it was read is written nothing, and its removal
waits for the rows being written.

**11. It is measured, and two silences alert.** Counters by outcome and reason, the delay from an
arrival to LIA's reply, sends by kind and result (`observability/metrics_lia_mailbox.py`); a sweep
that stalls and an e-mail whose block could not be read each alert
([LiaMailbox.md](../runbooks/alerts/LiaMailbox.md)). The window of the first is held to the slowest
sweep the setting accepts by a test.

## Consequences

- The feature is broad by nature: every module that reads the person's mailbox learns which
  address is LIA's, and every delivery chain learns a fourth channel. Each is declared in a registry
  a guard holds complete, so the next lister or the next chain cannot forget it.
- What the proof authenticates is the sender's DOMAIN (DMARC). That the exact address is the
  person's is their mail provider's doing; a personal domain on a careless host does not give it.
  Confirmations bound to their thread are the second line.
- The provider's block is read strictly, on the shape measured: a legitimate variant never seen is
  refused, visibly (`no_google_block`, `unknown_block_header`, `unreadable_stamp`, and their
  alert), and its fix is a code change backed by a message read on a real mailbox. Two were met on
  the first real day (2026-12-24), a stamp holding any quote being then unread: the provider
  writes between quotes the first characters of a DKIM signature that hold a « / » (one signature
  in eight) and an envelope sender whose local part holds a « = » (a bounce address, a forwarder's
  rewriting). Those two values are now read — each a whole word holding no blank, « ; »,
  parenthesis or quote — and every other quote still leaves the stamp unread. A rule that refuses
  is played on the SHAPE of real messages before it ships: on 300 messages of a real mailbox the
  block, both stamps and the sender line now read 300 times, and nobody a person wrote is refused.
- « Deletes all others » is the mailbox's trash, which the provider empties on its own schedule:
  deleting for good needs the full-mailbox scope, which LIA does not request.
- A label that cannot be removed at disconnection (an expired token cannot be renewed once its
  connector is gone) refuses the next instance, which is told how to remove it by hand.
- A slow sweep is refused by the setting itself: the interval's ceiling is the alert's.
- A question asked by e-mail waits no longer than one asked in the chat
  (`HITL_PENDING_DATA_TTL_SECONDS`). A waiting question holds its discussion — another e-mail is
  told one is waiting, an unattended turn stands aside —, so this channel, asynchronous as it is,
  is given no longer wait of its own. The e-mail says how long; a reply that comes after it is an
  ordinary message, read under the question, and nothing it would have confirmed is done. What
  keeps the channel asynchronous is that such a reply is never lost: LIA's e-mail says first that
  the question had stopped waiting, then the turn's own words — played on the real mailbox
  (2026-12-24), a « yes » that came too late executed nothing and the turn asked again with a
  fresh card. Raising the setting lengthens the wait on every surface at once; a test holds every
  store of pending questions to that one setting, so the e-mail cannot state a wait nobody keeps.
- Measured through the real connector on 2026-12-24, the code holding either way: the provider gives
  a sent message a `Message-ID` of its own (the row keeps the one read back after the send, which a
  reply names), keeps the `Auto-Submitted` its caller supplies, and rebuilds the text body from the
  HTML one for whoever receives it (the cost line is in both; what LIA quotes back is read from its
  own copy). Asked for the inbox, its history also lists what the mailbox SENT in one of its
  threads, labelled `SENT` alone: only what a record says is in the inbox is an arrival
  (`gmail_history.HistoryRead.added_message_ids`). A verdict planted in a message sent through the
  provider's own API does not even leave: the header is dropped at submission, and the message
  arrives with the provider's verdict alone. Where one planted by another sending system lands
  was measured on other senders' mail at the design: under the block, where it is never read.

## Rejected

- **A channel like Telegram.** Its handler is written against Telegram and its gateway has no typed
  outcome and no bound of its own; generalising a working channel first, to reach what the
  out-of-turn engine already gives.
- **The person's own mailbox sending under LIA's address.** Every message would leave from and stay
  in the person's mailbox, the opposite of the request, and a reply would be addressed back to the
  person (measured).
- **Naming LIA's e-mails « from LIA » in the chat's mail tool.** On a header nothing proves, LIA
  would vouch for a phishing e-mail; setting it aside cannot.
- **A timestamp gauge for the stalled sweep.** An unlabelled gauge exists at zero wherever its
  module is imported, and the send door is imported on every instance: counters exported at zero by
  the job's own module say « nothing since boot » only where the mailbox is shipped.
- **Removing the instance label before the unlink.** An unlink that then fails would leave a
  connected mailbox without its witness, and a second instance free to answer beside the first.
- **Redis counters for the two ceilings.** The ledger already holds every row to count: exact, and
  no key family to declare.
- **Holding the connector alone, or before the account.** The rows written name the account by a
  foreign key, so the account would be reached second, behind an unlink that holds it and waits for
  the connector: PostgreSQL then aborts one of the two, and the one it chose was the person's
  disconnection (reproduced with two connections).

## Amendment 2026-12-25 — what is set aside takes nobody's place

Decision 9 removed LIA's traffic from each page a lister had asked for, and nothing replaced what it
removed. « My last 3 e-mails » answered one: two of the mailbox's three latest were LIA's own, and
the answer added that there was no other. The rule was right, its place was not, in every module that
filtered a page it had listed: the chat, the briefing, the heartbeat and the push that wakes it, a
person's exchanges by name and by address, a contact's card and history, the radio. The writing style
alone read on past them, with a loop of its own.

1. **A reader asks for a number, and one door reads until it holds it**
   ([`readable_mail.py`](../../apps/api/src/domains/connectors/readable_mail.py)):
   `search_readable_mail` for a search, `search_mailbox_drafts` for the drafts the person keeps
   (LIA has none there, but a page can come back thin all the same: point 2),
   `latest_readable_mail` for messages somebody else named (a Gmail history, a push). The rule
   (`is_lia_traffic`) is unchanged and read on each message. Nothing in the door names a provider:
   what a listing costs is read from the client's contract (`SEARCH_HITS_ARE_WHOLE`). Where each
   hit is a whole read (Gmail, iCloud) the first page is the number asked; where a listing is one
   request whatever its size (Microsoft Graph) it is asked full, and the messages handed alone are
   read whole.
2. **The end of a search is a page that names no next one.** An empty page is not: Microsoft
   [documents](https://learn.microsoft.com/en-us/graph/paging) pages that hold nothing and still
   name a next one. What Graph checks on its own page (dates, read state, star:
   [ADR-287](ADR-287-Email-Content-First-Detail-Levels-Digests-And-Neutral-Message.md)) is read past
   the same way, drafts included: « my last 3 drafts to Paul from before October » answered one on
   Outlook, and their deletion trashed one and said that none remained.
3. **A reading is bounded by what it costs, and says where it stopped**: `MAIL_SEARCH_PAGES_MAX`
   pages everywhere, and `MAIL_PASSED_OVER_MAX` messages passed over where each is a whole read. On
   Outlook a page is one request whatever it holds: bounded by messages there too, « Paul's e-mails
   from before October » found none once Paul had written fifty times since. Short of the number,
   the chat tools publish `search_truncated` and a token that continues, and their message says it
   in words: the model that answers a pipeline turn reads the message, never the manifest that
   explains the fields.
4. **A later reading goes on from what was read, never from a count of places.** The mailbox moves
   between two readings, by the assistant's own acts first (« archive these, then the next ones »):
   from a count, as many messages as were archived were never shown, and nothing said so.
   - *A page read to its end* hands its provider's token, which says where that page ended. Gmail's
     names a message. The iCloud client's is the id of the last message listed, and the next page is
     what lies below it: a UID never changes in its folder and only grows
     ([`apple_listing.py`](../../apps/api/src/domains/connectors/clients/apple_listing.py)). The
     Outlook client's is an instant: a folder is listed by date, and the next page is the same
     request bounded there. A page ends between two seconds, never inside one, which is why it is
     asked for one message more than wanted
     ([`outlook_listing.py`](../../apps/api/src/domains/connectors/clients/outlook_listing.py)).
   - *Where a reading stops inside a page*, its token holds that page's own token and the short names
     (a hash) of its messages done with.
   - *Where Microsoft Graph can only count places* — a word search, which it orders itself and takes
     [with no filter](https://learn.microsoft.com/en-us/graph/search-query-parameter), and a second
     that holds more messages than a page — the page says so (`page_token_counts_places`). That token
     is followed at once within a reading and never handed to a later one, which reads the last page
     again first, and the page before it when a count led to the last: what moved up is found there.

   A mark a model did not copy whole is refused before anything is asked, as is any token the iCloud
   and Outlook clients did not write: IMAP took one it could not read for page one. The person's own
   mail screen turns its pages through the same door (`search_shown_mail`), LIA's e-mails shown with
   the others.
5. **A message listed and not read keeps its place** and is counted, as before: replacing it would
   ask more of a mailbox that is refusing its reads. On a page read again it is said again, and
   takes no second place.
6. **LIA's words answer for nobody.** Copied on a mail to a friend, LIA answers the person in the same
   conversation, and « a reply was received » was told of the friend still awaited. The reply-state
   door ([ADR-379](ADR-379-A-Listed-Mail-Says-Whether-It-Was-Answered.md)) leaves LIA's traffic out
   before it decides: a caller hands it LIA's address, read once for everything one trigger does, or
   says it keeps « answered » alone.
7. **A message says the person sent it wherever it is read.** The rule needs it for what they wrote
   to LIA's mailbox alone, and Graph writes no such word: a reading of every folder (`in:anywhere`,
   the usual search for « the mails about Rome ») listed the person's own request to LIA as an
   answer. The Outlook client reads it from the folder each message sits in, the Sent folder's id
   asked beside the excluded folder's, each once per client however many pages are read.
8. **Held as a family.** The registry says why a lister pages the mailbox itself (`own_pages`: a
   proactive discussion's source and the inbox analysis, which drain their pages); the guard refuses
   one that filters a page of its own, lists the drafts a request names without this door, or hands
   a client the token of an earlier page itself; and every other one is run through its own entry
   point, on the three clients, over a mailbox where LIA wrote last.

**What it costs.** Where LIA never wrote, a search is one listing, exactly as before. Past LIA's
e-mails, the next page is sized on what was passed over so far, so a long run of them is read in few
requests; at the bound, reading past them has cost about half of what Gmail serves one person in a
minute ([GOOGLE_API.md](../technical/GOOGLE_API.md), § 2.1). Graph answers a full page of heads where
it answered the number asked, in the same single request, and is asked for ten of them at most when
the messages wanted lie deep; a search of every Outlook folder asks one light read more, the Sent
folder's id. Telling where a mail stands calls no provider more: the mail screen and a contact's
history read LIA's address, one short query. Going on to the next page is one listing on every
provider, as before, one head more on Outlook; a second that holds more messages than the page
costs one request more. A word search on Outlook costs one request, then two, then three at every
later reading, each a page of heads: in the chat, and in the mail screen's « more ».

**Proof.** Replayed on a real Gmail mailbox through the chat's own tool, read only (2026-12-25).
Before, the page filter answered one e-mail for three asked and one for five. After, three for three,
five for five and ten for ten, in the inbox (four of LIA's read past) and in every folder (nine read
past, four pages, 0.7 s); one, then two, then five continued from the token are the eight asked at
once, and a token copied short is refused by name. That mailbox held no draft of its own to list.
Outlook and iCloud are proven on their own clients over a transport that pages as theirs does, not on
a real mailbox: there, a folder and a word search emptied page after page as they are read are
handed whole and once, by three, ten and twenty-five, as are messages that share one second.
A hundred and one rules of this change were broken in memory in turn, and a test caught each.

**What it does not settle.** In a word search on Outlook, the last two pages handed may leave at
once and hide nothing. Past them, what several earlier readings handed and leaves together can
still hide some, and what arrives while one is deep in the results may have a few told twice. Gmail's
token was measured on a real mailbox for its messages (the list one message shorter, the next page
starts where it did), not for its drafts.

**Rejected.** *Excluding LIA's address in the provider's query*: a provider matches a piece of an
address, so a correspondent whose address contains LIA's would vanish (ADR-276), and a mail sent to
LIA and to somebody else must stay. *Asking a few more messages than wanted*: a margin is a guess,
wrong the day LIA writes more. *A page loop in each lister*: nine loops to keep in step, which is how
eight of nine came to share the defect. *A word search read again from its first page*: nothing would
ever be hidden, but each reading would cost one request more than the one before it, and its token
would name every message handed so far, for a model to copy whole.

## Amendment 2026-12-26 — a search of received mail says whose

The door reads a reading's side too. `search_readable_mail(received_by=identity)` passes over what that
person wrote without receiving it (sent to others alone, a draft), by the one authorship predicate
(`core/mail_authorship.owner_received`), counts it apart (`unreceived_set_aside`, logged, never
published as LIA's), and reads on to the number asked exactly as past LIA's own. A note the person sent
themselves is received and stays: of their received mail, only what was exchanged with LIA's mailbox is
ever set aside (owner's rule, 2026-12-26). An identity that names no address cannot tell a note to
oneself from mail sent to others, Gmail labelling both `SENT`: nothing is set aside then. The chat's
mail tool asks it for a search of received mail
([ADR-287](ADR-287-Email-Content-First-Detail-Levels-Digests-And-Neutral-Message.md), amendment of the
same day); no other reader asks yet.

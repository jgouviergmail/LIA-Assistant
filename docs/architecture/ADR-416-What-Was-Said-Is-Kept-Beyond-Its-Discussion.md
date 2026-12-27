# ADR-416: What was said is kept beyond its discussion

**Status:** Accepted, 2026-12-10. Owner guideline of 2026-12-10 on LIA's four memories, and
its decisions of the same day:
- the third memory is the exchanges: « everything that was said in the discussions, by the
  person and by LIA », dated, « we keep everything but it is of low quality », erased
  « simply on a criterion of time »;
- what comes back from it is « what was said », never a fact: either of them may have been
  wrong;
- its lifetime is the person's own count of days (90 by default), set on the memory
  settings page;
- « no distinction between deleting and resetting »: the history survives both;
- it is on by default for every account.

Amends [ADR-042](ADR-042-Conversation-Lifecycle-Management.md) and
[ADR-378](ADR-378-Permanent-Main-And-Isolated-Discussion-Runtimes.md) (a reset or a delete
no longer removes what was said from LIA's records) and the doctrine of
[PROVENANCE_AND_CAPABILITIES.md](../technical/PROVENANCE_AND_CAPABILITIES.md) (no content
of a retired discussion survived elsewhere). Completes
[ADR-415](ADR-415-A-Fact-Lasts-Or-Passes-And-Directives-Are-Always-Read.md), which settled
the facts and the directives. Reference:
[EXCHANGE_HISTORY.md](../technical/EXCHANGE_HISTORY.md).

## Context

Until this decision, what was said lived in one place: the archive of a discussion
(`conversation_messages`). A reset or a delete removes those rows in one SQL transition
(ADR-378), and nothing else held the words: once a discussion was reset, LIA had no record
that the exchange ever took place, apart from the facts the extraction had drawn from it.

Measured on the development base on 2026-12-10 (read-only, counts and sizes):

- 3 390 archived rows, 1 055 214 characters. Of the visible rows LIA wrote, the great
  majority are incident reports addressed to the administrators, not something said in a
  discussion.
- Of the 23 answers LIA gave in a turn over the last 90 days, 19 are HTML documents (the
  answer's display mode). The archive keeps each as the card it was drawn as; its words are
  what a memory needs.
- Turning a card into its words costs 1.4 ms at the median, 14 ms at the ninth decile and
  108 ms for the largest (68 KB): work to keep off the event loop every open stream shares.
- An archived message's words never change afterwards: only its metadata and its speech
  synthesis columns are updated.

The production base was not read for this decision.

## Decision

1. **The exchange history is a copy, never a link.** `exchange_history` holds one row per
   archived message, as words, with its author, the instant it was said and the turn it
   belongs to. `message_id` and `conversation_id` name where it was said and carry NO
   foreign key: retiring a discussion cannot touch a row, by construction rather than by a
   rule each retirement would have to remember. Only three things remove a row: its age, its
   owner's request, the deletion of the account.
2. **One door writes it, in the archive's own transaction.** Every archived message goes
   through `ConversationService.archive_message`; that door calls `record_exchange`
   (`conversations/exchange_history.py`) right after the row is created, so the exchange is
   kept or not with its message — a rolled-back archive keeps nothing, and no job has to
   catch up with a reset that came first.
   - The write sits behind a SAVEPOINT. Whatever fails there is said in a log line carrying
     facts alone (the message's identifier, the author, the database's code) and leaves the
     archive whole: the weak memory never costs the archive its message.
   - One statement decides and writes (`INSERT … SELECT … ON CONFLICT DO NOTHING`): the
     owner and the account's switch are read where the row is written, and a message is kept
     once.
3. **« Everything that was said » is decided on what the archive DECLARES of a row, never on
   its words** (`exchange_of`). Kept: a visible row whose role is the person's or LIA's.
   Left out: a hidden row (the brief of an out-of-turn run), a row of any other role, a row
   with no word, and a notice of the instance's administration.
4. **Whoever archives a notice of the administration says so.** An incident report or a
   contract that moved is the instance speaking to its operator, not something said in the
   person's discussion. The notification dispatcher knows the event each notification
   speaks for and declares it at the archive's door (`administration_notice`, read from
   `notification_events.is_administration_notice`). The history reads no notification
   registry: a name excludes nothing.
5. **The author is who said it, the words are words.** The author is `person` or `lia`,
   from the archive's role. The person's words are kept as typed. An answer is kept as
   Markdown: an HTML document goes through the one reader of an answer
   (`core/html_markdown`, ADR-291), off the event loop. The row also keeps the archive's
   own name for it (`kind`: a notification, a reminder), whether it is a routine's
   instruction replayed by the scheduler (`automated`), and its turn (`run_id`, whole or
   absent: a cut identifier would join the wrong turn).
6. **Age alone erases, by each account's own count of days.**
   `users.exchange_history_retention_days` (90 by default, held between 1 and 36 500 by a
   CHECK) is the person's setting. The nightly memory job runs one statement over every
   account (`purge_aged_exchanges`), a day counted as 24 elapsed hours on absolute instants
   (ADR-318). The weak memory has no trail: an exchange erased is gone.
7. **The person switches it, sets its count and empties it.**
   `users.exchange_history_enabled` is on by default. Switched off, nothing new enters and
   what is held ages out: a switch removes the capability, never the record (ADR-280).
   `GET` and `PATCH /exchange-history/settings` publish the switch, the count with its
   bounds (ADR-184) and the EXACT number of exchanges held (ADR-185); `DELETE
   /exchange-history` empties it. Each answers the state after the act. Each memory keeps
   its own erasure: deleting every memory, or « Forget everything » on the learned
   habits, does not reach the history, and emptying the history reaches nothing else.
8. **It leaves with the account and is exported with it.** The account's deletion scrubs
   the `users` row without deleting it, so no cascade fires: the purge names the table. The
   account's export carries it whole, in the order it was said, each exchange opening on
   who said it.
9. **What the archive still held at the upgrade is adopted, once, by the same rule.** The
   migration adopts the person's words and LIA's answers that hold no `<` in one statement,
   then reads the answers that hold one through the same one reader, the newest first,
   within a budget of 20 seconds: the migrations run while the container starts. What the
   budget leaves stays in its discussion, counted in a log line.
10. **No instance switch, no capability of its own.** The history is on for every account
    (owner decision), and each person switches theirs. A deployment that wants it off for
    everyone has one function to gate (`record_exchange`).

## Consequences

- **A reset or a delete is no longer an erasure of what was said.** The three
  confirmations that retire a discussion say where the words stay, in six languages; so do
  the FAQ and the privacy policy, whose retention table gained the history's row
  (version 1.4). The memory screen is where a person shortens the count or empties the
  history.
- **The history holds no fact.** Nothing in it was checked: a reader presents it as what
  was said, with its author and its date, never as something LIA knows.
- **This lot writes, governs and exports the history; it does not read it into a turn.**
  The search and the recall of exchanges, and their list on the memory screen, come with
  the next lots of the same programme.
- **Each archived message costs one more statement** inside the transaction that archives
  it, behind a savepoint. No provider is called anywhere in this lot.
- **An account that switches its history off still holds what it kept**, until its count
  of days or until it empties it. The screen says so on the switch.
- **A shorter count acts that night**, for good: the field announces it while it is typed.
- **The adoption is bounded, not exhaustive.** On a base whose answers need more than 20
  seconds of reading, the oldest answers of the window are not in the history; they remain
  in their discussion until it is reset or deleted. Measured on the development base: 157
  exchanges adopted for 8 accounts, 21 of them through the reader in 0.26 s, none left.
- **The administrators' table shows one more switch**, and the administrators' agenda says
  the third thing the nightly memory job does.
- **The demonstrator exposes the three routes**: a visitor's own history, on the screen it
  already shows.

### Rejected

- **A foreign key to the discussion or the message, with `SET NULL`.** Survival would then
  depend on every retirement path keeping to the rule; with no link there is nothing to
  keep to.
- **Keeping the archived rows of a retired discussion, flagged.** Every reader of the
  message table would have to filter them (`message_readers`), a reset would no longer be
  one transition (ADR-378), and the archive holds cards, costs and metadata a memory has no
  use for.
- **Copying out of band, by a job.** A reset between the archive and the job loses the
  exchange: the very case the history exists for.
- **Reading the notification registry inside the history, by the row's name.** It adds a
  runtime cycle between two domains, and makes a name decide; the archiver knows the event
  and declares it.
- **Adopting HTML answers by stripping tags in SQL.** A second way of turning an answer
  into words, where ADR-291 has one.
- **Reading every answer at the upgrade, with no budget.** The migrations run inside the
  container's start budget.
- **A nightly pass that adopts whatever the history lacks.** It would bring back what the
  person emptied and write what was said while their history was off.
- **A trail for erased exchanges**, as the faded facts have one. A fact is restored because
  it was judged; an exchange is kept « but of low quality » and erased on time alone.

## Proofs

- `apps/api/tests/unit/domains/conversations/test_exchange_history.py` — what an archived
  row is read as: who said it, what is left out, the kind as a bounded label, a turn whole
  or absent, the person's words as typed and a card as its words.
- `apps/api/tests/integration/domains/conversations/test_exchange_history_db.py` — on
  PostgreSQL, through the archive's door: both sides of a turn kept with author, instant
  and turn; a card kept as words while the archive keeps the card; what is no exchange
  never enters; a switched-off account keeps nothing new; a message kept once; a failed
  write leaves the archived message whole; a rolled-back archive keeps nothing; the history
  surviving a reset then a delete through the lifecycle; each account's own count an hour
  either side; a day as 24 elapsed hours in a zone the evening its clocks changed; the
  erasure, the state, the CHECK.
- `apps/api/tests/integration/domains/conversations/test_exchange_history_routes.py` —
  through the real routes: the state with its bounds and exact total, the switch and the
  count written alone or together, nine refused changes that write nothing, the erasure of
  the person's history and no one else's.
- `apps/api/tests/integration/test_exchange_history_migration.py` — the table, its
  comments, indexes and CHECKs, the account's two columns; the adoption by each rule of the
  door, a card adopted as its words; the reading bounded and newest first; an answer the
  reader cannot read never costs the upgrade; the downgrade leaves the archive untouched.
- `apps/api/tests/unit/infrastructure/proactive/test_notification_administration_notice.py`
  — the real dispatcher: every event the registry files under its administration is
  declared at the archive, no other.
- `apps/api/tests/integration/domains/memories/test_forgetting_db.py` — the nightly job's
  exact report with its third step.
- `apps/api/tests/integration/test_account_deletion_gdpr.py` — the account's deletion
  purges its history and no one else's.
- `apps/api/tests/unit/domains/account_export/test_exchange_history_rendering.py` — the
  readable export: who said it and when, in the reader's language, in the order it was said.
- `apps/web/src/components/settings/__tests__/ExchangeHistorySettings.test.tsx`,
  `apps/web/src/hooks/__tests__/useExchangeHistory.test.tsx` — the screen: the switch, the
  count and its bounds, the exact total, the erasure that asks first, each failure said.
- On the running development instance, 2026-12-10, on the proof account alone and with no
  provider call: 33 checks through the real routes and the real lifecycle (kept, left out,
  switched off, reset, delete, bounds, emptying), everything put back. Read-only since the
  door was wired: 4 exchanges kept on real turns outlived the reset of their discussion,
  and the 6 incident reports archived meanwhile stayed out.
- The screen looked at on a phone and on a desktop, in light and in dark: the exact total
  written in the app's language, the grounds alternating at each level, no horizontal
  overflow.

## Amendment 2026-12-10 — the person reads what the history holds

Owner framing of the same day for the memory screen: four parts, from the strongest memory
to the weakest, the fourth being the exchanges — « the dated list with its author, the
search, the setting of its duration, "empty the history" », an exchange being « only dated,
with its author (the person or LIA) ». The first lot kept the history and stated its size;
this one lets its owner read it.

### Decision

1. **One reading door for the screen**, `conversations/exchange_listing.py`
   (`list_exchanges`, `read_exchange`). It lists the account's own history **whatever its
   switch says**: the switch stops what ENTERS the history, never what its owner may read
   of it. The two other readers do read the switch — the chat's search and a turn's recall
   (ADR-417) — because they bring words back into a conversation.
2. **One statement a page.** The ordering ends on the row's identifier and resumes by a
   keyset on `(written_at, id)`, carried by an opaque cursor (`ExchangeCursor`,
   `history_cursor.py`). A page says whether older exchanges follow and never a count it
   did not take: the settings already state the history's exact size (ADR-185).
3. **A search reads the words as the chat's search does** (`message_reads.containing`: case-
   and accent-insensitive, wildcards literal). Its bounds are published beside the count of
   days (`search_min_chars`, `search_max_chars` on `GET /exchange-history/settings`),
   because they are enforced (ADR-184); a term made of blanks is refused, since it would
   match every row.
4. **A long text is listed by a piece of itself** — its beginning, or what surrounds the
   words searched — at most `EXCHANGE_HISTORY_LIST_WORDS_MAX_CHARS`, and **the cut is said
   on each side** (`cut_before`, `cut_after`). One exchange is read whole by
   `GET /exchange-history/{exchange_id}`; another account's exchange and an unknown one
   answer alike.
5. **An exchange carries no act.** The screen shows who said it, when, and the words —
   a routine's replayed instruction named as one. Nothing edits, keeps or deletes ONE
   exchange: it is what was said, never a fact LIA holds, and it leaves by its age, with
   the whole history when its owner empties it, or with the account.
6. **The part is an index entry.** Folded, it states the exact size and the count of days;
   its list is read only once it is opened, by pages, and read again in place when the
   size changes. An empty history draws no list and no search: it has said it holds
   nothing.
7. **The words are shown as words.** What the history kept of an answer is Markdown: a
   piece reads a paragraph or a list item a line (a card's value joins the label above it,
   a list keeps its items — the shape read on a kept card and a kept list, not assumed), a
   link the cut fell inside is read as the words left of it, and the whole keeps its lines
   (`lib/search-excerpt.ts`: `plainTextPiece`,
   `plainTextLines`, both held linear by `flatteners-linear.test.ts`, ADR-326). The words
   searched are marked where they stand, on the original characters.

### Rejected

- **A total beside a search.** It would be a second statement for a figure nobody acts on;
  « older exchanges follow » is what the person needs to go on.
- **Deleting one exchange from the list.** The owner's rule is the age alone; a button a
  row would turn the weak memory into a record to curate.
- **Hiding the list of a history that is switched off.** What was kept before the switch is
  still the person's, and still ages out: they must be able to read it.
- **Rendering an answer's Markdown in the list.** A dated list of what was said is read as
  text; the answer as it was drawn belongs to its discussion.

### Proofs

- `apps/api/tests/integration/domains/conversations/test_exchange_listing_db.py` — on
  PostgreSQL: the list is the account's own, a switched-off account is still listed, pages
  at equal instants resume by the identifier, a search whatever the case and the accents
  with wildcards read as text, a cut said on each side, a window around the words found, one
  exchange read whole by its owner alone.
- `apps/api/tests/integration/domains/conversations/test_exchange_history_routes.py` —
  through the real routes: the list newest first, the next page where the cursor says, a
  search and its cut, the page size held to its published bounds, the search bounds the
  settings publish being the ones the list enforces, a damaged cursor refused in the
  person's language, one exchange whole, another account's and an unknown one alike.
- `apps/api/tests/unit/domains/conversations/test_search_cursor.py` — the list's position:
  it comes back as the keyset it was made from, no cursor is the newest page, a damaged one
  is refused and never guessed, another reader's position is refused both ways.
- `apps/web/src/hooks/__tests__/useExchangeList.test.tsx` — through the real read door, the
  transport alone faked: pages continued by the API's cursor, a search never shown the rows
  of the search before, a search that failed said with nothing of the one before, a re-read
  in place that starts over from its first page, a late page dropped, an answer the schema
  refuses held as a failed read.
- `apps/web/src/components/settings/__tests__/ExchangeList.test.tsx`,
  `ExchangeHistorySettings.test.tsx` — the rows and their controls; the part folded reading
  no list; the search from the length the API accepts.
- `apps/web/e2e/smoke/settings-memory-parts.spec.ts` — in a real browser, on a phone and on
  a desktop: no list asked while the part is folded, the rows, a text read whole by
  keyboard, older pages, the search marked, the keyboard kept when the last page takes its
  control away.
- The screen looked at on the running development instance, 2026-12-10, on the proof
  account alone and with no provider call (invented rows written and removed by
  identifier): a phone and a desktop, in light and in dark, no horizontal overflow, no
  console error.

## Amendment 2026-12-10 (b) — the journal steps back from what was said

Owner guideline of the same day: the journal of LIA (the fourth memory) is fed by the
three others; its consolidation is where LIA steps back from them. Until this amendment
it read the ARCHIVED messages of the active discussions — what a reset or a deletion had
taken away was gone from it too — and only for the three accounts that had found an
option labelled « higher cost », under a ceiling of messages that said nothing of the
slot's window.

Measured on the development base (read-only, counts and token sizes, no content read):
the busiest account said 23 exchanges in a week, plus 4 replayed by routines, which make
about 2 800 tokens once each text is bounded — about 120 tokens an exchange. The
consolidation slot's window is counted in hundreds of thousands.

### Decision

1. **A third reader, one door.** `conversations/exchange_period.py` reads a PERIOD of the
   account's history as one block: `read_period` answers the exchanges said since an
   instant in the order they were said — the newest kept when a bound cuts, their exact
   number beside them, a long text by its beginning with the cut said — and
   `said_since` answers whether anything was said since an instant. Like the chat's search
   and a turn's recall, it reads the switch: a history switched off answers nothing.
   Since 2026-12-22 a reader that marks what it read by an instant names where its
   period ends (`until`, included, in the page and in both counts): what is said while
   the consolidation runs belongs to its next pass and to no other
   ([ADR-079](ADR-079-Stratified-Journal-Consciousness.md), amendment 2026-12-22).
2. **A routine's turn is no exchange of the person's.** The instruction a routine replays
   (`automated`) and the answer of its run (the same `run_id`) are left out of the block
   and counted apart, and they never buy a consolidation (ADR-343 amendment 2026-12-10,
   second part). A turn with no run named is the person's own: nothing joins it to a
   routine.
3. **The block holds what fits, newest first, and says what it holds.**
   `journals/conversation_sources.load_conversation_history` keeps the most recent
   exchanges whose rendered block fits `JOURNAL_CONSOLIDATION_HISTORY_WINDOW_FRACTION` of
   the slot's effective window (counted off the event loop), at most
   `JOURNAL_CONSOLIDATION_HISTORY_MAX_EXCHANGES` from one read, over
   `JOURNAL_CONSOLIDATION_HISTORY_MAX_DAYS`. The header states the shown, the total and the
   replayed counts, the excerpt bound and the person's zone; each line is dated through the
   one stamp of a stored row (ADR-381) and names its author, LIA's unprompted words with
   their kind. The prompt tells the model what it reads: what was SAID, by either side,
   never a fact.
4. **Reading the history is on by default.** `users.journal_consolidation_with_history`
   defaults to true and migration `c7e4a19d5b30` switched every existing account on: an
   account that had switched it off on purpose cannot be told from one that never opened
   the setting. The journal's settings keep the switch, and its line says that nothing is
   read while the exchange history itself is off. The former `…_MAX_MESSAGES` ceiling is
   gone with its reader.

### Rejected

- **Keeping the archive as the consolidation's source.** It is not what was said: a reset
  removes it, and a notice of the administration sits in it.
- **A ceiling of messages alone.** It bounds nothing a model reads; a share of the window
  does, and the count of messages stays as a bound on one read.
- **Restoring, at the downgrade, who had the switch off.** That was not kept; the
  downgrade restores the default alone, and says so.

### Proofs

- `apps/api/tests/integration/domains/conversations/test_exchange_period_db.py` — on
  PostgreSQL: the period in the order it was said, a routine's instruction (with or
  without its run) and its answer left out and counted, another account's routine never
  leaving a turn out, the newest kept with the exact size, a long text by its beginning,
  LIA's unprompted words with their kind, a history switched off read as nothing; and,
  since 2026-12-22, a period that ends at the instant its reader names — no exchange read
  twice nor lost between two reads, a routine run after that instant leaving no earlier
  turn out.
- `apps/api/tests/integration/domains/journals/test_multi_conversation_sources.py` — the
  block: dated in the person's zone, grouped by discussion, the newest that fit the share,
  the unavailable line when the read fails.
- `apps/api/tests/integration/test_journal_history_default_migration.py` — the revision's
  default and its update, and a downgrade that keeps who it switched on.
- Seventeen mutations of the period door, each red as aimed (one survivor first, a
  routine's instruction kept with no run named: a test added).

# ADR-417: What was said is found again, and a turn recalls it

**Status:** Accepted, 2026-12-10. Owner decisions of 2026-12-10 on the third of LIA's four
memories, the exchanges:
- « the search tool finds an exchange even after a reset »;
- « up to three earlier exchanges close to the message enter the turn, dated, presented as
  what was said »;
- « when the data comes back to the agent, tell it the author and the date, so that it
  knows who to attribute it to and which one is the latest »;
- no systematic block of the last exchanges; the chat's search field reads the history too;
- no model call is added to a turn for any of it.

Completes [ADR-416](ADR-416-What-Was-Said-Is-Kept-Beyond-Its-Discussion.md), which keeps
the exchanges and did not read them. Amends
[ADR-378](ADR-378-Permanent-Main-And-Isolated-Discussion-Runtimes.md), amendment of
2026-11-13: the one door that searches every discussion now also reads what a reset or a
delete removed from them, and the assistant's lookup narrows by a period and an author,
resumes, and reads around a passage. Reference:
[EXCHANGE_HISTORY.md](../technical/EXCHANGE_HISTORY.md).

## Context

ADR-416 keeps everything that was said, beyond a reset or a delete, and nothing read it:
the search field and the assistant's lookup still read the discussions alone, so an
exchange disappeared from both the day its discussion was reset, and a turn in a fresh
thread knew nothing of what had been said in the previous one.

Measured on the development base on 2026-12-10 (read-only, counts and sizes):

- 161 exchanges kept for 9 accounts. A turn is one row of the person and one row of LIA
  sharing a run identifier (24 turns out of 26).
- An answer given in a turn holds 5 597 characters on average; what a person wrote holds
  34 at the median, and none exceeds 500, the width a turn's vector reads.
- 104 of the rows are notifications LIA wrote outside any turn.

A turn already computes ONE vector for the person's message, to choose the memories and
the journal entries it reads. Nothing else is needed to find what was said before that
resembles it.

The production base was not read for this decision.

## Decision

### Finding what was said

1. **One statement reads everything that was said, each message once.** The door of the
   search (`conversations/discussion_search.py`) reads the union of what the chat still
   shows of the account's discussions and what the exchange history alone holds: a kept
   exchange is served once no live discussion shows its message. One statement, so a
   message that leaves its discussion between two reads is never served twice nor lost,
   and the ordering — newest first, ending on the message's identifier — is the same on
   both sides of a reset (ADR-185).
2. **The account's switch is read where its rows are read.** A history switched off is read
   by no search: the statement joins the switch, no caller checks it. A discussion that was
   reset still exists and names what it said before; a deleted one took its title with it.
3. **A search narrows by words, by who said it, by a period, and resumes where it
   stopped.** The words are optional: a period or an author alone lists what was said.
   `position_of` turns the last message served into the position a page resumes after;
   `read_around` reads what was said just before and after a message, in the discussion it
   was said in, and says whether more was said on either side — without a count.
4. **The assistant's lookup says who, when and where, and takes its passages back.** Every
   passage of `search_conversations_tool` carries, as before, who said it (the person or
   LIA), when, on the person's clock, and in which discussion — `main`, an annex's title,
   and now a discussion deleted since — with its words cut around the search. It gains a
   handle (`ref`), which is what the lookup takes back: `around` reads the exchanges around
   a passage, `older_than` the next page. A routine's instruction replayed by the scheduler
   is marked as such. Every bound is one constant read by the manifest and by the schema
   (ADR-310), every refusal is typed and says that nothing was read, and an account whose
   history is off is told so beside the result: « I did not look » is not « found
   nothing » (ADR-292).
5. **The search field reads the same door.** `GET /conversations/me/search` answers
   `in_discussion`: false when the chat no longer shows the message. The panel lists such a
   result with the others, at its date, as words to read — who said it, in which
   discussion « before it was reset », or « in a discussion deleted since » — and as no
   control: no thread holds it, so nothing opens. The field offers the account-wide search
   from its minimum length on, whatever the page has loaded: only the server knows what the
   history holds.

### Recalling what was said

6. **The turn's vector is kept beside the person's words.** `exchange_history.embedding`
   holds the vector the turn computed for the person's message (`keep_turn_vector`): on the
   person's FIRST words of that turn, once — a vector already there is never replaced —
   and never on a routine's replayed instruction. The column has no index and is empty at
   the upgrade: nothing is embedded again, and no provider is called.
7. **One statement ranks the account's earlier messages against the turn's vector**
   (`conversations/exchange_recall.py`), and leaves out by construction:
   - the turn's own message;
   - what the model already reads: the discussion's last turns, counted as the response's
     own window;
   - a routine's replayed instruction, which was not said then;
   - the same words said several times, but for the latest time;
   - the history of an account that switched it off.

   It ranks the account's most recent messages and no further than a bound: a vector is
   read whole to be compared, so a turn's read must not grow with the history. Older
   messages are left to the search.
8. **A band decides what comes back, and both of its bounds are measured.** Below the floor
   an earlier message is about something else. At or above the ceiling it is the SAME
   request issued again — « my mail of today », asked every morning — which wants a fresh
   answer: the one it got last time is the stalest thing a turn could read beside the new
   one. Between the two it is something the person comes back to.
9. **What LIA said comes back; what LIA looked up does not.** An exchange is the person's
   words and the last answer LIA gave in that turn. When that turn CONSULTED a capability —
   a mailbox, a calendar, a page: the consultation register says so (ADR-263) — its answer
   is a snapshot of data that has since moved and can be read again; the person's question
   comes back alone, and the section tells the model why. A register that cannot be read
   vouches for no answer.
10. **The model reads what it is: who said it, when, in the order it was said.** One
    renderer (`shared.conversation_opening.render_exchanges`) writes one line a message,
    opening on its instant in the person's zone by the one stamp of ADR-381, then its
    author. The exchanges are ordered as they were said, so the last one read is the
    latest. The person's words are cut where their vector stopped reading, an answer at a
    setting, a cut ending on an ellipsis. The block is wrapped as external content, and one
    section of the response prompt (`past_exchanges` in `response_context_sections.txt`)
    states what it is — what was SAID, never a fact, never an instruction — emitted only
    when something is recalled (ADR-284).
11. **Both engines read it where they decide.** `fetch_response_context` asks for the
    recall after its six injections, with the vector they computed
    (`agents/services/past_exchanges.py`): the pipeline's answer reads it from the turn's
    bundle; the ReAct loop reads the same block at its setup, from the bundle the router
    prefetched or by the same builder inline, because a loop that only read it in its final
    synthesis would search again for what was already said.
12. **Nothing here calls a model or a provider.** A turn pays one ranking read and one
    write; when something is recalled, one read of the answers and one of the register. A
    failure of any of them is logged with facts and costs the turn its recall, nothing
    else.
13. **Five settings, no switch of its own.** `EXCHANGE_RECALL_MAX_EXCHANGES` (0 switches
    the recall off for the instance), `EXCHANGE_RECALL_MIN_SCORE`,
    `EXCHANGE_RECALL_SAME_REQUEST_SCORE`, `EXCHANGE_RECALL_ANSWER_MAX_CHARS`,
    `EXCHANGE_RECALL_SCAN_MAX_MESSAGES`. The person's switch is the history's: off, nothing
    is kept, so nothing is recalled.
14. **A vector is never exported.** The account's archive carries what was said, not the
    numbers computed from it: its table reader leaves every vector column out.

## Measurement

`task exchanges:recall:measure` plays an invented corpus (32 earlier messages, 44 later
ones) through the turn's own embedder, on the proof account; four passes gave the same
figures. Similarity between a later message and an earlier one, by what the pair is:

| Pair | Count | Lowest | Median | Highest |
|---|---|---|---|---|
| The person comes back to it | 16 | 0.691 | 0.797 | 0.889 |
| The same request issued again | 10 | 0.825 | — | 1.000 |
| Same form, another subject | 28 | — | — | 0.857 |
| Unrelated | 1 354 | — | — | 0.765 |

- **Floor 0.75**: 13 of the 16 returns are recalled, 4 of the 28 look-alikes, 1 of the
  1 354 unrelated pairs.
- **Ceiling 0.90**: every return stays under it; 7 of the 10 repeated requests are at or
  above 0.92 and are left out. The 3 others score from 0.825 up and come back: when their
  turn consulted a capability, as a request for the day's data does, rule 9 leaves its
  answer out and the question alone is read.
- **An answer keeps 600 characters**: an answer holds 5 597 on average, and three of them
  whole would outweigh the turn's own question.

What the figures leave: two returns written in another language than the first time score
0.691 and 0.702 and are not recalled; a look-alike of the same form can come back (up to
0.857), which is why the section says what the block is and the lines say who and when.

What the ranking costs, measured on a disposable PostgreSQL with random vectors (the
development workstation, warm cache): a kept vector holds about 8 KiB, and ranking reads
them at about 5 ms per thousand — 7 ms for 1 000 messages, 21 ms for 5 000, 100 ms for
20 000. Linear, and without a ceiling while a person keeps their history for years: hence
the bound of rule 7, 10 000 messages by default (47 ms for the same 20 000).

## Consequences

- **A reset no longer hides what was said from a search**, in the field and for the
  assistant alike, and a turn in a fresh thread can be handed what was said in the previous
  one.
- **The recall starts with the turns that follow the upgrade.** The exchanges adopted by
  ADR-416's migration hold no vector; the search reads all of them from the first day.
- **The recall reads the account's most recent messages, 10 000 by default.** What a
  person said before them is found by the search, not recalled by a turn. A kept vector
  also costs its room: about 8 KiB beside each message of the person, for as long as the
  exchange is kept.
- **Nothing embeds again.** A deployment that changes its embedding model keeps vectors of
  the former one, which the new ones do not compare with; a model of another dimension
  cannot be kept at all (the write fails, is logged, and the turn goes on).
- **The pipeline's planner does not read the block**: the answer does. A plan that needs
  what was said asks the lookup, which the planner's catalogue offers.
- **Every run of the graph recalls**, a routine's or a ticket's included: its instruction
  is the message it reads. Its own instruction is never recalled by a later one.
- **The field's account-wide search is always offered**, where it used to be hidden when
  the page had loaded everything it knew of: an account with one short discussion sees a
  button that finds nothing more.
- **`search_conversations_tool` changed its contract.** `query` became optional, five
  parameters joined it (`said_by`, `start_date`, `end_date`, `around`, `older_than`) and a
  passage gained `ref`; the manifest is at 1.1.0.
- **The web answer gained `in_discussion`**, and `conversation_kind`, `conversation_title`
  and `conversation_revision` may be null.
- **The account's archive no longer reads any vector.** It used to read the memories' and
  the journal's with every row, to drop them unread: a defect of the export this decision
  met and corrected.
- **A result's excerpt shows words, in one pass.** What the history keeps of an answer is
  Markdown, so the panel drops the marks that wrap or open words. Two defects of the
  history search were met and corrected on the way, both quadratic on a long message: the
  pattern that dropped tags, and the mapping of each match back to the text, which scanned
  the whole text once per match (`findNormalizedMatches`, shared with the chat's own
  highlighting; now a bisection, proven equal to the scans).

### Rejected

- **A second read for the history, merged with the discussions' by the caller.** Two
  orderings to interleave and two cursors to resume: a message that leaves its discussion
  between the two reads is served twice, or by neither.
- **An approximate vector index.** It could carry none of the statement's predicates, and
  an exact ranking over a bounded read costs tens of milliseconds.
- **Ranking every message the account keeps.** A read that grows with the history, at
  every turn, for as long as the person keeps it.
- **Embedding every message when it is archived, LIA's answers included.** A provider call
  per message, where the turn already holds the one vector the recall needs.
- **Embedding the adopted history at the upgrade.** A paid pass of unbounded size, for
  exchanges older than the feature.
- **A model call that picks or sums up what is recalled.** The owner's decision; and a
  summary would turn what was said into something LIA states.
- **Repeating the answer of a turn that looked something up.** It reads as current beside
  the turn's own data and is wrong by the time it is recalled.
- **A systematic block of the last exchanges.** The owner's decision: the thread already
  holds them.
- **Opening a kept result in the chat.** No thread holds it; the list of the exchanges
  belongs to the memory screen.
- **A recall switch per account.** The person already has the history's.

## Proofs

- `apps/api/tests/integration/domains/conversations/test_discussion_search.py` — on
  PostgreSQL: each message served once whether shown or kept; a reset discussion named, a
  deleted one not; the switch; the author, the period, the pages across both sides with
  equal instants; the position of a message; what was said around one, in its discussion
  alone and with what was said before a reset.
- `apps/api/tests/integration/domains/conversations/test_discussion_search_route.py` — the
  real route: a kept exchange answered as kept, what the chat shows as shown.
- `apps/api/tests/integration/domains/conversations/test_exchange_recall_db.py` — on
  PostgreSQL with real vectors: the vector kept on the first words, once, never on a
  replayed instruction; the ranking, the floor, the ceiling, the turn's own message, the
  discussion's window, the same words, the switch, another account; the answer of the
  turn.
- `apps/api/tests/integration/domains/conversations/test_exchange_history_reading.py` —
  through the real doors in sequence: archived, kept, its vector, found, recalled, then a
  reset, a delete and the emptying.
- `apps/api/tests/integration/domains/agents/effects/test_consulted_runs_db.py` — which
  turns the register says consulted.
- `apps/api/tests/unit/domains/agents/tools/test_conversation_search_tools.py` — the
  lookup: every parameter, every refusal, the passage as the model reads it, the manifest
  and the schema holding the same words.
- `apps/api/tests/unit/domains/agents/services/test_past_exchanges.py` — the block: dated
  and attributed lines in the order they were said, the cuts, the wrapping, the answer of a
  turn that consulted left out, a register that cannot be read, every failure that costs
  the turn nothing.
- `apps/api/tests/unit/domains/agents/nodes/test_response_past_exchanges.py`,
  `test_react_past_exchanges.py` — the response node itself, its model's prompt read; the
  ReAct setup from a prefetched bundle and inline.
- `apps/api/tests/unit/domains/account_export/test_export_completeness.py`,
  `apps/api/tests/integration/domains/conversations/test_account_export_scope.py` — no
  vector column is read by the archive, on a base that holds real vectors.
- `apps/web/src/components/chat/search/__tests__/ChatSearchBar.test.tsx`,
  `apps/web/src/hooks/__tests__/useChatHistorySearch.test.ts`,
  `apps/web/e2e/smoke/chat-history-search-discussions.spec.ts` — a kept result read in the
  panel with who said it and where, opening nothing.
- `apps/web/src/lib/__tests__/search-excerpt.test.ts`, `utils.test.ts`,
  `flatteners-linear.test.ts` — the excerpt's words without their marks, every match mapped
  where a scan of the whole text maps it, and both held linear on the hostile witnesses of
  ADR-326.
- The panel looked at on the running development instance, on a desktop and on a phone,
  in light and in dark, with a result still shown, two kept from a reset discussion and
  one from a deleted one: no horizontal overflow, the match marked, nothing to open on a
  kept result.
- Mutations played on copies of the two doors and of the response node's call sites: 59
  mutants, each killed by the test it aimed at — the few that first survived each led to a
  stronger test — and the three equivalent controls survive.
- On the running development instance, 2026-12-10, on the proof account alone: two real
  turns in an annex with a real reset between them, on each engine (19 then 21 checks).
  The first turn kept its vector under the run its message was archived with; the search
  route answered the message in its discussion, then as kept after the reset, then with no
  discussion after the delete; the second turn logged one exchange recalled at 0.769 and
  named in its answer what only the first had stated (its engine also called the lookup,
  which read the same kept exchange). Everything was put back. Cost: 0.027 EUR.

## Amendment 2026-12-24 — a search reads every word, in any order

Owner decision of 2026-12-24 (« OK pour lot 3 »), on a study of how another product
recalls what was said: of its six proposals the owner kept two, this one being « search
by every word » (plan
[2026-12-24-veille-hindsight-plan.md](../superpowers/plans/2026-12-24-veille-hindsight-plan.md)).

Until then a search was read as ONE string: `devis toiture` found a message holding
exactly « devis toiture ». A person recalls two words of something said, and so does a
model; they are rarely side by side. Measured on the development base (read-only, counts):

- 2026-12-23, one account's exchange history: two words drawn from ONE message found
  nothing in 81 to 87 % of the cases.
- 2026-12-24, the proof account (808 messages a search may read, 507 of them kept by the
  history alone): 570 searches of two or three words drawn out of order from 300 of them.
  Read as one string, 15 serve their message; read word by word, all 570 do.

### Decision

1. **A search over what was said or remembered finds a text holding EVERY word of it, in
   any order** (`core/sql_search.containing_every_word`). One reading for the chat's field
   and the assistant's lookup (`conversations/discussion_search.py`), the history's list
   (`exchange_listing.py`), the memory screen across its parts and the journal
   (`memories/repository.search_part`, `journals/repository.get_for_user`), and the
   conversation source of the proactive discussions (`message_reads.matching_content`).
   Case- and accent-insensitive as before, a word being found inside a longer one. It
   never finds less than the one string it replaces: a text holding that string holds
   each of its words — proven on PostgreSQL against the former reading.
2. **A word is what stands between blanks, the punctuation around it set aside, and it
   holds a letter or a digit** (`search_words`). `c++`, `50%`, `rendez-vous` and
   `aujourd'hui` are read whole; a dash, « & » or a bullet standing alone between two
   words is no word, or « devis - toiture » would ask every message for a dash; a search
   holding no word at all (a sign, an emoji) is read as it stands.
3. **The page cuts a search as the server does.** `lib/utils.ts::searchWords` is the
   splitter's twin, the two held equal by ONE table of cases both test suites read
   (`apps/web/src/lib/__tests__/search-words.cases.json`). So the page marks what the
   server found: each word where it stands, in the results, in the opened message and on
   the memory screen, and the instant filter over the loaded messages keeps what the
   server would.
4. **Several columns are read as one text.** A word in a journal entry's title and
   another in its content are both in what the entry shows; likewise a memory's text, its
   nuance and its topic. The columns are joined by a line break, so no word is made of the
   end of one and the start of the next.
5. **The text is folded once, the patterns computed once.** `unaccent(text) ILIKE ALL
   (ARRAY[…])` folds a row's text once whatever the number of words, and each pattern is a
   scalar subquery: written inline, PostgreSQL recomputed it for every row
   (`unaccent()` is not immutable), a cost that grew with the words. Both measured on the
   development base.
6. **A wildcard is escaped AFTER the fold.** `unaccent()` folds the full-width `％`, `＿`
   and `＼` an East Asian keyboard types to `%`, `_` and the escape character. Escaped
   before the fold, as every search had been since ADR-276, they came out of it as
   wildcards: `50％` found « 500 euros » (measured on PostgreSQL). The server now folds
   what was typed, then escapes what the fold produced (`_folded_needle`); both widths of
   a sign read alike.
7. **A name stays one string** (`containing`). The relations' card and timeline look a
   person up by their name (`memories/repository._mentions`): two other people sharing
   its two words are not that person. The administration's two searches over accounts
   read a name the same way and now go through that door (`users/service.py`,
   `users/repository.py`): one escaped before the fold, the other escaped nothing.
8. **An extract opens on the first word found**: the passage the lookup returns
   (`agents/display/passage.py`), the piece the history lists (`first_position`), the
   panel's excerpt (`lib/search-excerpt.ts`).
9. **An empty search of several words says which of them no message holds**
   (`discussion_search.words_never_said`; `words_not_found` in the lookup's answer). One
   aggregate statement over what the search read, narrowed as it was, each message folded
   once, asked only when a FIRST page is empty: one word alone was simply never said, and
   a later page that is empty is the end of the results. None absent means each word is
   held by one message, never together. A model told nothing drops the wrong word, or
   gives up (ADR-292: a source says why it has nothing).
10. **The reading is published where it is enforced** (ADR-184). The lookup's `query`
    wording says every word must be there, from the one constant the manifest and the
    schema read (ADR-310); the three routes publish one sentence
    (`SEARCH_WORDS_DESCRIPTION`).

### Consequences

- **A search finds more.** Two words no longer need to stand side by side, and a sign
  alone between them no longer counts. An exact phrase is still found, among the messages
  that hold its words: nothing ranks it first.
- **`search_conversations_tool`'s answer gains `words_not_found`** on an empty search of
  several words; the manifest is at 1.2.0.
- **No migration, no index, no model call.** What a search costs is one fold of each text
  it reads, as before.
- **The page's marks follow the browser's fold, the server's is wider.** `unaccent()`
  also folds `œ`, `ß` and the full-width signs: such a result is found and shown, its
  word left unmarked. This was already so.

### Rejected

- **Full-text search (`tsvector`, a language's stemmer).** A message declares no
  language among the six, a stemmer does not find a figure, a code or a name cut short,
  and it needs an index and a migration. The measured need was the words out of order,
  not their inflection.
- **Any word, ranked.** A list ordered newest first has no relevance to rank by: one
  common word would flood it.
- **Quotes for an exact phrase.** Not asked. Every message the former reading found is
  still found.
- **Reading a name word by word.** Rule 7.
- **Naming the absent words on every empty answer.** For one word, and for a later page,
  there is nothing to say that the empty page does not.

### Proofs

- `apps/api/tests/unit/core/test_sql_search.py` — the splitter against the shared table
  of cases; a blank search refused by the door itself; the text folded once; what was
  typed reaching the server as typed, escaped after the fold.
- `apps/web/src/lib/__tests__/utils.test.ts` — the page's splitter against the same
  table; the marks of several words, merged where they touch.
- `apps/api/tests/integration/domains/conversations/test_discussion_search.py` — on
  PostgreSQL: every word in any order, over what is shown and what is kept; every search
  the former reading found still found (the former reading as the oracle); both
  apostrophes; the full-width signs literal; the words no message holds, narrowed by the
  run, the author and each bound of a period; a history switched off.
- `apps/api/tests/integration/domains/conversations/test_exchange_listing_db.py` — the
  list and its exact count on one filter; a long text listed around the first word found.
- `apps/api/tests/integration/domains/memories/test_memory_screen_search_db.py` — a word
  in a memory's text and another in its topic, a title and a content, and no word made of
  two columns.
- `apps/api/tests/integration/domains/relations/test_crm_queries_db.py` — a name is one
  string.
- `apps/api/tests/integration/domains/users/test_admin_account_search_db.py` — the two
  searches over accounts read `_`, `%` and their full-width forms literally.
- `apps/api/tests/unit/domains/agents/tools/test_conversation_search_tools.py` — the
  lookup: the absent words named and asked as the search was narrowed, the three empty
  answers, nothing asked for one word, a found search or a later page; the wording.
- `apps/web/src/lib/__tests__/search-excerpt.test.ts`,
  `rehype-search-highlight.test.ts`, `apps/web/src/hooks/__tests__/useChatHistorySearch.test.ts`,
  `apps/web/src/components/chat/__tests__/AssistantMessageBody.test.tsx`,
  `apps/web/e2e/smoke/chat-history-search-discussions.spec.ts` — every word marked in the
  panel and in the opened message, the instant filter, a fold of cards opened by one
  word.
- On the running development instance, 2026-12-24, on the proof account alone, read-only
  (the figures of the context): 570 of 570 searches serve their message; the passage of
  each of the 249 long messages shows a searched word; a word no message holds is the one
  named, 57 times of 57; the history's list and its count agree on 60 searches of 60, and
  each of the 431 pieces listed shows a searched word. A first page takes 20 ms at the
  median.

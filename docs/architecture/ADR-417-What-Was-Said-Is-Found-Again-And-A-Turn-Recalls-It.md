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

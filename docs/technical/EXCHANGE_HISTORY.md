# The exchange history

What was said in a person's discussions, by them and by LIA, kept beyond the discussion it
was said in, found again by a search and recalled by a turn. Decisions and reasons:
[ADR-416](../architecture/ADR-416-What-Was-Said-Is-Kept-Beyond-Its-Discussion.md) (keeping
it) and
[ADR-417](../architecture/ADR-417-What-Was-Said-Is-Found-Again-And-A-Turn-Recalls-It.md)
(reading it). The other memories: [LONG_TERM_MEMORY.md](LONG_TERM_MEMORY.md) (facts and
directives), [JOURNALS.md](JOURNALS.md).

## What it is

The weak memory of the four. It keeps everything that was said, dated, with its author, and
nothing more reliable than that: either of them may have been wrong, so a reader presents a
row as « what was said », never as a fact. It outlives a reset and a delete of its
discussion, and is erased by its age alone, at the person's request, or with the account.

## The table

`exchange_history` (`conversations/exchange_history_models.py`), one row per archived
message:

| Column | Meaning |
|---|---|
| `user_id` | The owner (`ON DELETE CASCADE`). |
| `message_id`, `conversation_id` | Where it was said. No foreign key: the row outlives both. `message_id` is unique. |
| `run_id` | The turn it belongs to: what joins an answer to the words that asked for it. Whole or absent. |
| `author` | `person` or `lia`. |
| `kind` | The archive's own name for the row (a notification, a reminder); NULL for a turn's message. |
| `automated` | A routine's instruction replayed by the scheduler, not words typed then. |
| `words` | What was said, as words: an HTML answer is kept as its text. Never empty. |
| `written_at` | When it was said: the instant its count of days starts from. |
| `embedding` | The vector the turn computed for the person's message, on the person's first words of that turn; NULL on every other row. No index. Loaded only when named. |

Two columns on `users` (`users/retention_columns.py`): `exchange_history_enabled` (on by
default) and `exchange_history_retention_days` (90 by default, held between 1 and 36 500 by
a CHECK).

## The door

`ConversationService.archive_message` is the one door every archived message comes through;
it calls `record_exchange` (`conversations/exchange_history.py`) right after the row is
created, in the same transaction, behind a savepoint.

```mermaid
flowchart LR
    A[archive_message] --> B[message row created]
    B --> C{exchange_of}
    C -- hidden, other role,<br/>no word, notice of<br/>the administration --> D[not kept]
    C -- the person or LIA --> E[words_of]
    E --> F[INSERT … SELECT<br/>account switch read here<br/>ON CONFLICT DO NOTHING]
    F -- fails --> G[savepoint rolled back<br/>log line, facts only]
    F --> H[kept with the archive's commit]
```

- **Kept**: a visible row whose role is `user` or `assistant`.
- **Left out**: a hidden row (the brief of an out-of-turn run), any other role, a row whose
  words are blank, and a notice of the instance's administration. The last is declared by
  whoever archives it: the notification dispatcher passes `administration_notice`, true for
  an event of the administration (`is_administration_notice`) and for one notice that
  declares itself (`message_reads.declares_administration_notice`: a Workboard ticket another
  account filed, told to an administrator — ADR-276 amendment 2026-12-24). The history reads
  no notification registry.
- **The words**: the person's as typed; an answer through `core/html_markdown` (the one
  reader of an answer), run off the event loop when it is an HTML document.
- **A failure** is logged as `exchange_history_write_failed` with the message's identifier,
  the author and the database's code, and leaves the archived message whole.

## What governs it

| Route | Does |
|---|---|
| `GET /exchange-history/settings` | The switch, the count with its bounds, the bounds of the list's search, the exact number of exchanges held. |
| `PATCH /exchange-history/settings` | Writes the switch, the count, or both. A request naming neither, or a count out of its bounds, is refused. |
| `DELETE /exchange-history` | Empties the person's history. The switch and the count stay. |
| `GET /exchange-history` | A page of what the history holds, the newest first (`q`, `limit`, `cursor`). |
| `GET /exchange-history/{exchange_id}` | One exchange with all its words. |

The first three answer the state after the act. Switched off, nothing new enters and what is
held ages out. There is no instance switch and no platform capability: the history is on for
every account, and each person switches theirs on the memory screen
(`ExchangeHistorySettings.tsx`). The administrators' table shows the switch
(`users/admin_columns.py`).

## What its owner reads of it

The memory screen lists the history, as its fourth and weakest part
(`ExchangeHistorySettings.tsx`, `ExchangeList.tsx`): who said it — the person or LIA —
when, and the words. One door reads it, `conversations/exchange_listing.py`:

- **It reads the account's own history whatever the switch says.** The switch stops what
  enters; what was kept before is still its owner's to read. The chat's search and a turn's
  recall are other readers, and they do read the switch (below).
- **One statement a page**, ordered `written_at DESC, id DESC` and resumed by a keyset the
  page hands back as an opaque `next_cursor` (`history_cursor.ExchangeCursor`). A page says
  whether older exchanges follow (`has_more`) and never a total: the settings state the
  exact size.
- **`q` keeps the exchanges that contain every word of it, in any order**, read as the
  chat's search reads them (`core/sql_search.containing_every_word`: case- and
  accent-insensitive, wildcards literal; ADR-417 amendment 2026-12-24). Its length is held
  to the bounds the settings publish; a term made of blanks is refused.
- **A long text is listed by a piece of itself**, at most
  `EXCHANGE_HISTORY_LIST_WORDS_MAX_CHARS` characters: its beginning, or the window around
  the first word found of those searched. `cut_before` and `cut_after` say what was left
  out; the whole is read by its identifier, and another account's exchange answers like an
  unknown one.
- **No act stands on an exchange.** It is not edited, kept apart or deleted alone: it
  leaves by its age, with the whole history, or with the account.

The part folds closed and states the exact size and the count of days; its list is asked
for only once it is opened, read again in place when the size changes, and not drawn at
all for an empty history. The words are shown as text (`lib/search-excerpt.ts`): a piece a
paragraph or a list item a line (a card's value joins its label, a list keeps its items),
the whole with its lines, the words searched marked where they stand.

## What erases it

- **Its age.** The nightly memory job (`infrastructure/scheduler/memory_cleanup.py`) runs
  `purge_aged_exchanges` as its third step: one statement over every account, each by its
  own count, a day counted as 24 elapsed hours on absolute instants. The job's report
  carries `exchanges_erased` and `exchange_accounts`.
- **The person**, through `DELETE /exchange-history`.
- **The account's deletion**: `build_purge_statements` names the table, because the `users`
  row is scrubbed, never deleted.

A reset or a delete of a discussion does not read the table.

## Export

The account's export carries the table whole (`ExportPolicy.FULL`), in the order it was
said, with a readable form where each exchange opens on who said it
(`account_export/builder.py`). A vector is never exported: the archive's table reader leaves
every vector column out, here as for the memories and the journal.

## At the upgrade

Migration `74a0848ef16a` creates the table and the two columns, then adopts what the archive
still holds by the door's own rule: the person's words and the answers that hold no `<` in
one statement, the answers that hold one through the one reader, the newest first, within 20
seconds. A log line counts what was read, what could not be and what was left.

Migration `0b9e504e2844` adds the `embedding` column, empty: nothing is embedded again, so
the recall below starts with the turns that follow the upgrade.

## Finding what was said

One door, `conversations/discussion_search.py`, read by the chat's search field
(`GET /conversations/me/search`) and by the assistant (`search_conversations_tool`).

- **What it reads**: one statement over the union of what the chat still shows of the
  account's discussions and what the history alone holds — a kept exchange is served once
  no live discussion shows its message. Each message once, newest first, the ordering ending
  on the message's identifier, resumed by a keyset.
- **The switch** is joined inside the statement: a history switched off is read by no
  search. A discussion that was reset still exists and names what it said before; a deleted
  one does not.
- **Narrowing**: the words (optional), who said it, a period. `position_of` gives the
  position a page resumes after; `read_around` reads what was said just before and after a
  message, in its discussion, and says whether more was said on either side.
- **The words** (ADR-417 amendment 2026-12-24): a message is found when it holds EVERY word
  of the search, in any order (`core/sql_search.containing_every_word`), case and accents
  aside, a word being found inside a longer one. A word is what stands between blanks, the
  punctuation around it set aside, holding a letter or a digit (`search_words`); the page
  cuts a search the same way (`lib/utils.ts::searchWords`, one table of cases for both) and
  marks each word where it stands. A wildcard typed is literal, whichever width it was
  typed in. The memory screen's search and the journal's read their rows the same way,
  several columns as one text; a person's name, in the relations, stays one string
  (`containing`).
- **The route** answers `in_discussion` on every result; `conversation_kind`,
  `conversation_title` and `conversation_revision` are null for a discussion deleted since.
  The panel draws a kept result as words to read — its date, who said it, where — and as no
  control (`ChatSearchBar.tsx`, `KeptRow`).
- **The tool** returns passages: `ref`, `discussion`, `said_by`, `said_at` on the person's
  clock, `excerpt`, and `routine_instruction` on a replayed instruction. `around` takes a
  `ref` and reads the exchanges around it; `older_than` takes the last `ref` of a page and
  reads the next. An account whose history is off is told so beside the result. An empty
  search of several words says which of them no message read holds (`words_not_found`,
  from `words_never_said`): none named means each is held by one message, never together.

## Recalling what was said

A turn computes one vector for the person's message. `agents/services/past_exchanges.py`
asks the history for the earlier exchanges closest to it, and keeps the vector beside the
person's words so that a later turn can find this one. No model and no provider is called.

- **Kept** (`exchange_recall.keep_turn_vector`): on the person's first words of the turn,
  once, never on a routine's replayed instruction.
- **Ranked** (`exchange_recall.recall_exchanges`): one statement over the account's most
  recent embedded messages, no further than `EXCHANGE_RECALL_SCAN_MAX_MESSAGES` — a vector
  is read whole to be compared, so a turn's read does not grow with the history; older
  messages are left to the search. Left out: the turn's own message, what the model
  already reads (the discussion's last turns, counted as the response's window), a replayed
  instruction, the same words but for the latest time, an account whose history is off.
- **The band**: an earlier message comes back from `EXCHANGE_RECALL_MIN_SCORE` up, and
  under `EXCHANGE_RECALL_SAME_REQUEST_SCORE`: at or above it, it is the same request issued
  again, which wants a fresh answer. `EXCHANGE_RECALL_MAX_EXCHANGES` bounds how many come
  back; 0 switches the recall off for the instance.
- **The answer** is the last thing LIA said in that turn, cut at
  `EXCHANGE_RECALL_ANSWER_MAX_CHARS`. It is left out when that turn consulted a capability
  (`TreatmentRepository.runs_that_consulted`): what LIA looked up then is stale and can be
  read again; the person's question comes back alone. A register that cannot be read
  vouches for no answer.
- **What the model reads**: one line a message, opening on its instant in the person's zone
  then its author, the exchanges in the order they were said, wrapped as external content,
  under the `past_exchanges` section of `response_context_sections.txt`.
- **Where**: the pipeline's answer reads it from the turn's context bundle
  (`ResponseContextBundle.past_exchanges`); the ReAct loop reads the same block at its setup
  (`react_context.build_past_exchanges_block`).
- **Observability**: `past_exchanges_recalled` carries how many came back, how many answers
  were left out and the best score; `past_exchanges_recall_failed`,
  `past_exchanges_vector_not_kept` and `past_exchanges_register_unreadable` carry the
  failure's facts. None costs the turn anything but its recall.

The two bounds were measured on an invented corpus through the turn's own embedder
(`task exchanges:recall:measure`); the figures and what they leave are in ADR-417.

## Stepping back from what was said

The journal's consolidation reads the last days of the history as ONE block
([ADR-416 amendment (b)](../architecture/ADR-416-What-Was-Said-Is-Kept-Beyond-Its-Discussion.md),
[JOURNALS.md](JOURNALS.md)). One door, `conversations/exchange_period.py`:

- **`read_period`** answers the exchanges said since an instant, in the order they were
  said: the newest `limit` when the period holds more, its exact size beside them, a long
  text by its beginning with the cut said. A routine's turn — its replayed instruction
  (`automated`) and the answer of its run (the same `run_id`) — is left out and counted
  apart; a turn with no run named is the person's own. An account whose history is off is
  read as nothing (`None`), like the search and the recall. A reader that marks what it
  read by an instant names it (`until`): the period ends there, itself included, in the
  page and in both counts, so what is said meanwhile belongs to its next read and to no
  other.
- **`said_since`** answers whether anything the period would read was said since an
  instant: the consolidation's BACKGROUND matter (ADR-343 amendment 2026-12-10), never a
  routine's turn alone.
- **The block** (`journals/conversation_sources.load_conversation_history`) keeps the most
  recent exchanges that fit a share of the consolidation slot's window, whole, each line
  dated in the person's zone and naming its author, grouped by discussion; its header
  states the shown, total and replayed counts. Each line of the person carries a
  reference (`x1`…) that the consolidation may cite as a recurrence — what the person
  said again is evidence about a rule of the journal (ADR-079 amendment 2026-12-10) —
  or as the ground of an observation it writes (the cold review, amendment 2026-12-22:
  the lines said since the last consolidation are marked `(new)`, and a note needs one);
  LIA's lines carry none.
- **Whether it reads**: the person's own switch in the journal's settings
  (`users.journal_consolidation_with_history`, on by default), and nothing while the
  history itself is off.

## What it does not do

One exchange is never edited or deleted alone, and nothing restores an erased one: the
history is the weak memory, kept whole and erased on time
([ADR-416](../architecture/ADR-416-What-Was-Said-Is-Kept-Beyond-Its-Discussion.md)).

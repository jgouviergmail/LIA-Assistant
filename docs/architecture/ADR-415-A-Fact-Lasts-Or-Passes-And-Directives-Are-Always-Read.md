# ADR-415: A fact lasts or passes, and the directives are always read

**Status:** Accepted, 2026-12-10. Owner guideline of 2026-12-10 on LIA's memories, and its
decisions of the same day:
- a fact comes from the person alone and has one of two lifetimes: some « cannot be erased,
  with an unlimited lifetime », others are « important but passing, though it stays relevant
  to refer to them »;
- the rules and directives the person gives are « special and must ALWAYS be pinned », read
  at every turn, « with no need to qualify or weigh them »;
- a passing fact fades N days after its last recall, N set by the person (180 by default);
- « a memory that is seldom used is not, for that reason, one to delete »: nothing lasting
  fades on the grounds of use.

Amends [ADR-405](ADR-405-A-Memory-Pin-Protects-Only-From-Forgetting.md) (every memory was
pinned at creation; an unpinned directive faded like any fact),
[ADR-236](ADR-236-procedural-memory.md) (a directive reached a turn through the semantic
search) and [ADR-013](ADR-013-LangMem-Long-Term-Memory.md) (the retention score).
Extends [ADR-374](ADR-374-JEV-Retirements-Declared-Thresholds-And-Durable-Statistics.md)
with one gate kind.

## Context

Measured on the production instance on 2026-12-10 (read-only counts):

- 102 live memories over 4 accounts, 92 of them pinned, about 2 created a week. Since ADR-405
  every memory is born pinned: nothing fades any more, and a project of the month is kept as
  long as a date of birth.
- 22 directives, 19 of them never counted as recalled. A directive reached a turn only when
  it resembled the message (`memory_injection`, floor 0.70): a rule such as « answer me
  shortly » was read on the turns that talked about answering shortly.
- The forgetting formula scored a memory on its importance and on its age since CREATION
  (`retention.py`), then deleted it for good. A fact used every week and a fact never used
  faded on the same day. Its settings read backwards (« lower threshold = more aggressive
  purge », where a higher one purged more).

## Decision

1. **A memory has two lifetimes, and its pin says which.** Pinned, it lasts. Unpinned, it is
   a passing fact: still recalled while it serves, then faded. `memories/protection.py`
   declares the rule once (`pin_at_birth`, `pin_for`).
2. **The lifetime of a fact the extraction learns is judged at its birth.**
   - The extraction decides WHAT is worth remembering; a native decision
     (`JevUsage.MEMORY_PIN`, `agents/services/memory_pin_judgement.py`) decides HOW LONG, on
     the fact itself: « still true and worth knowing in two years ». It never reads the
     importance, nor how often the fact will serve.
   - One request per distinct fact, the facts of one extraction asked together, BEFORE the
     write transaction opens (ADR-304).
   - The judgement can only lower a pin, and only on a decided answer. A switched-off usage,
     an unready slot, a refused spend, a failure or an answer with no probability keep the
     fact pinned, as every memory was under ADR-405.
   - Whatever the person creates themselves (the settings form, a confirmed creation card,
     an import) is born pinned. A correction keeps its predecessor's pin.
3. **The gate is a probability, a new kind** (`GateKind.PROBABILITY`). Its condition holds
   once the probability reaches the threshold, and both sides of it decide: nothing is handed
   back to another processing. It is the one kind an administrator can move over the whole
   range: at 0 every fact is pinned, at 1 only a fact judged certain. Default 0.35, qualified
   on two synthetic corpora (see Proofs). The administration screen says such a gate in its
   own words (« holds » and « does not hold »).
4. **A directive is always pinned.** It is never judged, the constructor pins it whatever it
   is asked, a fact edited or corrected into a directive takes the pin, an import never
   unpins one, and the one door of the pin refuses to remove it: `409 DIRECTIVE_ALWAYS_PINNED`
   on the route, a refusal said before any card to the assistant. The migration pins the
   active directives a person had unpinned.
5. **Every directive is read at every turn.**
   - One door, `memories/directives.read_standing_directives`, answers « the person's rules »
     for the chat's profile, the extraction and the memory screen.
   - The profile (`build_psychological_profile`, the builder both engines share) carries
     every active directive whatever the message. The semantic search then chooses among
     FACTS alone.
   - A directive is its text and the day it was given. It carries no emotional label and no
     nuance of the extraction's own, drives no emotional state, and is never counted as a
     recalled memory.
   - A lookup (the phone's memory lookup, an owner call's context) answers its question: it
     reads no standing directive.
   - The extraction is offered every directive, found by its search or not: a rule that is
     always applied is always within reach of the correction that revokes or replaces it.
     Its prompt no longer asks a qualification for a directive.
6. **Nothing is silently cut.** The directives are read whole while their texts fit together
   under `MEMORY_DIRECTIVES_MAX_CHARS` (12 000). Past it the set is NOT read whole: every
   reader falls back to choosing directives by relevance, as before this decision, and the
   memory screen tells the person.
7. **A passing fact fades N days after its last recall.**
   - N is the person's own setting, `users.memory_passing_retention_days` (180 by default,
     between 1 and 36 500, held by a CHECK and by the write schema), read and set on the
     memory screen (`GET` / `PATCH /memories/settings`, which publish the bounds). No instance
     setting decides it.
   - The count starts again at each recall, and from the creation for a fact never recalled.
     A recall is a fact GIVEN to the model by a search: for the message, for a person the turn
     designates, or by the memory tool, at the floor those searches run with
     (`MEMORY_MIN_SEARCH_SCORE`). There is no second, higher bar. The recency fallback (a
     message with no vector) chose nothing and is no recall.
   - One statement decides and writes (`memories/forgetting.forget_passing_facts`): an
     unpinned fact, no directive, of an account whose memory is on, past its owner's count.
     No selection goes stale between a read and a write: a pin or a recall committed while the
     statement waits on that row is read again before the row is written.
   - Nothing fades while its owner keeps memory off, and no day is announced then: the
     statement and the day shown read the same account state (`fading_days_of`). Switching
     memory back on starts every count again, in the switch's own transaction
     (`auth/preference_commands`, the one door of that switch).
   - Elapsed time is counted on absolute instants (ADR-318): a day is twenty-four hours in the
     statement, whatever zone the database session runs in.
   - The day a fact will fade is published with it (`fades_at`), computed by the one rule the
     statement applies; a day already passed is said as the next nightly pass.
8. **Fading goes through the trail.** A faded fact leaves the active set (`invalidated_at`)
   with the mark `forgotten`, and stays in the supersession trail for
   `MEMORY_INVALIDATED_RETENTION_DAYS` (90 days). Its owner lists what faded, with the exact
   total, and restores one (`GET /memories/forgotten`, `POST /memories/{id}/restore`). A
   restored fact is active again with a fresh count, and is compared again by the
   consolidation. The mark tells a faded fact from one a correction retired: only the first
   is offered for restore.
9. **The retention formula is gone**, with its eight settings (`MEMORY_PURGE_THRESHOLD`,
   `MEMORY_PURGE_AT_RISK_MARGIN`, `MEMORY_MIN_AGE_FOR_CLEANUP_DAYS`,
   `MEMORY_RECENCY_DECAY_DAYS`, `MEMORY_USAGE_PENALTY_AGE_DAYS`, `MEMORY_USAGE_PENALTY_FACTOR`,
   `MEMORY_RETENTION_WEIGHT_IMPORTANCE`, `MEMORY_RETENTION_WEIGHT_RECENCY`), the purge-risk
   levels of the API and `MEMORY_RELEVANCE_THRESHOLD` (a recall is now a memory given to the
   model). `get_memory_context_for_response`, which nothing called, is deleted.
10. **What LIA did to the memory is shown where its other acts are.** The activity timeline
    gains two kinds: a fact LIA learned from a conversation and still holds, a passing fact
    that faded. A fact is LIA's when its extraction pointed it at its conversation
    (`provenance_references`, outcome `origin`); what the person wrote, edited or deleted is
    their act and is absent.

## Consequences

- **Nothing lasting fades on the grounds of use.** A date of birth nobody asks about for
  years stays: it is pinned, and the count of days never reads it.
- **The judge is off until the operator switches it on**, like every native decision usage.
  Until then every fact is born pinned, exactly as under ADR-405.
- **A judged fact can be wrong both ways, and both are cheap to undo.** A passing fact kept
  as lasting only costs room, and one click unpins it. A lasting fact judged passing is still
  recalled while it serves; if it fades, it is restorable for 90 days. The default threshold
  sits on the side that keeps.
- **The unpinned facts an account already holds are not pinned** (owner decision of
  2026-12-10): they start being counted from their last recall. On the production instance,
  8 of the 10 such facts are past 180 days and fade at the first pass, restorable for 90 days.
- **Every turn pays the directives' tokens**: about 2 500 characters for the largest account
  measured. The prompt keeps stable content before volatile content (ADR-309).
- **A correction of a pinned memory works again.** Since ADR-405 pinned every memory, the
  preparation of the extraction's embeddings still left pinned rows out, so the write refused
  every automated correction (« Memory write inputs changed after preparation »). Found and
  fixed with this decision (`memory_embedding_preparation.py`).
- **A recall is counted more often.** Every fact a search gives the model now counts, where
  only those above a second threshold did: the count shown beside a memory rises faster, and
  it is what keeps a passing fact from fading while it serves.
- **A shorter count acts that night.** The person who lowers N is told on the field: the
  facts already past it fade at the next pass, each restorable while the trail keeps it.
- **The extractions' spend names its slot.** The memory, interest, open-loop and journal
  extractions filed their spend with no `llm_type` and read « no slot » in the statistics
  (ADR-272). They name it now, and `test_spend_slot_guard.py` holds every recorder to it: the
  recorders not migrated yet are a shrink-only list.

### Rejected

- **Judging « important and lasting ».** Measured on the calibration corpus: 7 of 28 lasting
  facts fell under 0.50 (where the person lives, a preference rarely useful). The owner's
  guideline says it: a passing fact may be important.
- **Judging « still true in a year ».** A six-month training scored 0.71: lasting.
- **Fading on use** (a count of recalls, a score). The owner's rule forbids it for a lasting
  fact, and for a passing one the last recall already says whether it still serves.
- **A hard delete at fading.** The trail existed (ADR-235) and makes the fade undoable.
- **Asking the person to confirm each judgement.** A card per learned fact is noise; the
  memory screen shows both lifetimes and one click moves a fact from one to the other.
- **A token budget for the directives.** A character budget is exact, needs no tokenizer of
  a particular model, and is what the screen can state to the person.

## Proofs

- `apps/api/tests/unit/domains/memories/test_birth_pin.py` — the pin at birth, by category
  and judgement.
- `apps/api/tests/unit/domains/agents/services/test_memory_pin_judgement.py` — the gate (a
  probability, inclusive, exact, over the whole range), a decided answer sets the pin, an
  undecided attempt keeps it, a directive is never asked about, each fact once, nothing asked
  once consent is withdrawn, the call owns its ledger.
- `apps/api/tests/integration/test_memory_birth_pin.py` — on PostgreSQL and the real
  extractor: each new memory born with its judged lifetime, no session held across the
  provider's call; a memory corrected whatever its pin; a directive the search did not find
  retired.
- `apps/api/scripts/memories/measure_pin_judge.py`, `task memories:pin-judge:measure` — the
  qualification, through the production door on the proof account. 2026-12-10, two draws, 192
  calls, €0.0036: on calibration (48 synthetic facts) every lasting fact scored >= 0.41 and
  every passing one <= 0.36; on the held-out corpus (48 facts, six languages) >= 0.48 against
  <= 0.28; no lasting fact under the threshold on either.
- `apps/api/tests/unit/domains/agents/middleware/test_memory_directives_always_read.py` —
  every directive in the profile whatever the message, the search among facts alone, a
  directive is its text, no emotional state, never counted, the budget's fallback, a lookup
  reads none.
- `apps/api/tests/unit/domains/memories/test_standing_directives.py` — the one door: read
  whole or said not to fit, never a cut page taken for the whole set; what an extraction is
  offered.
- `apps/api/tests/unit/domains/memories/test_directives_always_pinned.py`,
  `apps/api/tests/integration/domains/memories/test_directives_db.py` — every write door pins
  a directive, the pin's door refuses to remove it, on the wire and to the assistant in six
  languages; the read of the directives on PostgreSQL.
- `apps/api/tests/unit/domains/memories/test_forgetting.py`,
  `apps/api/tests/integration/domains/memories/test_forgetting_db.py` — when a fact fades,
  each account's own count, nothing fades and no day is announced while memory is off, the
  day shown and the statement agree an hour either side of the count, switching memory back
  on starts the counts again through the switch's own door, the trail lists and restores,
  the trail's purge, the nightly job's exact report.
- `apps/api/tests/integration/test_memory_cleanup_pin_race.py` — two connections on
  PostgreSQL: a pin, a recall or a change of category committed while the statement waits on
  the row withdraws that fact; a change the conditions do not read leaves it to fade.
- `apps/api/tests/integration/domains/memories/test_lifetime_routes.py` — through the real
  routes: the count, its bounds and the directives' state, a count outside its bounds refused,
  the day shown following a new count, the trail's page and exact total, the restore, and
  only a faded fact of the account restored.
- `apps/api/tests/unit/domains/agents/middleware/test_memory_usage_counted_once.py` — what a
  recall is: a fact found at the injection floor counts, the recency fallback does not.
- `apps/api/tests/integration/test_memory_lifetimes_migration.py` — both columns, the CHECK,
  active directives pinned and nothing else, the downgrade keeps the pins.
- `apps/api/tests/integration/test_activity_listing.py`,
  `apps/api/tests/unit/domains/activity/test_repository_sql.py` — the timeline's two kinds on
  real rows: a fact LIA learned and still holds, a fact that faded dated when it left, never
  the person's own acts nor another account's.
- `apps/api/tests/unit/test_spend_slot_guard.py` — every recorded model spend names its slot.
- `apps/web/src/components/settings/__tests__/MemorySettings.test.tsx`,
  `apps/web/src/hooks/__tests__/useMemoryLifetimes.test.tsx` — the screen: the day a passing
  fact fades, no pin offered on a directive, the count's field and its bounds, the directives
  past their size, the faded facts and their restore.

## Amendment 2026-12-10 — the screen lists the memory in four parts, and counts exactly

Owner framing of the same day: « four parts, from the strongest to the weakest: (1) rules
and directives: the text, editable, with no qualification and no weighting; (2) lasting
facts: as today, with "make it passing"; (3) passing facts: as today, with the day they
fade, "make it lasting", the count of days and the facts recently faded; (4) the exchanges
([ADR-416](ADR-416-What-Was-Said-Is-Kept-Beyond-Its-Discussion.md)) ». Parts 1 to 3 keep
what the screen already did: a memory is still created, edited and deleted there.

The same lot closes a defect this ADR's first lot recorded: `GET /memories` read the 200
newest rows, counted its total on that page and its categories on those rows — a cap that
said nothing, and counts that were claims about a page.

### Decision

1. **Each part is an index entry**: it folds closed, and states its exact size and, where
   one applies, its duration — the person's own count of days, never one that is not
   running: with long-term memory off, the part says that nothing fades meanwhile. The
   parts stand in the order of their strength, as ONE list whose four entries follow one
   another at the same step; the count of days and the facts that faded stand in the part
   of the passing facts, which they govern.
2. **`GET /memories` answers a page and the exact counts of the whole set.** ONE aggregate
   statement (`MemoryRepository.count_live`) gives the total, each category and each part
   (`parts`: `directives`, `lasting`, `passing` — a directive is counted as one whatever its
   row's pin says). The page holds at most `MEMORY_LIST_MAX_ITEMS` memories, **the
   strongest first** (`list_strongest_first`: directives, facts that last, then passing
   ones, each newest first), so what a page too short leaves out is the oldest passing
   facts, never a rule the person set. Its vectors stay in the database. The repository's
   former count by category, which nothing called, is removed: the set has one aggregate.
   So is the page hook's category filter, which no screen ever set and whose filtered
   page the parts' sizes would have contradicted; the route keeps its own, now held to
   the declared categories (a text someone typed is refused, and never reaches a log).
3. **A count shown is the API's, or is not shown** (ADR-185). A part states the size the
   API gave; a part whose page is shorter says so with both figures — or that none of its
   rows is listed — and then counts no category; an API that states no part size leaves
   the parts without one, and a cut is then said once for the whole list, no part
   counting a category or saying it holds nothing. The page moves
   the counts by the memory an act just changed (`useMemories.countsAfter`), never by
   recounting rows, and after a deletion on a page shorter than its set it reads the list
   again in place: the room it freed belongs to memories only the API can name.
4. **A directive is its text.** Its row shows the text and when it was set — no emotional
   weight, no importance, no nuance, no trigger topic, no count of recalls. Its form asks
   the text and the category alone, and a save sends those two alone
   (`memoryFormPayload`): what the row holds of the rest stays as the API has it, a value
   the form does not show is neither judged nor sent (`isMemoryFormSavable`), and it comes
   back on screen with another category.
5. **A lifetime is changed by what it does.** The two acts read « make it last » and « make
   it passing », the pin staying their gesture and their icon; the confirmation says the
   fact now lasts, or now passes. The row then leaves its part, and **the keyboard does
   not leave with it** (`useFocusKeeper`): it follows the row where that part is open,
   stays on the row now at its place, or goes to the summary of the part it left.

### Rejected

- **One request a part.** Three reads of one set, and a part's size that could disagree
  with the list beside it; one page ordered by strength and one aggregate say the same
  thing once.
- **Raising the page's bound instead of ordering it.** Any bound is reached one day; the
  order decides WHAT a cut leaves out.
- **Dropping the categories under the parts.** A fact keeps its category: the parts say how
  long it lasts, the category what it is about.
- **A fourth lifetime for the rules.** A directive is pinned by its category (this ADR); the
  screen shows that, it adds no setting.

### Proofs

- `apps/api/tests/integration/domains/memories/test_memory_list_counts.py` — through the
  real route on PostgreSQL: the counts are the account's whole set with more passing facts
  than a page holds, a retired fact and another account's left out; the page lists the
  rules and the lasting fact first although they are the oldest rows; an account with no
  memory reads zeros; a category's list states that category's exact count, and a category
  outside the vocabulary is refused.
- `apps/api/tests/unit/domains/memories/test_active_set_filters.py` — both new reads serve
  the active set alone.
- `apps/web/src/hooks/__tests__/useMemories.test.ts` — the counts moved by the memory an
  act changed on a page of one row read from a set of 250: a deletion, a creation, a pin,
  a fact turned into a rule, the passing facts wiped; a re-read after a deletion on a cut
  page and none on a whole one; no part size invented for an API that gave none.
- `apps/web/src/components/settings/__tests__/MemorySettings.test.tsx` — the four parts in
  order, each memory in its part, each part's exact size, a cut said and its categories
  uncounted, a rule shown, edited and created as its text alone, a value its form does not
  show never holding its save, the keyboard kept in the part a fact left.
- `apps/web/e2e/smoke/settings-memory-parts.spec.ts`,
  `apps/web/e2e/smoke/settings-memory-grounds.spec.ts` — in a real browser, on a phone and
  on a desktop: a fact made lasting leaves its part, both parts state their new size and
  the keyboard stays in the part; the grounds alternate at each level, in light and in dark.
  Played once on a build whose part hands the keyboard nowhere, the two keyboard journeys
  fail and no other: the journey reads the browser's focus, not the code's intent. The
  grounds' journey also holds the four folded parts to one step: 8 px three times, in
  light and in dark, on a phone and on a desktop; played on a build that puts the former
  step back, it fails four times on « 8, 8, 16 ».

## Amendment 2026-12-12 — one search over every memory

Owner request: « il manque une recherche transverse à toutes les mémoires ». His guideline
names four memories — the facts, the rules and directives, what was said, and LIA's journal;
the screen showed the first three in its parts and the journal in a section of its own, and
only the exchanges could be searched.

### Decision

1. **One field at the head of the memory screen searches every memory at once**: the
   directives, the facts that last, the facts that pass, the exchange history and LIA's
   journal. While words are searched, what they found stands in place of the parts, part by
   part in the same order of strength, the journal last; fewer characters than the API
   reads, or none, leave the parts as they were.
2. **ONE reading of the words** for every search over the person's records:
   `core.sql_search.containing` (case- and accent-insensitive, wildcards literal), moved there
   from the conversations domain so that memories and the journal read it without a second
   copy. A memory is found by what its row shows — its text, its nuance, its topic; a journal
   entry by its title or its content; an exchange by its words, a long one listed by the
   piece around them.
3. **Each part answers a page and the exact count of its matches** (ADR-185), the newest
   first, its order ending on the primary key (`GET /memories/search`); a part is paged
   further on its own route (`GET /memories/search/{part}`, `/search/exchanges`,
   `/search/journal`) by the offset of what it shows. The bounds of the words are the chat's
   search's, published by `GET /memories` (`search_min_chars`, `search_max_chars`).
4. **What is read is the live set the screen shows**: a forgotten fact is in the trail, the
   history is its owner's whatever its switch says, an archived journal entry is still the
   journal's and says so. A memory found keeps its acts; any act reads the search again, a
   memory past the page's cut included. The journal leads to its own section, where it is
   tended. No model, no vector, no provider call: a search costs nothing but its statements.

### Proofs

PostgreSQL (`tests/integration/domains/memories/test_memory_screen_search_db.py`): the five
parts with their exact counts, accents and case folded, another account and a forgotten fact
left out, a directive found whatever its pin and by its topic, each part paged alone, `%` and
`_` literal, the bounds refused both ways. Browser: `e2e/smoke/settings-memory-search.spec.ts`.

## Amendment 2026-12-21 — what passes is worth keeping, and the extraction says how long

An event told in the chat, days ahead, left no passing fact. The owner approved the correction
the same day and gave its direction: « maintenant que nous avons la distinction entre mémoire
pérenne et mémoire ponctuelle, nous pouvons nous permettre d'élargir les faits ponctuels mis
en mémoire ».

### Context

The two lifetimes had reached the storage, the screen and the forgetting, not the door. The
extraction prompt still applied the admission doctrine of
[ADR-166](ADR-166-Extraction-Admission-Doctrine.md), written when every memory lasted: what
would not outlive its date was refused, so a celebration, a trip or an exam never reached the
judgement that would have made it a passing fact. On the production instance, from 2026-12-11
to 2026-12-21 (read-only counts), 114 extractions wrote 4 memories: 2 of them passing, none of
the category `event`.

Widening that door alone would have been wrong, for three reasons found on the way:

- the judgement is off by default and an unjudged fact was born pinned, so every passing fact
  let in would have joined the lasting ones;
- a plan that came true kept the plan's missing pin: « I passed my driving test », written over
  « I am taking it in December », would have faded;
- a plan was read back weeks later as if it were still ahead.

### Decision

1. **What the person lives, prepares or goes through is kept** (amends ADR-166 for the memory
   alone; the interests keep theirs). It must be about their own life and worth recalling
   later: a celebration, a trip, an exam, a move, a convalescence, a project. Between keeping
   and dropping such a fact the prompt keeps it: a passing fact fades by itself, so a doubt
   costs room, where the opposite error costs the fact. What stays out: a bare slot or errand
   (a dentist's appointment, a delivery, a call to make: the calendar and the lists hold them),
   the mood of the moment, the mere subject of an exchange, words that are not theirs (a text to
   translate or to correct), a third party's own facts, what is true of almost anyone, the state
   of the world.
   - **What the person asks to be remembered is kept all the same**, whoever wrote it and
     whatever it is about: a passage of LIA's answer, in its own words, `lasting` unless it says
     when it ends. « Remind me to… » is an errand, and a request written in a pasted text is the
     text's.
   - **A secret is not, even asked for**: a password, a bank card's number or PIN, a one-time
     code. A memory goes in clear to the model at every recall, to the screen and to the export.
     The code of a door is no secret here.
2. **The extraction states how long each fact lasts**, `lasting` or `passing`
   (`ExtractedMemory.lifetime`), and `lasting` when in doubt. What the judgement decided comes
   first, then what the extraction stated, then the pin (`judge_lifetimes`, `pin_at_birth`).
   This replaces the last sentence of decision 2's third point and the consequence « until then
   every fact is born pinned »: with the usage off, its slot unready, a refused spend or a
   failure, the extraction's word stands. A word outside the two is read as no statement; the
   fact is never lost for it.
3. **A correction may give a pin and never takes one** (`pin_after_correction`; replaces « a
   correction keeps its predecessor's pin »). The new words of a PASSING fact are judged like a
   birth. What it costs, said: a fact the person made passing themselves lasts again once they
   say something lasting about it.
4. **A passing fact says when, with its year, and its readers compare.** What is ahead is
   placed after the day it was said. The chat's profile states that the date in parentheses is
   the day a fact was noted, and that what is over is told in the past; the continuity directive
   never brings back a corrected fact, and holds that a thing just over is worth one question,
   never a recital. A plan given up leaves nothing to know: it is retired, and nothing is
   written in its place.
5. **LIA says nothing of what it will remember**, neither way. The answer is written before the
   extraction runs, so the answering model cannot know: the response prompt's `<DataAuthority>`
   forbids it to say that something was noted or will be remembered, and to say that it will
   not be, unless the turn's data shows an act that did it. The second half was measured:
   forbidden to announce alone, the model denied instead (« I cannot keep this, tell me
   again »).
6. **An extraction says what it did.** One that keeps nothing files
   `memory_extraction_kept_nothing` (counts alone): « nothing was worth keeping » and « nothing
   ran » read the same before. A creation without its category or its text is a WARNING naming
   the missing field (`memory_item_missing_required_fields`), where a DEBUG line carried the
   item and production said nothing.

The merge of two memories and the learning of a voice session lost facts too: see the
amendments of the same day in
[ADR-405](ADR-405-A-Memory-Pin-Protects-Only-From-Forgetting.md) and
[ADR-299](ADR-299-Live-Voice-Mode-Two-Intelligences-One-Seam.md).

### Measured

`python -m scripts.measure_extraction_selectivity --battery memory`: the runtime's own rendering
and parser, three model families (one figure each), sentences invented in six languages
(`scripts/memories/admission_corpus.py`). One corpus was written with the prompt, one held out,
and one written once the wording was frozen. The extraction's word alone, the judgement aside:

| Share of the replies | Prompt before | Prompt now |
|---|---|---|
| Passing facts kept, tuned corpus | 0.21 · 0.23 · 0.64 | 1 · 1 · 1 |
| Passing facts kept, held-out corpus | 0.24 · 0.35 · 0.74 | 1 · 1 · 1 |
| Passing facts kept, fresh corpus | 0.32 · 0.23 · 0.87 | 1 · 1 · 1 |
| Lasting facts kept, on each corpus | 1 · 1 · 1 | 1 · 1 · 1 |
| What they ask to be remembered, kept, the three corpora | 0.14 · 0.10 · 0.67 | 1 · 1 · 1 |
| Something written where nothing should be, worst corpus | 0.02 · 0 · 0.04 | 0 · 0.03 · 0 |
| Passing facts with the right date, fresh corpus | 0.59 · 0.50 · 0.76 | 1 · 1 · 1 |
| Outcomes, moves and cancellations right, fresh corpus | 0.72 · 0.94 · 0.67 | 1 · 1 · 1 |

- An extraction costs about what it did: €0.00017 to 0.00018 a message on these families, against
  €0.00013 to 0.00017.
- **The first wording that kept whatever they ask for kept their secrets too**, a password or a
  card's PIN nearly every time, where the former prompt had kept 4 in 36 answers. A secret is now
  the first thing left out: none since, and the code of a door is still kept.
- **What the prompt ends on decides the language of what is written.** It ended on the known
  memories: as distant words moved, a Spanish instruction or a German code came out in French
  every time or never. The exchange now stands last, and its last message is named as the one
  thing that sets the language: 2 answers in 1,227 are in another, against 27 in 1,291. It
  stays possible: one fact of four written end to end on the development instance came out in
  English, and none of the 24 replays of the same state did.
- **An account that holds nothing yet** (`--newcomer`) is read the same way: 102 answers right
  in 102, the three families together, each fact in its own language. The bench told every case
  three known memories and said an account always holds some: a first day holds none.
- **The fresh corpus found what the two others had not**: asked for a lifetime of everything, one
  family left out the category of a standing instruction, which was then dropped (7 kept of 20,
  where the former prompt kept them all). The prompt now says what a `procedural` memory is made
  of: 20 of 20, and the corpora hold ten of them.
- **With an instance's judgement on top** (`jev-1.16.0`, its declared gate), the lifetime is the
  expected one for 94, 95 and 97 % of the facts, no lasting fact read as passing: it errs on the
  side its gate was set for. The extraction's own word is the expected one for all of them.
- **Decision 5**, 72 answers to « remember that… » by wording, same families: forbidden to
  announce, 19 announced and 10 denied; forbidden both, 6 and none.

### Rejected

- **Widening the door and leaving the lifetime to the judgement alone.** It is off by default:
  every passing fact would have been pinned.
- **The extraction's word before the judgement's.** It was right more often here, on sentences
  written by the prompt's own author; the judgement was qualified apart, an administrator moves
  its gate, and its error only costs room. An operator who prefers the extraction's word
  switches the usage off.
- **Keeping appointments and errands too.** They live in the calendar, the reminders and the
  tasks, where they are moved and ticked off; a copy in the memory would only go stale.
- **Keeping a secret because it was asked for.** The person's
  [vault](ADR-419-The-Persons-Vault.md) holds their logins, encrypted and never shown to a model.
- **Having the model name the language before it writes.** It then named the wrong one, and wrote
  in it.

### Proofs

- `apps/api/tests/unit/domains/memories/test_extracted_lifetime.py`,
  `apps/api/tests/unit/domains/memories/test_creation_pin.py`,
  `apps/api/tests/unit/domains/memories/test_birth_pin.py`,
  `apps/api/tests/unit/domains/agents/services/test_memory_pin_judgement.py` — the word read and
  any other set aside, the order of the three readings, a correction that raises and never
  lowers, nothing asked of a directive nor of a memory that lasts already.
- `apps/api/tests/integration/test_memory_birth_pin.py` — on PostgreSQL and the real extractor:
  the lifetime a fact is born with, and the plan that came true.
- `apps/api/tests/unit/domains/agents/prompts/test_extraction_prompt_doctrine.py`,
  `apps/api/tests/unit/domains/agents/prompts/test_response_grounding_doctrine.py`,
  `apps/api/tests/unit/domains/agents/middleware/test_memory_profile_prompt_extraction.py` — the
  doctrine of the three prompts.
- `apps/api/tests/unit/domains/agents/services/test_memory_extraction_kept_nothing.py`,
  `apps/api/tests/unit/domains/agents/services/test_memory_extractor.py` — what an extraction
  says, and never what it read.
- `apps/api/tests/unit/scripts/test_measure_extraction_selectivity.py` — the bench itself: a
  failed call is never « nothing to keep » and its scenario never shown as right, a candidate
  reads what the runtime fills, a date and a language are read from the words, and a newcomer
  is told what the runtime tells an account that holds nothing.

## Amendment 2026-12-22 — a fact a turn's memory judge adds was recalled

A turn's answer may now read facts no search served: those a memory judge keeps among the
person's facts nearest to the message
([ADR-313](ADR-313-Long-Term-Memory-As-An-Active-Lookup.md) amendment 2026-12-22). The
owner settled what that does to a passing fact the same day: « si un fait ponctuel est
légitimement ramené c'est qu'il est utile et doit donc repousser sa suppression. Si besoin
l'utilisateur peut toujours faire lui-même une curation de ses souvenirs ».

- **A fact the judge adds is recalled.** Rule 7 holds as written — a recall is a fact GIVEN
  to the model — and the additions join the facts the builder counts: one recall a turn,
  through the same predicate, the fact's similarity to the message being its score. A
  passing fact the judge brings back starts its count of days again.
- **How much less fades is counted.** The judge counts, a day at a time, the passing
  facts it alone recalled (`passing_facts_recalled`, one of the sums its usage declares:
  [ADR-374](ADR-374-JEV-Retirements-Declared-Thresholds-And-Durable-Statistics.md)
  amendment 2026-12-23), on what the profile really gained: a fact it kept that found
  no room in the profile was not given to the model, so it is not recalled.
- **A painful memory is selected like any other.** The owner's second decision of the day:
  « un souvenir de la zone sensible ne doit pas être écarté, il fait partie des souvenirs
  et peut donc complètement être utile. La seule différence est qu'il doit être traité
  différemment lors de son utilisation lors de la réponse à l'utilisateur ». Nothing in
  the selection reads a memory's weight; the emotional state, which decides the safety
  directive, is computed over what is served, additions included.

### Consequences

- Once the usage is on, a passing fact that still serves fades later than under the
  search alone, which seldom reached it; nothing lasting is concerned.
- Pinned by `apps/api/tests/unit/domains/agents/middleware/test_memory_selection_profile.py`
  (an added fact counts as recalled; a painful one fires the safety directive) and by
  `apps/api/tests/unit/domains/agents/services/test_memory_selection.py` (the counts are
  of what the profile really gains).

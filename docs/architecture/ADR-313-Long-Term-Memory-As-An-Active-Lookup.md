# ADR-313 — Long-term memory becomes an active lookup, through one door

**Status**: accepted — 2026-09-24 (owner question: would a memory search/read domain help the ReAct mode, and what else would?)
**Amends**: ADR-070 (the ReAct loop gains a capability), ADR-293 (a new family the binding covers), ADR-304 (no transaction across the embedding call), ADR-303 (a failure is never « nothing remembered »)

## Context

Long-term memory reached a turn one way only: the profile injected into the prompt,
ranked on the person's MESSAGE. It holds what their words evoke and nothing about a
subject the turn discovers on the way — the sender of an e-mail the loop just read, a
place named in a document, « the rules I gave you ». Neither the planner nor the ReAct
loop could look such a subject up.

Writing the lookup exposed a defect in the paths that already existed. Three callers
turned a query into memories three different ways, and one did not search at all: the
phone's `recall_memories` lookup and the owner call's context handed their query to the
chat's profile builder WITHOUT a vector, which then served the ten most RECENT memories
whatever was asked.

## Decision

1. **One lookup door** — `domains/memories/search.py`: `embed_lookup` embeds a query as
   a KEY (`is_conversational=False`: the chat triviality patterns collide with real
   names and short questions), `search_memories` serves the owner's live memories above
   the relevance floor, optionally narrowed to categories. The vector is computed before
   a session opens, and the session serves one query (ADR-304). The embedding's cost
   lands in whatever tracking context is active (turn, routine, phone call).
2. **Every existing caller goes through it**: the memory facts of the planner, the
   initiative and the reference resolution (`get_memory_facts_for_query`), the 360°
   person recall, and the phone's lookups (`build_profile_for_lookup` in the memory
   middleware) — the phone now searches instead of listing the most recent memories;
   only when no vector can be computed (provider down) does the recency fallback
   answer, as it always did.
3. **A routable `memory` domain with one read tool**, `search_memories_tool`
   (`memory_agent`): internal, read-only, no OAuth, no HITL. Its bounds are published
   from the sources the tool enforces (ADR-184): the category vocabulary IS the stored
   `MemoryCategoryType`, the result ceiling IS `MEMORY_MAX_RESULTS`, the query has a
   minimum length. The person's `memory_enabled` preference refuses the lookup like it
   refuses the injection; a sensitive or painful memory comes back flagged with its
   usage nuance as an obligation; a failure is classified, never an empty success.
4. **The phone is untouched by construction**: the domain is not in `PHONE_DOMAINS`,
   which already carries the native `recall_memories`.
5. **The skill generator knows it** (`validate_skill.py` `VALID_AGENTS`, the tool
   catalogue): a generated skill may look up what the person told LIA.

## Consequences

- The ReAct loop and the planner can resolve a subject the message did not name.
- The phone call answers « what do I know about X » with X, not with last week.
- The consultation register files the lookup under the `memory` domain (translated in
  the six languages of the treatment labels).
- Proven on real PostgreSQL (`tests/integration/domains/memories/`): relevance order,
  the floor, the category narrowing, the owner isolation.

## Amendment 2026-12-07 — the people a turn designates are looked up for the profile

**Context.** The reference resolver already looked up the memories of each relational
reference (« my brother ») to name the person, then dropped them: the profile the model
reads stayed ranked on the message alone. A long message about something else rarely
comes within the similarity floor of what is remembered of the people it names, so the
answer went on without facts the person had given LIA (production, 2026-12-07: two
memories passed for a message designating three people whose memories the resolver had
just found).

**Decision.**

- `memory_subjects` (`analysis/resolved_references.py`) says who a turn designates: the
  words of every reference the memory resolver resolved, then every person's name the turn
  resolved (`person_name_values`, whoever resolved it). `turn_memory_subjects` reads it
  from the current turn's QueryIntelligence, after the router only.
- `build_psychological_profile(..., subjects=...)` looks each subject up through this
  ADR's door (`search_memories`), under the profile's own bounds (`MEMORY_MAX_RESULTS`,
  `MEMORY_MIN_SEARCH_SCORE`): the floor decides which memories are about the person, the
  maximum only bounds the tokens; no cap of its own. The lookups run after the consent
  check and once the profile's session is closed (ADR-304); a lookup that fails adds
  nothing. Each memory appears once with its best score; usage tracking and the emotional
  state read the union.
- Both modes hand the same subjects to the one builder: the ReAct setup at once; the
  response node completes the profile the router-entry prefetch built before the
  references were resolved, through `profile_for_turn` (`ResponseContextBundle.profile_subjects`
  says whom a bundle's profile looked up; the inline fetch looks them up at once).

- A memory shown several times in one turn counts once beside it: the turn keeps the
  memories whose use it counted (`LiaRuntimeContext.counted_memory_ids`, a live holder
  shared like `turn_engine`). A ReAct turn already built its profile twice (router-entry
  prefetch, loop setup) and counted every memory twice in the figure the settings show.

**Consequences.** A turn designating people pays one lookup per subject (a reference's
vector is usually cached by the resolver; a resolved name is embedded once, under the
turn's accounting) and, when its profile was prefetched, one rebuild. The profile grows by
what is known of those people. Pinned by `test_memory_subjects_profile.py`,
`test_memory_usage_counted_once.py`, `test_response_context.py`,
`test_react_memory_parity.py` and `test_response_node.py`.

## Amendment 2026-12-15 — the voice is offered the domain, the native lookup stands for the search

Decision 4 no longer holds as written
([ADR-423](ADR-423-Every-Agent-Domain-Is-Decided-On-Every-Surface.md)). The `memory` domain is
offered to the voice, for the search of what was SAID in past exchanges
(`search_conversations_tool`, ADR-417). What LIA remembers keeps its one spoken door: the native
`recall_memories` declares that it stands for `search_memories_tool`
(`LiveToolSpec.stands_for`), so the voice rule never derives the catalogue's search beside it.
The person's switch for this domain reads « Past exchanges » on « Mon téléphone », next to the
switch of the native lookup.

## Amendment 2026-12-22 — a turn's answer also reads the facts a judge keeps

**Context.** The profile a turn's answer reads was ranked by similarity alone: the facts
close to the message, above a floor, then those of the people the turn designates
(amendment 2026-12-07). Measured on real turns of one account on 2026-12-22 (read-only,
112 messages, labels by two judges), that search serves a fact the message needs for 8 of
the 26 messages that need one by a strict reading, 10 of 53 by a broad one (31 % and
19 %): a fact about what the message talks about is often not close to its words.

**Decision** (owner decisions of 2026-12-22).

- The profile of a turn's answer is what the searches serve PLUS the facts a memory judge
  keeps among the person's facts nearest to the message: one request to the decision
  provider, one condition a fact
  ([ADR-325](ADR-325-JEV-Bounded-Decisions-With-Hot-Switches-And-Accounted-Fallbacks.md)
  amendment 2026-12-22; one usage, off as shipped; [qualification record](../superpowers/qualification/jev-memory-selection-2026-12/README.md)).
  The judge adds and never removes: every fact a search serves stays served.
- `build_psychological_profile(..., judged=True)` is asked by the two callers of a turn
  alone — `fetch_memory_profile` (the pipeline's profile and the response's completion) and
  `build_memory_profile_block` (the ReAct setup): both engines, one builder. A lookup
  (`build_profile_for_lookup`), the search tool, the voice and the delivery between
  connected people keep the searches' profile.
- The judge's candidates go through this ADR's door: `nearest_facts` reads the facts the
  message's vector ranks — facts alone, a directive being read whole through its own door
  ([ADR-415](ADR-415-A-Fact-Lasts-Or-Passes-And-Directives-Are-Always-Read.md)); no
  similarity floor, since the judge and not a floor says which ones matter; a short
  session of its own, closed before the request leaves (ADR-304); the vector the turn
  already computed for its message. A message with no vector is not judged.
- The judge is called once the profile's own session is closed and the designated people
  looked up, BEFORE the builder's early return: the searches serving nothing is the most
  frequent case, and the one where the judge brings the most.
- A turn builds its profile up to three times (router-entry prefetch, ReAct setup, the
  response's completion): the switches are read once and the judge asked once, both kept
  on `LiaRuntimeContext.memory_judgement`, a live holder like `counted_memory_ids`.
  Builds reaching the judge together wait for one request; a judgement that failed is not
  asked again in the turn.
- Search and judge together stay within the search's own maximum (`MEMORY_MAX_RESULTS`),
  the memories of the designated people included.
- Whatever fails — the provider, the spend ceiling, an incomplete answer, an error in the
  judge's own code — the profile is the one the searches built. The builder turns any
  exception into an empty profile, so nothing of the judge's may raise through it.

**Consequences.** A judged turn pays one short read of the switches, and, while a usage is
on, one read of the nearest facts and one request to the decision provider, on the turn's
accounting; with both usages off it pays the read of the switches alone. An added fact is
recalled (ADR-415 amendment 2026-12-22) and weighs on the emotional state like any served
fact. The debug panel says where each fact of the profile comes from. Known and stated: the
judge reads each fact alone, so a message about a namesake of someone the memory knows
keeps that person's facts. Pinned by `test_memory_selection_profile.py`,
`test_memory_selection.py`, `test_memory_search.py` and `test_react_memory_parity.py`.

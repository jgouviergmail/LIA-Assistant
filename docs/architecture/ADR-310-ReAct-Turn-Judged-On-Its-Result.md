# ADR-310 — A ReAct turn is judged on its result: what the loop sets out to obtain ends obtained or declared, and a declared gap buys a bounded recovery pass

**Status**: accepted — 2026-09-24 (owner decisions: a result-oriented loop that uses every tool it has within bounds; a network run to an unknown host always asks the person; a fact from a fallback source is given with its source; on by default; approach A below)
**Amends**: ADR-248 (a sixth ReAct invariant), ADR-303 (a gap the loop could not close is SAID, with what was tried), ADR-298 (the sandbox as a rung of the ladder — its permission question unchanged), ADR-284 (no attempt count promised; the script rung only where it runs), ADR-184 (the weather tool's date contract published where the loop reads it)

## Context

On 2026-09-23 the owner asked, in ReAct mode on dev: « je veux aller chez mon frère demain en
voiture, comment faire pour arriver à 19h pour l'apéro ? ». The loop found the contact, computed
the route (arrival 2026-09-25 at 19:00), called the weather forecast with `date: "demain"`, and
answered « I could not get the forecast of the 25th — the service sent me the 24th's ». It
stopped by itself after 4 iterations of the 70 its budget allowed. Four causes, each read in the
logs or the code:

1. **The tool answered another question and said nothing.** `_calculate_target_date` read
   English words only — the pipeline's semantic pivot translates the query, the ReAct loop reads
   the person's own words — and mapped any unknown reference to today:
   `{"date_ref": "demain", "target_date": "2026-09-24", "offset": 0}`. Its manifest invited the
   value (« Accepts: temporal reference ('today', 'tomorrow') »). Counter-proof the next minute:
   with `2026-09-25` the tool served the right day. The initiative was misled the same way.
2. **The recovery rules missed the case.** The prompt recovered on an ERROR or an EMPTY result;
   a success that answers another question is neither.
3. **The prompt told the loop to give up on enrichments** (« Never stall the primary intent for
   secondary enrichment »), and the weather of a trip was a cross-check the loop had started.
4. **Nothing named another source, and nothing checked the end.** The loop ended as soon as the
   model called no tool, so persistence rested entirely on how the configured model read one
   sentence — the wrong place, since every slot is configurable and models are interchangeable.

## Decision

**A ReAct turn is judged on its result, by a mechanism in the loop and not only by a sentence
in a prompt.**

1. **What the loop sets out to obtain ends obtained or declared.** Every fact the loop set out to
   obtain — what the person asked for, and each cross-check it started — goes through the
   recovery ladder when it is missing, wrong or unverifiable, and ends either obtained or
   declared in an `<unresolved>` block that closes the final message, one line per fact with the
   rungs tried — never dropped in silence. No block when nothing is missing. A detail nobody
   asked for and nobody looked up is not a gap, nor is a fact obtained from another source: it
   carries that source (`Source: … (fallback)`). The anchor is what the loop DID, because both
   subjective anchors failed on the bench (Consequences).
2. **One reader, one predicate.** `declared_unresolved` (`nodes/react_recovery.py`) reads every
   block, case-insensitively, wherever the model put it; a block runs from the LAST opening
   before its closing — on the runtime proof the model named the tag in its reasoning before
   writing the real block, and read from the first opening the prose between them became twelve
   « facts »; an empty line, the `...` placeholder or a lone « none » in six languages declares
   nothing. `should_recover` is true when the last message is a final answer that declares a
   gap, fewer passes were taken than `REACT_RECOVERY_PASSES_MAX` (default 1, bounded 0-3, `0`
   switches the pass off), and `react_exit_reason` — which it CALLS, never copies — lets the loop
   go on. The router reads it in its « no tool calls » branch.
3. **A node that calls no model.** `react_recovery` removes the draft from the thread at once
   (`RemoveMessage`, the compaction's own mechanism) and appends `{anchor_id, draft, unresolved}`
   to `react_recovery_passes` — declared in `MessagesState`, reset by `react_turn_reset()`, held
   there by the reset guard, which learned the new decider. Removing the draft AT the pass, not
   at finalize, keeps one answer in the thread on every exit of the loop, the draft hand-off to
   the HITL dispatch included.
4. **What the model is shown is transient.** `with_recovery_directives` puts, on every later call
   of the turn, the draft and a directive (`react_recovery_directive.txt`) right after the
   draft's place — after the system messages glued to it, so the turn's context stays after its
   question (ADR-308). Neither is written to `messages`: no later turn reads the directive as
   something the person said, the roles alternate on every provider, and the prefix before the
   anchor is the one the provider's cache already holds. Passes sharing an anchor (a pass whose
   reply called no tool leaves the next draft the same predecessor) are shown together, in the
   order they were taken. The final message after a pass REPLACES the draft, so the directive
   asks for it complete — every finding restated, updated.
5. **The outcome is counted once, and a pass never trades an answer for nothing.**
   `react_finalize` merges `react_agent_result["recovery"]` (`passes`, `outcome`: `resolved`,
   `partial`, `still_unresolved`, `cut`) through `recovery_report`, which keeps the node's
   complexity where the ratchet froze it, and counts `react_recovery_turns_total{outcome}`
   (dashboard 20). A pass that ends with no usable answer — an empty reply, or a budget that
   stops it with calls pending — hands the last draft back as the final message: the draft left
   the thread AT the pass, and a complete answer the turn already had is never replaced by
   nothing (an empty reply is `still_unresolved`, never `resolved`). The debug panel's ReAct
   section draws the passes and their outcome (« Recovery »).
6. **The doctrine that feeds it** (the ReAct prompt's static part): VERIFY — a result counts only
   if it answers what was asked: the right entity, date or period, place, and complete (a list
   the tool says it cut is not); the RECOVERY LADDER — (1) the loop's own call corrected: an
   absolute date, an exact value, a wider window, a relaxed query, what an error payload says to
   fix; (2) another source: a sibling tool, then, for public facts, the web search or page fetch
   tools of the turn's list, the fact marked with its source; (3) the declaration. Never repeat a
   call that already failed with the same arguments; stop when no rung left can bring new
   information. No attempt count is written, because nothing counts attempts per fact (ADR-284).
   The sandbox rung lives in the `<Computation>` block, rendered only when `run_python_tool` is
   bound; a network run to an unknown host still asks the person (ADR-298). The response prompt
   states a fallback fact with its source, and a declared fact as missing with what was tried —
   never an estimate.
7. **Absolute dates.** The ReAct, pipeline planner and initiative prompts resolve every relative
   date or time expression, in any language, against the current date and timezone of their
   context into ISO 8601 before a tool parameter is written; the ReAct exemplar passes ISO
   values.
8. **A tool never replaces a value it cannot read.** The weather forecasts refuse an unreadable
   date with `ToolErrorCode.INVALID_INPUT` and a technical English message naming the value, the
   accepted format and the person's current date (`tools/weather_dates.py`, extracted —
   `weather_tools.py` shrank from its frozen 922 lines to 820). The contract is ONE constant,
   `FORECAST_DATE_DESCRIPTION`, read by the manifest AND by both `@tool` signatures: the loop
   binds the `@tool` schema, never the manifest, which is how the manifest's promise had never
   reached it. The English words and localized absolute dates are still read, never published.

## Consequences

- **Measured on the bench** (2026-09-24, `task react:recovery:measure`: eight scenarios of
  deterministic stub tools through the loop's own functions — the system prompt builder, the
  predicate, the transient directive, the outcome — on three model families with distinct cache
  mechanisms, deepseek-flash at `none`, gpt-6-luna and gemini-3.7-flash at `low`, three
  repetitions each, the final doctrine against the one it replaces with everything else equal;
  144 runs for the comparison, 1.26 USD for every run of the work, no Anthropic call):
  - facts obtained on the seven obtainable scenarios: **58/63 against 50/63** (deepseek-flash
    21/21 against 18/21, gpt-6-luna 18/21 against 16/21, gemini-3.7-flash 19/21 against 16/21);
  - the incident's own shape — a trip whose weather is a cross-check, today's forecast served
    first: the right day obtained **7/9 against 3/9**; a run that called the forecast and ended
    without the right day **0/9 against 5/9**; the wrong day stated as tomorrow's, 0 in both; 2
    runs of 9 did not check the weather at all, which stays the loop's choice;
  - a clean control turn: no pass and no extra call on any family. The static prompt grew by 388
    tokens (1,654 → 2,042, o200k), read from the cache where the provider's prefix cache works,
    paid in full where it does not;
  - every source failing: the gap declared 9/9 with the rungs tried, one pass each, then
    concluded — at 5.6 tool calls per run against 3.3, and 6 identical failing calls repeated
    against 0: the price of a bounded second effort, which the loop guard (ADR-170) bounds;
  - two passes recovered a fact their draft had declared missing (tomorrow's forecast; a meeting
    found once the search was relaxed); three were spent by one family declaring a fact it held
    from a web search « not confirmed by the official source »;
  - a fallback source was named in 6 runs of 9 against 0.
- **Three wordings and one parser were corrected by measurement before acceptance.** « One line
  per fact the answer needs » made two families of three declare wind and rain on the clean
  control, a pass each that could change nothing. « A fact the answer cannot do without » let 4
  replays of the incident in 9 drop the wrong-day forecast without a word (one wrote « not a fact
  the answer depends on »). « Conclude again » made a model rewrite its draft as a list of gaps,
  and the list of appointments it held never reached the answer. And on dev a model NAMED the
  tag in its reasoning before writing the real block: read from the first opening, the prose
  between them became twelve « facts ».
- **Runtime proof on dev** (a dedicated proof account, ReAct mode): « Quel temps fera-t-il à Lyon
  demain ? » passed `date: "2026-09-25"` to the forecast (`target_date 2026-09-25, offset 1`,
  against `demain` → 2026-09-24 on 2026-09-23) and took no pass. The incident's own question, on
  an account with no contacts connected, climbed contacts, other contacts, the agenda and the
  location, took one pass (`react_recovery_pass_started`, then the mailbox and the drive, sources
  it had not tried), and settled `still_unresolved` with the gaps said and the rungs listed —
  one answer in the thread.
- A turn with a declared gap costs at most `REACT_RECOVERY_PASSES_MAX` passes of at least one
  model call each, under every existing budget: iterations, compute and tool time, ADR-170's
  repeated-call guard, the sandbox's runs per turn. A provider failure on a pass's call fails
  the turn like any other iteration's call would: the draft is in the turn's record, not in an
  answer.
- **The final cold review found three defects before acceptance**, each closed by a failing test
  first: two passes on one anchor were shown in reverse order (reachable for any
  `REACT_RECOVERY_PASSES_MAX` of 2 or 3); an empty reply after a pass lost the draft and was
  counted `resolved`; and the debug panel the Decision promised never read the outcome. The
  lone « none » is also read in the forms the six languages write it (`无。`, `—`, `nessuna`,
  `keins`).
- Deferred, stated: the pass is not drawn in the progress panel (it has no display metadata);
  a turn that took a pass and then prepared a draft for confirmation settles through the HITL
  hand-off and is not counted by the outcome metric; a PAST ISO date is still served by the
  weather tool from today onward, which the VERIFY rule treats as an obstacle.
- The draft may already have been streamed to the progress panel as reasoning; it only leaves
  the thread. The response prompt's static part changed, so its cached prefix is written again
  once at deployment.
- A model that never writes `<unresolved>` gets no pass — the behaviour before this ADR; on
  every-source-failing the declaration rate was 9/9.
- Dollars are not comparable across two runs on DeepSeek, whose tariff has hourly windows
  (off-peak at half price): the two doctrines ran on either side of one. Calls and tokens are.
- Not measured: Anthropic (no credit for this work — unit tests only).

## Rejected

- **Doctrine only**: the prompt already had a recovery rule and it did not fire; persistence
  would stay whatever each configured model makes of a sentence.
- **An independent verifier**: the strongest detection, but one more model call on every ReAct
  turn (cost, one to three seconds) and a second authority on « is the answer complete ».
- **« The facts the answer needs » and « a fact the answer cannot do without »** as the anchor of
  a declaration: both measured and replaced (Consequences).
- **A multilingual reader of relative dates**: a second authority on languages, when the model
  holds both the date and the language.
- **A per-fact attempt counter**: the loop cannot tell which call serves which fact.
- **Persisting the directive as a message**: later turns would read it as the person's words.
- **A second lookup to confirm a fallback fact**: owner decision — the fact carries its source.
- **Recovery in pipeline mode**: out of scope; the date contract serves both modes.

## References

- `apps/api/src/domains/agents/nodes/react_recovery.py`, `nodes/routing.py`, `nodes/react_nodes.py`,
  `graph.py`, `models.py`, `utils/react_budget.py`
- `apps/api/src/domains/agents/prompts/v1/react_agent_prompt.txt`,
  `react_recovery_directive.txt`, `react_computation_prompt.txt`,
  `response_system_prompt_base.txt`, `initiative_prompt.txt`, `smart_planner_prompt.txt`
- `apps/api/src/domains/agents/tools/weather_dates.py`, `tools/weather_tools.py`,
  `weather/catalogue_manifests.py`
- `apps/api/src/infrastructure/observability/metrics_react.py`, dashboard
  `20-react-browser.json` (« Recovery Passes (by outcome) »)
- `apps/api/scripts/react/measure_recovery.py`, `task react:recovery:measure`
- [ADR-248](ADR-248-React-Memory-Parity-And-Progress-Earned-Budget.md),
  [ADR-303](ADR-303-Tool-Failure-Restitution.md), [ADR-298](ADR-298-Sandbox-Egress-Toolbox.md),
  [ADR-284](ADR-284-Prompt-States-What-The-Code-Enforces.md),
  [ADR-184](ADR-184-Published-Bounds-And-Non-Prescriptive-Verdicts.md),
  [ADR-170](ADR-170-React-Compute-Budget-And-Loop-Guard.md),
  [ADR-308](ADR-308-ReAct-Cross-Turn-Prompt-Cache.md)

## Amendment 2026-11-05: the honesty directive judges the turn too

« The call corrected » is the first rung of the ladder, and the failures directive now agrees: a
failure answered by a later call of the same tool no longer reaches the response, each success
answering one failure. What was set out and not obtained stays declared by the loop itself. See
[ADR-370](ADR-370-A-Page-The-Model-Writes-Runs-In-The-Chat-In-The-Strictest-Frame.md).

## Amendment 2026-11-14: the fallback mark says what the loop did

On dev, on 2026-11-14, a ReAct turn asked for an illustrated presentation on the history of large
language models told the person that its chronology « repose sur une recherche web unique, faute
d'autre source disponible ». The turn's checkpoint holds the 78 tools it bound: Brave's web and
news search, the unified search (Perplexity, Brave and Wikipedia in one call), a page fetch, two
encyclopedia tools and thirteen MCP tools among them. Nothing the loop called had failed. It
searched once (Perplexity, ten citations; the doctrine asks for no second lookup), generated the
deck, and wrote « Source : Perplexity (…) — fallback, aucune autre source disponible ». The
response, bound to state a fallback fact with its source, said it, though it held five Brave
results from its own knowledge enrichment.

The cause was one sentence of the final-message rules: « A fact obtained outside the tool
dedicated to its domain carries its source: "Source: <site or tool> (fallback)" ». It hung the
mark on a JUDGMENT (which tool is dedicated to this fact's domain?) that a public fact cannot
answer, where Decisions 1 and 6 tie it to the ladder: a fact obtained from another source, once
the first did not deliver it, carries that source. Given a mark nothing had earned, the model
wrote a reason for it. The bench could not see the defect: no scenario held a public fact a web
search delivers first, and it read `(fallback)` with its parentheses, a form the incident did not
write.

**Decision.** The mark says what the loop did, in both places that speak of it. The ladder's
second rung: « The fact carries the source you used, marked (fallback). » The final message: « A
fact obtained from another source after the tool you called for it did not deliver it carries its
source: "Source: <site or tool> (fallback)". A fact the tool you called for it delivered — a web
search included — carries its source without the mark. » A third sentence, « Never write that no
other source was available. », was measured with these two and then withdrawn (below): the
prompt forbids no sentence about the other sources. « Did not deliver » is the ladder's own word: it covers a failure, an empty, partial
or unverifiable result and an answer to another question, and every later rung — the second, or
the sandbox's when `<Computation>` adds it. One consequence is deliberate: a fact the web
delivered first while a dedicated tool was bound and never called is no longer marked; whether
that tool should have been called first is the plan's question (the Workflow's PLAN step), not
the mark's. The response prompt is unchanged: it states what the data marks, and the data no
longer marks a first source. Pinned by `test_the_fallback_mark_follows_what_the_loop_did`.

**The bench learned the case.** `public_web_first` replays the incident's shape: a deck on a
public subject, with a web search, an encyclopedia and a document tool, every one answering, so a
mark there is false by construction (without `--bind-catalogue`, whose neutral answers would make
a later web search a true fallback). The readers (`marks_fallback`, `claims_no_other_source`) are
French and English, as the bench's answers are: a mark is the prompt's word, parentheses or not,
or a French name for a fallback source, anywhere, and an ordinary word (« repli », « en
remplacement ») or a failure report only on the line naming a source, never when negated on
either side; a claim says no other source was available, never what the turn consulted or what
no source said. A run's facts are looked for outside its declared gaps, each block read from the
last opening before its closing, as production reads it. Each run records its reasoning level,
the lines carrying either reading (`marked_lines`) and its whole final message (`final_text`),
so that every count below can be read again line by line. Pinned by
`apps/api/tests/unit/scripts/test_react_recovery_measure.py`.

**Measured** (2026-11-14, `scripts/react/measure_recovery.py`, the script behind `task
react:recovery:measure`, run inside the dev API container; the final sentences against their
predecessors through `--baseline-prompt`, everything else equal; deepseek-flash, gpt-6-luna and
gemini-3.8-flash at `low`, recorded on every run; 120 runs, 0.34 USD; every count below re-read
from the kept final messages with the readers above; no Anthropic call; the forbidding
sentence was part of the doctrine measured):

- `public_web_first`, 24 runs a doctrine (deepseek-flash, the incident's family, 12): a source
  that had answered marked as a fallback, nothing having failed, in 2 runs before (both
  deepseek-flash, on some of the facts its first search or the encyclopedia had delivered); in
  none after.
- The substitution said where it is due, `dedicated_down`, 18 runs: 15 before, 17 after
  (gpt-6-luna 3 of 6, then 5; the two other families 6 of 6 in both).
- « No other source available » did not go down: 1 run of 42 before (a declared gap), 6 after,
  all deepseek-flash: twice a remark that « the only accessible pages » or sources were the
  example domains, once beside a due fallback mark (« aucune source indépendante trouvée »), and
  three times in the reasoning or a declared gap. Every one came after both of the bench's sources
  had been tried, so true in a bench binding two; the new sentence forbidding it is not reliably
  obeyed. At this size the rise is not significant, but it is not a reduction.
- The forbidding sentence compared alone (same day, the prompt with it against the prompt
  without it through `--baseline-prompt`, deepseek-flash at `low`, `dedicated_down` and
  `public_web_first`, 24 runs an arm, 0.055 USD): the claim in 1 run of 24 with the sentence,
  in 2 of 24 without — a declared gap listing the rungs tried, or a remark that the bench's
  example domains were the only sources, each true there. No effect is measurable either
  way, so the rise above was not the sentence's doing; a source that had answered was marked
  as a fallback once in 12 `public_web_first` runs with it, never without, and the due mark
  was written 12 times of 12 in both. **The sentence is withdrawn**: no code enforces it
  (ADR-284), it forbids a statement that can be true — the ladder's own declaration names
  the rungs tried — and it buys nothing that was measured.
- Recovery passes: deepseek-flash declared gaps in 1 run of 6 before and 4 after on
  `dedicated_down` (twice the hours it held, as unconfirmed by the place provider, twice details
  nobody asked for), and in 4 runs of 12 before and 9 after on `public_web_first` (location,
  collections, attendance, the founder's biography: details it chose to look up; once an
  independent check of the chronology it held). An exploratory series on the sentence's first
  wording found the opposite on `dedicated_down` (6 runs of 9 before, 2 after) and no difference
  on `public_web_first` (13 of 18 in both): at six to eighteen runs a family, an effect on passes
  is not measurable, and none is claimed.
- Answers obtained: `dedicated_down` 18 in both; `public_web_first` 23 before, 22 after, the
  difference gpt-6-luna's: before, one run wrote an outline to complete without searching; after,
  one run gave the dates as provisional and one ended on a client exception raised inside the
  model call (`TypeError: 'tuple' object is not callable`), unrelated to the prompt and left for
  its own investigation.
- `control`, 18 runs each: no mark, no claim, no pass, one call, every forecast stated, in both.
- The static prompt grew by 41 tokens (o200k) with the three sentences, 32 once the third
  was withdrawn, measured on a working tree that holds other pending edits to the same
  prompt; its cached prefix is written again once at deployment.

The exploratory series (144 runs, 0.44 USD) is otherwise not quoted: its reader counted the
English token alone, missed one family's French marks, and cut a final message at the first
mention of `<unresolved>`. The bench reproduces the incident rarely: the turn held 78 tools and a
production context, which `--bind-catalogue` cannot replay for this scenario. « After » is a
sequence: when the dedicated tool and a web search go out in one batch, a literal reading leaves
the web's fact unmarked. The old sentence met that case three times on `dedicated_down` and marked
it each time; no final run after the change batched the two, so how the new one reads it is not
measured. The decision rests on the mechanism; the measurement shows that the final sentences mark
no first source in 24 runs where the old one marked two, and take no due mark away where the
calls followed one another.

## Amendment 2026-11-24: the loop's reasoning never leaves the loop

In production, on the morning of 2026-11-24, six time routines of ten finished
`scheduled_action_executed_success` with `response_length: 0`, and no answer reached the chat.
The owner had moved the `response` slot from deepseek-flash to Claude Haiku 5.5 overnight (`low`,
thinking omitted, the configuration that had served the response from 2026-10-12 to 2026-11-10).
Every empty answer stored in the checkpoint carries `stop_reason: refusal`; replayed through the
SDK's beta surface, which `langchain-anthropic` does not carry over, each one names
`stop_details.category: reasoning_extraction`, « the Terms of Service restrictions on reverse
engineering or duplicating model outputs ». The same refusals had already made the slot leave
Claude on 2026-11-10 (Sonnet 5.5, 05:05 and 21:43), and the `react_agent` slot between 2026-11-18
and 2026-11-22 (calls with no output at the routines' hours).

The cause is the final-message rule of `react_agent_prompt.txt`: « Wrap all internal reasoning,
loop planning, and observations inside `<thought>...</thought>` tags. » A loop on a model that
writes its reasoning as text (deepseek-flash here) did, the final `AIMessage` kept the blocks in
`messages`, and every later model-bound history read them back as earlier assistant turns: the
response's, the loop's own cross-turn history, the post-response extractions, the compaction. All
seven histories read from production held one to six such turns. A conversation whose assistant
turns reproduce reasoning is what the vendor refuses. The instruction alone is not the trigger:
Claude, given the prompt and a plain question, wrote no `<thought>` (its reasoning stays in its
native thinking) and was never refused. *(With the loop's tools declared, it is: amendment
2026-12-22.)*

**Measured** (2026-11-24, budget 0.50 EUR granted by the owner, 0.222 USD spent; Claude Haiku 5.5
in the production request shape: adaptive thinking omitted, effort `low`, the binding-control
beta; the history prepared by the response node's own code from each run's checkpoint, a reduced
system prompt — identity and the HTML directive; read-only on the database):

- four refused turns, sent as they were: 8 refusals in 9 sends, every one `reasoning_extraction`
  (one block in the history is enough: the 05:05 turn held one, refused once in two);
- the same turns with the blocks removed from the assistant turns: 9 answers in 9;
- on dev, a synthetic history of three short turns, no personal data: 3 refusals in 3 with the
  blocks, 3 answers in 3 without; the ReAct prompt itself with a plain question: 3 answers in 3;
- the four refused turns through the fixed path (the turn-start repair applied by the production
  reducer, then the response node's preparation): 8 answers in 8 with this module, 12 in 12 with
  its first version, no block left.

Why it began on 2026-11-10 cannot be read from here: from 2026-10-12 the loop already ran on
deepseek-flash while Claude answered, about 800 responses without one empty output, and the
histories of that time are no longer kept. The date points to the vendor's classifier, not to a
change in LIA.

**Decision.** What the loop wrote as reasoning stays in the loop. The two grammars of the final
message live in one module (`nodes/react_final_message.py`): `UNRESOLVED_BLOCK`, read by the
recovery and the metrics, and the scratchpad. One function says what a scratchpad is and removes
it (`without_scratchpad`): a closed block read from its last opening before its closing — the rule
`<unresolved>` follows — whatever its case, a block nested in a block going with it (bounded
passes, so the time stays linear); an opening never closed is left alone, since nothing says
where it ends; nothing else of the text changes. An `<unresolved>` declaration written inside the
reasoning is kept. `scratchpad_repairs` turns it into reducer operations: a same-id replacement
that keeps the calls, the provider metadata and the model view, a text block left empty dropped,
and a removal for a message that held nothing else and calls nothing — an empty assistant turn is
one more thing a provider refuses. It is applied where the loop's messages leave it:

- its exit, `react_finalize_node`: the answer handed to the synthesis is the one without the
  reasoning, and the turn's messages are repaired by id, so the thread keeps what any later model
  may read;
- its draft hand-off, `react_call_execution._draft_update`: a draft ends the loop without the
  finalize node (the turn goes to the confirmation, then the response), so the same repairs leave
  with the call's result;
- the turn start, `router_node_v3`: what a checkpoint written before this amendment still holds,
  mended before any model of the turn reads it, composed with the dangling-call repair into ONE
  list of operations (`turn_start_history_repairs`) so one message gets one operation.

Inside the loop, the recovery pass shows its draft again to every later call of the turn as an
assistant message: the record keeps it without its reasoning, and « is there an answer » is judged
on what remains, so a pass ending on reasoning alone hands the turn's draft back as it did on an
empty reply. Only an assistant message is touched; the words a person or a tool wrote are theirs.
A closed `<thought>` block is removed from every assistant message, whoever wrote it: an answer
that quoted one loses it from what later models read, the archive the person reads unchanged (none
in the 30 days of production answers read on 2026-11-24).

The turn start alone counts what it mends, on
`langgraph_history_repairs_total{shape="reasoning_scratchpad"}`, read by the existing « History
Repairs » panel: the loop's exits remove reasoning as a matter of course, so the count says a
message reached a later turn with it. It falls to zero once the old checkpoints are mended; one
that does not means a writer still leaves reasoning in the thread.

The prompt is unchanged. The tags are what makes the removal exact, findings outside and
reasoning inside; dropping the instruction would change what the loop writes and is a decision to
measure on its own *(dropped since for the models that may decline it: amendment 2026-12-22)*. After the loop, nothing read the reasoning: the response prompt never
mentioned the blocks, and the declarations are kept.

**Rejected.** Stripping the blocks at each reader: eight readers through three projection
functions, and a ninth would leak again. Removing the loop's answer from the history: its findings
are context the later turns read. The vendor's `fallbacks`, which serve a refused request with
another model: an answer, and the cause still in the thread. A refusal of any other kind is said,
not shown as an empty success: ADR-303's amendment of the same day.

Pinned by `apps/api/tests/unit/domains/agents/nodes/test_react_final_message.py` (the scratchpad and
its linear time on hostile input, the repairs, the composition through the real reducer and the
response node's preparation, the loop's exit through the real reducer, the recovery pass, the draft
hand-off, the count at the turn start alone, the prompt naming the tag the code removes) and
`test_router_state_isolation.py::TestRouterRepairsAnEarlierLoopsReasoning`.

## Amendment 2026-12-12: a pass the code forces needs a failure the turn can act on

The predicate still calls one function, `should_recover`, and a declared gap still buys a pass.
What the CODE observes is narrower ([ADR-336 amendment 2026-12-12](ADR-336-Requested-Outcomes-Checked-Against-Canonical-Observations.md)): a started
read that failed forces a pass only when its error code leaves the turn a chance
(`FAILED_READ_LEAVES_A_CHANCE`) and no later read of the same tool answered it. Measured in
production before: 9 of the 18 passes the code forced followed a refusal of LIA's own limiter,
none recovered; and a pass that corrected the call was reported `still_unresolved`.

## Amendment 2026-12-22: the written reasoning is asked only where it may be, and a declined reply ends the loop

**The defect.** Some generations of Claude may decline a request whose prompt asks them to write
their reasoning in their answer: an HTTP 200, no answer, category `reasoning_extraction`. The
loop's prompt asks for it (`<thought>`). The amendment of 2026-11-24 took those blocks out of the
history and kept the instruction, a plain question having been answered three times of three. That
measurement declared no tool. With the tools, the instruction is what is declined:

| Measured on 2026-12-22 | Declined |
|---|---|
| Opus 5.6, the loop's prompt and its tools | 3 of 3 |
| the same without the instruction | 0 of 2 |
| loop calls of production since 2026-12-07, on the Claude models in service | 14 of 314 |
| the same in development | 12 of 575 |
| loop calls on the other providers, production and development | 1 of more than 6 300 |
| browser agent, same instruction, production and development | 0 of 883, 264 of them with the thinking off |

What the history holds does not explain it: of 155 loop calls read in the checkpoints, the 126 with
no `<thought>` before them hold the 7 declined ones.

Nobody was told. The empty reply entered the thread and passed for the loop's answer; the response
node then answered, 14 times of 14 in production, without saying that the loop had stopped.

**Decision.**

1. **The instruction is written only for a model that may receive it.**
   `claude_surface.refuses_written_reasoning` holds the vendor's fact, one column per generation;
   `llm_config_helper.may_write_its_reasoning` reads the slot; `prompts/scratchpad.py` renders the
   three passages of the two prompts that carry them, the loop's and the browser agent's. These
   models think on their own, and « Change the prompt » is the vendor's remedy. For every other
   model both prompts are what they were, to the byte.
2. **A slot whose thinking is off keeps it**: the block is then the only deliberation its model
   has. The vendor exempts no setting, so this is a known risk, taken on 0 refusals in 264 calls.
3. **A declined reply is not a reply** (`react_output_guard.model_call_update`). Nothing of it
   enters the thread and none of its calls runs. The loop ends on `output_refused`: the answer says
   it was interrupted, the decision register and the turn's panel say why, and
   `react_output_refused_total{reason}` counts it. Nothing asks again: the same request is usually
   declined again.
4. **A call whose arguments did not read is answered where it was written**
   (`utils/unreadable_calls.py`). LangChain files it apart (`invalid_tool_calls`), where neither
   loop looked: the words announcing the call became the answer (production, 2026-07-28, in a
   sub-loop). It is now a call that never ran, with an answer that says so, and the model writes it
   again.

**Not measured.** What the loop's answers gain or lose without the written reasoning on these
models. `measure_recovery.py --baseline-prompt` compares the two, and says a declined reply apart
from an empty one.

**Rejected.** Dropping the instruction for every model: where a model does not think on its own, it
is its only deliberation. The vendor's `fallbacks`: « No fallback model is recommended » for this
category.

Pinned by `test_written_reasoning.py` (the two prompts byte for byte, the column of each
generation, every bench that loads these prompts), `test_react_output_refusal.py` and
`test_react_unreadable_call.py`.

## Amendment 2026-12-25: a sentence saying nothing is missing declares nothing

**The defect.** The prompt asks for no block when nothing is missing. A model writes one all the
same, and says so in a sentence: « Aucun élément manquant pour le premier trimestre. » The reader
knew the bare words (« none », « aucun »), so the sentence was a gap and bought a pass that had
nothing to find. Of the 33 distinct blocks kept from the real turns of ADR-428's bench, 12 were
one of these; 17 named a gap; 4 were already read as empty.

**Decision.** `declared_unresolved` reads such a sentence for what it says, in the six languages:
a negation, at most three plain words, « missing » or « unresolved », then nothing or a
complement; or a bare « none » that ends its sentence. Everything else stays a gap, because a pass
for nothing costs less than a gap nobody looked for again: a word that introduces another thing
(« no access to the missing statement »), what was done (« no missing statement was found »), an
exception anywhere in the line (« nothing missing except April »). Replayed on the 33 blocks: the
12 sentences are silent, and the one real gap that opens on a negation (« Aucune donnée pour
avril… ») is kept.

**Not changed**: the prompt. The line that asks for no block is already there; another wording
would have to be compared over alternated runs. Pinned by
`test_a_sentence_saying_nothing_is_missing_declares_nothing` and
`test_a_gap_that_opens_on_a_negation_stays_declared`.

**The same day, the directive of a pass says who reads the draft: nobody.** On one of those turns
the answer that replaced a draft told the person that « ma réponse précédente affirmait ce
contrôle sans l'avoir fait ». The directive said the final message replaces the answer above, never
that the person had not seen it, and what it forbade was to speak of the pass alone. It now says
both (`react_recovery_directive.txt`), pinned by `test_react_recovery_doctrine.py`.

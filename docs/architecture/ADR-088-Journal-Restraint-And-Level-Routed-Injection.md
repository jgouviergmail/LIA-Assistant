# ADR-088: Journal Write Restraint + Level-Routed Operational Injection + ReAct Directive Coherence

## Status

Accepted — 2026-06-02. **Amends (does not supersede) [ADR-079](ADR-079-Stratified-Journal-Consciousness.md)**: it keeps the stratified-consciousness architecture (levels, epistemic status, deferred self-evaluation, portrait diffusion) and refines how levels are *written* and *read*.

## Context

After [ADR-079](ADR-079-Stratified-Journal-Consciousness.md) shipped the stratified journal, real usage surfaced a quality regression: the assistant produced journal entries that were frequently useless or actively harmful, without any clear user signal. Two reproducible failure modes:

1. **Surface over-generalisation** — a single short user message produced a standing directive ("WHEN the user writes briefly → DO answer briefly without detail"), which then stripped detail out of every later answer. Message length is not a request for less content; the inference is a non-sequitur.
2. **Capability hallucination** — after a tool returned empty, the assistant wrote a directive asserting it lacked access to the user's data ("I have no access to the user's personal data"), which then made it refuse to even try on later turns.

Root-cause analysis (reading both write prompts and the read path) found a **systemic production bias amplified by an indiscriminate read path**:

- **Write side, both prompts push production, not grounding.** The extraction prompt (`journal_introspection_prompt.txt`) opened with "most conversations do not warrant entries" but spent ~300 lines pressuring the model to extract signals ("L0 sweep", "0-`learnings` is a red flag", "favor under-produced themes", a distribution target). The consolidation prompt was worse: STEP 5 *mandated* L2 synthesis ("you MUST do ONE of", "red flag: 5+ consolidations producing zero L2 — be more proactive"). The extraction model is a low-reasoning `mini`; it obeyed the loudest, most concrete instructions — all of which pushed volume.
- **No grounding or validity bar.** Nothing required an entry to rest on an explicit user signal, nor that the directive be safe to obey blindly. The `WHEN → DO BECAUSE` format manufactured plausible-but-wrong rules from one occurrence, with a fabricated `BECAUSE`.
- **No capability grounding.** Nothing forbade directives about the assistant's own access/tools, so an empty tool result became an enshrined self-limitation.
- **No level discipline at the read path.** `build_journal_context` (`repository.search_by_relevance` + `get_recent_for_user`) filtered by user/status only — it injected **L0, L1, L2, L3 mixed** into operational prompts under the header "BEHAVIORAL DIRECTIVES". So an ambiguous **L0 raw observation** was presented as a directive to apply, and **L3 facets** were injected raw *and* again via the compiled portrait (redundant, mis-labelled).
- **Cross-mode asymmetry.** In pipeline mode, directives reach the planner (reasoning) and response. In ReAct mode, the reasoning loop received only the L3 portrait brief — never the per-turn L1/L2 directives, which reached only the final `response_node`. A procedural directive ("verify Y before acting") therefore steered the plan in pipeline mode but not the tool-calling reasoning in ReAct.

These compound along an **amplification path**: a weak inference → a mis-grounded L1 → consolidation *forces* it into an L2 synthesis → the L2 feeds a portrait facet → the portrait is diffused to every channel. One bad inference can contaminate all surfaces.

The intent of the feature ([ADR-057](ADR-057-Personal-Journals.md), ADR-079) is the opposite: an *organ of operational meta-cognition* that builds **accurate** understanding over time. The levels were defined (L0 raw, L1 directive, L2 pattern, L3 portrait) but had **no operational meaning at read time** — they were cosmetic except for the portrait.

## Decision

Refine the journal along three coherent pillars. Guiding principle:

> **Keep the discriminators and discovery mechanisms (they improve correctness); remove the quotas and mandates (they force production). Give each level a distinct role at read time: L0 = private feedstock · L1/L2 = behaviour · L3 = portrait.**

### Pillar 1 — Write discipline: grounding over production

- **Extraction prompt rewritten restraint-first** (`journal_introspection_prompt.txt`, ~311 → ~150 lines). Default output is `[]`. An L1 requires BOTH (a) **grounding in an explicit user signal you could quote** (a correction, a stated preference, a behaviour visibly repeated in the conversation) and (b) **being safe to obey blindly** (it makes a future response better, never worse). Generic **hard prohibitions** name the error *classes* — never assert a limit on your own capabilities/access/tools (the toolset evolves; an empty result means "not found this time"), never generalise from a single surface feature, never project a third party's trait onto the user. **L0 is a capped release valve** (at most one per turn, default zero; private, never injected; feeds consolidation). A maintenance carve-out makes explicit that the "write nothing" default governs *creation* only — pruning, confidence demotion, and `evidence_outcome` signalling stay welcome.
- **Consolidation prompt de-pressured** (`journal_consolidation_prompt.txt`). STEP 5 keeps the topic-clustering *scan* but makes L2 synthesis **conditional on genuine convergence** ("zero L2 is the correct outcome when no convergence exists; a forced or spurious L2 is worse than none"). STEP 1 dedup keeps its aggressiveness on true duplicates but adds a guard: *never merge two directives that prescribe different actions*. Self-audit and Section 2 lose the theme-distribution targets and keep only the classification discriminators. L0→L1 promotion now requires **recurrence** (an isolated one-off L0 is not promoted).
- **Analyst persona aligned** (`journal_analyst_persona.txt`): the "thematic diversity" production nudge becomes a neutral discriminator note; the quality gate is hardened and made generic ("write only what is TRUE, GROUNDED, and SAFE to obey blindly; never assert a limit on your own capabilities/access/tools").

### Pillar 2 — Level-routed operational injection

The operational read path now carries **only L1/L2 behavioural directives**. L0 (private feedstock) and L3 (already carried by the compiled portrait) are excluded.

- New domain constant `JOURNAL_OPERATIONAL_INJECTION_EXCLUDE_LEVELS = ["L0", "L3"]`.
- `JournalEntryRepository.search_by_relevance` and `get_recent_for_user` gain an optional `exclude_levels: list[str] | None = None` parameter. **Default `None` preserves the current behaviour** — extraction and consolidation call the repository directly and must keep seeing every level.
- `build_journal_context` (the single operational chokepoint: response, planner, heartbeat, reminder, react) excludes the configured levels **by default**, so all existing call sites are fixed without modification. An explicit `exclude_levels=[]` re-enables all levels.

This makes the levels operationally meaningful at last: an ambiguous L0 can no longer masquerade as a directive, and L3 is no longer double-injected.

### Pillar 3 — ReAct procedural coherence

The ReAct reasoning loop now receives the L1/L2 directives, closing the cross-mode gap.

- `react_setup_node` injects, **once at setup**, a bounded set of L1/L2 directives via `build_journal_context` (its own DB session, query = last user message), as a `SystemMessage`. L0/L3 are excluded by the Pillar-2 default.
- The cap is **by count, not by characters** — `JOURNAL_REACT_CONTEXT_MAX_ENTRIES` (new setting, default 3) injected **in full** (`truncate_to_budget=False`), so a directive is never cut mid-sentence. Size is naturally bounded (`N × max_entry_chars`). Set to 0 to disable (portrait only).
- **Deferred self-evaluation stays anchored to `response_node`** (where `injected_journal_ids` is persisted, in both modes) — it is not duplicated in ReAct.

## Architecture

The two distinct read moments, now disambiguated:

| Read moment | Reader | Levels seen | Mechanism |
|---|---|---|---|
| **Operational injection** | response · planner · heartbeat · reminder · **react** | **L1 + L2** only | `build_journal_context` (excludes L0/L3 by default) |
| **Portrait diffusion** | every flow LIA speaks through | **L3** synthesis | `build_journal_user_model_block` (unchanged) |
| **Maintenance read** | extraction · consolidation | **all levels** | repository called directly (`exclude_levels=None`) |

## Storage changes

**None.** No schema change, no migration. The `level` column from ADR-079 is reused; this ADR only changes how it is read and written.

## Consequences

### Positive

- **Kills the two reported failures at the source**: the grounding bar + generic capability prohibition stop ungrounded and capability-asserting entries; runtime validation confirmed sober output (3/4 conversations wrote nothing; the one entry was an L1 grounded in a quoted user statement).
- **Levels finally mean something operationally**: L0 feedstock and L3 portrait no longer pollute behavioural injection; the amplification path is cut at the read stage even when a weak entry slips through.
- **Cross-mode coherence**: ReAct reasoning is now guided by the same directives as the pipeline planner.
- **No truncation in ReAct**: count-capped, full-entry injection; intuitive to calibrate.
- **Zero migration, minimal blast radius**: the operational exclusion is centralised in one function; extraction/consolidation are untouched by construction (default `None`).

### Negative / Trade-offs

- **Sobriety over richness (deliberate bet)**: fewer directives are written and injected. The portrait (always present) carries the relational dimension; richness accrues over time through consolidation. If the journal proves too thin, the lever is to relax via `confidence` (allow reasoned low-confidence inference), not to re-introduce production pressure.
- **L0 promotion yield is unproven**: an isolated L0 that never recurs ages out unused; its primary value is to absorb the L1 over-generalisation pressure, not necessarily to be promoted. Bounded by the per-turn cap and consolidation GC.
- **Capability guard is prompt-only (by choice)**: no structural output filter was added, to avoid over-engineering and a brittle hardcoded tool list. Mitigated by the generic prohibition plus natural attrition (isolated → not promoted → GC'd). Not airtight; observed in production.
- **Minor double `injection_count`**: a directive may be injected at both `react_setup` and `response_node` in one ReAct turn (+2). Acceptable — it reflects real usage.
- **Behavioural discontinuity for existing users**: L0/L3 raw entries that were being injected stop being injected; `journal_zero_injection_age_days` will shift.

## Alternatives Considered

1. **Structural capability filter** (regex/classifier rejecting capability-denial entries before persistence, mirroring the UUID-hallucination filter): rejected as over-engineering. The generic prohibition + level attrition is sufficient for now; revisit if production shows leakage.
2. **Character budget for ReAct injection**: rejected — a char budget truncates a directive mid-sentence, which is worse than absent. A count cap with full entries is predictable (`N × max_entry_chars`) and intuitive.
3. **Full rewrite of the consolidation prompt** (symmetric to extraction): rejected. Its dedup, reclassification audit, epistemic lifecycle, and portrait steps are sound; only the production mandates needed removal (done as coherent block rewrites of STEP 5 / self-audit / Section 2).
4. **Keep injecting all levels and only fix the prompts**: rejected. The L0-as-directive injection is a read-path bug; a prompt that promises "L0 is never injected" while the code injects it would be internally inconsistent.
5. **Per-iteration directive injection in the ReAct loop**: rejected — too costly (a semantic search per iteration). One bounded injection at setup is enough to guide the loop.

## References

- [ADR-057: Personal Journals](ADR-057-Personal-Journals.md) — original feature
- [ADR-064: Journal Analyst Persona](ADR-064-Journal-Analyst-Persona.md) — analyst persona, directive format, dedup discipline
- [ADR-079: Stratified Journal Consciousness](ADR-079-Stratified-Journal-Consciousness.md) — levels, epistemic status, deferred self-evaluation, portrait diffusion (**amended here**)
- [ADR-070: ReAct Execution Mode](ADR-070-ReAct-Execution-Mode.md) — the ReAct loop this ADR makes journal-coherent
- `docs/technical/JOURNALS.md` — operational reference (updated)

## Amendment 2026-12-10 — an observation is written whenever the turn shows one

Owner decisions of 2026-12-10: the journal is LIA's behavioural and analytical memory of
the person, whose levels must actually climb from observation to conviction; LIA may
write more observations, since an L0 is never injected into a turn.

The restraint of Pillar 1 made the L0 « a capped release valve, default zero ». Counted
in production on 2026-12-10 (counts only): 0 observations, 58 directives, 2 patterns,
nothing new since October — the consolidation had no observation to promote.

### Decision

1. **The default `[]` governs DIRECTIVES.** An L1 keeps both bars of Pillar 1. An L0 is
   written whenever the last turn shows something observable about the person: a
   reaction to what LIA delivered, a way of working or a habit, a need that comes back,
   a context that explains the request (dated: it passes), a preference stated in
   passing that is not yet a rule. A turn that only asks for a fact, a computation or
   an act, or only exchanges courtesies, shows nothing.
2. **What bounded the L0 still does**: at most one per turn (`l0_turn_limit`, stated in
   the prompt), never injected (Pillar 2 unchanged), removed by the consolidation when
   it does not recur.
3. **An observation has its own form**: `Observed: [what the person said or did]
   ([its context])`, no directive form. The output example shows one creation per
   level: a single example carrying both forms had its labels copied into the content.
4. The prompt's French examples are now English (prompts are generic, their examples
   English).

### Measured (proof account, real `journal_extraction` slot, before and after)

`apps/api/scripts/journals/measure_observations.py` runs the real extraction over 12
INVENTED turns (`observations_corpus.json`: 4 with nothing to note, 6 observable, 2
explicit rules), on an empty journal (the proof account's own entries are parked for
the run and given back):

| | nothing → nothing | observable → noted | rule → rule | L0 written |
|---|---|---|---|---|
| before | 4 of 4 | 2 of 6 (both as rules) | 2 of 2 | 0 |
| after | 4 of 4 | 6 of 6 (5 with an observation) | 2 of 2 | 6 |

Spent: 0.012 € for the three passes (one discarded for the label leak above). What it
does not show: whether the consolidation promotes these observations — that is the
recurrence of [ADR-079](ADR-079-Stratified-Journal-Consciousness.md) (amendment
2026-12-10), measured with it.

### Second part — the patterns are read in every turn (same day)

Pillar 2 injected L1 and L2 by similarity to the message alone: a pattern — what the
journal concluded across many rules — reached a turn only when the message resembled it.
The owner's guideline: the patterns of the journal are always present in a turn, beside
the directives chosen by relevance.

5. **Every turn reads the patterns first** (`context_builder._pattern_entries`,
   `JournalEntryRepository.get_operational_patterns`): the active L2 the journal trusts
   (no low confidence, no contradiction: the bar of an injected directive), the most
   trusted then the newest, at most `JOURNAL_CONTEXT_PATTERNS_MAX`. They come BESIDE the
   relevant directives — the account's count of results stays theirs — and first in the
   block, so a budget too small for everything keeps them. A pattern also found by
   similarity is read once. A reader that excludes L2 reads none. The block's header
   moved to a versioned lines file (`journal_context_lines.txt`), which says what the
   `[pattern]` label means. The block has four readers, and all four now read the
   patterns: the response, the planner, the ReAct loop (its count cap, never its
   characters) and the heartbeat's journal source.
6. What follows from « read in every turn », said where it is read: a pattern's `uses`
   counts turns, not relevance (the consolidation prompt says so beside the field), so a
   trusted pattern is never « stale »; and the deferred self-evaluation, which lists what
   the previous turn read, now lists the patterns at every turn. Its instruction leaves
   a directive that was not relevant alone, and one contradiction takes a pattern out of
   the turns (`effective_confidence`). Measured on 2026-12-11 with the real extraction
   (`apps/api/scripts/journals/measure_self_eval.py`, proof account, INVENTED
   `self_eval_corpus.json`: two trusted patterns and one rule read by the previous turn,
   six reactions of the person): the patterns unrelated to the exchange were left alone
   11 times out of 11, and the one pattern the person refused was contradicted (1 of 1);
   the rule got its evidence and its contradiction where expected, left alone 3 times out
   of 4 — a « thanks » before a new subject was counted as evidence for the short e-mail
   just written. Six calls, 0.0035 €.
7. Left for later, in writing: the patterns the proactive discussions keep in their own
   context (ADR-358) are not read by the chat; they live under that feature's consents,
   and reading them in a turn is a decision of its own.

Proofs: `apps/api/tests/integration/domains/journals/test_journal_patterns_in_turn.py`
(on PostgreSQL, no provider: a pattern unrelated to the message is read first, beside the
full count of relevant rules; a doubted or contradicted pattern is not read; a reader
excluding L2 reads none; a relevant pattern is read once; the most trusted is first; the
budget keeps the patterns), and ten mutations of the block and of the repository's
reading, each red as aimed.

## Amendment 2026-12-22 — the turn is no longer the only writer of an observation

The amendment of 2026-12-10 made the turn write an observation whenever its last message
shows one. A turn reads its last message alone: what shows only across several exchanges
stayed unwritten. Since 2026-12-22 the consolidation notes it, in the same form
(`Observed: …`) and at the same level (L0, never injected), each note citing the lines of
the person it was seen in — decision, bounds and measurements in
[ADR-079](ADR-079-Stratified-Journal-Consciousness.md) (amendment 2026-12-22).

What stays this ADR's: the restraint on DIRECTIVES. The consolidation no longer creates
one directly — a finding is an observation first — and the bound « at most one per turn »
is the turn's; a pass has its own (`JOURNAL_CONSOLIDATION_OBSERVATIONS_MAX`).

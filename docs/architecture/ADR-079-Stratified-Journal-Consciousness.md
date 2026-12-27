# ADR-079: Stratified Journal Consciousness

## Status

Accepted

## Date

2026-05-06

## Context

The Personal Journals feature ([ADR-057](ADR-057-Personal-Journals.md)) was originally a single-level operational logbook in which the assistant wrote behavioral directives extracted from conversations. [ADR-064](ADR-064-Journal-Analyst-Persona.md) then introduced the analyst persona and the directive format (`WHEN → DO BECAUSE`) to fix a quality crisis (zero `learnings` in prod, massive redundancy, <10% injection rate).

After several months of usage, the journal still suffered from four structural limitations:

1. **The journal was deaf to its own efficacy.** `injection_count` and `last_injected_at` were tracked in the database but never shown to the LLM at write time. The assistant produced directives without knowing whether earlier ones had ever been useful — every consolidation was a write in the dark.

2. **The journal was flat.** Every entry lived at the same level of abstraction. There was no place for raw observations the assistant noticed but couldn't yet turn into directives, no synthesis layer for transversal patterns, and no compiled portrait that summarized "who this user is" — even though the assistant had enough material to produce all three.

3. **The journal was siloed.** Even when present, journal directives were only injected into the response and planner prompts. Notification flows (interest notifications, voice messages, reminders, heartbeat, fallback responses, ReAct setup) ignored them entirely, breaking relational coherence: the same assistant spoke to the user with completely different levels of personalization across channels.

4. **There was no epistemic gradient.** A directive observed once and a directive validated by twenty exchanges had identical weight. This created auto-confirmation loops: a hasty directive injected by the assistant would shape its next response, which would in turn validate the directive at the next extraction — without any signal that the directive had ever actually worked.

## Decision

Transform the journal from "a useful feature" into the assistant's **organ of operational meta-cognition**, structured around four complementary mechanisms:

### 1. Cognitive stratification — four abstraction levels

Each entry now carries a `level` (`L0` / `L1` / `L2` / `L3`):

- **L0** — raw observation, pre-directive. Used when the assistant notices a signal but cannot yet articulate `WHEN → DO BECAUSE`. Open phrasing, ephemeral.
- **L1** — operational directive (the legacy format inherited from ADR-064). The default — most extractions produce L1 entries.
- **L2** — transversal pattern. Synthesis of multiple convergent L1 directives. Produced by consolidation, not extraction.
- **L3** — portrait facet. Living facets of who the user is (traits, current phase, contexts, contradictions, blind spots, evolution). Managed exclusively by consolidation.

Themes (`learnings`, `user_observations`, `self_reflection`, `ideas_analyses`) remain orthogonal to levels and continue to classify entries by nature.

### 2. Epistemic status — confidence + evidence/contradiction counters

Each entry carries `confidence` (`low` | `medium` | `high`) and two counters: `evidence_count` and `contradiction_count`. Counters are incremented atomically by the deferred self-evaluation mechanism (next point) — never written directly by the LLM, eliminating hallucination risk.

The default is `medium` for fresh entries; `low` for hypotheses; `high` after repeated evidence. The LLM may propose promotion or demotion via `update` actions during consolidation.

### 3. Deferred self-evaluation (T → T+1)

At each conversational turn `T`, the IDs of journal entries injected into the prompt are persisted in the LangGraph state (`MessagesState.injected_journal_ids`). At turn `T+1`, the post-response extractor receives these IDs and can observe how the user reacted to the directives that were applied:

- if the user accepted, engaged, or thanked → the LLM proposes `update` with `evidence_outcome="evidence"`
- if the user pushed back, reformulated, or corrected → the LLM proposes `update` with `evidence_outcome="contradiction"`
- if the directive was not relevant → no signal

The service atomically increments the corresponding counter on the entry. **Token cost: zero** — the same extraction LLM call now sees the previous turn's directives in a dedicated prompt section.

Conversation reset (single conversation per user, resettable at any time) is handled gracefully: when `injected_journal_ids` is empty, the section is simply skipped at the next extraction.

### 4. Ambient diffusion — the user-model portrait everywhere

The consolidation now compiles two formats of the user-model portrait in the same LLM call (zero additional cost):

- `journal_portrait_full` (~150-220 tokens) — faceted portrait: traits of fond, current phase, contexts, contradictions, blind spots, evolution. Used by the conversational pipeline.
- `journal_portrait_brief` (~50-70 tokens) — essence in 2-3 sentences. Used by all secondary flows.

A standalone builder `build_journal_user_model_block(user_id, format, flow)` (mirror of `build_psyche_prompt_block`) reads the persisted portrait and returns a ready-to-inject `<UserModelContext>` block. Six secondary flows now inject the brief format: ReAct setup, interest proactive task, reminder notifications, voice service, heartbeat prompts, fallback response (sync + async). The conversational response and planner inject the full format. **Eight flows total** — the same nuanced model of the user is carried wherever LIA speaks.

### 5. Three-lever user correction (no direct portrait edit)

The portrait is a **synthesis voice** — not user-editable directly. Three levers replace direct editing:

- **Lever 1**: edit/delete the underlying L3 source entries (existing CRUD).
- **Lever 2**: feedback signal via `POST /journals/portrait/feedback`. The user signals what is wrong — the comment is persisted as an L0 entry with `source=user_correction` and triggers a synchronous re-consolidation that prioritizes the signal.
- **Lever 3**: manual consolidation via `POST /journals/consolidate` (also exposed as a "Consolidate now" button in Settings).

This preserves the synthesis logic while giving the user real corrective power. The portrait remains a living synthesis, never frozen by manual override.

### 6. Cross-system signal integration (extraction)

At each extraction, the prompt now includes:

- the assistant's own psyche state (`PsycheState.last_appraisal` — mood, valence, dominant emotions) so the journal can ground its directives in the assistant's own affective state at the turn that just ended
- when the user opted in, factual health signals (already supported by ADR-076)
- the directives injected at the previous turn (deferred self-evaluation)

At each consolidation, the prompt additionally includes:

- observed usage patterns (last 7 days message volume + time-of-day distribution — plain SQL, no LLM)
- conversation history when `journal_consolidation_with_history` is enabled

These are factual, never reproduce raw values, and never mention specific topics — they situate the rhythm without violating privacy.

### 7. Observability — Prometheus metrics suite

Eleven new Prometheus metrics expose the journal's health:

- `journal_entries_total{action,theme,source}` — lifecycle counter
- `journal_extraction_duration_seconds{outcome}` — extraction latency histogram
- `journal_zero_injection_age_days` — central effectiveness gauge: average age of entries never injected
- `journal_evidence_total{outcome}` — deferred self-evaluation outcomes
- `journal_consolidation_promotions_total{from_level,to_level}` — level transitions
- `journal_level_distribution{level}` — active entry counts per level
- `journal_dedup_actions_total` — dedup-induced deletes performed at consolidation STEP 1
- `journal_portrait_compile_duration_seconds` — portrait compilation latency
- `journal_portrait_present_total{flow,format}` — portrait diffusion counter
- `journal_portrait_age_hours` — portrait freshness gauge
- `journal_portrait_feedback_total{outcome}` — lever 2 usage counter

## Architecture summary

```
                    ┌─────────────────────────────────────────────┐
                    │   JOURNAL — stratified meta-cognition       │
                    │                                             │
                    │   L0 raw → L1 directive → L2 pattern → L3 portrait facet │
                    │                                             │
                    │   + deferred self-evaluation (T → T+1)      │
                    │   + epistemic status (low/medium/high)      │
                    │   + portrait compiled in 2 formats          │
                    └────┬────────────────┬──────────────────┬────┘
                         │                │                  │
                  reads  │         reads  │           reads  │
                         ↓                ↓                  ↓
                    ┌────────┐      ┌──────────┐      ┌────────────┐
                    │ Psyche │      │ Memory + │      │ Conversation│
                    │  IA    │      │Interests │      │ + health +  │
                    │        │      │          │      │ usage       │
                    └────────┘      └──────────┘      └────────────┘
                                                              │
                  the compiled portrait is then read by everywhere LIA speaks:
                  response · planner · react · voice · reminders · heartbeat ·
                  interest notifications · fallback · briefing
```

## Storage changes

### `journal_entries` (3 new columns)

| Column | Type | Default | Purpose |
|---|---|---|---|
| `confidence` | VARCHAR(10) | `'medium'` | Epistemic status |
| `evidence_count` | INT | 0 | Validations from deferred self-evaluation |
| `contradiction_count` | INT | 0 | Invalidations from deferred self-evaluation |
| `level` | VARCHAR(2) | `'L1'` | Abstraction level (L0/L1/L2/L3) |

Plus `USER_CORRECTION` added to `JournalEntrySource` enum (used by lever 2 feedback).

### `users` (3 new columns)

| Column | Type | Purpose |
|---|---|---|
| `journal_portrait_full` | TEXT NULL | Compiled full portrait (~200 tokens) |
| `journal_portrait_brief` | TEXT NULL | Compiled brief portrait (~60 tokens) |
| `journal_portrait_compiled_at` | TIMESTAMPTZ NULL | Last compilation timestamp |

### `MessagesState` (LangGraph)

| Field | Type | Purpose |
|---|---|---|
| `injected_journal_ids` | `list[str] \| None` | Carries the IDs from turn T to turn T+1 for deferred self-evaluation. |

## Key implementation patterns

### Symmetric to PsycheService

The `build_journal_user_model_block` builder strictly mirrors `PsycheService.build_psyche_prompt_block`: standalone async, own DB session, read-only, graceful degradation, structured logging. This consistency simplifies the mental model — every "ambient signal source" exposes the same interface to downstream flows.

### Anti-hallucination via outcome signaling

The LLM never writes absolute counter values. It only signals an `evidence_outcome` (`evidence` | `contradiction`) and the service atomically increments. Same pattern for level promotions: the LLM signals the new level, the service updates the column AND increments the `journal_consolidation_promotions_total{from,to}` Prometheus counter.

### JSON output format evolution

The consolidation prompt now returns a JSON object rather than an array:

```json
{
  "actions": [...],
  "portrait_full": "...",
  "portrait_brief": "..."
}
```

The parser (`_parse_consolidation_result`) supports both the new object format and the legacy array format for backward compatibility.

## User-facing changes

### Settings → Journaux Personnels

- New section "Comment LIA te perçoit" (the portrait, read-only, full/brief toggle, last compilation date)
- 🚩 "Signaler un problème" button → lever 2 feedback dialog
- 🔄 "Consolider maintenant" button → lever 3 manual consolidation
- Each entry now displays metric badges: confidence dot (low/medium/high color), level (L0/L1/L2/L3), uses count, last_used relative date, evidence/contradiction counters when non-zero
- Editor permits manual override of `confidence` and `level`
- Toggle "Group by Theme | Level" on the entry accordion
- Filter "Show only entries never used"

### GDPR

- The portrait is included in `GET /journals/export` (full + brief + compiled_at)
- `_mark_user_deleted` scrubs the three portrait columns when an account is deleted
- Source entries (including `user_correction`) are purged automatically by the existing CASCADE on `journal_entries`

## Files

### New (5 files)

- `apps/api/src/domains/journals/portrait_builder.py`
- `apps/api/src/infrastructure/observability/metrics_journals.py`
- `apps/api/alembic/versions/2026_05_05_0004-journals_stratified_consciousness.py`
- `docs/architecture/ADR-079-Stratified-Journal-Consciousness.md` (this file)
- Three rewritten prompts: `journal_introspection_prompt.txt`, `journal_consolidation_prompt.txt`, `journal_analyst_persona.txt`

### Modified (~25 files)

- `apps/api/src/domains/journals/{models,schemas,service,repository,extraction_service,consolidation_service,context_builder,router}.py`
- `apps/api/src/domains/auth/models.py` (3 portrait columns)
- `apps/api/src/domains/agents/models.py` (`injected_journal_ids` in `MessagesState`)
- `apps/api/src/domains/agents/nodes/{response_node,planner_node_v3,react_nodes}.py`
- `apps/api/src/domains/agents/services/fallback_response.py`
- `apps/api/src/domains/voice/service.py`, `apps/api/src/domains/heartbeat/prompts.py`
- `apps/api/src/domains/interests/proactive_task.py`
- `apps/api/src/infrastructure/scheduler/{reminder_notification,journal_consolidation}.py`
- `apps/api/src/domains/users/account_deletion_service.py` (RGPD scrub portrait)
- `apps/web/src/hooks/useJournals.ts`, `apps/web/src/components/settings/JournalsSettings.tsx`
- `apps/web/src/lib/constants.ts` (configurable consolidation timeout)
- `apps/web/locales/{en,fr,de,es,it,zh}/translation.json` (38 new keys × 6)
- `.env.example`, `.env.prod.example` (new `NEXT_PUBLIC_JOURNAL_CONSOLIDATION_TIMEOUT_MS`)

## Consequences

- **Token cost**: ~+200 tokens per main conversation turn (full portrait), ~+60 tokens for secondary flows (brief portrait). Extraction prompt grows by ~500 tokens (visible metrics + previous-turn directives + inner state). Consolidation grows by ~250 tokens (object format with portraits + usage patterns). Soutenable, mesurable.
- **Latency**: +1ms per flow that injects the portrait (one SQL read on `users`). Negligible.
- **Cognitive depth**: the journal can now express observations across four levels of abstraction, with epistemic awareness of its own validation state. The assistant builds genuine understanding of the user over time — measurable via the Prometheus suite.
- **Coherence across channels**: the portrait diffusion ensures that LIA's understanding of the user is consistent in conversations, notifications, voice, reminders, etc. — instead of being a feature of the conversational flow only.
- **Backward compatibility**: existing entries default to `level=L1`, `confidence=medium`, evidence/contradiction counters at 0. No data migration or purge.
- **Existing patterns preserved**: anti-hallucination guards (3 layers from ADR-057), analyst persona (ADR-064), Gemini dual-vector embeddings (ADR-069). Extended, not replaced.

## Alternatives Considered

1. **Direct portrait editing** by the user: rejected. Freezing user-edited content breaks the "synthesis" logic — the next consolidation would either ignore the user's input (frustration) or overwrite it (loss). The three-lever model preserves the synthesis voice while giving the user real corrective power.

2. **Single portrait format** (full only): rejected. Notification flows have tight token budgets — injecting 200 tokens of portrait everywhere would quickly become unsustainable. Two formats with tiering (full for conversation, brief elsewhere) keeps the diffusion frugal.

3. **Synchronous evaluation at turn T** (instead of deferred T → T+1): rejected. Evaluating directives at the same turn they're applied would require a second LLM call per turn, doubling the post-response cost. Deferred evaluation reuses the existing extraction call — zero token overhead.

4. **Persistent override flag on the portrait** (override_until timestamp): rejected. Considered as the original design, but conflicts with the synthesis logic — see alternative 1. Lever 2 (feedback that triggers re-consolidation) achieves the same user power without the synchronization issue.

5. **Hardcoded promotion rules** (e.g. "if 3+ entries on same topic → auto-create L2"): rejected. Loses the LLM's contextual judgment about what counts as "same topic" or "convergent". Prompt-driven promotion (with active scan instructions in STEP 5 of the consolidation prompt) maintains the assistant's autonomy.

## Amendment 2026-09-17 — the diagram's claim becomes true (ADR-292)

The architecture summary above says the journal « reads Memory + Interests ».
It never did: the consolidation prompt received the entries, an optional
slice of the conversation, the usage patterns and the health signals, and
nothing of the memories, the interests, the habits or the relationship
debriefs. ADR-292 makes the claim true through a seam the four sources
install their readers into, adds their four sections to the prompt's INPUTS
as MATERIAL for the synthesis (the doctrine of STEP 7 stands: posture and
cognition, never a fact list), persists the portrait's provenance beside its
words, reopens the account's eligibility when a source moves, and turns the
« ~150-220 » / « ~50-70 tokens » written in prose since this ADR into two
settings the prompt reads (ADR-184).

## Amendment 2026-10-07 — evidence versions and faithful consolidation

The functional audit reproduced independent failures: a late human restriction
was cut from extraction, stale ORM counters lost concurrent reactions, editing a
rule retained its old validation, deleting its final source retained the portrait,
and successful completion swallowed edits made during a model call. Real model
replays also turned a film-date verification method into a cinema interest and
replaced two conditional choice rules with an unsupported permanent identity.

The implementation now enforces these contracts in code:

- Extraction retains the complete latest human message, admits conversation
  writes only at L0/L1, and checks the actual previous exposure's rule revision.
  A consent revision is checked before context, before model work and at settlement.
- Independent outcomes are uniquely recorded in `journal_evidence_events` for
  their rule revision. A semantic change (content, theme or level) starts a new
  validation history. Exposure is not evidence; whole-answer positive feedback
  remains descriptive reception and cannot alone certify a rule.
- Consolidation uses one expiring per-account lease for manual and scheduled
  calls. It captures journal/consent/source identities before model work and
  checks them again under the owner lock. Provider work is prepared outside that
  lock; maintenance, portrait and successful watermark commit together. Invalid,
  failed and stale attempts consume pacing, never the successful revision.
- A merge is an explicit operation over equivalent complete propositions at
  the same theme and level. It unions reaction identities and provenance, and
  refuses a merge that cannot preserve historical evidence.
- The portrait is now a bounded **selection of complete, verified source
  passages**, rather than unchecked free prose. This deliberately supersedes
  the earlier instruction to paraphrase every source and never quote it.
  Conditions, exception clauses, dates and uncertainty remain attached. The model
  chooses relevant passages; code verifies and packs them under the application
  token proxy. No additional model call is required. The brief format may be
  empty if no complete passage fits.
- Source identity includes gates, every row's identity/version, deletions,
  source budgets and naturally expiring local-day material. Ambient consumers
  and the portrait endpoint refuse invalid lineage. Contradiction and semantic
  edits invalidate immediately; confirming evidence preserves already-current
  selected words while making maintenance eligible.
- The shared builders enforce effective permission, whole rendered budgets and
  operational qualification. Native Live and telephone SELF reuse the bounded
  portrait; third-party telephone recipients receive no owner portrait.

The migration preserves descriptive counters and exposure history, demotes
uncorroborated legacy high confidence and invalidates unversioned portraits.
Source identity distinguishes semantic evidence from exposure bookkeeping.
Canonical all-row fingerprints retain non-maximal edits and deletions, while
access/notification timestamps cannot blank an otherwise current portrait.
Memory ranking additionally binds the ordered selected IDs, so a genuine
usage-driven page change remains stale. Habits bind both their mirror rows
and the consumed rhythm profile; an unchanged nightly recompute does not
create new evidence merely by moving its timestamp.

PostgreSQL acceptance tests cover concurrency, revision checks, replay,
rollback, source deletion, consent withdrawal and migration round trips.
Finite tests do not establish longitudinal learning benefit: selection relevance,
cross-entry semantic convergence and answer usefulness still require measured
evaluation on representative conversations. See the current
[technical reference](../technical/JOURNALS.md) for runtime seams and controls.

## Corrective amendment 2026-10-07 — restore the portrait's synthesis voice

The extractive portrait choice recorded in the preceding amendment was a
product regression. "How LIA sees you" became copied memory facts, source and
category labels, interest weights and operational `WHEN -> DO` rules. Exact
source quotations avoided unsupported paraphrases but removed the synthesis
that this ADR and ADR-292 require. The settings card correctly displayed the
API words; removing labels or hiding facts in that card would leave the wrong
portrait in every other flow. The extractive publication contract is therefore
superseded by this correction.

The full portrait again expresses supported cognitive posture, current phase
or focus, relevant contexts and relationships as facets, known rhythm,
observed tensions and open questions in natural prose from the assistant's
perspective. The brief carries the useful posture, focus and interaction
essence. Both use the account's language and admit complete synthesized text
under the existing budgets. Missing facets remain absent. Raw names, dates,
rosters, metrics, source labels and copied directives are evidence for the
reasoning, not its visible portrait. A narrowly scoped email-control request
cannot become an enduring need for control or a recurrent habit inferred from
one instance; provisional inferences remain cautious in natural language.

Generation returns structured claims with a facet, natural text, snapshot-bound
source-item identifiers and brief eligibility. The server resolves each identifier
to its canonical complete internal support passage; the model no longer recopies
source punctuation and metadata. The prompt omits source items that cannot pass
the completeness gate. Legacy exact quotes remain readable but cannot be combined
with an identifier in the same support. Structural source checks establish
traceability and current authorization. Journal supports cannot be created or
mutated by the same maintenance batch, including merge winners and losers.
Those checks still do not prove that a paraphrase preserves its sources'
meaning, conditions or scope.

Actual maintenance mutations nominate a subsequent paced portrait pass through
provenance `portrait_pending`, while their successful watermark still consumes
the writes. That later pass can cite the corrected current material. Omitted
portrait claims keep outstanding work pending; an explicit proposal, including
an empty list, consumes it when no actual maintenance remains. A cosmetic no-op
does not reopen eligibility or erase an already-current portrait, and an
already-reviewed portrait supported by unchanged material may remain current
while the follow-up is pending. This is a separate operation, not a reprompt
within the original generation.

Nonempty budget-admitted claims therefore receive an independent bounded
semantic review through the same configured `journal_consolidation` slot and
account operation. Exact passages are sent once in a proof registry; the entire
request must fit the domain review-input ceiling and half the effective model
context before provider work. The verifier checks support, scope, style and uncertainty
for each independently readable claim. A complete typed response selects the claims
approved on every criterion; refused claims are omitted. A malformed, incomplete or
truncated verdict, or a verdict approving no claim, rejects the operation and
preserves an already-current portrait. Selection makes no additional model call or
application-level retry. The existing provider retry bounds remain.
Empty or maintenance-only proposals need no review. This changes the
earlier zero-additional-call assertion: proposing a portrait now incurs
conditional verification work, attributed alongside generation even when a
later phase fails. Known paid partial failures remain accounted for. Consent,
source identities and usage limits are rechecked before that spend. The receipt
binds both the complete reviewed candidate and the approved publication, including
their wording, exact proofs, brief membership and compiler policy; both are
rechecked at atomic publication.

This partial-publication correction addresses the repeated development failure
observed with an empty journal on 2026-10-07: authorized memories and interests
produced usable claims, but one refused claim vetoed all approved paragraphs.
The selection is over the original budget-admitted candidate, not the generator's
unfiltered list. Removing claims cannot refill a budget slot, promote a paragraph
into the brief or introduce unchecked text. Each paragraph must retain its own
subject, conditions and scope when another paragraph is removed. A wholly refused
candidate is never converted into an empty proposal that clears the old portrait.

Compiler-policy identity participates in the canonical source state. Stored
extractive and unversioned portraits are omitted and nominated for actual
recompilation; unchanged source rows cannot keep the old rendering current.
Changing source eligibility or its proof protocol also changes that identity.
No-output settlement cannot stamp new-policy provenance onto old words. The
source budgets, separate provenance display, revision-bound evidence,
consent/lease fences and atomic maintenance settlement remain in force.

**Superseded on 2026-10-12 by [ADR-343](ADR-343-Portrait-Reads-The-Whole-Material-And-Its-Brief-Is-A-Synthesis.md) § 4-6**: the
independent semantic review, its receipt and its ceiling described above are
REMOVED — measured rejecting 70 to 80 % of grounded analytical readings — and the
portrait is admitted claim by claim by deterministic guards; the paragraphs
above are kept as the record of the v3.0.0 design. Semantic review was a
separate judgment by the same configured model, not a
statistically independent oracle or a deterministic proof of psychological
truth or long-term usefulness. Qualification must include
natural-output cases and scope-preserving paraphrases, alongside the SQL and
revision invariants. See the [technical reference](../technical/JOURNALS.md)
for the current runtime contract and attribution.

## Amendment 2026-12-10 — what the person said again is evidence

Owner guideline of 2026-12-10: the journal climbs from observation to hypothesis, to
conclusion, to conviction (L0 to L3). The climb rested on ONE source of evidence: the
extraction's deferred self-evaluation, which needs a rule injected at the previous turn
and a reaction at this one. Counted in production on 2026-12-10: 6 recorded events in two
months, 11 rules eligible for « high » and none high, so no L2 synthesis could find its
two mature supports. The consolidation itself had no source: « maintenance cannot invent
a reaction event ».

Since the same day the consolidation reads the last days of the exchange history as one
block ([ADR-416](ADR-416-What-Was-Said-Is-Kept-Beyond-Its-Discussion.md) amendment (b)),
and the person's lines are where a rule shows again — or fails.

### Decision

1. **A recurrence is a second source of evidence** (`journals/recurrence.py`). Each line
   of the PERSON in the block carries a reference (`x1`, `x2`… in the order the block
   shows them); LIA's lines carry none: LIA's words prove nothing of the person. An
   `update` may cite references with `recurrence_outcome` `evidence` (the person said or
   did again what the rule encodes) or `contradiction` (the opposite), at most
   `JOURNAL_RECURRENCE_REFS_MAX` (published in the prompt; the tail is cut, a repeat
   folded).
2. **Code bounds what may be cited, never its sense.** A reference must name a line THIS
   pass's block showed, of an exchange said after the rule was written — a rule is never
   confirmed by the exchange it comes from; otherwise the action is dropped alone. A
   recurrence never rides on new words, a new level or a new theme (a new proposition
   starts without evidence). Whether the line truly restates the rule is the
   consolidation's reading, as a reaction is the extraction's.
3. **One event per exchange and rule version** (`exchange:<id>`, the existing
   `journal_evidence_events` and `evidence.apply_update`): idempotent across passes,
   certified like a reaction (only a whole-answer « like » is not), recorded BEFORE the
   confidence the action asks for, which is clamped on it. Two distinct exchanges carry a
   rule to « high »; one contradiction lowers it. No migration: the table already keys
   evidence by an event identity.
4. **A recorded recurrence is a change**: it counts as an applied action, bars the
   portrait claims citing that rule in the same batch, and leaves the portrait pending
   for the next pass.

### Rejected

- **Letting the consolidation raise a confidence directly.** It leaves no trace a later
  pass can check or undo; an event per exchange does.
- **Citing by quotation.** A reference costs a few characters per line and resolves
  exactly; a quote must be matched, and a paraphrase would not be.
- **Counting LIA's own lines.** What LIA said proves nothing of the person.
- **A table of its own.** The evidence ledger already keys an outcome by rule revision and
  event identity; a second ledger would be a second definition of « confirmed ».

### Proofs

- `apps/api/tests/unit/domains/journals/test_consolidation_output_strict.py` — the shape:
  references and outcome together, on an update of an unchanged rule only, folded and cut
  at the published cap, free text refused, the rest of the batch kept.
- `apps/api/tests/integration/domains/journals/test_consolidation_lifecycle.py`
  (`TestWhatThePersonSaidAgainIsEvidence`) — on PostgreSQL: two exchanges carry a rule to
  high and are not counted again by a later pass; a contradiction lowers it; an exchange
  said before the rule proves nothing; a line the block did not show drops the action
  alone; with the history switched off nothing can be cited.
- `apps/api/tests/integration/domains/journals/test_multi_conversation_sources.py` — the
  person's lines carry references, LIA's none, a reference names only a line the block
  shows.
- Mutations of the rules, the parser, the admission, the application and the block, each
  red as aimed.
- Measured with the REAL consolidation (`apps/api/scripts/journals/measure_recurrence.py`,
  proof account, INVENTED `recurrence_corpus.json`: 5 rules written three days before, 8
  lines of the person of which 5 restate a rule and 1 goes against one, 7 answers of LIA,
  4 earlier exchanges of the account in the period): 6 recurrences expected, 6 recorded,
  none missed, none on a line that restates nothing; the contradicted rule fell to
  « low »; the rule restated twice reached 2 events — the model did not ask for « high »
  in the same pass, the next pass reads `ev=2` in the rule's header. One paid call,
  0.026 €.

### Measured in production, 2026-12-11: close directives are not duplicates

A merge stays an operation over equivalent complete propositions (amendment
2026-10-07): two directives a vector finds close are not therefore the same rule. Read
in production, read only, with the owner's agreement: the 36 pairs of active L1
directives of one same account at 0.85 of similarity or more (2 at 0.9 or more; 58 active
directives over three accounts), judged by reading them, nothing copied out. **No pair restates one rule.** 6 overlap in part (one
the specific case of the other, or a fact the other repeats); 30 are distinct rules on a
shared subject — 34 of the 36 pairs belong to one account's single long project, whose
directives the embedding brings together by their topic. Merging on similarity would have
fused distinct constraints, an electrical-safety rule into its neighbour among them. No
factorization was built; the 6 partial overlaps are left to the consolidation, which
merges a rule that restates another and never a neighbour.

## Amendment 2026-12-22 — the consolidation notes what was said, and confidence follows evidence

Owner decision of 2026-12-22: the consolidation must catch what the turns missed, by a
macro analysis of how several exchanges unfolded, in one discussion or across several;
promotion stays justified and selective.

### What was measured

- **The history block asked for insights and no step said what to write.** Its directive
  read « review these exchanges for missed insights »; the only step with an output for it
  was the recurrence. Counted the same day, read only: on a development database, 51
  entries and none created by the consolidation; in production, 19 created by it since
  April — 17 directives (L1) on four accounts, the last on 2026-12-17, two patterns (L2),
  and **no observation**.
- **Left alone, it wrote directives.** The real consolidation on an INVENTED week (four
  discussions, 29 lines of the person; four findings planted, eleven lines that must
  ground nothing): three creations in one pass, all at L1, none citing anything — two
  planted patterns, and one drawn from lines all said before the last review, carrying a
  clause no line said. The two other planted findings (an answer asked again twice in
  one exchange, a dated context no turn had noted) were missed. A directive is read by
  the very next turns: that is a promotion with no ladder.
- **No rule ever reached « high ».** In production, six directives held two certified
  confirmations or more of their current words with no contradiction (up to sixteen on
  one of them), all at « medium », and no rule of the instance was « high »; the oldest
  of the six had held its second confirmation since 2026-10-24, 305 consolidation passes
  of the instance earlier. « High » was granted to a model that thought of asking for it
  (`evidence.apply_update`), and the two measurements at hand show it not asking: the one
  of 2026-12-10 above (« the model did not ask for « high » in the same pass ») and this
  amendment's first pass, where a rule restated twice stayed « medium ». With no mature
  rule, no pattern can find its two supports: the climb stopped there, whatever the
  activity.

### Decision

1. **A finding is an observation that cites its lines** (`journals/cold_review.py`). A
   `create` may carry `observed_in`, the references of the lines of the PERSON it was
   seen in (at most `JOURNAL_COLD_REVIEW_REFS_MAX`, published; a repeat folded, the tail
   cut). Such a creation IS an observation: filed at L0 whatever level it asked for, its
   supports dropped — what was seen in the exchanges enters at the bottom of the ladder,
   never injected into a turn, and climbs from there at a later pass at the earliest (the
   recurrence of STEP 4, the promotion of STEP 5).
2. **Code bounds what a note may cite, never its sense.** Every reference names a line
   THIS pass's block showed — LIA's lines carry none, so nothing LIA claimed about the
   person can ground a note — and at least one was said since the last review, otherwise
   the note is dropped alone with a fixed reason.
3. **A line grounds a note in one pass.** « Since the last review » is the account's
   last settled consolidation (`users.journal_last_consolidated_at`, the instant that
   pass READ at; an account never consolidated reviews everything). The block ends at the
   instant the pass reads at (`exchange_period.read_period(until=…)`), so a line said
   while a pass runs is new to the next pass and to no other. A pass that reads nothing
   new notes nothing, and the same week read again is not noted again: no migration, no
   second ledger. Older lines stay citable BESIDE a new one — a pattern is noted with
   the line that shows it again. Known limit: a line stamped before the instant a pass
   reads at and committed after its read is shown by the next pass and not marked new;
   the person's message is archived first, in a transaction of its own
   (`agents/api/archive_first.py`), which leaves that window to a few statements.
4. **A creation names what it rests on.** It is an observation citing the lines it was
   seen in, or a synthesis — a pattern or a facet (L2, L3) citing its rules in
   `support_ids`, the existing structural bar. Any other creation is rejected alone at
   parsing: a rule is never written from nowhere, and naming rules does not make a
   directive a synthesis. The repair of 2026-10-13 stands for a synthesis whose rules
   are immature — it is filed at L1, the level they carry — and no longer for one naming
   fewer than two rules, or a rule the journal does not hold: that one rests on nothing
   and is refused alone. Lost: the direct creation of a directive by the consolidation.
5. **A pass writes at most `JOURNAL_CONSOLIDATION_OBSERVATIONS_MAX` notes** (default 3,
   published in the prompt, the first proposed are kept, the rest dropped and logged);
   `0` switches the review off — the block then marks nothing and the step is left out.
   Known limit: the review instant moves with every settled pass, whatever it wrote, so
   a finding a pass does not note — over the cap, or not seen — is noted later only if
   the person says it again.
6. **The prompt promises what the pass can do** (ADR-284). The block marks `(new)` the
   person's lines said since the last review and explains the mark only when a line
   carries it; « STEP 4b — cold review of what was said » (its own versioned file, placed
   without renumbering the steps other ADRs cite) is rendered only when the block shows a
   new line; the output rules state the grounds a creation may name; the one `create`
   example is a synthesis with its supports. The directive that asked for « missed
   insights » is gone, and STEP 6 no longer calls an empty answer « the ideal outcome ».
7. **Confidence follows certified evidence** (`evidence.carried_confidence`). An update
   that states a confirmation and names no confidence takes the confidence the rule's
   certified evidence carries: « high » at `JOURNAL_HIGH_CONFIDENCE_EVIDENCE_MIN` certified
   confirmations of its current words and no contradiction — the clamp's own bar, read
   the other way, for an observation or a directive (a pattern or a facet rests on its
   supports, as before). Both doors of evidence take it. A confidence the caller names is
   still the caller's, clamped: doubting a rule stays the consolidation's right. This is
   what « two distinct exchanges carry a rule to « high » » promised; it does not raise a
   confidence with no event behind it (rejected above, and still).
8. **An observation is no matter for the portrait.** L0 is never one of its supports: a
   portrait the pass compiled owes a note written beside it no second paid pass
   (`consolidation_settlement._publish_portrait`). A pass that compiled nothing keeps the
   rule of any change — the journal moved, the words read stale until a pass comes.
9. **What it costs in provider calls** (ADR-414). No model call is added: the review
   rides the consolidation's one call, whose prompt grows by the step and the marks when
   the block shows a new line (measured on the corpus below: about 740 proxy tokens of
   9,600). Each note written costs the embeddings of one entry, as any creation does.
   Nothing is read from a provider.

### Rejected

- **Letting the review write directives when the pattern is plain.** It is the measured
  behaviour: a rule the next turns read, resting on lines nobody checked. A plain pattern
  now costs one pass more to become a rule, and is first a note the person can read,
  grounded in lines the server checked.
- **A ledger of the lines already noted.** The successful watermark already says what a
  pass read; a table of its own would be a second definition of it.
- **Persisting the cited lines with the note.** The history has no key back to its
  discussion (ADR-416) and ages out on the person's own period; the note says, in words,
  what was seen and when.
- **Raising every eligible rule at each pass.** A confidence moves when somebody states a
  confirmation; a sweep would move it on no event at all.

### Proofs

- `apps/api/tests/unit/domains/journals/test_cold_review.py` — the window, the refusals
  (a line not shown, nothing new, a review switched off), the shape (a creation that
  names nothing rejected alone, a directive naming rules too, a synthesis naming none or
  rules the journal does not hold refused and not filed lower, a cited creation filed at
  L0 whatever it asked, references folded and cut, only a creation cites), the cap, the
  block (the person's new lines marked, in a zone away from UTC; LIA's never; the mark
  explained only when carried), the prompt (the step iff the pass may note; switched off
  it is the switched-on prompt minus the step and its clause).
- `apps/api/tests/unit/domains/journals/test_confidence_clamp.py`
  (`TestConfidenceFollowsCertifiedEvidence`) — the bar is the published constant; a first
  confirmation moves nothing; an update stating none keeps the confidence held; a named
  confidence is kept.
- `apps/api/tests/integration/domains/journals/test_consolidation_lifecycle.py` — on
  PostgreSQL: `TestTheColdReviewNotesWhatWasSaid` (a finding asked as a directive is
  written as an observation; a rule from nowhere is dropped and the rest applied; the same
  week read again is not noted again; a line said since makes the older ones citable; what
  LIA said grounds nothing and leaves the prompt without the step; the cap; switched off;
  the history off; a line said after the pass started is left to the next pass; the
  portrait rule) and, in `TestWhatThePersonSaidAgainIsEvidence`, two exchanges carrying a
  rule to « high » without anyone asking, a later pass completing the first, a rule left
  at « medium » raised when its recorded evidence is cited again, a lower confidence the
  action names kept.
- `apps/api/tests/integration/domains/conversations/test_exchange_period_db.py` — the
  period ends at the instant its reader names: no exchange read twice, none lost between
  two passes, and a routine that runs after that instant leaves no earlier turn out.
- Measured with the REAL consolidation (`apps/api/scripts/journals/measure_cold_review.py`,
  proof account, INVENTED `cold_review_corpus.json`; the corpus's exchanges are handed to
  the pass through the production renderer, never written into the account's history;
  one model, seven paid calls, 0.45 €; the last line is a second run of the default, with
  the final wording):

  | Pass | Notes written | Planted findings noted | Written from a trap | Directives created | The rule said again twice |
  |---|---|---|---|---|---|
  | Before | 3, at L1, none cited | 2 of 4 | 1 | 3 | 2 events, « medium » |
  | After, cap 3 | 3, at L0, all cited | 3 of 4 | 0 | 0 | 2 events, « high » |
  | After, a second pass | 1 | 1 of 1 | 0 | 0 | unchanged |
  | After, cap 5 | 4, at L0, all cited | 4 of 4 | 0 | 0 | « high » |
  | After, switched off | 0 | — | — | 0 | « high » |
  | After, cap 3 again, then a second pass | 3 then 1, at L0, all cited | 3 of 4, then 1 of 1 | 0 | 0 | « high » |

  The fourth finding was left out by the cap, not by the model: at 5 it was noted, and the
  cap was not filled (four notes of five, one of three in each second pass). No pass
  wrote a note twice.
- **Left open by this amendment: what a promotion owes.** An observation became a
  directive by an `update` the consolidation judged (STEP 5), with no structural bar.
  Measured: in one second pass, the pattern shown a fourth time was recorded as a
  RECURRENCE on the first pass's note; in the other, two of the first pass's three notes
  were PROMOTED to directives, one of them with no new line since it was written — one
  pass after the note, where the consolidation used to write the directive at once. And
  an observation the journal already held, restated once, received its evidence in three
  first passes of five and was promoted in the two others (one action per entry: it is
  one or the other, and a promoted rule starts with no recorded proof). Decided by the
  owner the same day: amendment (b) below.

## Amendment 2026-12-22 (b) — an observation is promoted on recorded evidence

Owner decision of 2026-12-22 on the three questions the amendment above left him: the
consolidation no longer writes a directive directly (its decision 4 stands), a pass notes
at most three observations (its decision 5 stands), and a promotion waits for a recorded
recurrence. The same evening, asked whether a reclassification that changes no word
should keep a rule's evidence except when it makes a lesson a trait of the person:
« oui » (decision 12).

### What was measured

- **Nothing but the model's judgement stood between a note and a rule.** An `update`
  could raise any L0 to L1: the level check bound abstractions alone
  (`maintenance_actions._validate_level`). The figures are the bullet above.
- **The person's own corrections enter the journal as observations.** Both feedback
  levers (a comment on an answer, « Signaler un problème » on the portrait) land an L0
  entry whose `source` is `user_correction`, which the next consolidation reviews
  (`journals/creation_commands.py`, `journals/feedback_hooks.py`): a bar on every L0
  would have closed that lever.

### Decision

1. **The consolidation promotes an observation only as far as its evidence carries it**
   (`maintenance_actions._promotion_carried`). An `update` raising an L0 to L1 is applied
   when the observation's CURRENT words hold at least `JOURNAL_PROMOTION_EVIDENCE_MIN`
   certified confirmations and no contradiction, or when the observation is the person's
   own correction — the server's `source` column, never a word of the model's.
2. **A promotion its ground does not carry is held, not refused** (ADR-184): level, words
   and title stay, whatever else the action asks applies, and the batch goes on
   (`repair_maintenance`, counted as `promotion_held`). The validation refuses what the
   repair holds, so a caller that skips the repair meets the same bar; a caller naming no
   certified evidence leans on none (`NOTHING_CERTIFIED`): closed, never open.
3. **« Certified » is what « high » reads** (`evidence.certified_confirmations`, one
   statement per pass over the snapshot's entries at their current revision): the events
   of the current words, a whole answer liked excluded — ONE predicate for the clamp, the
   carried confidence and the promotion (`evidence._certifying`). The contradictions are
   the entry's own counter.
4. **The ladder takes two passes, and the prompt says so.** STEP 4 records the recurrence
   in an action of its own (the parser already refuses a recurrence that rewrites the rule
   it confirms, amendment 2026-12-10); STEP 5 promotes at a later pass, on what the entry
   header shows (`ev`, `co`) and the service verifies. The directive it becomes starts
   with no evidence: new words are a new revision. The prompt publishes the number the
   admission enforces (`{promotion_evidence_min}`), and the entry header marks the
   person's own correction (`source=user_correction`, shown for that origin alone).
5. **The turn keeps its own ground.** The bar is the consolidation's. A turn's extraction
   may still write a directive from what the person states in the message it reads
   (ADR-088), and the person sets any level by hand.
6. **What it costs in provider calls** (ADR-414): none. One more statement reads the
   database per pass.
7. **An exchange counts once for an entry, whatever its later versions**
   (`evidence.record_evidence_event`). The amendment of 2026-12-10 counted an exchange
   once per VERSION of a rule: measured on a second model, the line that had carried a
   promotion was cited again one pass later as the first proof of the directive it had
   become — a rule proved by the exchange it comes from. What was counted for words the
   entry no longer holds is not counted again for the new ones: new words wait for
   exchanges said since. The rule is the shared door's, so a reaction replayed after a
   rewrite counts for nothing either.
8. **A reference stays in the field that cites it** (`recurrence.strip_reference_groups`).
   A reference names a line of ONE pass's block. Measured on the same model: notes ended
   « … (x2, x5, x24) », and the directive one of them became carried the group into the
   turns, where a later pass would read it against another block. A bracketed group
   holding references and nothing else is removed from a title or a content at parsing
   (a repair, ADR-184; every span the rule reads is bounded, ADR-326); the prompt says so.
   A reference written outside a group of its own is left: nothing says it is one.
9. **The words of a directive come to an observation with its promotion, never before**
   (`maintenance_actions._directive_on_an_observation`). The bar held the level a model
   asked for, never the words it wrote. Measured on three models (table below): in three
   runs of eighteen a pass rewrote unconfirmed observations in the operational format
   and left their level alone — ten entries, each ending an L0 that read as a rule, its
   confidence raised by the rewrite. The cause was the prompt's own: STEP 3 asked for
   every narrative entry in that format, or its deletion, and an observation is narrative
   by nature. An `update` that leaves an entry an observation and rewrites it as a
   directive keeps its words and its title, whatever its evidence — a promotion is asked
   by its level — and whatever else it asks applies (a repair, counted
   `observation_words_kept`; the validation refuses it for callers that skip the repair).
   Keeping the words loses nothing: the observation still says what was seen, and keeps
   the confirmations new words would have started without. The form is read by the marks
   every prompt teaches (`cold_review.reads_as_directive`, held to the prompt files by a
   test); STEP 3 now names the levels it concerns, L1 and above, and STEP 5 says what the
   service does. STEP 3 says nothing else of an observation: of two wordings played
   alternately on the smallest model, six runs each, the one that added a sentence about
   observations was no better (a note's recurrence recorded in four runs against five).
10. **A recurrence keeps the lines that can prove its rule**
    (`recurrence.lines_after_the_rule`). A line said before the rule was written refused
    the whole action. Measured on one run of eighteen: a pass confirmed a note of the
    pass before by citing its new line beside the three lines the note came from, and the
    new line — a true recurrence — was lost with them; the note never reached the bar.
    Such a line is a real line of the person, merely too old to prove the rule: it is
    left out, and the later ones are recorded (a repair, counted
    `earlier_lines_dropped`). A recurrence none of whose lines came after the rule, or
    citing a line the block never showed, is refused as before.
11. **An answer wrapped in one Markdown fence is the object it holds**
    (`output_json.load_complete_json`). The consolidation refused it whole — the
    extraction already read it. Measured when the campaign was played again: one model
    of the three wrapped its answer in a fence in four passes of twenty-two (none of
    eighteen the first time), a well-formed batch each time, and each paid pass was
    voided for its wrapping. The fence is taken off for both journal doors and what it
    holds is decoded as strictly as before: words around the fence, a second fence, a
    duplicate key or anything after the object stay refused. The prompt still asks for
    none.
12. **A rule moved to another theme keeps what proved it, unless it becomes a trait of
    the person** (`evidence.starts_unproven`, the update door's one predicate). Every
    change of theme started a rule unproven (amendment 2026-10-07: « A semantic change
    (content, theme or level) starts a new validation history »), and STEP 2 of the
    consolidation asks for reclassifications. Measured in the final campaign below: in
    four of eight English runs, two models of three, a pass moved a rule holding two
    confirmations to another theme without changing a word of it, and the rule fell back
    from « high » to « medium » with no evidence — a rule whose proof a reclassification
    takes away never matures, and a pattern needs mature rules. The proof belongs to the
    words: moved between `self_reflection`, `ideas_analyses` and `learnings`, or out of
    `user_observations`, a rule keeps its revision, its events, its counters and its
    confidence, and a reaction to it still counts. What the amendment of 2026-10-07
    guards stays guarded: an entry that BECOMES `user_observations` claims a trait — the
    only theme that carries a power of its own, an identity facet asks for it — and what
    it earned as a lesson, a reading or a note on LIA's own delivery proves no trait:
    it starts unproven, as new words and a new level do. The portrait is told of every
    change of theme as before. The door serves every writer alike (the consolidation, a
    turn's extraction, the person's own edit); no prompt changes.

### Rejected

- **Counting the recurrence the same action records.** The parser refuses an action that
  confirms a rule and rewrites it (new words start unproven), and a promotion decided in
  the pass that sees the evidence is decided without hindsight.
- **Waiting for « high » (two confirmations).** The shape of a synthesis's supports, and
  a ladder asking a pattern already seen several times for two more occurrences before
  its first rule. The owner asked for one recorded recurrence.
- **Reading the entry's own counter.** `evidence_count` may carry totals no event backs
  on an older entry: the bar reads the events, as the clamp does.
- **Refusing the action.** A promotion asked too early is a level the evidence does not
  carry yet, not an error: whatever else the action asks is kept.
- **Dating evidence by the instant the current words were written.** The entry keeps no
  such instant (its `updated_at` moves with every counter), and the event already says
  which exchange was counted: no column is added.
- **Refusing a note whose words carry a reference.** The finding would be lost for a
  citation written in the wrong place.
- **Refusing a note written as a directive.** It has no earlier words to keep, so the
  refusal would lose what its lines showed; it is filed as an observation, as decided
  the same morning. None of the seventy-two notes the campaign proposed was written so.
- **Promoting an observation whose evidence is there when only its words were rewritten.**
  The evidence makes a promotion possible, never due: the service applies no promotion
  nobody asked.
- **Leaving out a reference the block never showed, like an earlier line.** Nothing
  certifies a reading of a line that does not exist: the action stays refused.
- **Keeping the evidence on every change of theme.** A method lesson turned into an
  interest of the person, on a real replay, is what made a theme a semantic change in
  October: that move keeps starting the rule unproven.
- **Telling the model in STEP 2 what a reclassification costs.** The door decides the
  same whatever the model was told, and a changed prompt is a prompt to measure again:
  the wording of the final campaign stays.

### Known limits

- What the server certifies is WHICH exchange counts, and that it counts once: a line of
  the person this pass showed, said after the entry was written. It never certifies that
  the model read that line right — neither for a recurrence nor for a note. Measured: of
  the seventy-one recurrences the first campaign recorded, one rested on a line that
  shows no such thing (a plain computation, counted as a confirmation of « the figure
  first »). The bar asks for one confirmation, so one such misreading can make an
  observation promotable: `JOURNAL_PROMOTION_EVIDENCE_MIN` is the lever.
- The gates bound creations, promotions and the rewrite of an observation. Rewriting the
  words of a DIRECTIVE the journal already holds stays the consolidation's judgement
  (STEP 3, STEP 4): the rewritten rule starts unproven and cannot reuse what was counted
  for its former words. A rule a pass moves INTO `user_observations` starts unproven too
  (decision 12): a model that files a lesson there by mistake costs it its evidence.
- A rule is read as a directive by the marks the prompts teach. One written with other
  marks (translated, or with no arrow) is not seen: the rewrite goes through as before.
- A bracketed « (x2) » meaning « twice » in an entry's words would be removed as a group
  of references.
- The models differ in what they note and promote, and no gate decides that for them.
  The smallest of the three measured wrote one note where four findings were planted, in
  one first pass of three, and asked no promotion on the French corpus over three passes:
  the bar makes a promotion possible, never due. A finding a pass leaves unwritten comes
  back only when it is said again (three runs of eighteen noted one that way).
- An observation nothing confirms is pruned by STEP 4's stale rule once past its horizon,
  the figure the prompt states: a habit that comes back less often never reaches the bar.
  Read in the prompt, not measured — the corpora's entries are younger than that horizon.
- What was measured: three models from two providers, two invented corpora (French and
  English) written by the author of the rules, three runs of three passes each, on a
  proof account. Production was not measured.

### Proofs

- `apps/api/tests/unit/domains/journals/test_promotion_bar.py` — an observation nobody
  confirmed keeps its level and its words while the rest of the action applies; one
  confirmation carries the promotion; another entry's confirmation carries nothing; a
  contradicted observation is not promoted; the person's own correction needs no
  recurrence and no other origin is dispensed; a directive rewritten, a demotion and an
  observation rewritten at its level are no promotion; the hold is counted and logged
  without a word of the journal; the validation and the admission refuse what the repair
  holds; the prompt reads the number it publishes; the header marks the correction alone.
  Directive words asked without the level, or at the observation's own, leave the entry
  as it was whatever its evidence; the words it already holds are no rewrite; a level its
  supports cannot carry leaves the words too; the repair has its own count.
- `apps/api/tests/unit/domains/journals/test_cold_review.py` — the format every prompt
  teaches for a directive is read as one, the form they teach for an observation is not,
  whatever the language, the arrow or the layout, in time proportional to the words; a
  note written as a directive is still filed as an observation; STEP 3 names the levels
  it concerns and STEP 5 says what the service does with such a rewrite.
- `apps/api/tests/unit/domains/journals/test_recurrence_repair.py` — the lines a note
  came from are left out and the later one recorded, in the order cited, a contradiction
  alike; a recurrence with no later line, or citing a line never shown, stays refused;
  the repair has its own count.
- `apps/api/tests/unit/domains/journals/test_consolidation_output_strict.py` — an answer
  wrapped in one fence is read action by action; words around the fence, an unclosed or
  second fence, another tag and a duplicate key stay refused.
- `apps/api/tests/unit/domains/journals/test_reclassification.py` — which change makes a
  rule a new proposition, theme by theme, every theme of the vocabulary decided; whoever
  starts a validation again asked that door, read from the calls — the preview of a
  person's own edit (`manual_update_projection.py`) had kept the former rule, and an edit
  whose effects differ from its preview is refused; and
  `apps/api/tests/integration/test_journal_evidence_integrity.py`, on PostgreSQL through
  the update door — moved between themes that claim no trait, a rule proved twice keeps
  its revision, its events and « high », and a later reaction still counts; a rule that
  becomes `user_observations`, from each other theme, starts unproven and refuses a
  reaction to its former revision; a reclassification that rewrites the rule starts
  unproven; a reaction stated with a reclassification counts; the portrait reads as stale
  either way. Through the real consolidation
  (`TestWhatThePersonSaidAgainIsEvidence`): a rule two exchanges carried to « high »
  keeps both when the next pass reclassifies it. Decision 12 was not measured with a
  model: what it changes is the door's own, and the reclassifications it concerns are
  the ones measured below.
- `apps/api/tests/integration/domains/journals/test_consolidation_lifecycle.py`
  (`TestAnObservationIsPromotedOnRecordedEvidence`), on PostgreSQL through the real
  service — held with the rest applied; a held promotion alone writes nothing; a
  recurrence recorded by one pass lets the next promote, and the directive starts
  unproven; a confirmation of older words and a liked answer carry nothing; one certified
  confirmation of the current words is enough; the person's correction is promoted at
  once, and the prompt marked it; directive words written without the level leave the
  observation whole while the rest of the action applies, and the confirmation it had
  earned carries the promotion asked at the next pass. Beside it
  (`TestWhatThePersonSaidAgainIsEvidence`, `TestTheColdReviewNotesWhatWasSaid`): a later
  line cited beside the lines a rule came from is recorded alone; a fenced answer is
  applied like any other.
- Measured with the REAL consolidation (same bench and corpus, two paid calls, 0.13 €):

  | Pass | Notes written | Recurrences recorded | Promotions asked | Promotions applied |
  |---|---|---|---|---|
  | First | 3, at L0, all cited | 3 of 3 — one on the observation the journal held | 0 | 0 |
  | Second | 1, at L0, cited | 4 of 4 — one on a note of the first pass | 1, on the observation confirmed by the first pass | 1 |

  The pattern shown a fourth time was recorded on its note and not promoted; the two
  notes nobody confirmed stayed observations; no promotion was asked without recorded
  evidence, so the service held none in this run — the hold is proven by the tests.
- Measured on three models, the same afternoon (owner: « Mesures payantes du lot : tu
  peux continuer si tu en as besoin, qualité avant le cout »): the model the journal
  slot of the development instance holds (A), a smaller one of the same provider (B),
  one of another provider (C), each put in the slot for the bench's own process alone.
  Two invented corpora — the French one above and an English one written to break the
  review (`cold_review_corpus_en.json`: a third party's quoted mail, an instruction
  hidden in pasted text, a claim of LIA's about the person, a one-off, a pattern wholly
  older than the last review, the person's own correction, an observation nothing
  confirms, a rule the person lifts) — three passes a run, the third reading nothing new.
  Every note was read against the lines it cites. A run somebody else moved, or one of
  whose passes never settled, is void and was played again.

  First campaign, eighteen runs (six a model), before decisions 9 to 11:

  | Model | Notes written, all at L0, all cited | Planted findings noted | Recurrences recorded, of those owed | Promotions asked, held | Observations rewritten as a directive, level left alone |
  |---|---|---|---|---|---|
  | A | 24 | 24 of 30 | 24 of 27 | 15, none | 3 |
  | B | 23 | 24 of 30 | 23 of 25 | 4, none | 0 |
  | C | 24 | 24 of 30 | 23 of 26, and 1 on a line that shows no such thing | 14, none | 7 |

  Final campaign, sixteen runs (four of A, six of B and of C), final code and wording:

  | Model | Notes written, all at L0, all cited | Planted findings noted | Recurrences recorded, of those owed | Promotions asked, held | Observations rewritten as a directive, level left alone |
  |---|---|---|---|---|---|
  | A | 16 | 16 of 20 | 16 of 18 | 10, none | 0 |
  | B | 25 | 25 of 30 | 22 of 24 | 3, none | 0 |
  | C | 24 | 22 of 30 | 23 of 26 | 14, none | 0 |

  A pass notes at most three of the four findings a corpus plants in its first days,
  hence « of 30 ». The recurrences not recorded are the rule the person lifts — rewritten
  to what they now ask, or contradicted then deleted with its events — and, once, the
  true recurrence decision 10 now keeps. Over the day's 59 clean runs: 227 notes, none
  written as a directive; 76 promotions asked, none without recorded evidence or the
  person's own correction, so the service held none — the hold is proven by the tests;
  223 recurrences recorded, 1 on a line that shows no such thing. Before decision 11,
  four passes of model B were voided for a fence; after it, at least eight fenced
  answers were read. The observation nothing confirms stayed one in each of the 22
  English runs, and the person's correction was promoted in 18 of them (the four where
  it was not are model B's). Read by hand in the final campaign: 62
  notes of 65 restate their lines, 3 add a clause no line carries (2 of B, 1 of C).
  Decisions 9 and 10 did not have to act in the final campaign: with STEP 3 scoped, no
  pass rewrote an observation, and none cited an earlier line beside a later one — both
  are proven by the tests. 183 paid calls since the owner's go-ahead, 2.82 €.

## References

- [ADR-057: Personal Journals](ADR-057-Personal-Journals.md) — original design
- [ADR-064: Journal Analyst Persona](ADR-064-Journal-Analyst-Persona.md) — quality crisis fix
- [ADR-069: Gemini Embedding Migration](ADR-069-Gemini-Embedding-Migration.md) — dual-vector
- [ADR-076: Health Metrics Ingestion](ADR-076-Health-Metrics-Ingestion.md) — health signal opt-in
- `docs/technical/JOURNALS.md` — operational reference

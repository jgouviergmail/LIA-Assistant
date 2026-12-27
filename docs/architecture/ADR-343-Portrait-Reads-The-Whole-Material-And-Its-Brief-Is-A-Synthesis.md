# ADR-343 — The portrait reads the whole material, and its brief is a synthesis

- **Status**: Accepted
- **Date**: 2026-10-12
- **Amends**: ADR-292 (four sources under five caps; the budgets « stated,
  not a clamp »), ADR-079 (the brief as « core essence in 2-3 dense
  sentences »), ADR-284 (a prompt states what the code enforces), ADR-269 (a
  dated synthesis is kept, never replaced by nothing), ADR-184 (what is
  mechanically repairable is repaired), and the portrait pipeline that shipped
  with commit 499c4cecc (v3.0.0) without an ADR of its own — proven claims,
  a semantic review, a hard clamp before the review, a brief carved out of the
  full, a wipe on every journal change
- **Scope**: `domains/shared/portrait_sources.py` (the seam, nine keys), one
  `portrait_source.py` per source domain, `domains/journals/portrait_sources.py`
  (the assembler), `source_state.py`, `consolidation_output.py`,
  `consolidation_settlement.py`, `lifecycle.py`, `removal_commands.py`,
  `portrait_read.py`, `portrait_builder.py`, the consolidation prompt (the
  review prompt and `portrait_review.py` are deleted by § 6), the journals
  settings, the settings card and its six locales,
  `scripts/journals/measure_portrait.py`

## Context

The portrait went from a free synthesis to a pipeline of proofs in v3.0.0, and
nobody measured what the person received. Measured on 2026-10-12, production
and dev, before anything was decided:

| Fact | Owner's account, production | Dev, three accounts |
|---|---|---|
| Claims proposed → cut by the budget before review → rejected → published | 6 → 1 → 2 → 3 | 3→1, 6→5, 2→2 |
| Published full | 736 characters, 140 of 300 tokens | 122 / 459 / 389 characters |
| Published brief | ONE claim of the full, 257 characters | one or two claims everywhere |
| Sources the prompt received | memories 38 of 81 (2 clamped into ineligibility), interests 15, habits 1, debriefs 0 of 3 (all three clamped into ineligibility) | — |
| Sources the published claims cited | journal entries only | journal entries only |

Three mechanisms produced it. The brief was packed from the full's own
paragraphs under 70 proxy tokens, and a paragraph weighs about fifty, so one
fitted — the prompt promised « a synthesis, not a chopped full text », which the
code could not produce. Five caps bounded the sources (40 memories, 30
interests, 10 debriefs, a 200-character clamp per item that made every clamped
item INELIGIBLE as a proof, 12 000 characters in all), and the prompt's rule
said only journal rules could support a claim, so the four sources were read and
never cited. And every journal change set the four portrait columns to NULL:
between an extraction and the next consolidation (a 5-hour scheduler, a 6-hour
cooldown) no surface had a portrait at all — the owner's « it does not show the
profile any more » of that morning.

The owner's directives: the portrait is fed from ALL the material LIA keeps,
never a limited or truncated selection; the brief is a real summary; the
synthesis is complete; and nothing ships before a measured simulation.

## Decision

1. **Every record about the person is a portrait source, read WHOLE.** The seam
   keeps its closed vocabulary, grown from four keys to nine in the prompt's
   order: `memories`, `interests`, `habits`, `relation_debriefs`, `open_loops`,
   `workboard`, `routines`, `reminders`, `bookmarks` — each with a
   `portrait_source.py` of its own (reader, gates read at call time, exact total,
   never raises, a `FreshnessProbe`), each line one whole item. Not a source,
   and why: the psyche state (LIA's own inner state, numbers the prompt forbids
   restating), the meeting minutes (third parties' words), the peer connections
   (a roster of names). The conversation slice stays the person's option.

2. **One physical bound replaces five caps, and a cut is stated.** The item
   caps, the per-item clamp and the character cap are deleted. The sources may
   take `JOURNAL_CONSOLIDATION_SOURCES_WINDOW_FRACTION` (0.5) of the
   consolidation slot's effective context window (ADR-278's door); sections keep
   their order; when the material exceeds the share, the LAST sections lose items
   from their END at item boundaries, and the provenance states `used` of
   `total` with `reason: over_budget` (ADR-286's rule) — a section whose header
   alone does not fit stays `used` with `used: 0`, never « could not be read »,
   and the settings card names the cut sources on a line of their own. One
   length per item line, `PORTRAIT_ITEM_MAX_CHARS` (the seam's), is a CUT, counted
   as `cut_items`, never a drop; a kept answer's excerpt stops at
   `BOOKMARK_EXCERPT_MAX_CHARS` with the bound stated in its header and NO marker
   in the line (review 2026-10-12: the catalogue admits whole lines only, so a
   marked excerpt was invisible to the model). On the measured deployments (a
   1 000 000-token window) the share is never reached.

3. **The brief is written as its own claims.** `PortraitClaim.placement` is
   `full` or `brief`; the prompt asks for two or three short brief sentences,
   each a claim with its own supports, condensing what the full claims establish;
   `grounded_portraits` publishes each format from its own claims. The brief is
   no longer a prefix of the full.

4. **The portrait is an ANALYSIS of the person, under the v1.45 contract, on nine
   sources** (amended 2026-10-12 b, after the owner's reading of the measured
   output). The v3.0.0 commit `499c4cecc` (2026-10-11, ADR-335 to 338 — none of
   which names the portrait) had replaced the v1.45 instruction « a faceted
   synthesis of the living person » by « describe only what the cited evidence
   supports, preserve each passage's scope »: under those rules the only safe
   sentence restates one item, and the measured output was the material
   paraphrased, one paragraph per source, enumerations included. STEP 7 is the
   v1.45 contract again, extended to the nine sources: a READING of the person
   across the sources on seven facets (`posture`, `focus`, `context`, `rhythm`,
   `tension`, `interaction`, `uncertainty`), never an inventory — no list of
   items, no paragraph per source, a fact only as the ground of a reading, a
   pattern named from the set rather than its items, one isolated item grounding
   no trait. Measured (2026-10-12 c), the model named a pattern and then listed
   what grounded it — the protected slots, the tickets, the open loops — so STEP 7
   says NAME THE PATTERN AND STOP (amendment 2026-10-13): the items are the
   claim's `supports`, shown apart; one example at most; a final reread rewrites
   a sentence that walks through slots, tasks or commitments; `rhythm` names the
   KINDS of time defended, never the slots; and the contrastive example is
   unrelated to the measurement persona, so it cannot be copied into the
   measured output. The brief is the core essence in two or three sentences. A
   reading cites EVERY item it rests on (`PORTRAIT_CLAIM_SUPPORTS_MAX` — a cap of
   eight had forced one-item paraphrases). The budgets
   (`JOURNAL_PORTRAIT_FULL_MAX_TOKENS`, `JOURNAL_PORTRAIT_BRIEF_MAX_TOKENS`) are
   targets the prompt states;
   the publication keeps every admitted reading whole (owner rule: the synthesis
   is complete). Policy `analytical_reading_v5`: every stored portrait is
   recompiled once.

5. **A claim is repaired or dropped, never fatal to the batch.** A provisional
   claim filed under another facet than `uncertainty` is REPAIRED (the facet is
   metadata). A claim whose reference the snapshot cannot resolve — an unknown
   or ambiguous id, a passage that is not the whole current rule, a duplicate,
   an entry this batch changes — is DROPPED and logged
   (`journal_portrait_claims_dropped`, codes only; `admit_portrait_claims`).
   Measured: with the old rule, three candidate consolidations of three were
   refused whole for one such claim, three paid generations for nothing. The
   maintenance actions follow the same rule since the amendment of 2026-10-13:
   measured, ONE action had voided a whole paid run, portrait included, in 3
   runs of 11 on the measurement persona — twice a synthesis on immature rules,
   once supports cited by their portrait id. An abstraction its supports cannot
   carry is REPAIRED (`repair_maintenance`: a new entry is created at L1 — when
   it names at least two rules of the snapshot, since
   [ADR-079](ADR-079-Stratified-Journal-Consciousness.md)'s amendment of
   2026-12-22: one that names fewer, or a rule the journal does not hold, rests
   on nothing and is refused alone —, an
   update keeps the entry's level, a rewrite of a validated L2/L3 keeps its
   words — the level is evidence the code decides, as `_confidence` already
   lowers a confidence), counted (`journal_maintenance_abstractions_repaired`);
   an action the parser cannot read or the snapshot refuses is DROPPED alone,
   with every action naming the same entry (`_parse_actions`,
   `admit_maintenance`, `journal_maintenance_actions_dropped`, codes or fixed
   reasons only); an answer of actions alone, every one refused, is still
   `invalid_output`. Steps 3 and 5 and the transactional rules of the prompt
   publish all of it, and Step 5 says which identifier a support is — an
   entry's `id`, never a `portrait_item_id`, the confusion measured. A failure
   WHILE writing still rolls the whole transaction back (no case observed:
   isolating each write is not built), and a snapshot that moved during the
   call is still `stale`. A batch whose EVERY claim was dropped compiled nothing —
   the words stay, nothing is stamped, the pass is `no_op` when it applied
   nothing — and so does a batch whose only surviving claims are `brief`: a
   brief alone would replace a good full with nothing (review 2026-10-12 b).
   The same review found that a claim-LEVEL fault — a 41st support, a figure in
   a sentence, an unknown facet, a text past its bound — voided the whole paid
   run through the payload's schema: the claims are now read one by one
   (`_parse_claims`), a duplicate support is folded and the tail past
   `PORTRAIT_CLAIM_SUPPORTS_MAX` cut (repairs), an unreadable claim is rejected
   alone with its codes (`rejected_claims`), and both caps are published to the
   model (`{portrait_claims_max}`, `{portrait_supports_max}` — ADR-184). Only an
   action that actually CHANGED its entry bars the claims citing it (a
   zero-effect update is no change), and a paragraph whose own proofs resolve
   is never dropped as the twin of an earlier one whose proofs did not.

6. **No model reviews the readings; what refuses invention is structural.** The
   v3.0.0 semantic review (a second paid call judging `supported`,
   `scope_preserved`, `uncertainty_preserved`, `synthesized` per claim, with a
   receipt bound to the publication) is REMOVED, with its prompt, its receipt,
   its ceiling and its tests. Measured on the analytical contract, 2026-10-12 b,
   on the proof account (deepseek-flash, 0.128 €): the generation wrote
   readings — 0 paragraph restating an item, 0 enumeration, 2 to 2.3 kinds of
   record per reading, against 3 enumerations and one source per paragraph for
   the descriptive baseline — and the reviewer rejected 1 of 9, 3 of 10, 3 of 10
   as « unsupported », after two successive recalibrations of its criterion, the
   second telling it in so many words to refuse only an invented FACT or a
   contradiction and to pass interpretation. A verifier demands a literal proof;
   an analysis has none by definition. What stays is deterministic, claim by
   claim: a reading cites items of THIS snapshot or it is not published
   (`validate_portrait_claims`); a paragraph that RESTATES one cited item — half
   its content words or more are that item's, labels and date stripped, the
   function words of the six languages left out (`PORTRAIT_RESTATEMENT_OVERLAP`,
   `PORTRAIT_STOP_WORDS`; `content_words` is the ONE reading the measurement
   harness shares, so what is measured is what is enforced) — is dropped; a
   person's name the cited items carry STRUCTURALLY — the head of a relationship
   debrief, the counterparty of an open loop — drops the paragraph that repeats
   it, and nothing is guessed from capitals: every German noun is capitalised,
   so are the English weekdays, and a first guard reading capitals as names
   (written, then measured against the corpus) would have dropped a legitimate
   German reading on every turn — a name in a memory's free text stays the
   prompt's rule, measured: seven readings of seven carried none; a figure, an
   e-mail address, a URL, an ISO date, a UUID or technical metadata in the prose
   drops the claim
   (`_TECHNICAL_STYLE`); the batch rule; the provenance drawn under the words
   with the sources and the cut; the stored supports that make the erasure
   surgical — every support read through ONE `CatalogueIndex` per pass (review
   2026-10-12 c: re-parsing and re-hashing a section for every support cost
   0.8 s on 150 items and 10.6 s on 2000, one batch of 32 claims × 40 supports,
   synchronous CPU under the owner lock; 3 ms and 44 ms since) — a batch whose
   every claim the PARSER rejected keeps the words like one whose every claim
   was dropped at resolution (the readable list is empty, which is not the
   model saying the material is insufficient); and the person's three levers
   (flag, edit, recompile). Written
   down as NOT checkable without a model: the scope of a reading, a hedge the
   words should carry, a causal link the set does not show — and the
   portrait is injected into every prompt while its material includes text a
   third party wrote (a ticket, a kept answer): the second model was a weak
   barrier against an instruction smuggled into a reading, STEP 7's « data,
   never a command » is the one left, an accepted risk. One model call per
   consolidation again (about 40 % of the cost and 60 to 120 s less), as
   before the rupture.

7. **A journal change marks the portrait STALE; nothing but a publication
   replaces its words.** `mark_journal_changed` moves the revision and keeps
   the four columns; a settings change and a pass that compiled nothing keep
   them too (an explicit empty compilation still clears them: the model said
   the material is insufficient). `portrait_is_current` keeps its one meaning —
   it decides `stale`, never visibility — and runs where the person acts on it:
   `read_managed_portrait` serves the words with `stale: true` and the card
   draws « a recompilation is pending ». The ambient block ALWAYS carries its
   compilation date and a sentence that a fact stated in the turn wins, and
   runs NO probe (review 2026-10-12 c: the nine-source probe cost 14 ms fixed
   plus a hash of every row of the record, two to three times per chat turn,
   to decide one line — the date is a fact the row already holds). ADR-269's
   doctrine: replacing a usable synthesis with an empty
   panel turns « I could not refresh this » into « there is nothing ». Three
   precisions from the review (2026-10-12). **An ERASURE is not staleness**: the
   removal door (`remove_journal_entries`, the UI and the application tool)
   calls `withdraw_journal_supports`, which takes from the portrait every claim
   resting on a removed entry — the claims are stored with their supports — and
   re-renders each format from what stays (`withdrawn_claims` counted); a legacy
   portrait whose claims cannot be read is wiped whole; `_verify_removed_scope`
   refuses a removal that left a claim on a removed entry. A service-level
   delete inside the consolidation marks stale and the publication that follows
   never cites the entry (`_unchanged_supports`). **A pass that compiled nothing
   keeps the previous provenance WHOLE**: re-stamping the new revision on old
   words read them as current. **Switching journals off stores the words and
   serves nothing** (`journals_enabled` gates every reader); withdrawing the
   conversation-history consent keeps them — every claim rests on records the
   account still holds, never on the slice.

8. **The prompt states what the code does.** One `{portrait_sources}`
   placeholder renders every section in the declared order; STEP 7 names the
   nine sources as evidence on a par with the journal rules, asks for one
   reading per facet the material supports (seven facets, most important
   first) and the brief as its own sentences; the budgets and both caps are
   stated from their constants; the server's own refusals are stated as they
   are enforced, and no verifier is promised. Omitting `portrait_claims` keeps
   the current portrait; an EMPTY list clears it, and the prompt says so. The
   policy version moves to `analytical_reading_v5`, so every stored portrait
   is recompiled once at its next eligible pass.

9. **A repeating reminder is its schedule, never its next instant.** The
   reminders reader renders the instant of a one-off reminder and the recurrence
   of a repeating one, and its probe hashes `content`, `recurrence` and `status`
   — `trigger_at` moves at every firing, and hashed it reopened a paid
   consolidation after each (review 2026-10-12). The habit profile's payload and
   the debriefs' daily expiry predate this lot and are left as they were.

10. **Measured before it is trusted.** `task journals:portrait:measure` seeds
   an INVENTED persona (`scripts/journals/portrait_corpus.json`) into the proof
   account on dev, runs the real `consolidate_journals_for_user` and reads what
   it published; the report of 2026-10-12 is
   `docs/superpowers/plans/2026-10-12-portrait-whole-material-simulation.md`.

## Alternatives rejected

- **Raising the five caps** — a larger page is still a page, and the 200-character
  clamp would still make a long memory ineligible as a proof.
- **A second model call to write the brief from the approved full claims** — one
  more paid call per consolidation for what the generation can do in the same
  call, with the same verification.
- **Keeping the budgets as clamps and raising them** — any clamp drops a verified
  facet whole; the owner's rule is that the synthesis is complete.
- **Keeping the semantic review as a gate and recalibrating its criterion** —
  tried twice on 2026-10-12 b (grounded synthesis, then « refuse invention and
  contradiction only »): 70 to 80 % of grounded analytical readings still
  rejected; a reviewer that must find a literal proof shrinks every portrait
  back to its sources, which is the defect the lot set out to remove.
- **Keeping the review as a logged diagnostic that gates nothing** — a paid
  call whose verdict nothing applies; dead code with a bill.
- **Hiding a stale portrait** (the v3.0.0 behaviour) — measured on production,
  the portrait was absent for hours after every conversation; a dated synthesis
  beats none, and the gate still says it is dated.

## Consequences

- Five new `portrait_source.py` modules (open loops, workboard, scheduled
  actions, reminders, bookmarks) and five scaffold blocks in
  `journal_portrait_source_lines.txt`; `SourceBudget`, `ITEMS_BOUNDED_BY_SOURCE`
  and the memories' selection query are gone (`clamp_item` stays for the
  radio); `flat_item` collapses newlines and cuts nothing.
- Settings: `JOURNAL_CONSOLIDATION_MEMORIES_MAX`, `…_INTERESTS_MAX`,
  `…_DEBRIEFS_MAX`, `…_SOURCE_ITEM_MAX_CHARS` and `…_SOURCES_MAX_CHARS` are
  deleted; `JOURNAL_CONSOLIDATION_SOURCES_WINDOW_FRACTION` (0.5) is added;
  `JOURNAL_PORTRAIT_FULL_MAX_TOKENS` moves from 300 to 400;
  `NEXT_PUBLIC_JOURNAL_CONSOLIDATION_TIMEOUT_MS` moves from 240 000 to 330 000
  (the server bound is 300 s; measured 199 s on production when the
  consolidation still made two model calls with reasoning — kept with the
  margin, the single call still reasons over a 40 000-character prompt).
- `JournalPortraitResponse.stale`; the settings card draws the stale line, nine
  provenance sources and the sources the window cut, in six languages, and
  starts on the format the portrait has; the frontend marks the portrait stale
  after a write instead of blanking it; the provenance carries `cut_items`,
  `omitted_claims` and `withdrawn_claims` (a `portrait_review` receipt an older
  row still carries is dropped at the boundary); the application tool
  publishes `brief`, `compiled_at` and `stale` and no longer
  describes a wipe; a flow asking for the brief is served the full when no brief
  claim was published (the frame budget still decides); the harness restores
  every account column it overwrites and deletes under the proof account's id.
- Measured on dev, HISTORICAL — the first lot, under the descriptive contract
  and the semantic review both since removed (deepseek-flash, the proof account,
  the invented persona): every record read whole (62 memories, 20 interests, 2
  habits, 3 debriefs, 5 open loops, 4 tickets, 3 routines, 3 reminders, 3 kept
  answers); 15 claims proposed, 13 approved, 2 rejected; the full portrait four to six paragraphs
  under the former 300-token clamp, every approved paragraph now; the brief one
  or two dense sentences; sources cited: journal, memories, open loops,
  workboard. Baseline on the same material: 9 proposed, 4 published, journal
  only. Total spend of the simulation: 0.265 €.
- Measured again on 2026-10-12 b, on the analytical contract (five runs,
  0.128 €): what the generation published read as analysis — e.g. the tension
  between a wish to delegate and the habit of rereading every message, the
  tempo of support against the slowness of a workshop — and the brief as a rule
  of interaction; the harness now carries three deterministic oracles
  (`restatement_ratio` on the stored canonical quotes, `enumerations`,
  `mean_source_kinds` / `multi_source_share`), restores every account column
  it overwrote, removes the entries the runs' own maintenance created, and
  refuses a second seed over a live state. One run was lost to a dev scheduler
  sweep writing on the account mid-run (`stale`), one to the maintenance
  contract (`invalid_output`). The restatement figure of that evening was read
  on the journal-backed supports alone (the oracle looked the other supports up
  by an id the stored claims never carry — review 2026-10-12 b); the
  item-agnostic reading of the same texts (every paragraph against every seeded
  item: 0.00-0.03 overlap against 0.05-0.09 for the baseline, 0 enumeration
  against 3) is what the conclusion rests on. The deterministic guards were
  then confronted, at no cost, with the seven readings those runs published,
  each against every seeded item (review 2026-10-12 c): none restates one
  (maximal overlap 0.18, far under `PORTRAIT_RESTATEMENT_OVERLAP`), none carries
  a figure, and
  none carries a name — and the same confrontation found the first name guard
  wrong by construction, since every German noun is capitalised, which is why
  the guard became structural (§ 6).
- Measured once more on 2026-10-12 c, on the GUARDED chain the review left (no
  reviewer, the deterministic guards, the per-claim parse; three runs on a fresh
  seed, 0.049 €): the first run was lost whole to ONE maintenance action — a
  higher-level synthesis without enough mature supports, `invalid_output`, the
  all-or-nothing contract below; the two others published ten readings each,
  and the guards dropped none of the twenty (no false positive), with no
  paragraph restating one item, every facet present and a brief written as its
  own claims. Two residuals, stated: the full portrait ran at 1.6 to 2 times
  its target and the brief at 0.9 to 1.6 times its own (`JOURNAL_PORTRAIT_*_MAX_TOKENS`,
  targets, never a clamp); and in six readings of ten a sentence lists three
  grounds or more — the rhythm, focus and context paragraphs open on a reading
  (« defended windows », « a phase of tidying and closing ») and then list what
  grounds it (the protected slots, the tickets, the open loops), which the
  one-item restatement guard does not see by design, while posture, tension
  and uncertainty read as analysis and the brief as a synthesis.
- Measured on 2026-10-13, after the two maintenance remedies (§ 5) and the two
  prompt levers (§ 4): six runs, 0.109 €, every one published — 10 to 12
  readings, none dropped, no paid pass lost, where one action had voided 3 runs
  of 11 before. The listed grounds receded without vanishing: sentences of three
  commas or more were 6 and 6 readings of ten before any lever, 4, 6 and 6 after
  the first, 3, 2 and 5 after the second, and the `listed_grounds` oracle (one
  sentence naming three cited items) read 0.2, 0 and 0.2, then 0.1, 0.08 and 0.
  `rhythm` names the KINDS of time defended in two runs of three and still walks
  through dated slots in the third; `focus` states a direction after three
  summarised activities. The measurement had first to stop waking the dev
  workers: at every earlier seed the workboard runner executed the persona's
  « todo » ticket — a paid agent turn on the dev slots nobody budgeted, about
  0.11 € in five seeds — and its moves made two consolidations `stale`; a
  reminder due an hour later fired, the interest sweep notified, and fifteen
  projected kept answers stayed orphaned after the teardown. The seed is now
  inert (verified: four minutes, nothing moves, nothing billed) and the teardown
  removes a kept answer through its own door.
- Left open, in writing: the
  corpus states no gender and the model alternates « il » and « elle », which
  a real account's prompt does not settle either; `portrait_is_current` runs
  one aggregate per source — nine since this ADR, over every row, where ADR-292
  ran four with the memories bounded by their page — and it ran at every ambient
  portrait read until review 2026-10-12 c measured it (14 ms fixed plus a hash
  of every row of the record, two to three reads per chat turn) and moved it to
  the journals page alone, the ambient block carrying its date instead (§ 7); a
  cached verdict keyed on the revision stays the next lever for the page if a
  measurement on a large account shows it; the deploy's `.env.encrypted` copies
  are regenerated from `.env` by `deploy-prod.ps1` at the next deployment; a
  failure while WRITING the maintenance still rolls the whole pass back (0 of
  62 production consolidations over 30 days failed at all, read-only
  2026-10-12 c — isolating each write waits for a case); and `rhythm` still walks
  through dated slots in one run of three after two prompt levers — a third
  lever is measured before it is trusted, never assumed.

## Amendment 2026-12-10 — a new day is not a change in a source

§ 9 left « the debriefs' daily expiry » as it was: the debriefs' identity carried the
person's LOCAL DAY, so it moved every midnight whatever the source held. Measured on a
development database of six accounts with a portrait (read-only, keys and counts): the
date was a difference for all six, and the ONLY one for three of them — a consolidation
paid every day by an account in which nothing had moved. In production the slot ran 165
times in thirty days for one maintenance action in a week's twenty-nine passes.

### Decision

1. **A source that reads its rows only while they are young declares the age**
   (`AgeWindow` on its `FreshnessProbe`: the local-date column and the published age).
   Its identity then counts the rows STILL WITHIN that age (`within_age`), beside the
   age itself. It moves the day a row ages out — what the source reads did change — and
   never with the date alone. The debriefs declare `generated_for` and
   `relation_debrief_injection_max_age_days`; `expires_daily` and the `local_day` it
   wrote are gone, and `source_state.py` no longer names another domain's setting.
2. **One passage is paid for the change of shape.** A portrait compiled before this
   amendment stored `local_day`: its state differs once from the one read now, it reads
   as stale and is compiled again at its next eligible pass, then stays quiet.

### Rejected

- **Keeping the day for accounts that hold a debrief.** A debrief far older than the
  published age would still move the identity every midnight; the count of rows within
  the age moves exactly when the reader's own bound does.
- **Reading the stored state leniently to spare the one passage.** Two shapes compared
  through a tolerance is a second definition of « unchanged »; one paid passage per
  portrait ends the old shape.

### Proofs

- `apps/api/tests/integration/test_journal_source_semantics.py` — on PostgreSQL, the
  clock injected: the identity is the same every day a debrief stays within the age and
  differs the day it ages out; an account with no debrief keeps one identity whatever
  the day; `consolidation_needed` answers no for a new day alone, and yes once a debrief
  aged out. The three were red before the change.
- Left open, in writing: the rhythm at which a change in a source's CONTENT is paid for
  (interest signals, the nightly habit profile) is unchanged — the consolidation's
  cooldown bounds it; it is settled with the reading of the exchange history
  (ADR-416), which brings the same question. Settled below.

### Second part — two rhythms (same day)

What the person and LIA said is read by the consolidation since the same day (ADR-416
amendment 2026-12-10): a new message would have been, like a new interest signal, a
reason to pay a consolidation at the next pass — every few hours for an account that
talks every day, for matter a step back gains nothing from re-reading so often.

3. **Two rhythms, one predicate** (`consolidation_lifecycle.consolidation_needed`).
   Settled at the NEXT paced pass: a journal that changed, an attempt to take again, a
   portrait still owed, and a change in the sources that presses (`_presses`): a
   rendering setting, a gate that moved, a source that appeared or went away, a source
   that reads FEWER rows — something removed (by the person or by the source's own
   lifecycle) or a row that aged out of its window. What was removed must not stay in a
   portrait for a whole period. BACKGROUND matter — what a source GAINED, a row that
   changed without leaving its source, and what was said since the last consolidation
   (`conversations/exchange_period.said_since`) — is paid for at most once per
   `JOURNAL_CONSOLIDATION_BACKGROUND_HOURS`, counted from the last successful
   consolidation; an account never consolidated has no period to wait.
4. **A routine's turn is no matter.** What a routine replayed (its instruction and the
   answer of its run) is left out of the block the consolidation reads AND of what buys
   one: an automatism that ran is nothing to step back from.
5. **The person's levers bypass both.** The portrait's feedback and « Consolider
   maintenant » run at once; a row the person corrected without removing it reaches the
   portrait at the next background pass, or at once through those levers — the state
   cannot tell a correction from a refinement, and guessing it would be a second
   definition of « change ».

#### Rejected (second part)

- **One rhythm for everything (the cooldown).** It pays every few hours for what was
  said by an account that talks every day.
- **One rhythm for everything (the period).** An erasure or a closed gate would stay in
  the portrait for a whole period: what the person removed is settled at once.
- **A count of new exchanges as the threshold.** A number of messages says nothing of
  their matter, and is a tuning knob nobody can measure against.

#### Proofs (second part)

- `apps/api/tests/unit/domains/journals/test_consolidation_rhythm.py` — the decision
  table of `_presses`, whole: what presses, what waits, a stored state that cannot be
  compared.
- `apps/api/tests/integration/test_journal_source_semantics.py` — on PostgreSQL: what a
  source gained waits for the period; what it lost, a closed gate, a rendering setting,
  a journal change are settled at the next pass; a first consolidation does not wait;
  what was said since is read once per period, never for an account that does not
  have it read or keeps no history, never for a routine's turn alone.
- `apps/api/tests/integration/domains/journals/test_consolidation_lifecycle.py` — the
  scheduler's query nominates an account that only talked, once it lets its exchanges
  be read, and never for words the last consolidation read or another account said.
- Mutations of the admission played against those tests, each red as aimed.

## Amendment 2026-12-22 — a synthesis of nothing the journal holds is refused

Two consequences of [ADR-079](ADR-079-Stratified-Journal-Consciousness.md)'s amendment of
the same day, where the consolidation stops writing a rule from nowhere:

1. **The repair of § 5 needs rules to file a synthesis lower.** A new pattern or facet
   citing immature rules is still created at L1, the level they carry. One citing fewer
   than two rules, or a rule the snapshot does not hold, carries no level at all: it is
   left as proposed and refused alone by the admission
   (`maintenance_actions._rests_on_rules`), where it used to become a directive nothing
   grounded.
2. **An observation is no matter for the portrait.** An L0 is never one of its supports:
   a portrait the pass compiled owes a note written beside it no follow-up pass. A pass
   that compiled nothing keeps the rule of any change — the journal moved, the words read
   stale until a pass comes (`consolidation_settlement._publish_portrait`).

Proofs: `apps/api/tests/unit/domains/journals/test_cold_review.py` (the repair, both
ways) and `apps/api/tests/integration/domains/journals/test_consolidation_lifecycle.py`
(`TestTheColdReviewNotesWhatWasSaid`: the three portrait cases, on PostgreSQL).

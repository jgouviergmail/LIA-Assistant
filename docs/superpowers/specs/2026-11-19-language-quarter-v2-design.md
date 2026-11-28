# Language Quarter v2 — a place to learn, not only to practise

**19 November 2026 · Owner request, decisions and approved direction.**
Supersedes the first-release scope of [the world-experiences framing](2026-10-29-world-experiences/03-language.md)
for everything below. Plan: [2026-11-19-language-quarter-v2](../plans/2026-11-19-language-quarter-v2.md).

## Why

The owner tried the first Language Quarter and found it too thin: two fixed scenes, no level,
a three-verdict review, three hand-picked expressions, a bare two-counter corner of the World.
The goal of the feature is to help a person **learn, master or perfect a foreign language
through written or spoken practice in situations**, and to **capitalise** on that practice:
every session must leave something that grows (a notebook, reviews, exercises, a measured
progression), segmented by language, for one or several languages.

## Owner decisions (19 November 2026)

| Topic | Decision |
|---|---|
| Model spend | « Le qualitatif avant tout. » Quality first; every paid act stays an explicit gesture of the person. |
| Concurrency | The rule shared with the Theatre is broken: **one open session (practising or paused) per language**, independent of the Theatre. Several languages can be practised in parallel. |
| Quarter form | Cosmopolitan **in form** (each establishment carries a culture: trattoria, tapas bar, Bäckerei, tea house, pub…), but **every place practises every language**. |
| Quarter language | One quarter that speaks the language chosen by the person: names, greetings and shop signs follow it; culture comes from characters, customs and notes of that language. |
| Execution | Inline, all lots in sequence, TDD, a cold adversarial review at the end of every lot. |

## Pedagogical foundations

The design follows established second-language-acquisition practice, each principle mapped
to a mechanism the code enforces:

| Principle | Source | Mechanism |
|---|---|---|
| Can-do levels | CEFR (A1–C2) | A declared level per language; every prompt carries the level's calibration rules (`language_levels.txt`). |
| Task-based learning cycle | Willis (pre-task, task, language focus) | **Prepare** (a situation card: objectives, key vocabulary, culture notes, a starter at A1–A2) → **Practise** (dialogue) → **Debrief** (corrections, upgrades, grammar focus). |
| Comprehensible input i+1, pushed output | Krashen, Swain | The partner speaks at the declared level and pushes slightly beyond it; the debrief offers « upgrades » one step above the learner's own words. |
| Interaction and negotiation of meaning | Long | Situations hold an information gap and a complication the learner must clarify. |
| Corrective feedback | Lyster & Ranta | Two modes: immersion (corrections after the session) or inline notes (one discreet private note when a turn holds an error that matters); the partner recasts naturally either way. |
| Noticing | Schmidt | Corrections quote the learner's exact words, give the corrected form and a short explanation with its category. |
| Lexical approach | Lewis | The notebook holds words **and** expressions/chunks, grammar patterns and culture notes, each with an example in context. |
| Retrieval practice and spacing | FSRS (Anki's scheduler) | Every notebook entry has an FSRS memory state; reviews schedule the next one; « review conversations » ask the partner to make the learner reuse due entries in context. |
| Four strands balance | Nation | Meaning-focused output (situations, encounters), meaning-focused input (partner turns, situation cards, listening via speech synthesis), language-focused learning (debrief, drills, notebook), fluency (repeating situations, timed review rounds). |
| Intercultural competence | Byram | Culture notes per language and situation; partner personas from that culture; register (tu/vous, du/Sie, 你/您) made explicit. |

Explicit non-goals, unchanged from the first release: no certification or claimed CEFR
score, no pronunciation judgement from text, no streak or minutes-connected metric, no real
booking or purchase, no peer matching.

## Concepts

- **Learner profile** — one per account and language: CEFR level, explanation language (any
  of LIA's six), regional variant (`en-GB`/`en-US`, `es-ES`/`es-MX`, `fr-FR`/`fr-CA`, single
  variant for `de`, `it`, `zh-CN`), optional learning goals (encrypted, used to tailor
  situation cards). Practice languages are **all six** LIA languages (French joins).
- **Session** — a training attempt of feature `language` with an `activity`:
  `situation` (catalogue), `custom` (the person's own setting and objective), `encounter`
  (spontaneous chat with a character of the quarter), `review` (a conversation built on due
  notebook entries), `drill` (a generated exercise set). Its profile is frozen at preparation.
- **Situation catalogue** — venues and situations declared in `language_learning/catalog.py`,
  with model-only English seeds in `prompts/v1/language_situations.txt` and UI titles in the
  six locales. Each situation names its venue, theme and suggested entry level.
- **Quarter cast** — one keeper per venue and a set of residents. Personas (model-only English)
  and, per practice language, the character's name, its greeting and the venue's sign name live
  in `prompts/v1/language_cast.txt`; the World only authors where they stand and how they move.
- **Situation card** — generated once per preparation by the coach slot (purpose `prepare`):
  the partner's name and role, the setting, 2–4 objectives at the session's level, 6–14 key
  vocabulary items with glosses, 1–3 culture notes, a starter at A1–A2, and a hidden partner
  brief (facts the learner must discover) that is never published to the browser.
- **Notebook** — per account and language: entries of kind `word`, `expression`, `grammar`,
  `culture`, encrypted at rest, deduplicated by an owner-keyed fingerprint of the normalised
  term, each with an FSRS state. Debriefs **add their vocabulary automatically**; the person
  edits, removes or adds entries freely.
- **Session metrics** — a content-free row per debriefed session (objectives met/total,
  corrections per category, challenge signal, entries added). Progress is computed from it and
  from the notebook and its review log, without any model.

## Session flow

```mermaid
flowchart LR
  P[Prepare: choose situation, level, mode] -->|explicit paid gesture| C[Situation card]
  C --> S[Practise: written or Live]
  S -->|optional paid help: hint, translate, ask| S
  S --> R[Stop → review phase]
  R -->|explicit paid gesture| D[Debrief]
  D -->|same transaction| N[Notebook entries + FSRS reuse + metrics]
```

- **Encounter**: no card. The character's authored greeting (practice language, free) is the
  first partner turn; the learner answers; the debrief works as for any session.
- **Review conversation**: the card is built around up to `LANGUAGE_REVIEW_TARGETS_MAX` due
  entries; the partner creates chances to use them; the debrief judges each reuse, and a reuse
  counts only when the learner's quoted words contain the entry's term.
- **Drill**: the card step generates 6–12 items (cloze, choice, reorder, translate) aimed at the
  learner's recent correction categories and due entries; closed items are graded locally by one
  normaliser shared (with test vectors) by the browser and the server; `translate` items go to
  the coach on request. Linked entries are reviewed through FSRS.

## Paid acts

All model calls go through the existing training execution authority (reserve → dispatch →
publish → close; usage, decisions and quotas unchanged).

| Purpose | Slot | Phase | Output |
|---|---|---|---|
| `prepare` | `language_coach` | preparing | Situation card, or drill items |
| `actor` | `language_partner` | practising (written) | Partner reply, optional inline note |
| `help` | `language_coach` | practising, paused | Hint, translation of the last partner line, or an answer to « how do I say…? » |
| `feedback` | `language_coach` | review | Debrief (situations, custom, encounters, reviews) or open-item grading (drills) |

Local validation never rescues an answer with a second call: an unsupported quotation is
dropped, an unsupported positive verdict becomes `no_evidence`, a reuse claim whose quote lacks
the term becomes `not_used`, an item asserting how the learner *sounded* is dropped (explicit
patterns in the six explanation languages, `language_acoustic_terms.txt`).

## Oral practice

The first release required an operator-maintained list of qualified provider × model × voice ×
device cells, empty by default: speech was never offered. Following the owner's 18 November rule
for the Theatre (« tous les connecteurs live disponibles, sans liste blanche ni liste noire »), the
list and its device-family detection are removed. The person's chosen Live connector is offered
for every practice language. A provider whose sessions run on an agent rehearses on LIA's empty
copy of that agent, which is LIA's own resource: it speaks the practice language, written at
every start (ElevenLabs `conversation_config.agent.language`, an English-only voice model moved
to the v2.5 model of its family; Fish Audio `voice.speaking_language`, and a recognition the
person bound to one language bound to the practised one) and read back before any credential.
A workspace that did not keep the language refuses the start with `language_live_agent_language`.
Correction of 20 November: the first version copied the person's agent's language and refused
every other one, so a French agent never let an English session start in production.
Correction of 25 November: the language alone was not enough. A voice carries the accent of the
language it was made in (three vendors out of four say so in their own words), and the person's
French voice spoke Spanish with a French accent on an agent published in Spanish. A language
session now speaks in a voice its vendor declares for the practised language and variant, the
person's own wherever it is one (ADR-300, amendment of 25 November); a provider that names none
refuses nothing and the session says the voice is not native. The same day a woman of the
quarter was heard in a man's voice: the voice now also has the gender of the character the
session plays, declared by the catalogue or by the card (amendment (b)). Written
practice adds a **listen** control on partner turns and notebook
entries through the browser's own speech synthesis (no server, no spend, hidden where the device
has no voice for the language).

## The quarter in the World

- An eastern district reached from the Theatre forecourt: a main street, a central square with a
  fountain, and side rows of establishments, each a culturally styled open storefront (station,
  caffè, Bäckerei, trattoria, tapas bar, market hall, pharmacy, doctor's practice, hotel,
  bookshop, pub, tea house, boutique, post office, tourist kiosk, estate agency, coworking).
- Shopfronts face the camera (open toward +x or +y), like the existing counters; signs are
  painted in the quarter language and re-baked when it changes.
- **Keepers** stand at their counters, turn toward a nearby person and greet them in the quarter
  language (authored, free). **Residents** follow authored routines (terrace table, fountain
  bench, market, kiosk, easel, bus stop) as a pure function of their own local clock; talking to
  one pauses its clock. Characters are presentation only: never authoritative, never shared,
  never blocking, never a « peer ».
- Approaching a keeper offers its venue's situations and a free chat; approaching a resident
  offers a free chat. Both open the same private workspace as the dashboard.
- Resource discipline (owner directive, 18 November): static art is baked and cropped; characters
  share the bounded actor cache through a quantised pose set; an idle frame pays nothing new;
  the texture envelope of the art tour and the frame cost are measured before and after.

## Data

| Table | Purpose | Content |
|---|---|---|
| `language_learners` | One profile per account and language | level, explanation, variant (clear); goals (encrypted) |
| `language_notebook_entries` | The notebook | kind, FSRS state, due date (clear); term, gloss, example, note (encrypted); owner-keyed fingerprint |
| `language_review_log` | Reviews and in-context reuses | grade, mode, instants (no words) |
| `language_session_metrics` | Content-free debrief summary per session | counts and categories (no words) |
| `training_attempts.practice_language` | The per-language open-session rule | partial unique indexes per (account, language) and per account for the Theatre |

All four tables cascade with the account, enter the account export (decrypted where encrypted)
and the deletion map. Entries outlive their session (`source_attempt_id` is `SET NULL`).

## What is left to the builder

Exact prompt wording, item counts within the published bounds, the quarter's tile geometry, the
characters' appearances and routines, and the visual composition of each storefront — each
proven by the tests and measurements named in the plan.

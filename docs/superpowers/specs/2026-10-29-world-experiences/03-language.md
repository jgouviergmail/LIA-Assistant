# Workstream 3 — Language immersion quarter

[Master plan](README.md) · [Contracts](contracts.md) ·
[Decisions](decisions.md) · [Launch prompt](prompts/03-language.md)

**Status — 19 November 2026.** The first-release direction is accepted under
D01, D03–D07 and D09–D11. This delivery is framing. Language remains
unimplemented and G4 is open. The staged Theatre lifecycle is reusable and has
bounded qualification evidence. Language needs to install its own policy and
prove the adapted common contracts with Theatre both enabled and disabled.

[Product and private workspace](03-language-design.md) ·
[World implantation](03-language-world.md) · [Source/reuse and technical contracts](03-language-contracts.md) ·
[Corpus and qualification](03-language-qualification.md) · [Handoff and review](03-language-handoff.md) ·
[Ordered plan](../../plans/2026-11-19-world-language-quarter.md) ·
[Complete owner request](03-language-owner-request.md)

## Job and useful result

“Let me accomplish something in another language at a level I can handle,
understand what blocked me, and practise that difficulty again.”

Example: ask for a change to a booking, clarify an ambiguous reply, then revisit
the difficult phrase in another scene. Success is communicating the intended
request; perfectly reproducing a model sentence is not the goal.

## Accepted first-release scope

- A genuinely dedicated compact quarter, connected to the isometric campus.
  The detailed proposal is an east-side pedestrian extension from the Theatre
  forecourt, with a station counter and a café. Each place seeds one practical
  goal in the same private workspace used by the dashboard.
- A small authored set of practical scenes: a shop, a journey, a social
  introduction or a work interaction are possible domains. The proposed launch
  uses a ticket change and a café substitution to practise clarification.
- Explicit target language, preferred explanation language and user-selected
  starting difficulty. UI language and learning language remain separate.
- Written and true Live practice using the shared isolated training lifecycle.
- Two correction behaviors: uninterrupted immersion with a later debrief, or
  opt-in coaching at meaningful pauses. Avoid interrupting every sentence.
- Hints, reformulation and a brief debrief with selected examples.
- Explicit saving of practice targets and a deterministic revisit schedule.
  The scheduler need not buy LLM work to decide that something is due.
- An explicit saved goal can seed a later editable exercise. Project links are
  deferred in the detailed proposal. The exercise performs no real booking,
  purchase or message.

Deferred under D01: formal proficiency certification, broad course authoring,
a public ranking, automatic peer matching and pronunciation grading without
qualified audio evidence. Human peer practice may be added through explicit
consent and its own privacy contract; peer translation does not silently run.

## Pedagogical distinctions

The language rubric extends the training contract with communicative objective,
target language, acceptable variants, selected correction mode and practice
targets. It must recognize valid alternative phrasing and separate a failure to
communicate from a harmless accent or stylistic choice.

A difficulty recommendation is a suggestion the user can override. Text
transcripts can support vocabulary and phrasing feedback; they do not prove
pronunciation or acoustic fluency. Only offer audio-specific feedback when the
actual provider pathway supplies adequate evidence and that rubric is qualified.

Saved learning data stays in an explicit pedagogical store. “Practised ordering
a meal” is a learning event, not evidence that the user travelled, bought a meal
or has the preferences spoken by a fictional character.

## Reuse and adaptations

Reuse the implemented training phases, isolation, paid attempts, checkpoint and
export authority. Extend policy-selected scenario and evidence validation. The
native Live offer includes Gemini, OpenAI, ElevenLabs and Fish Audio through
declared capabilities. The owner selected English, German, Spanish, Italian and Mandarin Chinese for conversation. Explanations can be in English or French. The [wire and device matrix](03-language-qualification.md#live-provider-and-device-qualification)
specifies evidence for actually publishing a target and Live combination.

The 18 November retention amendment applies to Focus and Theatre. Extending the
effective training setting to Language is the new decision in the [handoff](03-language-handoff.md#owner-decisions-and-recommendations).
Explicit saved targets and deletion remain central. Language's goals, titles and
performance stay outside the current private-activity summary readers.

Native World text translation is a separate consenting paid action; it is not a
free pedagogical correction service. If exposed during peer practice, retain its
existing payer and attempt contract.

A saved progress view can be deterministic and cached. Fresh personalized
feedback is an explicit accounted call. A reminder should use a native scheduling
mechanism only after user opt-in; project/session creation does not subscribe a
person to notifications.

## Acceptance criteria

| ID | Observable pass condition |
|---|---|
| LNG-01 | A person completes a practical communicative task in both written and qualified Live modes, receiving feedback linked to the stated objective. |
| LNG-02 | The same training lifecycle and billing/isolation contract serves theatre and language; disabling theatre does not disable language. |
| LNG-03 | Target language, explanation language and UI locale can differ; available options match actual supported policy. |
| LNG-04 | Immersion mode does not interrupt each turn with corrections; coached mode provides requested help without losing the exercise checkpoint. |
| LNG-05 | A fixed evaluation corpus includes valid paraphrases, partial success, ambiguity and no usable input; feedback distinguishes those outcomes and does not invent evidence. |
| LNG-06 | No pronunciation score is produced from a text-only transcript. Unsupported audio assessment is clearly unavailable. |
| LNG-07 | Each new actor/correction/debrief call has owner-attributed platform accounting and native decision provenance; personal Live bills remain separate. |
| LNG-08 | Revisit scheduling and saved progress views generate no hidden LLM calls; retries and provider failures obey native uncertain-outcome rules. |
| LNG-09 | A fictional scenario statement does not become personal memory or trigger a real action; saved goals remain explicitly pedagogical and owner-scoped. |
| LNG-10 | Saved learning targets can be inspected, exported and deleted; expiring transcripts and account deletion fence late writes. |
| LNG-11 | Quota exhaustion preserves review/stop controls; input methods, keyboard/touch and reduced-motion behavior retain the common training guarantees. |
| LNG-12 | Any offered peer interaction uses explicit consent and native visibility; it does not grant access to private proficiency records or subsidize translation without payer consent. |

## Validation and useful signals

Extend the theatre corpus with language-specific evidence and representative
difficulty levels. Qualify each offered target-language/provider pairing to the
degree required by the promised behavior; publish the supported pilot subset.
Real speaking comfort, comprehension and turn-taking need human and device
evaluation, not only snapshots or LLM self-grading.

Measure task accomplishment, voluntary revisits and whether users can reuse a
practice target later. Do not infer learning from minutes connected, number of
tokens or a streak. The [qualification plan](03-language-qualification.md)
defines candidate packs, corpus and cell-specific proof. Agree thresholds against
measured baseline before interpreting results.

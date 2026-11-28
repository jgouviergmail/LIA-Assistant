# ADR-396: Private practice — the Theatre and the Language Quarter rehearse without a conversation

**Date:** 2026-11-28 (records the decisions taken from 2026-11-17 to 2026-11-25)
**Status:** Accepted. Implemented; proven by unit, PostgreSQL integration and hermetic browser tests;
both capabilities off by default (`THEATRE_ENABLED`, `LANGUAGE_QUARTER_ENABLED`).

## Context

Two workspaces let a person practise with LIA rather than ask it to act:

- the **Theatre** rehearses a conversation before it happens — asking for help, setting a
  boundary, giving feedback — with LIA playing the other person and a coach reading the
  person's words;
- the **Language Quarter** practises a foreign language in conversation, at a level the person
  declares, with a coach, a debrief, a notebook of what was learned and exercises.

Both speak with a model about things that never happened, often about the person themselves.
Their words must not feed the memories, journals or registers built for real conversations; a
rehearsal must never act; and a voice rehearsal must never run on the person's own voice agent,
whose tools and knowledge would hear words meant for nobody. The design and its qualification
were written in [the world experiences specification](../superpowers/specs/2026-10-29-world-experiences/README.md)
(`02-theatre-*`, `03-language-*`, `training-contract.md`), the plans
[2026-11-17-world-theatre](../superpowers/plans/2026-11-17-world-theatre.md) and
[2026-11-19-language-quarter-v2](../superpowers/plans/2026-11-19-language-quarter-v2.md);
[ADR-392](ADR-392-Focus-Keeps-Time-Private-And-Execution-Owned.md) settled retention for Focus and
the Theatre together. This record gathers the decisions the code already cites.

## Decision

### 1. A practice session is not a conversation

`domains/training` owns the preparation, the acknowledged dialogue, the separate coaching, the
checkpoints and the command receipts of both workspaces. No ordinary conversation, memory,
journal entry or learning target is created from a session; its words live in an encrypted
attempt payload, erasable apart from the attempt's metadata. A source document volunteered to a
rehearsal is read through the attachment detector and the native readers, previewed, and adopted
into the preparation; it creates no attachment, index or lasting file.

What other surfaces may know is bounded and declared: over one week, how many sessions, for how
long and under which titles, for the dashboard greeting, the personal radio and a voice call;
notifications and proactive discussions read the count and the time alone, never a title. Each
reader is switched off in its own settings. The exchange, the review and the person's notes never
leave their workspace.

### 2. One open session per feature, and per practised language

The authority admits one open session at a time for the Theatre and, for the Language Quarter,
one per practised language: Italian and Spanish run side by side, never two Italian ones
(`training/controls.py`). A paused session waits beside a new one in another language.

### 3. What is free and what is paid is declared, call by call

Preparing, editing, reading the history, reviewing the notebook and sending exercise answers call
no model. The paid calls run on native slots and count in the person's usage limits:
`theatre_actor`, `theatre_feedback` and `theatre_research` for the Theatre; for a language
session four calls (`training/language_quarter.py`) — `prepare` (the situation card or an
exercise set), `actor` (the partner, slot `language_partner`), `help` and `feedback` (the debrief,
or the grading of translations, slot `language_coach`). Each session shows what it consumed. A
call reads the session's frozen profile and admitted words only: never the notebook beyond what
the session froze, never an ordinary conversation.

### 4. A voice rehearsal runs on the person's own key, never on their agent

A spoken session runs on the person's own Live connector: the voice is billed by their provider,
never by the instance, and every Live provider is offered for every language. A provider whose
sessions run on an agent of the person's (ElevenLabs, Fish Audio) rehearses on an EMPTY agent of
LIA's own, « LIA rehearsal », which copies only the voice and the model, written at every start in
the rehearsal's language and read back before any credential ([ADR-393](ADR-393-Fish-Audio-Is-A-Second-Voice-Vendor-Behind-Two-Seams.md)).
A language session speaks in a voice of the practised language and of the character's gender,
chosen by the provider from what its vendor declares ([ADR-300](ADR-300-A-Second-Live-Provider-One-Seam-Two-Wires.md)
amendments of 2026-11-25). A dropped connection pauses the session; it does not end it.

### 5. The notebook remembers by FSRS, without words in its log

One term is one entry per account and language whatever its spelling (a keyed fingerprint of its
normal form), its words encrypted. Reviews are scheduled by a faithful port of FSRS-6
(`language_learning/fsrs.py`, MIT notice retained) without random fuzz, so the due date a person
reads is the one computed; at most fifteen new entries join a day. The review log keeps no
words. A typed answer is read one way in the browser and on the server, held equal by shared
vectors (`language_learning/answers.py`).

### 6. Progress comes from records alone

The Progress tab is computed from the notebook's states, the review log and the per-session
summaries the debriefs and exercise sets write — no model, no words, no streak. A level change is
only ever suggested, from the person's last sessions at their declared level.

### 7. A long text is bounded, and every cut is said

Every field a person types may hold a large text (a pasted vocabulary list, a context). Each
bound is a published constant; a preparation no call could read is refused when it is saved
(`training/scene_fit.py`); a call that reads a long conversation leaves out its earliest turns
and says how many (`training/history_window.py`); an optional part of a paid answer outside its
bound is dropped and logged, never the whole answer (`training/tolerant.py`); the session's scene
is a static part of the prompt the providers cache ([ADR-309](ADR-309-One-Prompt-Layout-For-Every-Cache-Mechanism.md)
amendment of 2026-11-25).

### 8. Kept until deleted, readable when switched off

A session is kept until the person deletes it, one at a time or several at once; a deployment may
set a finite lifetime, frozen at creation and shown on each session. Deleting a session removes
its conversation, its debrief and the retries built on it; the notebook keeps what it brought, and
saved takeaways stay until deleted too. Switching a capability off stops new sessions only: what
was kept stays readable and erasable, and goes with the account's export and deletion.

### 9. The quarter's identities are code, its words are prompts

The quarter's venues, situations and cast are identities in `language_learning/catalog.py` —
twenty-eight everyday situations across six languages and their variants, each character's gender
beside its venue — while what a model reads and what a person reads in the practised language
live in `prompts/v1` files, read once per worker and checked complete at boot: a venue without its
keeper, or a greeting missing in one language, refuses to start.

### 10. The registers record runs, never actions

A session performs no action of LIA's and opens no source of the person's, so it writes no action
and no consultation. Its runs are filed in the decision register under the person's authorship:
one per written call that was sent, and one per voice connection at its close, lasting the
connected time it measured ([ADR-263](ADR-263-Execution-Authority-Chain-And-Effect-Register.md)).

## Consequences

- A person can rehearse or practise about themselves without that practice shaping what LIA
  remembers, writes in their journals or proposes later.
- An operator turns each workspace on separately; the voice costs the instance nothing.
- The notebook and progress cost nothing to use: only the explicit paid calls spend.
- Physical-device voice quality, a bilingual review of the six languages' pedagogy and a pilot
  remain qualification steps beyond software proof, recorded in the
  [Theatre qualification](../superpowers/specs/2026-10-29-world-experiences/02-theatre-qualification.md)
  and the [Language qualification](../superpowers/specs/2026-10-29-world-experiences/03-language-qualification.md).

## References

- [Theatre](../technical/THEATRE.md), [Language Quarter](../technical/LANGUAGE_QUARTER.md),
  [LIA World](../technical/WORLD_PROTOTYPE.md)
- [ADR-263](ADR-263-Execution-Authority-Chain-And-Effect-Register.md),
  [ADR-300](ADR-300-A-Second-Live-Provider-One-Seam-Two-Wires.md),
  [ADR-309](ADR-309-One-Prompt-Layout-For-Every-Cache-Mechanism.md),
  [ADR-365](ADR-365-Private-Native-LIA-In-An-Authoritative-Isometric-World.md),
  [ADR-392](ADR-392-Focus-Keeps-Time-Private-And-Execution-Owned.md),
  [ADR-393](ADR-393-Fish-Audio-Is-A-Second-Voice-Vendor-Behind-Two-Seams.md)

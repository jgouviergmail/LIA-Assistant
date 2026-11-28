# Language Quarter

A person practises a foreign language in conversation: French, English, Spanish, German, Italian
or Mandarin Chinese, each with its regional variants (`LANGUAGE_VARIANTS`), from level A1 to C2.
LIA plays the partner, a coach corrects the person's words, and what is learned stays in a
**notebook** that brings it back for review at the right moment. The quarter is a page of its own
under **Personal growth** and a small town in LIA World; both open the same workspace
([`LanguageWorkspace.tsx`](../../apps/web/src/components/language-quarter/LanguageWorkspace.tsx)).
The decisions are recorded in
[ADR-396](../architecture/ADR-396-Private-Practice-The-Theatre-And-The-Language-Quarter.md); the
capability ships behind `LANGUAGE_QUARTER_ENABLED`, off by default.

## Two domains

| Domain | Owns |
| --- | --- |
| [`domains/language_learning`](../../apps/api/src/domains/language_learning/) | Learner profiles (one per account and language), the situation catalogue and the quarter's cast, the notebook and its review log, session summaries, progress. Routes under `/language` (catalogue, quarter, learners, notebook, review queue, progress). No model, provider or network call. |
| [`domains/training`](../../apps/api/src/domains/training/) | Sessions: preparation, the acknowledged dialogue, coaching, checkpoints, command receipts and retention, shared with the [Theatre](THEATRE.md). The Language policy (`language_quarter.py`) declares what each paid call reads and may answer. |

## The catalogue and the quarter

`language_learning/catalog.py` declares the identities: twenty-eight everyday situations grouped
by theme (transport, food and drink, shopping, health, social life, housing, work…) across twenty
venues, and the quarter's shopkeepers and residents, each character's gender beside its venue. The
words live in `prompts/v1`: what a model reads (situation seeds, level guidance, variant names,
personas) is technical English, what a person reads in the practised language (names, greetings,
shop signs) is written in that language. Both are read once per worker and checked complete at
boot: a venue without its keeper, or a greeting missing in one language, refuses to start. Each
situation is placed against the learner's level (easy, at level, one step above, demanding).

In LIA World the quarter is a small town — a station, a post office, a hotel, cafés and bars,
shops, a market, a square with its fountain and a bandstand — whose signs and greetings follow the
practised language. A shop's door or its keeper opens the quarter on its situations, **Talk with**
a resident opens a conversation with them, and a street musician plays public-domain tunes of the
language within earshot ([WORLD_PROTOTYPE](WORLD_PROTOTYPE.md)).

## A session

The **Practise** tab offers a situation, the person's own scene (a long pasted text or word list
is accepted, bounded and its cut said), an encounter in the quarter, a review conversation that
brings back the notebook's due words, and exercises. One session is open at a time per practised
language: Italian and Spanish run side by side, never two Italian ones.

Preparing is free: the session's level, the mode (in writing or aloud), who speaks first, and how
mistakes are pointed out (after the session, or a discreet note as it goes). Four calls are paid
and run on two native slots: `prepare` writes the situation card or an exercise set and `actor`
plays the partner (slot `language_partner`); `help` answers the learner and `feedback` writes the
debrief or grades the translations of an exercise set (slot `language_coach`). Every call reads
the session's frozen profile and admitted words as private fictional data, never the notebook
beyond what the session froze, nor any ordinary conversation; each session shows what it
consumed.

The written partner receives the practised language by name. A local classifier checks each
generated partner turn before publication: a confident mismatch
(`LANGUAGE_PARTNER_MISMATCH_CONFIDENCE`) produces a translated refusal, keeps the provider's
recorded usage and leaves the person in control of trying again. Brief neutral replies and
ambiguous names can pass.

The debrief reads the person's own words: goals met, partly met or unresolved, what worked, the
mistakes to correct by category (grammar, conjugation, agreement, vocabulary, register…),
flagging those that got in the way of understanding, phrasings one step further, a grammar point,
a cultural point, the notebook words reused and whether the level felt easy, right or demanding.
Pronunciation and accent are outside the text-based rubric. The words worth keeping go straight
into the notebook.

## Long texts and the bounds of an answer

Long sessions and pasted texts follow the shared training rules
([THEATRE.md](THEATRE.md#long-texts-and-the-bounds-of-an-answer)): a preparation whose scene no
call could read is refused when it is saved (`training/scene_fit.py`); a reply, a help or a
debrief reads the conversation as far back as its slot's window holds and is told how many of the
earliest turns it does not read (`training/history_window.py`), which the screen shows; an
optional part of a paid answer outside its bound is dropped and logged, never the whole answer
(`training/tolerant.py`). The partner's reply and the help end their system prompt with the
session's scene, the card included, so every turn repeats the prefix the providers cache
([ADR-309](../architecture/ADR-309-One-Prompt-Layout-For-Every-Cache-Mechanism.md) amendment of
2026-11-25).

## The notebook and the exercises

One term is one entry per account and language whatever its spelling: a keyed fingerprint of its
normal form holds it once, its words encrypted (`language_learning/notebook.py`). Reviews are
scheduled by a faithful port of FSRS-6 without random fuzz (`language_learning/fsrs.py`, MIT
notice retained in `FSRS_LICENSE.txt`, golden sequences in the tests), so the due date a person
reads is the one computed; at most `LANGUAGE_NEW_PER_DAY` new entries join a day. A card is
reviewed in several forms — recalling the meaning, writing the word, filling the gap of an
example, choosing among several answers — then rated **Forgot**, **Hard**, **Good** or **Easy**.
The review log keeps no words, and a resent review reads the first one back. A typed answer is
read one way in the browser and on the server, held equal by shared vectors
(`language_learning/answers.py`).

An exercise set (fill-the-gap sentences, multiple choice, sentences to put in order, sentences to
translate) is written on request by the coach for the learner's level. Sending answers is free and
graded at once; translations are graded by the coach when asked. The notebook words a set worked
come back at the pace its results set.

## Progress

The **Progress** tab is computed from records alone — no model, no words, no streak: the notebook
by memory state, what is due now, the reviews of the week and the recall rate over 30 days, the
sessions and goals met, the last `LANGUAGE_PROGRESS_WEEKS` weeks, how corrections evolve between
the latest debriefs and the ones before, and advice on the level only when several sessions
(`LANGUAGE_LEVEL_ADVICE_SESSIONS`) point the same way. A level change is only ever suggested.

## Native voice and availability

The operator controls the capability with the deployment ceiling in
[training settings](../../apps/api/src/core/config/training.py). The Live offer additionally
requires the person's own Live connector, and nothing else: every Live provider is offered, for
every practised language (owner rule of 2026-11-18, no allow-list and no deny-list).

A session speaks the practised language in a voice of that language. On three providers out of
four a voice carries the accent of the language it was made in, so the person's everyday voice is
kept only where its vendor declares it for the practised language; otherwise the provider names
one from what the vendor declares, down to the regional variant where the vendor says it
([ADR-300](../architecture/ADR-300-A-Second-Live-Provider-One-Seam-Two-Wires.md), amendment of
2026-11-25). A session plays a character, heard in a voice of its gender (amendment (b) of the
same day): a character of the quarter declares its own in the catalogue, a partner a situation
card invents is declared by the card's writer (`partner_gender`). A provider whose sessions run
on an agent rehearses on LIA's empty copy of that agent, written at every start in the practised
language and that voice, and read back before any credential
([ADR-393](../architecture/ADR-393-Fish-Audio-Is-A-Second-Voice-Vendor-Behind-Two-Seams.md)).

A gesture opens an isolated native speech session whose deadline is bounded by the session's
remaining Live time (`LANGUAGE_QUARTER_LIVE_MAX_SECONDS`). Pausing joins the connection and
resuming creates a fresh generation; a dropped connection pauses the session, it does not end it.
Only final learner transcripts and final partner transcripts with observed playback enter
coaching; **Clarify my words** lets the learner write what they meant, the original staying
visible. The personal voice bill and platform model usage have separate owners.

## Retention, privacy and the registers

A session is kept until the person deletes it; a deployment may set a finite lifetime, frozen at
creation and shown on the session. Deleting a session removes its conversation and its debrief,
with the sessions resumed from it; the notebook keeps the words it brought. Profiles, notebook and
sessions are part of the account's export and deletion. A session is not a conversation: nothing
said there feeds the memories or the journals, and other surfaces read only the week's count,
duration and titles.

A practice session performs no action of LIA's and opens no source of the person's, so it writes
no action and no consultation. Its runs are filed in the decision register under the person's
authorship, like the Theatre's ([THEATRE.md](THEATRE.md#what-the-registers-hold)): one per written
call that was sent, under `language_partner` or `language_coach`, and one per voice connection,
filed at its close under `language_live`, lasting the connected time it measured.

The [qualification matrix](../superpowers/specs/2026-10-29-world-experiences/03-language-qualification.md)
defines physical microphone, provider isolation, bilingual review and pilot acceptance; the
[v2 plan](../superpowers/plans/2026-11-19-language-quarter-v2.md) records the scope, and the
[local qualification ledger](../superpowers/plans/2026-11-19-world-language-quarter-progress.md)
the executed checks and outstanding external evidence.

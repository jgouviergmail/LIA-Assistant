# ADR-410: Every application operation declares its card, and a card is never a dump

**Status:** Accepted, 2026-12-08. Owner request of 2026-12-08: the confirmations and the
execution results of the settings tools « are not aesthetic at all » — they showed JSON. Three
principles approved the same night: a curated card (D1), a short note only where a consequence
cannot be read from the rows (D2), the approval's validity as a discreet foot (D3); then « the
header and the body of the draft and of the confirmation must be homogeneous, the draft as the
reference ».

Amends [ADR-339](ADR-339-Application-Commands-With-Current-Authority-And-Secure-Continuations.md) (the application commands'
card), [ADR-289](ADR-289-Draft-Surfaces-Drawn-From-One-Description.md) (a result is its draft's
card closed by its outcome, amendment of 2026-12-08) and
[ADR-263](ADR-263-Execution-Authority-Chain-And-Effect-Register.md) (a two-way act's wording says its
way). Applies [ADR-085](ADR-085-Draft-Display-Registry.md) (a registry the boot holds
complete) and [ADR-303](ADR-303-Tool-Failure-Restitution.md) (nothing guessed, nothing read as
success).

## Context

ADR-339 put 146 operations of the application (memories, reminders, routines, spaces, meetings,
skills, peers, tickets, devices, connectors, Live…) under ONE draft type,
`DraftType.APPLICATION_ACTION`. Its card was generic: one row per root of the envelope, labelled
`application_field_<root>`, valued `Before: {json} → After: {json}`, under a paragraph of notes.
The person confirmed a JSON object; the result said « Action executed ».

Measured on 2026-12-08: 146 operations, 349 `application_*` preview words in six languages, some
40 notes of several sentences — some of them false (the Live settings' note promised « a short
connection on your key »: the operation probes nothing). The former card even raised `KeyError`
on an operation it did not know.

## Decision

1. **One declared view per operation** (`apps/api/src/domains/agents/application/cards/`):
   `View(nature, family, facts, hidden, consequences, flat, interface_choices, consistent,
   returned)`. The nature (`CREATE`, `UPDATE`, `DELETE`, `RUN`) decides which side of the
   envelope a fact is read on and the card's mark (the classic cards' pencil and bin); the family
   gives its icon and emoji (`registry.FAMILIES`).
2. **One engine** (`cards/engine.py`) reads a view against the draft's sides. A fact has a kind:
   text, a Markdown answer flattened through the one door (`display/plain_text`), an instant in
   the reader's zone, a recurrence through the recurrence engine, a closed value, a count, a
   switch, a tally, or a domain's own words. A change reads « old → new ». A flat settings patch
   reads one row per setting under the setting's own label, and may declare the reading of a few
   settings (a time of day kept as minutes, a strategy nobody set).
3. **Words come from the screens.** A closed value the interface names reads in the interface's
   words, projected into `application/setting_choices.json` by
   `scripts/application_setting_choices.py` (never re-translated); every other word is the
   card's, in `core/i18n_application_cards.py`, six languages. Titles are infinitives; labels are
   the screens' own.
4. **What no row shows is said, once and short** (D2): a consequence fires on a predicate of the
   side that will stand (the side that stood, for a deletion). The approval's validity closes the
   card (D3).
5. **The reader is known.** `CardContext.reader` (the account the act runs for) lets a domain say
   « Moi » from the reader's side: a ticket's holder, its follow switch.
6. **The boot holds the declarations complete** (`cards/completeness.py`): every acting
   operation is declared, or silent (it can never ask); every word exists in six languages; a
   choice names its vocabulary; a card for an operation that never asks is refused. A guard holds
   the declarations TIGHT (`test_declarations_are_tight.py`): every fact is said, every
   consequence fires and every hidden path is needed by some real draft — recorded through the
   production preparations (`real_drafts.json`) or built through their schemas.
7. **Nothing is dropped, nothing is dumped.** A change no view declares reads as a raw row
   (« Autre changement ») and is logged (`application_card_change_unaccounted`); a value with no
   reading, or a draft naming no declared card, makes the card say it is unavailable
   (`application_card_unreadable`, `application_card_undeclared`).
8. **A result is its draft's card closed by its outcome**: the facts — never the consequences nor
   the validity, which would claim what a refused act did not do — then what the act RETURNED,
   as its view declares it (`View.returned`), on a success alone: the psyche summary written, a
   connection test's verdict, the changes a consolidation made. A value no view declares, a token
   included, is never read. The headline is the register's sentence for the act.
9. **A two-way act says its way.** The register's wording of ten confirmed operations reads the
   way their intent carries (`effects/labels._APPLICATION_WAYS`): « Canal de messagerie
   désactivé », never « activé ou désactivé »; server and web, six languages, boot-asserted.
10. **The former card is gone**: `_former_card` and its displays, 299 unread `application_*`
    words, 49 tables and 73 modules of `core/i18n_*` that only they fed. A guard holds every
    remaining `application_*` word read (`test_application_labels_are_read.py`).

## Amendment 2026-12-25: a list of several operations says each one by its card

A loop approved together is confirmed from a list alone, and a sequence opens on one (ADR-288).
Both named an operation by its title, the one field every envelope has: twenty reminders asked on
a real turn read « ⚙️ Action : Créer un rappel » twenty times, their words and their hours in none
of them. The outcome of the same lot already listed each act's facts.

1. **A line is read from the declared card** (`cards/door.operation_line`): the operation's emoji
   and title, then its card's first facts under their labels, each on one line, bounded and drawn
   as data; an ellipsis marks the facts left out. An operation with no declared card, or a content
   that cannot be read, keeps its title.
2. **What the cards warn of is said under the list, once each** (`cards/door.lot_warnings`):
   approving ten deletions together says they are final, as approving one does.

## What it does not hold

- **A personality is named by its id alone** in its draft — the sides are compared at execution,
  so they carry no title: the card says « Par défaut » or « Une autre personnalité ».
- **A holder or a lane the draft does not name** reads as the interface does: « Quelqu'un
  d'autre » for a peer who held a ticket before, the request's own name for a lane.
- **A ticket created for a peer is not announced to them**: only a reassignment is (observed,
  outside this decision).
- **Numbers and sizes** read through the shared formatters, not yet in the reader's conventions.
- **A batch of decisions** lists each act's facts, not what each returned.

## Measurements

| What | Value |
|---|---|
| Operations declared | 146 / 146 |
| Card words | 443 × 6 languages, plus 26 projected interface vocabularies |
| Card tests | 2 531 (engine, families, completeness, tightness, results, six languages) |
| Visual proofs | four lots, light and dark, 900 / 390 / 320 px, 0 defect measured |
| Removed | `_former_card`, 299 words, 49 tables, 73 modules |

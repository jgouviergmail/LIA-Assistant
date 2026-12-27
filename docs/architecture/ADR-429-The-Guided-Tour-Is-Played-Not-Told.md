# ADR-429: The guided tour is played, not told

**Status:** Accepted, 2026-12-24. Owner request (2026-12-23): « Quand un nouvel utilisateur ouvre LIA nous
avions mis en place un petit parcours de présentation assez basique et toujours en place. Je souhaite que
tu le modernise, que tu le complètes, que tu le rendes dynamique et vivant. C'est le premier point
d'entrée sur LIA […] rassuré par la prise en main et arriver sur LIA avec les principales informations
utiles pour en comprendre son fonctionnement et des fonctionnalités principales. Bien entendu le
rediriger vers la FAQ et le Guide d'utilisation en fin de parcours ». The mock-up was accepted on
2026-12-24 (« ok c'est bien »), the design the same night, and the plan after the owner asked whether it
was truly convincing, which sent every one of its claims back to the code.

Applies [ADR-280](ADR-280-Complete-Capability-Control.md) (what an instance switched off is offered
nowhere), [ADR-342](ADR-342-Opt-In-Runtime-Avatar-Preference-Campaigns.md) (a companion is the
device's), [ADR-206](ADR-206-A-Primitive-Owns-Its-Contract.md) (a control that leaves hands the keyboard
on) and [ADR-294](ADR-294-A-Face-That-Never-Plays-The-Same-Twice.md) (the face claims nothing it has no
evidence for).

Technical document: [ONBOARDING_TOUR.md](../technical/ONBOARDING_TOUR.md). Design:
[2026-12-24-onboarding-tour-design.md](../superpowers/specs/2026-12-24-onboarding-tour-design.md).

## Context

A new account opened on a dialogue of pages to read: an illustration, a title, a paragraph, a list. It
told what LIA is and showed none of it, promised things as given that a new account does not have
(initiatives are off at birth, the cost of a request is hidden at birth), and listed example sentences
nobody could act on. It also kept a constant on the server whose only reader was a comment.

The first plan of the replacement repeated the fault it was meant to cure, one level up: it stated what
the application does from memory. Read against the code, eighteen of its claims were wrong or wrong by
default. A colour chosen in the tour would have been lost at the next page load, because the account
holds the colour and the layout applies the account's. A sentence about cost would have been shown to an
account that displays none. A count of steps and a count of personalities were written in the copy,
though an operator changes both. Each of these is the same defect: the tour as a second, hand-written
description of an application that already describes itself.

## Decision

**1. A step plays what it says.** The tour is a dialogue presented by the person's own companion. Each
step has a stage: LIA's interface in miniature, where a request is prepared and a draft confirmed, a
memory kept then erased, a day's messages given a verdict, an answer said in another tone. The person
acts on the stage. A sentence that only describes is the exception, and it is short.

**2. A demonstration asks nothing of the server.** The scenes are written in advance
(`apps/web/src/components/onboarding/demo/`): no model, no connector, no register row, no spend, and
nothing read from or written to what LIA really knows of the person. The browser journey holds it: the
writes of a whole tour are counted, and they are the real settings alone.

**3. A real setting goes through the door the settings use, and is kept where they keep it.** The tone
through `usePersonality`, on the settings' own card; the companion through its store, on this device;
the colour through `apps/web/src/hooks/useColorThemeChoice.ts`, in the account; light or dark through
the theme's provider, in the account; notifications through the application's prompt. The step says
« on this device » where that is true and nothing where the account keeps the choice. What a door says of
a failure is said with the door's own sentence.

**4. One table says what the tour holds.** `apps/web/src/components/onboarding/tour-steps.ts` lists the
steps, their acts, and what each requires of the instance and of the account (`offered`). The frame, the
progress bar, the count read aloud, the welcome's programme and every « step n of N » read that table:
no step is named that will not come, and no number of steps is written in a sentence. Inside a step the
same rule holds by other means: the day shows the kinds of message this instance sends
(`notificationEventOffered`), the map is the header's own row (`offeredNavEntries`), the list named for
afterwards is the home page's own (`shouldRenderChecklist`, `visibleChecklistItems`).

**5. A sentence the application already says is read, never written again.** Labels of pages, of
settings sections, of kinds of message, of verdicts and of their acknowledgements, of the display modes
and of the accents are read by their keys. What a page is for is the user guide's own sentence, read in
the browser through `apps/web/src/lib/user-guide/page-sentences.ts`: one loader per language, so the
file of the language being read is the only one fetched. A name that the page's catalogue does not hold
(the guide's title) is a copy that a test holds equal to its source in every language.

**6. The tour shows what the chat draws.** The verdicts under a notice are the chat's own chips, taken
out of their transport (`ProactiveFeedbackChips`); a tone is the settings' own card
(`apps/web/src/components/settings/personality-style.tsx`); a swatch is the accent the stylesheet gives
the application (`COLOR_THEME_SWATCHES`, held to `globals.css` by its test). A demonstration cannot drift
from the real thing when it is the real thing.

**7. The end is one act.** Every way out (the last button, « Passer la visite », the guide, the help
page) goes through one function that records the end of the tour, then navigates, and stays in the tour
when the record fails. A tour replayed from the help page belongs to an account that finished it: it
records nothing, so that none of its ways out waits for the server (a dialogue with no other way out,
held open by a write that had nothing to say). The ways out are buttons of one busy group: a link opened
in another tab would skip the record. The last button opens the chat on the sentence chosen, written in
the composer and never sent.

**8. The page yields to the person.** The frame is a container and measures itself: the same sheet draws
a phone and a computer, and the frame's width is known before the first paint. Text sizes multiply the
person's own text scale. A scene is whole at once under reduced motion. The title of a step takes the
keyboard when the step opens, and what replaces a pressed control takes it inside the dialogue
(`useDialogArrivalFocus`), where the page's own helpers see nothing lost. Closing the tour gives the
keyboard back to what had it when the tour opened, the help page's button on a replay: Radix returns it
to a dialogue's trigger, and this dialogue has none (`OnboardingDialogContent`). Arrow keys turn the
pages, but not from a field and not from a dialogue opened over the tour.

The page is held in the six languages, not in the one it was drawn in. The browser journey walks every
step in each of them on two phone widths and in a laptop's window: nothing scrolls sideways, no box
holds more than it shows, and on the laptop no step scrolls. Read in French alone, the first version
cut a German word at its chip's edge and pushed a German button, and its whole step, past the frame.

**9. The old tour goes, whole.** Its components, its illustrations, its keys in the six languages, its
allowances in four guards, and the two constants that counted its pages, the server's among them.

## Consequences

- A new step is an entry of the table, a component, its texts in six languages, and its tests; a step
  that depends on a capability declares it in `offered` and is then counted nowhere it is absent.
- The tour costs nothing to play: no ceiling, no ledger and no provider is involved, so no spend road is
  declared for it.
- The settings gained what the tour needed of them: the act of choosing a colour is one hook shared by
  both; its failure is now said; the swatches are the real accents again (their light values had drifted
  from the stylesheet); the personality card is one component shared by both.
- The user guide gained a door for the browser. A sentence of its `pages` part is now read outside the
  guide: it must stand alone (`docs/technical/USER_GUIDE.md`).
- The companion that floats over the page is hidden while the tour is open, by a rule of the tour's own
  sheet; its preferences are not touched.
- Three things the tour showed were corrected at their source, for every screen that shares them. A
  chosen option card keeps the card's ground under the accent's wash (`choiceGround`,
  `apps/web/src/components/ui/option-card.tsx`): on the page's ground the wash alone left a
  description's grey under the contrast a small text needs. `apps/web/src/hooks/useElementWidth.ts`
  says the width as the element arrives, before the first paint. And the stock personalities'
  descriptions, which the tone step shows, are spelled as their language spells them: six French ones
  had been shipped without their accents (migration `6d387815212b`, the reference seed with it).
- Raw palette allowances shrink by the old illustrations' whole share
  (`apps/web/src/components/ui/__tests__/raw-colour.guard.test.ts`).

## Rejected

- **A richer slideshow** (the same pages, better drawn). It keeps the fault: it tells. The owner asked
  for « dynamique et vivant », and a newcomer learns a gesture by making it.
- **A tour on the real application** (spotlights on the real pages, a real first request). It spends
  tokens before the person has chosen anything, fails where a connector is missing, and its first
  request has the latency and the uncertainty of a model on the screen meant to reassure.
- **Copies of the application's sentences in the tour's own keys.** Faster to write, and the first
  renamed page or re-worded verdict makes the tour lie. Two copies remain, each held to its source by a
  test.
- **Exporting the chat's verdict tables to redraw the chips in the tour.** The tables would have been
  shared and the drawing duplicated; the chips themselves were taken out of their transport instead.
- **Keeping the colour in the browser** (`setColorTheme` alone), as the first plan did: undone at the
  next page load, since the account's colour is applied on every one.

# The guided tour of a new account

What a newcomer meets first: a dialogue presented by their own companion, whose steps play LIA instead
of describing it. The decision and its reasons are
[ADR-429](../architecture/ADR-429-The-Guided-Tour-Is-Played-Not-Told.md); the design is
[2026-12-24-onboarding-tour-design.md](../superpowers/specs/2026-12-24-onboarding-tour-design.md). This
page says what the tour is made of, the rules a change must keep, and how a change is proven.

The tour opens on the dashboard for an account whose `onboarding_completed` is false, and again from
the help page (« Revoir la visite guidée »). A first tour records its end on every way out; a replay
records nothing, and gives the keyboard back to the button that opened it.

## What it is made of

Everything lives under `apps/web/src/components/onboarding/`, its sheet in
`apps/web/src/styles/onboarding.css`, its words under `onboarding` in the six
`apps/web/locales/<lng>/translation.json`.

| File | What it holds |
| --- | --- |
| `tour-steps.ts` | THE table: each step, its act, what it requires of the instance and of the account (`offered`) |
| `OnboardingTour.tsx` | The dialogue: frame, progress, keys, the one way out (`complete`, `leave`) |
| `OnboardingDialogContent.tsx` | The frame's size: nearly the whole screen on a phone, and on a computer what a short window has; and the keyboard given back, when the tour closes, to what had it when it opened |
| `OnboardingTourGate.tsx` | Loads the dialogue on demand, inside an error boundary |
| `tour-context.ts` | What the dialogue hands a step: the offer, the steps, the frame's width, the busy group, the way out |
| `TourStepLayout.tsx` | The order of a step: LIA's words, the stage, the choices |
| `TourHost.tsx` | The person's companion and the line it says, at one of the renderer's own sizes |
| `TypedLine.tsx`, `useTimeline.ts` | A line written letter by letter; the moments of a scene |
| `ChoiceTile.tsx` | A choice drawn as a picture above its name |
| `useDialogArrivalFocus.ts` | What replaces a pressed control takes the keyboard, inside a dialogue |
| `tour-text.ts` | `say`: a sentence set for the page (the guide's typography, typographic apostrophes) |
| `demo/` | The scripts of the demonstrations: no component, no request |
| `steps/` | One component per step, and the pure rules a step reads (`tone-cards.ts`, `plan-map.ts`) |

Three doors were made for it elsewhere, and are shared with what already existed:
`apps/web/src/hooks/useColorThemeChoice.ts` (the settings' own act of choosing a colour),
`apps/web/src/components/settings/personality-style.tsx` (the settings' own personality card) and
`apps/web/src/lib/user-guide/page-sentences.ts` (the user guide's sentence of each page, in the browser).

## The rules

1. **The table decides what the tour holds.** A step that depends on a capability says so in `offered`.
   Whatever counts or names steps reads `offeredSteps`: never write a number of steps, in code or in a
   sentence.
2. **A demonstration asks nothing of the server.** A scene is data in `demo/` and state in its step. If
   a step needs a real answer, it is not a demonstration: it is a setting (rule 3).
3. **A real setting goes through the settings' door and is kept where they keep it.** Read the door
   before using it: who holds the value (the account, the device), what applies it at the next page
   load, what it says when it fails. The step says « on this device » where that is true.
4. **Read what the application already says.** A page, a settings section, a kind of message, a
   verdict, a mode, an accent: by its key. What a page is for: the guide's sentence
   (`steps/plan-pages.ts`). A copy is the last resort, held to its source by a test.
5. **Show the application's own controls.** A choice the settings draw is drawn by their component; a
   chip of the chat is the chat's chip. Extract what is missing from the original rather than redraw it.
6. **LIA is named, never gendered**, in the six languages: the tour is LIA speaking in the first person,
   so a past participle or an adjective about itself is where a gender slips in.
7. **The frame measures itself.** Layout follows the dialogue's own width (`NARROW_FRAME_BELOW_PX`, the
   container queries of the sheet), never the window's, and knows it before the first paint
   (`apps/web/src/hooks/useElementWidth.ts` reads the width as the element arrives: an observer answers
   a frame later, and a phone was shown one frame of the wide header). A text size multiplies
   `--lia-text-scale`.
8. **Nothing moves by itself for a reader who asked for less motion**: `useTimeline` ends at once, a
   typed line is whole, the stage does not scroll.
9. **The keyboard is never dropped.** The title of a step takes it when the step opens; what replaces a
   pressed control takes it (`useDialogArrivalFocus`); a control that refuses stays in the tab order
   (`aria-disabled`); and the tour, closing, gives it back to what had it when it opened (the frame
   remembers: Radix returns the keyboard to a dialogue's trigger, and this dialogue has none, so a
   replay left it on the page). And what is read aloud is live BEFORE its words change: the plan's
   card is silent while the walk moves it and live once nothing does, so that the first page touched
   is heard (`steps/PlanStep.tsx`; a region that becomes live as its words change is not reliably
   read).
10. **A layout holds in the six languages, not in the one it was drawn in.** A word is longer in German
    and a button in Spanish: a row of equal thirds, a label on one line or a name beside its picture
    fits in French and is cut elsewhere. Size a track by its words (`auto`), let a name take a second
    line, and give a narrow frame its own arrangement rather than a smaller font. No box may hold more
    than it shows, and what changes with a choice (the page being shown on the plan) has the room of
    its longest value, so that nothing moves under a finger. What is kept in sight over a scrolling
    part (that same card, on a phone) is held inside what it may cover, never over what a step opens
    on; where the frame is too small to keep it in sight, the touch brings it there, and a
    demonstration never scrolls the page.
11. **A choice stands on the card's ground.** The tour draws on the page's ground: its cards take
    `surface="primary"` and its tiles the same ground (`choiceGround`,
    `apps/web/src/components/ui/option-card.tsx`), chosen or not. A wash of the accent over the page's
    ground alone left a description's grey under the contrast a small text needs.
12. **Words keep their ink, under every accent.** A state is never said by dimming a box that holds
    words: `opacity` composites its text against what is behind it, and the ratchet of dimmed text
    reads a component's classes, not a sheet (a gesture « not reached yet », dimmed, read under the
    contrast a text needs for as long as its scene played). Say it with an edge, a mark or a glyph. A
    ground the sheet tints with the accent, or mixes from two tokens, is measured in the five accents
    and the three depths from the sheet's own figures
    (`apps/web/src/styles/__tests__/onboarding-sheet.guard.test.ts`): the tour is where the accent is
    chosen, the journey scans the default one alone, and a scan cannot measure words over the stage's
    dots.

## Adding or changing a step

1. Add the step to `TOUR_STEPS` with its act, and `offered` when it depends on anything.
2. Write its tests first (`__tests__/`, with `tour-test-kit.tsx`: `inTour`, `configWith`, `newcomer`):
   what is shown where the capability is off, what is written and through which door, where the
   keyboard is after each act.
3. Write the component on `TourStepLayout`, its scene in `demo/` when it plays one.
4. Add its words to the six languages (`title`, `programme` and the rest), then `task lint:i18n`.
5. Add it to the browser journey when it writes a setting or changes the end.
6. Look at it: a phone, a small phone and a computer; light, dark and absolute black; and in German on
   the small phone, where the words are longest. A phone's screenshot shows the top of a step: scroll
   to what is under it before calling it seen.

## Proving a change

```bash
# from apps/web, in PowerShell (vitest ignores mocks under Git Bash); the second path is the sheet's guard
pnpm vitest run src/components/onboarding src/styles/__tests__/onboarding-sheet.guard.test.ts
# the browser journey, against a production build of the application
task test:e2e
```

The journey is `apps/web/e2e/smoke/onboarding-tour.spec.ts`: the end (one record, the sentence in the
composer, nothing sent), a replay from the help page (nothing recorded, the keyboard back on its
button), what is kept after a reload, what the demonstrations do not ask of the server, and the page. The page is held in each of the six languages: on the two phone widths no step scrolls
sideways, no box holds more than it shows (`squeezed`: a word past its chip, a button wider than its
card) and the way on stays in sight; in a laptop's window no step scrolls at all. On the plan, a page
touched answers in sight and moves nothing of the map. Every step is scanned for accessibility in
light, in dark and in absolute black.

Its catalogue of personalities carries the reference seed's own sentences: a card is as tall as its
words, and a made-up short description hid a step that scrolled with the real ones.

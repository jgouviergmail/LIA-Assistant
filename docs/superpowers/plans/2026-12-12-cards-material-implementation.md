# Cards with material (proposal A′) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** give every HTML card of an answer the texture and the illustrations of the entity it
shows (a letter, a planner's page, a notepad, a postcard…) inside the unchanged shell, without
losing a fact, a contrast point or a rule the owner already settled.

**Architecture:** the shell (`lia-cards-craft.css`) stays the only place that paints a card's
ground: it reads three doors a family may declare (`--lia-card-art`, `--lia-card-cut`,
`--lia-card-room-top` / `--lia-card-room-bottom`) and keeps ONE paper colour. Every family's
material lives in ONE new sheet, `lia-cards-material.css`, wrapped once in
`@media (forced-colors: none) and (prefers-contrast: no-preference)`, so the material comes off
as a whole for whoever asks for more contrast. Pictures are files under
`apps/web/public/cards/v1/`.

**Tech Stack:** CSS (Tailwind v4 pipeline, native nesting, `color-mix(in oklab)`), vitest +
postcss guards, Playwright e2e (hermetic, mocked API), pytest for the two renderer changes.

**Spec:** [2026-12-12-cards-material-design.md](../specs/2026-12-12-cards-material-design.md),
proposal A′ as the owner approved it on 2026-12-12 (evening): section « Proposal A′ » there.

## Global Constraints

- The shell keeps its edge (1 px), corners (`--lia-craft-radius`), ONE paper colour
  (`--lia-craft-paper`), no shadow, its inset (`--lia-craft-pad`); nothing is hung on the card
  itself (`::before`/`::after` of a card stay `none`).
- No family paints a paper of its own colour. Colours: the account's theme (accent, ink) or a
  colour the card already carries (the reading's `--lia-weather-condition-color`, a calendar's
  own colour); fixed hues only inside illustrations (stamp, pin, tape, ribbon, lamp, bezel).
- Every mix of a hue with the paper is `color-mix(in oklab, …)`; no `light-dark()`; a night
  value sits under `.dark &`.
- No `font-family` in any card sheet; one title size; nothing moves at rest.
- No drawn sky on the weather card (owner 2026-11-20, 2026-12-06): a wash of the reading's
  colour, the condition's glyph kept.
- No rule per row of a list (owner 2026-11-24); no side rule inside a card (2026-11-23); one
  solid hairline under a header; vignettes upright; a place photo keeps its width.
- Masks behind `@supports (mask-image: none)`; holes cut only inside the band the card keeps
  free of text (its inset, plus its declared room).
- No information is hidden: every text of today's cards stays visible and readable (≥ 4.5:1,
  3:1 for large text) in light, dark and OLED.

## Review Focus

1. A decoration drawn over a word (a ribbon, a postmark, a stamp) on a long title, a long
   description or at 320 px → the decoration oracle (Task 9) refuses any decorated box crossing
   a text box.
2. A hole cut through text when a card is narrow or its text is enlarged (`--lia-text-scale`
   1.3) → the cut-band oracle (Task 9) keeps text out of the masked bands.
3. Contrast of small secondary text on a textured paper in dark theme (measured: 16 failures
   at a 5 % ink line without the secondary-ink rule) → the contrast oracle (Task 9), three
   themes.
4. A family that zeroes its padding (contact, calendar, place sheet, location, web search, MCP)
   ignores the room door → room composed on its own last band (MCP), asserted by the background
   picture oracle (Task 9: a single no-repeat layer smaller than the card, its box read from the
   computed layers, never over a word); the decoration oracle reads pseudo-elements only.
5. An engine without masks or without `prefers-contrast` → today's card, never solid
   rectangles: masks and their pictures under `@supports`, the whole material under the media
   query (guard, Task 2).

## File structure

| File | Responsibility |
|---|---|
| `apps/web/src/styles/lia-cards-craft.css` (modify) | The shell reads the doors; one secondary ink for every card; accent tints mixed in oklab |
| `apps/web/src/styles/lia-cards-material.css` (create) | The material of the twenty families, nothing else |
| `apps/web/src/styles/globals.css` (modify) | Import the material sheet after the family sheets, before motion |
| `apps/web/src/styles/lia-cards-people.css` (modify) | The contact's face: a rounded square instead of the arch |
| `apps/web/public/cards/v1/*` (create) | Textures and illustrations |
| `apps/web/src/styles/__tests__/card-shell.guard.test.ts` (modify) | The shell's doors; masks, clip-paths and the doors refused elsewhere |
| `apps/web/src/styles/__tests__/card-material.guard.test.ts` (create) | The material sheet's structure and its pictures |
| `apps/api/src/domains/agents/display/components/news_article_card.py` (modify) | The family class `lia-news` |
| `apps/api/src/domains/agents/display/components/weather_card.py` (modify) | `WEATHER_CONDITION_CLASSES`, the one set of condition classes |
| `apps/api/tests/unit/domains/agents/display/test_weather_condition_colours.py` (create) | Renderer set == sheet's colour table, both ways |
| `apps/api/tests/helpers/card_reference_cases.py` + corpus JSON (modify) | A news case in the reference corpus |
| `apps/api/tests/unit/domains/agents/drafts/card_reference_corpus.json` + its test (create) | Confirmation cards for the browser oracles |
| `apps/web/e2e/smoke/chat-card-alignment.spec.ts` (modify) | One shell: same edge, corners, line, paper, no shadow, nothing on the card |
| `apps/web/e2e/smoke/chat-card-material.spec.ts` (create) | Contrast, decorations off text, free pseudo-elements, cut bands, material off |
| ADR-332, `HTML_CARDS.md`, design guide, `apps/web/CLAUDE.md`, the spec (modify) | Documentation |

---

### Task 1: The shell's doors (lot 1)

**Files:** modify `lia-cards-craft.css`, `__tests__/card-shell.guard.test.ts`.

**Interfaces — Produces:** custom properties `--lia-card-art` (background layers, default
`none`), `--lia-card-cut` (mask layers, default `none`), `--lia-card-room-top`,
`--lia-card-room-bottom` (lengths, default `0px`); `--lia-card-muted` (the card's secondary
ink, captured on `:root` and on the answer's wrapper).

- [ ] **Step 1 (test):** in `card-shell.guard.test.ts`, the shell rule declares
  `background: var(--lia-card-art, none), var(--lia-craft-paper)`,
  `padding-block: calc(var(--lia-craft-pad) + var(--lia-card-room-top, 0px)) calc(var(--lia-craft-pad) + var(--lia-card-room-bottom, 0px))`,
  and, under `@supports (mask-image: none)`, `mask: var(--lia-card-cut, none)`; the four
  secondary-ink tokens read `var(--lia-card-muted)`. Refused on a card in any composition sheet:
  `mask*`, `clip-path` (new cases « a mask of its own », « a shape of its own »).
- [ ] **Step 2:** run `pnpm vitest run src/styles/__tests__/card-shell.guard.test.ts`: FAIL.
- [ ] **Step 3 (code):** the shell rule as above; `:root` and
  `.lia-response-wrapper[data-card-version='2']` declare
  `--lia-card-muted: color-mix(in oklab, var(--color-muted-foreground) 74%, var(--color-foreground))`;
  `--lia-craft-tint` and `--lia-craft-soft` mixed `in oklab` (same 12 % / 5 %).
- [ ] **Step 4:** the guard passes; the whole `src/styles/__tests__` folder passes.

### Task 2: The material sheet (lot 1)

**Files:** create `lia-cards-material.css`, `__tests__/card-material.guard.test.ts`; modify
`globals.css`, `card-shell.guard.test.ts` (`COMPOSITION_SHEETS` gains the sheet).

- [ ] **Step 1 (test)** `card-material.guard.test.ts`, on the sheet's CSS text (postcss):
  every rule sits inside `@media (forced-colors: none) and (prefers-contrast: no-preference)`;
  every `mask` / `mask-image` declaration and every rule declaring `--lia-card-cut` sits inside
  `@supports (mask-image: none)`; no `light-dark(`, no `in oklch`, no `font-family`, no
  `!important`; the four doors are declared in this sheet only (every other card sheet:
  none); each fixture refused is proven (an unwrapped rule, a bare mask, a `light-dark()`).
- [ ] **Step 2:** FAIL (sheet missing). **Step 3:** create the sheet (header comment, the media
  wrapper, shared private tokens `--lia-material-*` on the wrapper and on
  `.lia-card:is(.lia-draft, .lia-draft-result)`, `.dark &` values), import it in `globals.css`
  after `lia-cards-media.css`. **Step 4:** PASS.

### Task 3: The pictures (lot 1)

**Files:** create `apps/web/public/cards/v1/` — `grain.webp`, `grain-dark.webp`,
`fibres.webp`, `fibres-dark.webp` (neutral ink, lossy WebP, each ≤ 12 KB),
`topo-light.svg`, `topo-dark.svg`, `guilloche-light.svg`, `guilloche-dark.svg` (neutral ink),
`tape.svg` (amber), `pin.svg`, `clip-light.svg`, `clip-dark.svg`, `cone.svg`, masks
`stamp.svg`, `postmark.svg`, `postmark-round.svg`, `rubber-stamp.svg` (double ring + the
`edit_note` glyph of the app's own Material Symbols font, extracted, FILL 1).

- [ ] **Step 1 (test)** in `card-material.guard.test.ts`: the folder ships exactly the files the
  sheet names (`url('/cards/v1/<name>')`), and every name the sheet uses exists; each SVG starts
  `<svg xmlns="http://www.w3.org/2000/svg"`, has a `viewBox`, no script, handler, `href`,
  animation or `<style>`, ≤ 2 KB; each WebP ≤ 12 KB.
- [ ] **Step 2–4:** FAIL, produce the files, PASS.

### Task 4: People families (lot 2)

**Files:** `lia-cards-material.css`, `lia-cards-people.css` (contact face radius `0.5rem`, both
the wide and the narrow rule).

Values are the A′ prototype's (`proto-a2.css`, kept outside the repository), as tuned there:
mail laid paper + stamp/postmark on `.lia-email__overview > .lia-email__head > .lia-illus > span`;
SMS accent glow (`linear-gradient(180deg, var(--lia-craft-tint), transparent 75%)`); event:
room-top `0.9rem`, coil strip + grain, holes `radial-gradient(circle at 9px 16px, transparent 3.4px, #000 3.9px) 0 0 / 18px 100% repeat-x`,
the leaf's weekday on the accent with its top corners (`0.5rem 0.5rem 0 0`), the torn foot kept;
calendar cloth on `.lia-calendar__cover`/`__access`, elastic, ribbon hanging `0.7rem`; contact
linen + grain, notches (`intersect`), white edge + four photo corners, upright; task room-top
`0.4rem`, accent grid 18 px, perforation; reminder amber tape, foot shade, grain; tickets
room-top `0.6rem`, pin, grain.

- [ ] Each family checked at the image (Task 10's board) before the next lot.

### Task 5: World families (lot 3)

Weather: on `.lia-card.lia-weather:not(.lia-weather--hourly, .lia-weather--forecast)` a wash of
`var(--lia-weather-condition-color, var(--lia-craft-accent))` 24 % → 8 % at 50 % over 13 rem
(dark 17 % / 5 %), none from a 36 rem card (the band of 2026-12-06 keeps its own), the glyph
on a disc of its colour. Route: neutral contour lines, two folds, grain. Place
(`.lia-place:not(.lia-location)`): grain; on its sheet's header a stamp and a round postmark in a
`3.6rem` reserved corner. Address (`.lia-location`): fibres, grain, the title row framed as an
envelope's window. Lights: the dark wall, the cone only on `.lia-hues__scene--on`.

### Task 6: Knowledge and media families (lot 4)

File: fibres, the tab and its band in `color-mix(in oklab, var(--color-primary) 14%, var(--color-card))`
(dark 20 %), the clip. Article: grain, drop cap (size, weight, accent). Search and web search:
dotted paper. News: halftone + grain, the dateline in capitals (case and spacing only). MCP:
barcode at the receipt's foot, its room on the card's last part. TV: sheen, grain, bezel and
stand around the whole still. Film: neutral guilloche, grain. Confirmation: the sheet's soft
ground squared in the accent; the rubber stamp (mask file, accent, 60 %) in a `3.6rem`
reserved corner of `.lia-draft > .lia-card-top`.

- [ ] **news (TDD):** `test_news_article_card.py` asserts the card root's classes are
  `lia-card lia-news` (+ nested class); FAIL; add `lia-news` in `news_article_card.py`; PASS.

### Task 7: The weather's condition table (lot 3)

- [ ] **Step 1 (test)** `test_weather_condition_colours.py`: every visual the renderer can return
  (each value of `WEATHER_ICONS` and `PROVIDER_ICONS`, `_visual_for_reading` for squall,
  tornado, `01n`, `02n`, an unknown description) is in `WeatherCard.WEATHER_CONDITION_CLASSES`;
  the set of `.lia-weather--<x>` selectors declaring `--lia-weather-condition-color` in
  `lia-components.css` equals that set (a class nobody emits, or a class with no colour, fails).
- [ ] **Steps 2–4:** FAIL, declare the frozenset (28 conditions + `default`), PASS.

### Task 8: Every family in the browser's corpora (lot 4)

- [ ] A `news` case in `card_reference_cases.py` (a `Kind.NEWS_ARTICLE` registry item, every
  language); regenerate `card_reference_corpus.json`; `test_card_reference_corpus.py` passes.
- [ ] `apps/api/tests/unit/domains/agents/drafts/card_reference_corpus.json`: confirmation
  cards (mail, event, task) in the six languages from `to_html_card`, pinned by a test asserting
  the file equals a fresh render.

### Task 9: The browser oracles (lot 5)

- [ ] `chat-card-alignment.spec.ts`: the shell signature keeps edge, corners, line colour,
  paper colour, shadow and nothing on the card; `backgroundImage` leaves the signature.
- [ ] `chat-card-material.spec.ts` over the reference, SMS and confirmation corpora; samples fr
  390 light, de 320 dark, zh 390 OLED, it 1280 light, fr 1280 dark, fr 390 light at text scale
  1.3:
  - contrast: every visible text (Material Symbols aside) against its composited ground, the
    texture modelled as an 8 % ink layer on each element painting a background image (the
    weather wash and the SMS glow at their strongest), ≥ 4.5 (3 large);
  - decorations: every pseudo-element the material adds (material on vs `contrast: more`) was
    `none` without it, and its box (computed position, inflated 2 px) crosses no text box;
  - cuts: on a masked card no text within `--lia-craft-pad` of the edge the holes sit on;
  - material off (`contrast: more`, then `forcedColors: active`): no background image, no mask,
    no added pseudo-element on any card.
- [ ] Each oracle proven on a failing case (a ribbon lowered onto a line, a hole moved into the
  text, a darker texture), then restored.

### Task 10: The image (every lot)

- [ ] Board fed by the dev server's compiled stylesheet (`build.py --fetch`, outside the
  repository): every touched family in light, dark and OLED, at 390, 320 and 1280 px, with the
  German and Chinese corpora and text scale 1.3; fixes made at once.

### Task 11: Documentation (lot 6)

- [ ] ADR-332 amendment (2026-12-12): the material of each family, the doors, the material
  sheet, what stays (one paper, no sky), the tint mixed in oklab, the measured contrast.
- [ ] `HTML_CARDS.md`: section « The material of each family », the stylesheet table row.
- [ ] Design guide (`.claude/skills/lia-design/readme.md` › Cards) and `apps/web/CLAUDE.md`
  (the shell bullet): two lines each.
- [ ] The spec's status and its « Proposal A′ » section.

### Task 12: Verification (end)

- [ ] `task lint:frontend`, `pnpm exec tsc --noEmit --incremental false`, `task test:frontend`,
  the backend unit tests of display, drafts and corpus, `task lint:docs`, the card e2e specs
  (alignment, motion, reference, material).
- [ ] Cold adversarial review of every changed file; ratchets updated where a measure moved.

# Cards with material (proposal A) — design

**Status:** direction approved on 2026-12-12; proposal A was then revised into **A′** (section 11), approved and implemented the same day. Sections 4 to 9 describe A, kept for the record; where they differ, section 11 rules.
**For:** the session that implements it (another account). This document is
self-contained: read it whole, then the prototype it points to.
**Prototype:** [2026-12-12-cards-material/](2026-12-12-cards-material/README.md)
(rebuild and view it locally; also published as a private artifact on the owner's
account, <https://claude.ai/artifact/KM4vsT8CKAKeQsQVXdt7xv>, which only the owner can
share).

---

## 1. Intent

The owner, on 2026-12-12: « je pensais plutôt avoir un vrai rendu texturé et illustré
comme l'entité qu'elle représente (mails, sms, rdv, meteo, etc...) » — a real
textured, illustrated rendering, each card looking like the thing it represents.

Every HTML card of an answer (the deterministic cards of
[ADR-332](../../architecture/ADR-332-Deterministic-Cards-Received-Facts-And-Message-Owned-Actions.md),
[HTML_CARDS.md](../../technical/HTML_CARDS.md)) keeps its facts, its layout and its
actions, and gains the **paper** and the **picture** of its entity: a letter for a
mail, a phone's bubble for an SMS, a planner's page for an appointment, a piece of sky
for the weather, and so on for the twenty families.

**Success:** the owner recognises each entity at a glance, on a phone first, in light,
dark and OLED, without losing a fact, a contrast point or a millisecond he would notice.

## 2. Decisions already taken (do not reopen)

| Date | Decision | Why |
|---|---|---|
| 2026-12-12 | **No HTML-in-Canvas** for the interface | Shipped in Chrome 157 only (measured active by default in the owner's Chrome 158); WebKit and Gecko have taken no position, so nothing on iPhone, Safari or Firefox, and the iOS shell is WebKit. Textures and pictures need no canvas: CSS and image files reach every engine. Appendix A. |
| 2026-12-12 | **Proposal A, not B** | A: the material lives INSIDE the shared card shell (same edge, corners, inset). B (each card takes its object's shape: envelope flap, perforated ticket, torn page) was set aside: it breaks the thread's alignment and the phone reading rules, and costs more. |
| 2026-12-12 | **All twenty families, as prototyped** | « Pour le reste c'est très bien » after review, with one change: the contact portrait (section 4, row 5). |
| 2026-12-12 | **The contact portrait is no longer an arch** | « L'icône pour les contacts fait un peu pierre tombale » — the app's arch (`border-radius: 50% 50% .3rem .3rem`, `lia-cards-people.css`) became an identity photo held by four photo corners. |

**Owner rules that stay untouched** (each has its guard, keep them green): the card
reads in the person's font (no `font-family` in a card sheet, `response-craft.guard.test.ts`,
`card-shell.guard.test.ts`); one title size (`--lia-craft-title-size`); a card moves once
when it arrives and nothing moves at rest (`lia-cards-motion.css`); a phone reads every
card from its edge; a state is a chip, never a coloured side.

**The one rule that changes** — the shell of 2026-11-23 (ADR-332 amendment, HTML_CARDS.md
« One shell for every card »): edge, corners, inset and « no shadow » stay; **« the same
paper for every card » becomes « the paper of its family »**, declared per family and
derived from the theme tokens. This needs a dated ADR-332 amendment, the HTML_CARDS.md
section, and an adapted `card-shell.guard.test.ts` (section 6.1).

## 3. The prototype, and how far to trust it

- Built from the **real** French reference corpus
  (`apps/api/tests/unit/domains/agents/display/card_reference_corpus.json`, the one the
  shell guard measures), three cards rendered by the real renderers (SMS, news,
  confirmation; they are not in the corpus), and the application's **compiled**
  stylesheet fetched from `lia-web-dev`.
- `prototype/proto-a.css` is the **visual specification**. Its selectors are scoped under
  `#app [data-proto=A]` for the comparison page only; production rules belong in the
  family sheets (section 6), never with an id selector.
- It has been **measured**, not only looked at (section 8). It is still hand-written CSS
  in one sheet: the generic mechanism of section 6 is the work to do.

## 4. The twenty families

Light values first, the night value after « / ». All mixes are `color-mix(in oklab, …)`
with `var(--color-card)` (section 5, rule 4). The exact values are in `proto-a.css`,
one commented section per family.

| # | Family (root) | Entity | Paper | Picture | Notes for the implementer |
|---|---|---|---|---|---|
| 1 | Mail `.lia-email` | a letter that came by post | laid paper: 1 px lines every 5 px (ink 3 %), chain lines every 34 px (ink 4.5 %), grain, on `#f1e2bf` 40 % / `#d9c49a` 7 % | a perforated red stamp and its postmark on the existing envelope | The envelope draws its letter and pocket with its own `::before/::after`: the stamp and postmark hang on the initials' span (`.lia-email__head > .lia-illus > span::before/::after`). Masks `stamp.svg`, `postmark.svg`. |
| 2 | SMS `.lia-sms` | a bubble on a phone's screen | a screen gradient, blue 6 % → card / 10 % | the app's own received bubble, tinted | The app already draws the bubble AND its tail (`.lia-sms > .lia-card-content` and its `::before`, both in `--lia-craft-tint`). Set `--lia-craft-tint` (blue 12 % / 28 %); never redraw the tail. |
| 3 | Appointment `.lia-event` | a planner's page | grain on the card's paper | a spiral binding (coil strokes + holes cut through), the date leaf's weekday on a violet band (`#7c3aed` / `#6d4bd8`) | Holes: `mask: radial-gradient(circle at 9px 16px, transparent 3.4px, #000 3.9px) 0 0 / 18px 100% repeat-x`; padding-top + 0.9 rem. The planner's lines are the rows' (inset bottom shadow on the schedule, the participants heading and each participant). |
| 4 | Calendar `.lia-calendar__cover` + `.lia-calendar__access` | a notebook's cloth cover | cloth crosshatch over the cover's own colour | an elastic band down both blocks, a ribbon hanging under the access block | The access block is painted in the cover's colour: treat both blocks as the cover. Extra right padding so the elastic never covers the access chip. |
| 5 | Contact `.lia-contact` | a rotary file's card | bristol: `#e6edf7` 45 % / `#8fa6c8` 6 %, faint 45° linen, grain | the portrait as an identity photo (radius 0.25 rem, turned −2°, white edge, four photo corners); two notches cut at the bottom | Notches: two radial masks composed with `mask-composite: intersect`. Photo corners: one `::after` on the portrait, four corner gradients. Directory rows on ruled lines. |
| 6 | Task `.lia-task` | a page of a squared notepad | 18 px grid, blue 12 % / 9 % | a micro-perforation cut along the top | `mask: radial-gradient(circle at 6px 7px, transparent 2.1px, #000 2.6px) 0 0 / 12px 100% repeat-x`. |
| 7 | Reminder `.lia-reminder` | a sticky note | yellow `#fde68a` 55 % / amber `#b7791f` 15 %, a faint shade at the foot | a strip of tape at the top | The tape is a background layer (`tape.svg`), not a pseudo-element on the card. |
| 8 | Ticket `.lia-tickets` | a pinned index card | grain on the card's paper | a push pin at the top, a red rule under the header | Rows (chip row, due date) stand on blue ruled lines (inset bottom shadow). |
| 9 | Lights `.lia-hues__scene` | a corner of a room | a dark wall gradient (same idea at night) | a warm light cone under a yellow shade when the lamp is on | `cone.svg` on `.lia-hues__scene--on::before`; stem and foot in a warm grey. |
| 10 | Weather `.lia-weather` | a piece of sky | the card's top is the sky, fading into the paper | a scene per condition, from the avatar's sky artwork | Section 7. |
| 11 | Route `.lia-route` | an unfolded road map | map paper `#e4ecd2` 50 % / `#9fb889` 8 %, contour lines, two folds at 1/3 and 2/3 | a dotted track between departure and arrival | Contour lines are a background image (`topo-light.svg` / `topo-dark.svg`); the track only when two endpoints exist (`:has(.lia-route__endpoint + .lia-route__endpoint)`). |
| 12 | Place `.lia-place:not(.lia-location)` | a postcard | cream `#f2e5c9` 48 % / `#d9c39b` 7 %, grain | a stamp holding a tiny landscape and its postmark, at the header's corner; a photo hero takes a postcard's margin | The location card carries `lia-place` too: exclude it. Header padding-right 3.6 rem so a long title never runs under the stamp. |
| 13 | Address `.lia-location` | a kraft envelope | kraft `#c9a46b` 22 % / `#9c7a45` 12 %, fibres | the title row framed as an envelope window; the existing airmail border stays | Kraft was 30 % in the first pass: it failed contrast (section 8). |
| 14 | File `.lia-file` | a manila folder | manila `#ecd08f` 32 % / `#9a7b3c` 12 %, fibres | `.lia-file__tab` becomes the folder's tab (darker manila, rounded top), the sheet starts under a 0.4 rem band; a paper clip at the top right | The clip is a background layer (`clip-light.svg` / `clip-dark.svg`). |
| 15 | Research `.lia-article`, `.lia-search`, `.lia-web-search` | an encyclopedia page; a research notebook | warm paper; dotted 16 px paper | a three-line drop cap in the accent on the article's first paragraph; a double rule under each header | Drop cap: size and weight only, the person's font. |
| 16 | News `.lia-news` | a newspaper clipping | newsprint `#e6e0d0` 52 % / `#cfc5ad` 7 %, a stronger grain | a double rule under the header, a heavier title | **Renderer change:** `news_article_card.py` emits `class="lia-card "` with no family class; give it `lia-news`. |
| 17 | MCP receipt `.lia-mcp` | a till receipt | cool thermal paper `#eaf1f7` 60 % / `#9fb3c8` 6 % | a decorative barcode at the header's right (a repeating gradient in `currentColor`, 55 %) | Header padding-right reserves its room. The dashed rule, already the receipt's mark, stays. |
| 18 | TV `.lia-broadcast` | a programme guide's page | glossy paper: a soft diagonal sheen | the still inside a TV bezel, on its stand | The image stays whole (owner rule on media): the bezel is padding around it. |
| 19 | Film `.lia-film` | a cinema ticket | ticket paper `#7c3aed` 5 % / 9 %, guilloche | the stub's dashed perforation between the poster and the reading | Guilloche is a background image (`guilloche-light.svg` / `guilloche-dark.svg`). |
| 20 | Confirmation `.lia-draft` | a form before its stamp | carbon-blue 20 px grid on `.lia-draft__paper` | a round rubber stamp (`edit_note`, accent colour, 60 %) on the header | Covers every confirmation card (ADR-410 application cards share `.lia-draft`). The result card (`.lia-draft-result`) is not designed yet. |

## 5. Rules every implementation must hold

Each rule was paid for by a defect found in the prototype (section 8).

1. **The shell is untouched, and nothing is hung on the card itself** (`card-shell.guard`
   forbids it). A picture is a background layer of the card, or a pseudo-element of an
   element INSIDE it that the app leaves free. Before using one, check on the current
   app that it is free: `getComputedStyle(el, '::before').content` must be `none`. The
   SMS tail taught this: the first pass replaced the app's own tail.
2. **A hole is a real cut** (`mask` on the card), so whatever stands behind shows. The
   card sits on the assistant's bubble, not on the page background: a hole painted in
   `--color-background` would be a grey dot.
3. **Every colour has its light value and its night value under `.dark`. No
   `light-dark()`.** Inside a custom property it makes every declaration using it
   invalid at computed-value time on an engine that lacks it (Safari before 17.5): the
   card would lose its whole background instead of keeping today's.
4. **Mix in `oklab`, never in `oklch`**, when a hue meets the card's near-achromatic
   paper: `oklch` interpolates the hue along the shorter arc, and a blue mixed into the
   warm paper came out peach. (Aside, unverified: the app's own `--lia-craft-tint` is
   mixed in `oklch`, which may be why today's icon tiles and SMS bubble read beige.)
5. **On a material the secondary ink moves a quarter of the way toward the main ink**:
   `color-mix(in oklab, <muted> 74%, var(--color-foreground))` for
   `--color-muted-foreground`, `--lia-craft-muted`, `--lia-text-secondary` and
   `--lia-text-muted`. Capture the base muted value on an ancestor first (the prototype
   uses `#app { --a-muted-base: var(--color-muted-foreground) }`): a custom property
   that reads itself is a cycle.
6. **A ruled line belongs to a row** (inset bottom shadow on the row), never to a height
   measured by eye: at text size 1.3 the fixed lines of the first pass crossed the text.
7. **The weather draws a scene for every condition the renderer emits, and a neutral
   sky for any other** (section 7). The neutral default sits under `:where()`, or it
   outranks every scene.
8. **Forced colours and « more contrast » take the material off**: no background image,
   no mask, no decorative pseudo-element; the weather icon comes back.
9. **Masks sit behind `@supports (mask-image: none)`**: an engine without masks keeps
   today's card instead of solid rectangles.
10. **Pictures are files** installed with the app, as the avatar's sky is
    (`apps/web/public/avatars/sky/v1/`): no inline drawing, nothing fetched elsewhere.
11. **Nothing moves, no typeface**: the owner rules of section 2.

## 6. Production design

### 6.1 One door paints the paper: the shell

The shell (`lia-cards-craft.css`) stays the only place that paints a card's ground. A
family sheet **declares** its material and paints nothing:

| Custom property | Holds |
|---|---|
| `--lia-card-paper` | the paper colour (default `--lia-craft-paper`) |
| `--lia-card-art` | the image layers, positions and sizes (default `none`) |
| `--lia-card-cut` | the mask of its holes (default none) |

The shell reads them: `background: var(--lia-card-art, none), var(--lia-card-paper,
var(--lia-craft-paper));` and, inside `@supports (mask-image: none)`,
`mask: var(--lia-card-cut, none)`. `card-shell.guard.test.ts` then still refuses a
family sheet that declares a ground, a border, a shadow or a mask on a card, and allows
exactly these three properties. Dark values go under `.dark &`, as the family sheets
already nest them. The secondary ink (rule 5) is set once, by the shell, on cards.

### 6.2 Pictures

- Textures and pictures in `apps/web/public/cards/v1/` (copy them from
  `prototype/a/`; `assets.py` draws them again). The weather uses
  `apps/web/public/avatars/sky/v1/` directly, never a copy.
- `grain.png` weighs 44 KB: make a smaller tile or WebP, and measure.
- The pseudo-elements the material uses are few (the mail's initials span, the place's
  header, the calendar's two blocks, the lamp's scene, the MCP header, the confirmation
  header, the TV picture, the contact portrait, the route endpoints): keep their list in
  one place and test, on the rendered corpus WITHOUT the material, that each is free.

### 6.3 The weather's table

- Scenes grouped by the classes `weather_card.py` emits (its condition table), plus the
  night classes the sheet already knows: section 7.
- A guard compares, both ways, the set of `lia-weather--*` classes the renderer can emit
  with the scenes declared in `lia-cards-world.css`, and fails on a missing scene or a
  scene for a class nobody emits (the registry rule: a completeness check, never a
  silent fallback). `lia-weather--hourly` and `lia-weather--forecast` are layouts, not
  conditions.

### 6.4 Oracles (each proven on a failing case)

- **Contrast**, a Playwright spec over the reference corpus, beside
  `e2e/smoke/chat-card-alignment.spec.ts`: for every visible text node
  (`checkVisibility()`, Material Symbols excluded) of every family, in light, dark and
  OLED, the ratio between its colour and its paper (the nearest ancestor painting a
  colour) AND between its colour and the paper under a texture line (ink at 8 % over the
  paper) is at least 4.5 (3 for large text). Prototype result: 1 068 texts, minimum 4.64.
- **Weather**: for each of the 29 classes × 3 themes, the card's `background-image`
  names its scene's asset and `--a-sky-top` is the scene's own; the unknown class keeps
  the neutral sky and its icon. Prove it: re-add the defect of section 8 and watch it
  fail (prototype: 28 of 28 caught).
- **Layout**: the existing `chat-card-alignment.spec.ts` (one shell signature, one inset)
  must still pass unchanged.

### 6.5 Other changes

- `news_article_card.py`: the family class `lia-news`.
- Docs: a dated ADR-332 amendment (the shell's paper rule), an HTML_CARDS.md section
  « The material of each family », the CHANGELOG at release. This is a look, not a new
  feature: no FAQ entry unless the owner asks.

## 7. The weather in detail

- The sky is painted **on the card**: on a phone the reading's band
  (`.lia-weather__layout`) has no box of its own (its parts flow in the card's grid), so
  a background on it never shows. Layers: the scene's art, then
  `linear-gradient(180deg, top, mid 45%, transparent) 0 0 / 100% 12.5rem no-repeat`,
  then the card's colour. From 36 rem the band becomes a grid with its own wash: make it
  transparent so the sky shows through.
- **Art keeps to the top-right corner** at every width: the phone centres the reading,
  the wide card puts the air's lines on the right under the art.
- **Scenes** (classes from `weather_card.py`):

| Scene | Classes | Art | Sky (light → night top colour) |
|---|---|---|---|
| sun | sunny | sun glow, rays, core | `#a8d3ff` / `#133a63` |
| sun and cloud | partly-cloudy | the same sun, a fair cloud | `#b2d6f7` / `#173a5c` |
| clouds | cloudy, overcast | a fair cloud, a grey cloud | `#c2ccd6` / `#222c38` |
| rain | rainy, light-rain, heavy-rain, drizzle | a rain cloud, rain | `#b8c6d4` / `#1d2835` |
| storm | stormy, tropical-storm, hurricane, tornado | a rain cloud, a bolt, rain | `#8f9cad` / `#141b25` |
| snow | snowy, light-snow, heavy-snow, sleet, blizzard | a snow cloud, flakes | `#d3dee9` / `#1c2633` |
| fog | foggy, misty, hazy, smoky, dusty | soft horizontal bands | `#d1d6db` / `#232a31` |
| wind | windy, breezy, gusty | wind streaks, a small cloud | `#a8d3ff` / `#133a63` |
| night | clear-night, night, partly-cloudy-night | a moon and stars (+ a cloud) | a full night card whatever the theme |
| neutral | any other (`default`…) | none; the icon stays | `#cfe0ef` / `#1b2a3a` |

- **Night is the same card at night**: the night card overrides its own tokens
  (`--color-card` `#1b2547`, `--color-foreground`, `--color-muted-foreground`,
  `--color-border`, the `--lia-craft-*` and `--lia-text*` / `--lia-surface*` /
  `--lia-border` families), or the readings stay dark on navy.
- The condition's icon is hidden only where a scene is drawn, inside
  `@media (forced-colors: none) and (prefers-contrast: no-preference)`.
- The hourly card (`.lia-weather--hourly`) keeps today's look: not designed yet.

## 8. What the prototype measured, and the defects it cost

The owner asked « es-tu sincèrement et honnêtement pleinement satisfait et convaincu ? »;
the answer was no, and the review found:

| Found | Measured how | Corrected by |
|---|---|---|
| The weather drew 3 of 29 conditions; any other left the card with NO background | a « cloudy » clone: `background-color` transparent | the scene table and the neutral default (rule 7) |
| Contrast fell on 13 families; Address light 4.29 and Reminder dark 4.35 failed AA | the contrast oracle (6.4) | rule 5 and lighter kraft and amber |
| Fixed ruled lines crossed « Échéance » at text size 1.3 | `--lia-text-scale: 1.3`, screenshot | rule 6 |
| The SMS bubble's tail was replaced | the app's `::before` already drawn (16 px) | rule 1 |
| `light-dark()` in 12 custom properties | read in the CSS (deduced, not run on an old Safari) | rule 3 |
| While fixing the weather, a default outranked every scene, and the night card's top became unreadable; the first check (« a background is present ») did not see it | a screenshot, then the stronger oracle of 6.4 | `:where()` |

**Not verified yet:** the five other languages of the corpus (long German titles,
Chinese), long collections of cards (the `enveloppes` and `mixed` cases), a real Safari
or the WebKit project, a 320 px phone, and the paint cost of a long thread on a slow
phone.

## 9. Lots and effort

About **16 to 20 hours** of implementation, plus the owner's validation at the image
between lots.

1. The shell's door (6.1), the secondary ink, the adapted shell guard, the free-hosts
   test (6.2).
2. People families: mail, SMS, appointment, calendar, contact, task, reminder, ticket.
3. World families: weather (with its table and guard), route, place, address, lights.
4. Knowledge and media: file, research, news (renderer class), MCP, TV, film,
   confirmation.
5. Oracles: contrast and weather e2e, forced colours; the unverified list of section 8.
6. Documentation: ADR-332 amendment, HTML_CARDS.md.

At every lot, show each touched family **at the image** in light, dark and OLED, at
390 px, 320 px and desktop widths, with long content: the owner judges the image, not
the tests.

## 10. Out of scope

Proposal B (card shapes); HTML-in-Canvas; any motion at rest; a per-account switch
(not asked for); the hourly weather card and the confirmation result card (not designed).

## Appendix A — HTML-in-Canvas, the facts behind the decision

- Measured on 2026-12-12 in the owner's Chrome 158, no flag, no token:
  `drawElementImage`, `texElementSubImage2D`, `captureElementImage`,
  `updateElementGeometry` and the `paint` event exist; an element drew into a 2D canvas
  and its pixels read back. A cross-origin image without CORS stays blank; with CORS
  (`crossOrigin: 'use-credentials'`, as `apiImageProps` loads API images) it is drawn.
- Read: shipped in Chrome 157 after an origin trial from Chrome 148; renamed twice in
  2026 (`layoutsubtree` → `content="drawable"`, `texElementImage2D` →
  `texElementSubImage2D`); WebKit and Gecko « no signal », Mozilla with concerns about
  fingerprinting and compatibility. Sources:
  <https://developer.chrome.com/docs/web-platform/html-in-canvas/concepts>,
  <https://developer.chrome.com/blog/html-in-canvas-ot-changes>,
  <https://github.com/WICG/html-in-canvas>,
  <https://groups.google.com/a/chromium.org/g/blink-dev/c/BpWbzJ9P22s>.
- Where it would still be unique (not requested): a face textured on the avatar's 3D
  body (ADR-340's « projected DOM/SVG layers, not a facial mesh »), Chrome-only.

## 11. Proposal A′ — what was approved and built (2026-12-12, evening)

Asked to remove from A the contradictions with decisions already taken, keeping the aim (cards
more aesthetic and immersive, no information lost), the owner approved A′:

- **ONE paper for every card** (the 2026-11-23 rule stands): the material is a texture drawn in the
  theme's own ink plus the pictures of each entity; colours are the account's theme or a colour the
  card already carries; fixed hues only inside pictures.
- **Removed from A:** the papers tinted per family; the drawn sky and the night card (the weather
  card wears on a phone the wash of its reading's colour, as the wide band since 2026-12-06, its
  glyph kept); the rule under each row of a list; the dotted track along a route and beside a film's
  poster; double rules, the red rule and the heavier news title; the tilted contact photo (now the
  upright rounded square of Relations, 2026-12-05); the margin that shrank a place's photo.
- **Production design** (supersedes 6.1): the shell reads `--lia-card-art`, `--lia-card-cut` and
  `--lia-card-room-top` (no paper door: the paper is one); every family's material lives in
  `apps/web/src/styles/lia-cards-material.css` under ONE
  `(forced-colors: none) and (prefers-contrast: no-preference)` query; pictures in
  `apps/web/public/cards/v1/`; the accent's tints mixed in oklab; one secondary ink on every card.
- **Defects of the prototype found and fixed while building:** the place stamp hung into the chips'
  line; the leaf's weekday band overflowed the leaf on a narrow card; the calendar's elastic ran down
  the middle of a wide card; the ribbon could lie over a long description; the leaf's torn foot was
  clipped.

The record of what was built and why: ADR-332, amendment « the material of each family »
(2026-12-12); the reference: [HTML_CARDS.md](../../technical/HTML_CARDS.md#the-material-of-each-family-2026-12-12);
the plan: [2026-12-12-cards-material-implementation.md](../plans/2026-12-12-cards-material-implementation.md).

# News › Magazine — a composed front page for wide screens

**3 December 2026 · Owner request and approved decisions.** Rework of the third layout of the
News feed (`components/news/NewsFeed.tsx`). Front end only: no API, schema or migration change.
Composes [ADR-402](../../architecture/ADR-402-News-Owned-Evidence-And-Durable-Paid-Work.md)
(decision 3: how the list is drawn is the device's choice) and the design system
(`.claude/skills/lia-design/readme.md`).

## Why

Owner, 2026-12-03: « la vue magazine pour News n'est pas vraiment satisfaisante, probablement à
cause de la contrainte qu'elle soit également disponible sur téléphone. Je propose donc que la vue
magazine ne soit pas disponible sur téléphone mais uniquement sur desktop. Dans cette optique je
souhaite que tu révises cette vue afin d'en faire une véritable vue magazine, travaillée et
esthétique. »

What the « Magazine » layout is today (read in the code and on the screenshots of the 1 December
proofs): the « Cards » layout whose first card is enlarged (`NewsArticleHero`, picture 3/5 beside
the words 2/5), then three ordinary cards, then the « List » rows framed on two columns. Every
article is a box of its own (edge, shadow); every title but the first has the same size; the
opening leaves an empty band under its standfirst, because its words are much shorter than its
picture; on a phone everything stacks into one column. Nothing in it is composed.

## Decisions

| # | Decision | By |
|---|---|---|
| D1 | The magazine is offered from a viewport of **64rem (1 024 px)**: computers and tablets held landscape. Below, its toggle is not drawn, and a device that had chosen it draws **Cards** without forgetting the choice: the magazine comes back when the window widens again. | owner (D1), threshold mine |
| D2 | **The feed's order is kept** (option A): the most recent article opens the page; the composition varies the sizes, never the order. Same articles, same order as List and Cards. Rejected: sections by category (reorders the page, moves an article when its label arrives, two or three articles per section on a page of thirty). | owner |
| D3 | **The person's font** (owner rule 2026-11-24): no `font-family`; the hierarchy is made of size, weight, case, tracking, space and rules. | owner rule, kept |
| D4 | The magazine's titles go above the application's dense scale (20 px ceiling): up to about 42 px for the opening. Recorded as a design-system exception for this one editorial surface. | mine, announced |
| D5 | A picture is never drawn wider than the proxy serves it (`NEWS_IMAGE_EDGE`, 960 px): a wider sheet gains a column instead of enlarging its pictures. | mine, announced |

## Goals

- A front page that reads as edited: one sheet of paper, stories parted by rules and column
  rules, a strong opening, a clear hierarchy of four sizes, pictures used large where they are
  shown, text-only stories that read as text.
- Every article of the page shown, in the feed's order, with what each layout already offers:
  its title as the way in, its source and moment, its categories, its marks (advertising,
  updated since read, text unavailable), its read state, « keep » and the publisher's page.
- Robust to what a real feed holds: titles of 30 to 120 characters, empty or long standfirsts,
  articles without pictures, articles not judged yet (no category), a page of 10 to 100
  articles, a selection of 1 to 9 articles, a serif or monospace font, text enlarged 150 %.
- Proven at the image before it is reported (1 024 / 1 280 / 1 599 / 1 600 / 1 920 px; light,
  dark, OLED) and held by geometric oracles in the browser.

## Non-goals

- No server change: no new field, no larger picture, no reordering, no category sections.
- List and Cards are not changed (beyond the shared title's unread dot, see below).
- No new AI act, setting or record; « L'essentiel », the bar, the counts and the pager stay
  where they are.
- No phone or portrait-tablet magazine.

## Anti-goals (would be a failure even if it works)

- A grid of cards renamed « magazine »; a box per article.
- A visible void: under a standfirst, at the foot of a column, beside a picture.
- The neutral cover enlarged in a large frame for an article that has no picture.
- An article hidden, duplicated or moved out of the feed's order; a reading order (DOM) that
  differs from the visual order.
- A chosen typeface; a cut word, a clipped control, a horizontal scroll.
- A layout shift once the page is drawn (frames have their size before their picture arrives).

## Constraints

- **Order and reading**: the DOM order is the feed's order and the visual order
  (WCAG 1.3.2, 2.4.3; `news-feed-controls.spec.ts` already asserts the same order across layouts).
- **Actions** stay visible at rest (ADR-208), above the title's stretched link (`z-10`).
- **Lines and panels** (owner rule 2026-10-21, 2026-11-24): one neutral line colour (`border`);
  the sheet is a surface (`rounded-surface`, `bg-card`, `border`); a picture inside it is a block
  (`rounded-lg`); stories are not panels, so no ground alternates inside the sheet.
- **Motion**: one curve `cubic-bezier(0.4, 0, 0.2, 1)`, durations 150 / 250 / 350 ms, nothing
  under reduced motion.
- **Pictures** come through the bounded proxy (`newsImageUrl`, `NewsIllustration`), 960 px at
  most; `has_image === false` means the source declared none, `null` means « the door decides »
  (a picture is asked for).
- **Concurrency**: another session has a pending change in `NewsIllustration.tsx` (its
  docstring). This work does not edit that file, and re-reads every shared News file before
  editing it.
- **Gates**: the frontend ratchets (complexity, react-hooks, a11y, double casts) only shrink;
  six-locale key parity; `task lint:docs` (documents stated, not only linked).

## Approaches considered

**Order** (owner's choice): A, the feed's order; B, a section per category after the front page.
B was set aside for the reasons in D2.

**How the composition adapts to the width:**

1. *Pure CSS, fixed counts, container queries.* Rejected: the number of stories that balances a
   three-column sheet does not balance a four-column one, and with a fixed count the opening of a
   1 920 px sheet would be 1 160 px wide, far past the pictures' 960 px (D5).
2. *Flow measured in the browser* (fit stories into a column by their measured heights).
   Rejected: a state set from a layout effect (refused by the react-hooks ratchet), a re-layout
   whenever a font or a text size settles, and a composition no unit test can predict.
3. **Chosen: a pure composition function of the page and the sheet's column count.** The count
   (3 or 4) comes from the viewport through `useMediaQuery` (the sheet always stands on the page
   rail, so the viewport decides its width); the function returns the modules, their rows and
   each cell's place; CSS draws them. Deterministic, exhaustively unit-tested, no measurement,
   no shift.

## Design

### Availability (`lib/news/presentation.ts`, `NewsPage`, `NewsLayoutSwitch`)

- `NEWS_MAGAZINE_QUERY = '(min-width: 64rem)'`; `NEWS_MAGAZINE_WIDE_QUERY = '(min-width: 100rem)'`.
- `newsLayoutsOffered(wide)`: the three layouts from 64rem, List and Cards below.
- `newsLayoutDrawn(chosen, wide)`: the chosen layout, except `magazine` below 64rem, which draws
  `NEWS_LAYOUT_DEFAULT` (Cards). The device choice (`lia_news_layout`) is only ever written by a
  press on a toggle, never by the gate.
- The toggles show the layout drawn (Cards pressed under 64rem even if the device chose the
  magazine). The magazine toggle that leaves while it holds the keyboard hands it on
  (`useHandOnLeave`).
- Server render and first paint read `false` (`useMediaQuery`'s server snapshot) and settle at
  hydration, as the device choice already does; the feed itself arrives after the first paint.

### The sheet (`components/news/NewsMagazine.tsx`)

- ONE surface: `rounded-surface border bg-card shadow-[var(--lia-shadow-sm)]`, inset 24 px
  (32 px from 80rem), `@container` (inline size) so that type scales with the sheet (`cqi`).
- **Edition band** at its head: the weekday and date (`weekday: 'long', day: 'numeric', month:
  'long', year: 'numeric'`), then « édition de 10:42 » (`hour` and `minute`, 2 digits), from the
  page's `snapshot_at` (the instant the selection was taken: later arrivals await a new
  selection) in the account's time zone (`accountTimezone`), in the app's language
  (`formatDate`); one string
  `news.magazine.edition` (six locales), uppercase, tracked, 12 px, muted, centred between a
  heavy rule above and a hairline below, in a `<time dateTime>`.
- **Modules** follow one another, each parted from the previous one by a hairline across the
  sheet and generous space (32–40 px).
- **Inside a module**: rows of cells on a grid of equal columns; between two cells a column rule
  (1 px, `border` colour) centred in a 40 px gutter; inside a cell, stacked stories parted by a
  hairline. No story has an edge, a shadow or a ground of its own.

### Composition (`lib/news/magazine.ts`, pure)

`composeMagazine(items, columns)` → modules; a module has rows; a row declares its number of
tracks and its cells; a cell has a start, a span and a stack of stories; a story is an item, a
role (`lead`, `side`, `feature`, `column`, `brief`) and whether it shows its picture.

```
3 columns (64–99.99rem)                         4 columns (100rem and up)

FRONT  ┌──────────────────┬────────┐            ┌──────────────────┬────────┬────────┐
       │ LEAD (2)         │ S1 pic │            │ LEAD (2)         │ S1 pic │ S4 pic │
       │ picture 3:2      │ S2     │            │                  │ S2     │ S5     │
       │ kicker, title,   │ S3     │            │                  │ S3     │ S6     │
       │ standfirst       │        │            │                  │        │        │
       ├──────┬───────────┼────────┤            ├────────┬─────────┼────────┼────────┤
       │ R1   │ R2        │ R3     │            │ R1     │ R2      │ R3     │ R4     │
       └──────┴───────────┴────────┘            └────────┴─────────┴────────┴────────┘
FEATURE│ F1 (2): picture | words │ F2 F3 │      │ F1 (2): picture | words │ F2 F3 │ F4 F5 │
COLUMNS│ C1 │ C2 │ C3 │                         │ C1 │ C2 │ C3 │ C4 │
BRIEFS │ B1 B2 │ B3 B4 │ B5 B6 │   (text only)   │ B1 B2 │ B3 B4 │ B5 B6 │ B7 B8 │
```

- **Front** (first module): the lead spans two columns, picture above its words; each side cell
  stacks its stories, the first with its picture, the others as headlines; a row of pictured
  columns closes it. Sizes: 7 stories at 3 columns (1 + 3 + 3), 11 at 4 (1 + 3 + 3 + 4).
- **Then a rhythm** until the page ends: feature, columns, briefs, feature, … Feature: F1 spans
  two columns, its picture beside its words, the others stacked headlines with a short
  standfirst (3 stories at 3 columns, 5 at 4). Columns: one pictured story per column (3 or 4).
  Briefs: text only, a title, a two-line standfirst and the byline, two per column, read down
  then across (6 or 8).
- **Tails**: when fewer articles remain than the module due takes, a remainder that fits one row
  becomes a row of pictured columns of its own width (one article alone: a full-width story,
  picture beside words); a longer one becomes briefs, spread column by column as evenly as
  possible, the first columns taking the extra ones (5 at 3 columns: 2, 2, 1). A front that
  cannot fill its side cells (fewer than 1 + side stories) opens with the lead across the whole
  sheet, picture beside words, the rest following by the tail rule. A row holding fewer stories
  than the sheet has columns (a front's last row, a tail) has as many tracks as stories, so that
  no cell is left empty.
- **Pictures**: a role that shows a picture shows it when `has_image !== false`; otherwise the
  story is drawn as text in the same place (never the neutral cover enlarged). A picture that
  fails to load keeps today's behaviour (the neutral cover, no shift). A side story after the
  first, a feature story after F1 and a brief never show their picture.
- Reading order: front (lead, side cells top to bottom, left to right, row), then each module
  in the same way; the flattened stories ARE the input, in order. Two columns' worth of order
  examples are in the tests.

Initial counts are constants of the module, tuned at the image against the void oracle below.

### A story (`components/news/NewsMagazineStory.tsx`)

One component, its role deciding sizes; it reuses the shared pieces of `NewsArticleCard.tsx`
(title with its stretched link and read state, marks, keep and publisher icons, preview words)
and `ArticleMeta` for the byline. Starting values (rem, so the person's text size applies; `cqi`
lets the large titles follow the sheet):

| Role | Picture | Kicker | Title | Standfirst |
|---|---|---|---|---|
| lead | 3:2 above | yes | `clamp(1.75rem, 1.15rem + 1.35cqi, 2.625rem)`, up to 4 lines | 17 px / 1.6, up to 4 lines |
| lead, no picture | — | yes | one step larger, words centred in the cell | up to 6 lines |
| feature F1 | 3:2 beside (half) | yes | `clamp(1.375rem, 1rem + 0.8cqi, 1.875rem)` | 15 px, up to 4 lines |
| column / row | 3:2 above | yes | `clamp(1.0625rem, 0.9rem + 0.35cqi, 1.3125rem)` | 14 px, 3 lines (8 without picture) |
| side, feature stack | first side only | yes | 16–17 px | feature stack: 2 lines |
| brief | — | yes | 16 px | 2 lines |

- **Kicker**: the article's categories in the account's language, joined by « · », 11 px,
  semibold, uppercase, tracking 0.08em, theme colour; nothing for an article not judged.
- **Byline**: source, hour, date (`ArticleMeta`), then the marks, then keep and the publisher's
  page at the line's end, wrapping before anything is cut.
- **Read state** as everywhere: dot and weight for unread, muted title for read. The dot follows
  the title's size, `max(0.5rem, 0.28em)`: unchanged up to 28 px, so List and Cards do not move.
- **Hover**: the title takes the theme colour (as today); the picture scales to 1.03 over 350 ms
  on the standard curve (nothing under reduced motion). The sheet and stories never move.
- Story titles stay `h2`, as in List and Cards.

### Balance (the void)

Columns end where their stories end; the composition keeps them close, and the remaining
difference is absorbed without a hole: a side stack shorter than its lead spreads its stories
evenly (rules between them), and a lead shorter than its side stack lets its picture grow from
3:2 up to 4:3. Oracle: at the reference widths, with the long-title corpus, no front or feature
cell ends more than 48 px above its row's end.

### Loading

`NewsFeedSkeleton` draws the magazine's front at the current column count (sheet, band, lead,
side stack, row) instead of today's generic grid.

## Tests (oracles)

Unit (vitest, PowerShell):

1. `composeMagazine` for every page length 0–100 and both column counts: the flattened stories
   equal the input in order; no empty cell or row; every cell within its row's tracks and the
   spans of a row sum to its tracks; the module rhythm; a picture only where the role shows one
   and `has_image !== false`; the tails and the short front.
2. `newsLayoutsOffered` / `newsLayoutDrawn`.
3. `NewsMagazine`: article names in feed order; kicker words; a text-only story has no
   `[data-news-cover]`; the edition band's words and `dateTime` in the account's zone; every
   article keeps its keep and publisher acts; read and unread said.
4. `NewsLayoutSwitch` and `NewsPage`: two toggles narrow, three wide; a stored magazine draws
   Cards narrow without writing the device choice, and the magazine wide.

Browser (Playwright, hermetic, `news-magazine.spec.ts`, plus `news-feed-controls.spec.ts`
adapted):

5. 390 and 1 000 px: no Magazine toggle; a stored magazine draws Cards. 1 024 px: toggle and
   magazine. 1 280 → 1 000 → 1 280: the magazine comes back; the keyboard is handed on.
6. 1 024 / 1 280 / 1 599 / 1 600 / 1 920 px, light and dark (OLED at 1 920): one surface; no
   story with an edge or a shadow; title sizes strictly decreasing lead > feature > column >
   brief; DOM order = feed order; column rules between cells; no horizontal overflow and nothing
   clipped; the balance oracle; no picture wider than 960 CSS px; no neutral cover in a
   text-only story; every frame at its ratio.
7. Libre Baskerville and Fira Code at 1 024 and 1 920 px, and text at 150 % at 1 280 px: no
   overflow, nothing clipped.
8. Screenshots kept (`keepShot`) for the review at the image, with a corpus of thirty articles:
   titles of 30 to 120 characters, standfirsts empty to 300 characters, a third without
   pictures, categories on most.

## Documentation

ADR-402 amendment (m) (what is decided, what is given up: no magazine on a phone or a portrait
tablet); `docs/technical/NEWS.md`, `docs/guides/GUIDE_NEWS.md`, `docs/knowledge/50_news.md`;
FAQ `news.q2` in the six locales (the magazine on a wide screen); the design system's Type
section (the editorial exception of D4) and `lib/news/presentation.ts` / `NewsFeed.tsx`
docstrings. `NewsArticleHero` and the row's `framed` variant, used by the old magazine alone,
are deleted.

## Left to the builder

The exact clamps, line counts, gutters and side counts within the ranges above, tuned at the
image; how the lead's picture grows (flex growth with a 4:3 cap); how the shared pieces are
exported from `NewsArticleCard.tsx`; whether stacks are lists. The oracles above decide.

## Changes made at the image (3 December 2026, during the build)

Measured on the thirty-article corpus from 1 024 to 1 920 px; the code and ADR-402 amendment (m)
hold the final rules.

- The fourth column comes from **98rem**, not 100rem: without a scrollbar, the three-column lead
  passes 960 px from about 1 590 px.
- **A story alone in its cell fills its row**: its visual grows from 3:2 with what the row leaves
  (about a square at most at the default text size, held by the browser oracle). A text story in
  a row of pictures had left 200 to 280 px under it, a feature's picture 77 to 107 px.
- **A place that shows a picture keeps it when the source has none**: a plate in the theme's
  tint holds the kicker and the title (the composition no longer reads `has_image`); « set as
  text » had broken the rows' alignment.
- **A feature's stacked headlines carry no standfirst** (role `stack`), so its picture stretches
  less.
- **Briefs are set in rows as wide as the sheet**, the last one as wide as it holds, instead of
  columns read down (uneven columns left holes); what remains at a page's end joins the briefs
  before it, and a remainder of exactly one article per column stays a row of pictures.

## Risks

- Real feeds vary more than any corpus: tuned on a long-title corpus, checked again on the
  development instance's feed if one can be read without acting on it.
- Pictures of 960 px are slightly soft at the opening's size on a high-density screen (owner
  informed, D5); no server change in this work.
- An instance that files no categories shows no kickers; the byline still names the source.

# News › Magazine Implementation Plan

> **For agentic workers:** executed inline by the main session (owner rule: no subagents).
> Steps use checkbox (`- [ ]`) syntax for tracking. No git action: nothing is staged or committed
> (owner rule); the owner indexes.

**Goal:** Replace the News « Magazine » layout with a composed front page offered from 64rem,
in the feed's order, on one sheet with rules, a strong opening and four title sizes.

**Architecture:** A pure function (`lib/news/magazine.ts`) composes the page's articles into
modules → rows → cells → stories for a sheet of 3 or 4 columns (from the viewport through
`useMediaQuery`); `NewsMagazine` draws the sheet and its edition band, `NewsMagazineStory` one
story by its role. The gate (`lib/news/presentation.ts`) offers the magazine from 64rem and draws
Cards below without writing the device choice.

**Tech Stack:** Next.js 16, React 19, TypeScript strict, Tailwind v4 (container queries, `cqi`),
react-i18next, vitest (PowerShell), Playwright (hermetic, standalone build in `lia-web-dev`).

**Spec:** [`docs/superpowers/specs/2026-12-03-news-magazine-design.md`](../specs/2026-12-03-news-magazine-design.md)

## Global Constraints

- Magazine offered at `(min-width: 64rem)`; four columns at `(min-width: 100rem)`; three below.
- The flattened stories ARE the page's items, same objects, same order; DOM order = visual order.
- No `font-family` anywhere (owner rule 2026-11-24); hierarchy by size, weight, case, tracking, rules.
- No picture drawn wider than 960 CSS px (`NEWS_IMAGE_EDGE`).
- One surface: `rounded-surface border bg-card shadow-[var(--lia-shadow-sm)]`; stories have no
  edge, shadow or ground; lines in the `border` colour only; pictures `rounded-lg`.
- Motion: `cubic-bezier(0.4, 0, 0.2, 1)`, 150/250/350 ms, none under `motion-reduce`.
- `NewsIllustration.tsx` is NOT edited (another session's pending change); re-read every shared
  News file right before editing it.
- vitest runs from PowerShell (`Set-Location D:\Developpement\LIA\apps\web`), never Git Bash; no
  file edited while a full suite runs.
- Ratchets (complexity, react-hooks, a11y, double casts) only shrink; six-locale key parity.

## Review Focus

1. A lead whose words are still being prepared (`translation: 'pending'`): its state words drawn
   at the lead's size, italic, no kicker — never an empty heading. → Task 3 test.
2. A picture slot whose picture fails (`has_image: null` or `true`, proxy 503): the neutral cover
   in place, no shift; a `has_image: false` story never shows the cover. → Task 4 spec.
3. A title with a 40-character unbroken word in a 272 px side column at 1 024 px: wraps, nothing
   overflows. → Task 4 corpus + overflow oracle.
4. The window crossing 100rem while the keyboard is on an article: the composition changes and the
   focus comes back to the same article (`useFocusKeeper`, `data-focus-key` on each story). →
   Task 3 (keeper) + Task 4 (journey).
5. A selection of 1 to 9 articles (filters): short front, tails, no empty cell. → Task 2 table
   test + Task 4 screenshot at 1 280 px with 3 articles.

---

### Task 1: The gate — offered from 64rem, Cards below without forgetting

**Files:**
- Modify: `apps/web/src/lib/news/presentation.ts`
- Modify: `apps/web/src/components/news/NewsLayoutSwitch.tsx`
- Modify: `apps/web/src/components/news/NewsPage.tsx` (`NewsPageHead`, `NewsPage`)
- Test: `apps/web/src/lib/news/__tests__/presentation.test.ts`,
  `apps/web/src/components/news/__tests__/NewsToolbar.test.tsx` (`Layouts` harness),
  `apps/web/src/components/news/__tests__/NewsPage.test.tsx`

**Interfaces:**
- Produces: `NEWS_MAGAZINE_QUERY = '(min-width: 64rem)'`,
  `NEWS_MAGAZINE_WIDE_QUERY = '(min-width: 100rem)'`,
  `newsLayoutsOffered(wide: boolean): readonly NewsLayout[]`,
  `newsLayoutDrawn(chosen: NewsLayout, wide: boolean): NewsLayout`;
  `NewsLayoutSwitch({ layout, layouts, onLayout })` with `layouts: readonly NewsLayout[]`.

- [ ] **Step 1: Failing tests**
  - `presentation.test.ts` › « the magazine is the desk's »:
    `expect(newsLayoutsOffered(true)).toEqual(['list', 'cards', 'magazine'])`,
    `expect(newsLayoutsOffered(false)).toEqual(['list', 'cards'])`,
    `expect(newsLayoutDrawn('magazine', false)).toBe('cards')`,
    `expect(newsLayoutDrawn('magazine', true)).toBe('magazine')`,
    `expect(newsLayoutDrawn('list', false)).toBe('list')`.
  - `NewsToolbar.test.tsx` › `Layouts` harness takes `wide` and passes
    `layouts={newsLayoutsOffered(wide)}`; « offers the magazine on a wide screen only »: narrow →
    2 buttons, no `news.layout.magazine`; wide → 3; the existing three-way test runs wide.
  - `NewsPage.test.tsx` › a helper `wideScreen()` making `window.matchMedia` answer
    `matches: query === NEWS_MAGAZINE_QUERY || query === NEWS_MAGAZINE_WIDE_QUERY`; the existing
    « draws the list as the device chose » test runs wide; new « draws the cards on a narrow
    screen when the device chose the magazine, and keeps the choice »:
    `localStorage.setItem(NEWS_LAYOUT_KEY, 'magazine')` → `feed()` has
    `data-news-layout="cards"`, `localStorage.getItem(NEWS_LAYOUT_KEY)` still `'magazine'`, no
    `news.layout.magazine` button, `news.layout.cards` pressed.
- [ ] **Step 2: Run, expect FAIL** — PowerShell:
  `pnpm exec vitest run src/lib/news/__tests__/presentation.test.ts src/components/news/__tests__/NewsToolbar.test.tsx src/components/news/__tests__/NewsPage.test.tsx`
- [ ] **Step 3: Implement** the two constants and functions (docstring: owner 2026-12-03, the
  magazine is the desk's); `NewsLayoutSwitch` maps `layouts`, each toggle a small component
  holding a ref with `useHandOnLeave(ref)`; `NewsPage` reads `useMediaQuery(NEWS_MAGAZINE_QUERY)`,
  draws `newsLayoutDrawn(chosen, wide)` (feed, skeletons, switch's pressed state) and passes
  `newsLayoutsOffered(wide)` through `NewsPageHead`.
- [ ] **Step 4: Run, expect PASS** (same command).

### Task 2: The composition

**Files:**
- Create: `apps/web/src/lib/news/magazine.ts`
- Test: `apps/web/src/lib/news/__tests__/magazine.test.ts`

**Interfaces:**
- Produces:
  ```ts
  export type MagazineColumns = 3 | 4;
  export type MagazineRole = 'lead' | 'side' | 'feature' | 'column' | 'brief';
  export type MagazinePicture = 'above' | 'beside' | null;
  export interface MagazineStory { item: NewsItem; role: MagazineRole; picture: MagazinePicture }
  export interface MagazineCell { start: number; span: number; stories: MagazineStory[] }
  export interface MagazineRow { tracks: number; cells: MagazineCell[] }
  export type MagazineModuleKind = 'front' | 'feature' | 'columns' | 'briefs';
  export interface MagazineModule { kind: MagazineModuleKind; rows: MagazineRow[] }
  export function composeMagazine(items: readonly NewsItem[], columns: MagazineColumns): MagazineModule[];
  ```
  Constants (module-private, tuned in Task 4): `FRONT_SIDE_STORIES = 3`, `FEATURE_STACK = 2`,
  `BRIEFS_PER_COLUMN = 2`, `RHYTHM = ['feature', 'columns', 'briefs']`.

- [ ] **Step 1: Failing tests** (`magazine.test.ts`, items built with a local `item(index,
  { has_image })` factory over `NewsItem`):
  - « keeps every article once, in the feed's order »: for `n` in 0..100 and both column counts,
    `flatten(composeMagazine(items, c))` `toEqual(items)` (identity: `toBe` per index).
  - « fills every row exactly »: every row's cells are consecutive from `start` 1, spans sum to
    `tracks`, no cell without stories, `tracks >= 1`.
  - « opens with the front and follows the rhythm »: `n = 30`, 3 columns → kinds
    `['front','feature','columns','briefs','feature','columns','briefs']`, story counts
    `[7,3,3,6,3,3,5]`; 4 columns → `['front','feature','columns','briefs','columns']`,
    `[11,5,4,8,2]`; `n = 100`, 4 columns → last module `columns` with 4.
  - « gives the front its shape »: `n = 30`, 3 columns → front row 1 = `tracks 3`, cells
    `[{start:1,span:2}, {start:3,span:1}]` holding `[lead]` and `[side ×3]`, row 2 = 3 cells of
    one `column`; 4 columns → row 1 cells at starts 1, 3, 4 (spans 2, 1, 1), row 2 = 4 columns.
  - « opens a short selection with the lead across the sheet »: `n = 1` → one module, one row,
    `tracks === columns`, the lead `picture: 'beside'`; `n = 3`, 3 columns → rows: lead across,
    then a `tracks 2` row of columns; `n = 6`, 4 columns → lead across, then briefs `tracks 4`
    holding `[2,1,1,1]`.
  - « shows a picture only where the role takes one and the source has one »: `brief` and
    every `side`/`feature` story but the first of its cell → `null`; `has_image: false` →
    `null` everywhere; `has_image: null` → shown; a cell spanning its whole row → `'beside'`,
    `feature` F1 → `'beside'`, else `'above'`.
  - « spreads briefs down then across, the first columns taking the extra »: a tail of 5 at 3
    columns → `[2,2,1]`.
- [ ] **Step 2: Run, expect FAIL** — `pnpm exec vitest run src/lib/news/__tests__/magazine.test.ts`
- [ ] **Step 3: Implement** `composeMagazine` per the spec's Composition section (front with
  `columns - 2` side cells; short front when `n < 1 + (columns - 2) × FRONT_SIDE_STORIES`;
  rhythm; tail: `r <= columns` → one `columns` row of `r` tracks, else `briefs` spread over
  `columns`). Pure, no React, no DOM. Each function under the complexity ceiling.
- [ ] **Step 4: Run, expect PASS.**

### Task 3: The sheet and its stories

**Files:**
- Create: `apps/web/src/components/news/NewsMagazine.tsx`,
  `apps/web/src/components/news/NewsMagazineStory.tsx`
- Modify: `apps/web/src/components/news/NewsArticleCard.tsx` (export `ArticleTitle`,
  `ArticleMarks`, `ArticleActions`, `ArticlePreview`; unread dot `size-[max(0.5rem,0.28em)]`;
  delete `NewsArticleHero` and the row's `framed`), `NewsFeed.tsx` (magazine → `NewsMagazine`,
  docstring), `NewsFeedSkeleton.tsx` (`MagazineSkeleton`), `apps/web/locales/*/translation.json`
  (`news.magazine.edition`, six locales)
- Test: `apps/web/src/components/news/__tests__/NewsMagazine.test.tsx`

**Interfaces:**
- Consumes: Task 1 `NEWS_MAGAZINE_WIDE_QUERY`; Task 2 `composeMagazine`, `MagazineStory`.
- Produces: `NewsMagazine({ page, lng, saveAllowed, onOpen }: { page: NewsPageData; lng:
  Language; saveAllowed: boolean; onOpen?: (id: string) => void })`, root
  `[data-news-magazine]`, each story an `article` with `data-news-role={role}` and
  `focusKeyProps('news-story', item.id)`; edition `[data-news-edition]` with `<time dateTime={snapshot_at}>`.
  i18n: `news.magazine.edition` = fr « {{date}} · édition de {{time}} », en « {{date}} · edition
  of {{time}} », de « {{date}} · Ausgabe von {{time}} », es « {{date}} · edición de las {{time}} »,
  it « {{date}} · edizione delle {{time}} », zh « {{date}} · {{time}} 版 ».

- [ ] **Step 1: Failing tests** (`NewsMagazine.test.tsx`, `wideScreen()` false and true):
  - « draws every article in the feed's order »: article names (`aria-label`) equal the items'
    titles in order, for 3 and 4 columns.
  - « says what an article is filed under above its title »: an item with
    `['economy','science']` shows `news.categories.economy · news.categories.science` text in
    its kicker; an item with `[]` shows no kicker.
  - « draws a text story without any cover »: an item with `has_image: false` in a `column`
    slot has no `[data-news-cover]` and no `img`.
  - « dates its edition in the account's time zone »: `snapshot_at '2026-12-01T23:30:00Z'`,
    zone `Europe/Paris` → `[data-news-edition] time` has `dateTime` `2026-12-01T23:30:00Z` and the
    key `news.magazine.edition` rendered with a date of the 2nd (stub renders key + options).
  - « keeps each article's acts » — every article has its keep button and, when `has_source`,
    its publisher link; unread said by `news.article.unread`.
  - « draws a lead still being prepared with its state words » (Review Focus 1).
  - « hands the keyboard back to the same article when the sheet changes its columns »
    (Review Focus 4): focus the third article's link, flip `wideScreen` and re-render, focus is
    on that article's link.
- [ ] **Step 2: Run, expect FAIL** — `pnpm exec vitest run src/components/news/__tests__/NewsMagazine.test.tsx`
- [ ] **Step 3: Implement** the sheet (band, modules, rows as grids with `repeat(tracks,
  minmax(0,1fr))`, 40 px gutters, column rules as `before:` hairlines centred in the gutter for
  cells after the first, stacked stories parted by hairlines and spread with
  `justify-between`), `useFocusKeeper(sheetRef)`; the story by role with the spec's starting
  sizes (`@container` on the sheet; `cqi` clamps), kicker, byline (`ArticleMeta`, marks, acts),
  picture (`NewsIllustration` in a `rounded-lg` frame, 3:2; the lead's frame may grow to 4:3;
  zoom 1.03 on hover from the story's `group`, `motion-reduce:` none), eager pictures for the
  front. Skeleton of the front. Six locale keys.
- [ ] **Step 4: Run, expect PASS**, then the News folder:
  `pnpm exec vitest run src/components/news src/lib/news`.

### Task 4: Proof in the browser, tuning at the image

**Files:**
- Create: `apps/web/e2e/fixtures/news-magazine.ts` (corpus: 30 articles, titles 30–120
  characters incl. one 40-character unbroken word, standfirsts empty to 300 characters, a third
  `has_image: false`, two `null`, one failing picture, categories on most, two read, one
  commercial, one updated), `apps/web/e2e/smoke/news-magazine.spec.ts`
- Modify: `apps/web/e2e/smoke/news-feed-controls.spec.ts` (390 px: List and Cards only; 1 280
  px: the three)

- [ ] **Step 1: Write the spec** — journeys and oracles of the spec's « Tests » 5–8: gate at
  390 / 1 000 / 1 024 and 1 280 → 1 000 → 1 280 with the keyboard handed on; geometry at
  1 024 / 1 280 / 1 599 / 1 600 / 1 920, light and dark, OLED at 1 920 (one surface; no story
  edge or shadow; title sizes strictly decreasing `lead > feature > column > brief`; DOM order =
  feed order; column rules; no overflow; nothing clipped; no picture wider than 960 px; no cover
  in a text story; frames at 3:2 ±1 px except the lead's (3:2 to 4:3); balance: no front or
  feature cell ending more than 48 px above its row); Libre Baskerville and Fira Code at 1 024
  and 1 920; text at 150 % at 1 280; a 3-article page at 1 280; crossing 100rem with the keyboard
  on an article; `keepShot` at every width and theme.
- [ ] **Step 2: Build the standalone package in `lia-web-dev` and run** the two specs
  (method: memory `reference_e2e_standalone_in_dev_container`, port 3102, `E2E_SHOT_DIR` to the
  scratchpad). Expected first run: failures that name what to tune.
- [ ] **Step 3: Tune** constants (side counts, clamps, line counts, gutters) and look at every
  screenshot (1 024 / 1 280 / 1 600 / 1 920; light, dark, OLED); repeat until the oracles pass
  AND the pictures read as a composed page.
- [ ] **Step 4: Re-run** News browser specs (`news-*.spec.ts`, `settings-news.spec.ts`): all
  green.

### Task 5: Documentation

**Files:** `docs/architecture/ADR-402-News-Owned-Evidence-And-Durable-Paid-Work.md` (amendment
(m), 2026-12-03: D1, D2, D5; what is given up: no magazine on a phone or a portrait tablet),
`docs/technical/NEWS.md`, `docs/guides/GUIDE_NEWS.md`, `docs/knowledge/50_news.md`,
`apps/web/locales/*/translation.json` (`faq.sections.news.questions.q2.answer`, six locales),
`.claude/skills/lia-design/readme.md` (Type: the editorial exception D4),
`lib/news/presentation.ts` docstring.

- [ ] **Step 1:** Write them; French strings keep their no-break spaces before « : ; ? ! ».
- [ ] **Step 2:** `task lint:docs:preview` (new files are not staged) and `task lint:i18n`: PASS.

### Task 6: Gates and cold review

- [ ] `task lint:frontend` (ESLint, ratchets, non-incremental tsc): exit 0.
- [ ] `pnpm exec tsc --noEmit --incremental false`: exit 0.
- [ ] `task test:frontend:coverage` (nothing edited during the run): thresholds hold.
- [ ] Exhaustive cold adversarial review of every touched file, defects fixed with a test.
- [ ] Final screenshots looked at; report with what was looked at, the commands and their
  results, the design choices touched (ADR-402 (m), design-system type exception).

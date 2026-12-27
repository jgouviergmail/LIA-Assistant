/**
 * Public pages' mobile horizontal-overflow guard.
 *
 * Flex/grid children must never widen the page past the viewport. Since the home page became a
 * short answer (owner, 2026-12-19) the guard covers three pages:
 *
 * - the home: its duel stacks each question in a card below `sm`, LIA's answer and the
 *   contender's both shown, inside a frame that CLIPS — page bounds alone cannot see a word cut
 *   there, so its text is also measured against the frame;
 * - the full presentation (`/presentation`, every section the home used to carry): the
 *   comparison arena stacks its criteria one per card below `lg`, every fact shown, and its
 *   challenger tiles keep their two centred lines down to a 320px phone;
 * - the demo page: its screens, its rules, what the demonstrator has on and off and the
 *   full-size viewer, the demonstrator paused then open.
 *
 * Covered: the duel, the comparison and the demo page at 375px and 320px, every section of the
 * home and of the presentation at 375px, both pages in all six locales, and the 320px floor.
 */
import type { Locator, Page } from '@playwright/test';
import { test, expect, waitForHydration } from '../fixtures';
import { unfoldCatalogs, unfoldLandingDetails } from './landing-catalogs';
import { awaitStyledPage, expectNoOverflow } from './overflow-report';
import fr from '../../locales/fr/translation.json';
import { DEMO_CAPTURES } from '../../src/components/landing/demo-access/demo-captures';
import {
  DUEL_CONTENDERS,
  DUEL_NAMES,
  DUEL_QUESTIONS,
} from '../../src/components/landing/home/home-duel-data';

/**
 * Horizontal page bounds alone miss text cut INSIDE a clipping frame. Measure every visible
 * text range against its clipping ancestors. Scrollable ancestors remain reachable;
 * hidden/clip ancestors must contain the text. Text that is not drawn is skipped: inside a
 * closed disclosure (its content still answers `getClientRects`), or read by a screen reader
 * alone (`sr-only`: a one-pixel box that clips on purpose, like the duel's header row on a
 * phone).
 */
async function expectUnclippedScene(scene: Locator, label: string): Promise<void> {
  const clipped = await scene.evaluate(root => {
    const failures: Array<{ text: string; axis: string; container: string }> = [];
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    let textNode: Node | null;
    while ((textNode = walker.nextNode())) {
      if (!textNode.textContent?.trim()) continue;
      const element = textNode.parentElement;
      if (!element?.checkVisibility({ visibilityProperty: true })) continue;
      const range = document.createRange();
      range.selectNodeContents(textNode);
      for (const rect of range.getClientRects()) {
        if (!rect.width || !rect.height) continue;
        for (
          let ancestor: HTMLElement | null = element;
          ancestor;
          ancestor = ancestor.parentElement
        ) {
          const style = getComputedStyle(ancestor);
          const bounds = ancestor.getBoundingClientRect();
          const clipsX = ['hidden', 'clip'].includes(style.overflowX);
          const clipsY = ['hidden', 'clip'].includes(style.overflowY);
          const x = clipsX && (rect.left < bounds.left - 1 || rect.right > bounds.right + 1);
          const y = clipsY && (rect.top < bounds.top - 1 || rect.bottom > bounds.bottom + 1);
          if ((x || y) && bounds.width <= 1 && bounds.height <= 1) break;
          if (x || y) {
            failures.push({
              text: textNode.textContent.trim().slice(0, 100),
              axis: x ? 'horizontal' : 'vertical',
              container: ancestor.className,
            });
            break;
          }
        }
      }
    }
    return failures;
  });
  expect(clipped, `${label}: text clipped inside its frame`).toEqual([]);
}

/** The home's duel stays readable on a phone: every question a card, both answers shown, whole. */
async function exerciseDuel(page: Page, width: number): Promise<void> {
  const words = fr.landing.home.duel;
  const section = page.locator('section[aria-labelledby="duel-title"]');
  await section.scrollIntoViewIfNeeded();
  await waitForHydration(page, 'section[aria-labelledby="duel-title"] button[aria-pressed]');
  // The frame around the table clips its corners, and so any word that would run past it.
  const frame = section.getByRole('table').locator('..');
  for (const contender of DUEL_CONTENDERS) {
    const name = DUEL_NAMES[contender];
    const choice = section.getByRole('button', { name, exact: true });
    await choice.click();
    await expect(choice).toHaveAttribute('aria-pressed', 'true');
    for (const question of DUEL_QUESTIONS) {
      const cells = section
        .getByRole('row')
        .filter({ has: page.getByRole('rowheader', { name: words.questions[question] }) })
        .getByRole('cell');
      await expect(cells).toHaveCount(2);
      await expect(cells.first()).toBeVisible();
      await expect(cells.first()).toContainText(words.answers.lia[question]);
      await expect(cells.last()).toBeVisible();
      await expect(cells.last()).toContainText(words.answers[contender][question]);
    }
    await expectNoOverflow(page, `${width}px duel, LIA facing ${name}`);
    await expectUnclippedScene(frame, `${width}px duel, LIA facing ${name}`);
  }
}

/** The comparison arena stays readable on a phone: stacked criteria, every fact shown. */
async function exerciseComparison(page: Page, width: number): Promise<void> {
  const words = fr.landing.comparison;
  const caption = (name: string) => words.caption.replace('{{name}}', name);
  const section = page.locator('section#comparison');
  await section.scrollIntoViewIfNeeded();
  await waitForHydration(page, '#comparison [role="group"] button');
  // One structure at every width: below `lg` each criterion stacks in a card.
  const agentic = (rival: string) =>
    section
      .getByRole('list', { name: caption(rival) })
      .getByRole('listitem')
      .filter({ has: page.getByRole('heading', { level: 3, name: words.rows.agentic.label }) });
  let item = agentic('OpenClaw');
  await expect(item.getByText(words.rows.agentic.openclaw.head)).toBeVisible();
  // Every fact and punchline is shown, never folded (owner, 2026-11-15).
  await expect(item.getByText(words.rows.agentic.lia.b1)).toBeVisible();
  await expect(item.getByText(words.rows.agentic.lia.punch)).toBeVisible();
  await expectNoOverflow(page, `${width}px comparison, LIA facing OpenClaw`);

  const challengers = section.getByRole('group', { name: words.view_label });
  const tiles = await challengers.getByRole('button').evaluateAll(buttons =>
    buttons.map(button => {
      const box = button.getBoundingClientRect();
      return { top: Math.round(box.top), left: box.left, right: box.right };
    })
  );
  // Five duels since 2026-12-13 (OpenAI dots, Claude Duet joined): three tiles, then two,
  // the second line centred under the first.
  expect(tiles).toHaveLength(5);
  const [first, second] = [tiles.slice(0, 3), tiles.slice(3)];
  expect(new Set(first.map(tile => tile.top)).size, `${width}px: three tiles on a line`).toBe(1);
  expect(new Set(second.map(tile => tile.top)).size, `${width}px: then two on the next`).toBe(1);
  expect(second[0].top).toBeGreaterThan(first[0].top);
  const middle = (line: typeof tiles) => (line[0].left + line[line.length - 1].right) / 2;
  expect(Math.abs(middle(second) - middle(first)), `${width}px: the two centred`).toBeLessThan(2);

  const muse = challengers.getByRole('button', { name: 'Muse', exact: true });
  await muse.click();
  await expect(muse).toHaveAttribute('aria-pressed', 'true');
  await expect(
    section.getByRole('group', { name: words.contenders_label }).getByRole('article')
  ).toHaveCount(2);
  item = agentic('Meta Muse');
  await expect(item.getByText(words.rows.agentic.muse.head)).toBeVisible();
  await expect(item.getByText(words.rows.agentic.muse.b1)).toBeVisible();
  await expectNoOverflow(page, `${width}px comparison duel`);
}

/**
 * The demonstrator open, publishing every capability a screen of the mosaic needs and one that
 * is off, so the page draws all it can: each screen, and both columns of what is on and off.
 */
const OPEN_DEMONSTRATOR = {
  url: '**/api/v1/product/public-demo-link',
  method: 'GET',
  json: {
    enabled: true,
    url: 'https://demo.example.org',
    capabilities: {
      ...Object.fromEntries(
        DEMO_CAPTURES.flatMap(({ requires }) =>
          requires ? [[requires, { enabled: true, family: 'features' }]] : []
        )
      ),
      telephony: { enabled: false, family: 'voice' },
    },
  },
};

/** The demo page, demonstrator open: rules and capabilities unfolded, then the viewer. */
async function exerciseOpenDemo(page: Page, width: number): Promise<void> {
  const access = fr.showroom.access;
  const capabilities = page.getByTestId('demo-capabilities-details');
  await waitForHydration(page, '[data-testid="demo-capabilities-details"]');
  const tiles = page.locator('#demo-screens').getByRole('button');
  await expect(tiles).toHaveCount(DEMO_CAPTURES.length);

  const rules = page.getByTestId('demo-rules');
  await rules.getByText(access.rules, { exact: true }).click();
  await expect(rules).toHaveJSProperty('open', true);
  await capabilities.getByText(access.capabilities, { exact: true }).click();
  await expect(capabilities).toHaveJSProperty('open', true);
  await expectNoOverflow(page, `${width}px demo open, its rules unfolded`);
  await expectUnclippedScene(page.locator('main'), `${width}px demo open, its rules unfolded`);

  // A screen opens full size within the phone; the arrows move, Escape hands the focus back.
  const first = tiles.first();
  await first.scrollIntoViewIfNeeded();
  await first.click();
  const viewer = page.getByRole('dialog');
  await expect(viewer).toBeVisible();
  const box = await viewer.boundingBox();
  expect(box, 'the viewer is drawn').not.toBeNull();
  expect(box!.x, `${width}px: the viewer starts at the screen's edge`).toBeGreaterThanOrEqual(0);
  expect(box!.x + box!.width, `${width}px: the viewer ends within it`).toBeLessThanOrEqual(
    width + 1
  );
  await expectNoOverflow(page, `${width}px demo viewer`);
  const firstName = await viewer.getAttribute('aria-label');
  await page.keyboard.press('ArrowRight');
  await expect(viewer).not.toHaveAttribute('aria-label', firstName ?? '');
  await page.keyboard.press('Escape');
  await expect(viewer).toHaveCount(0);
  await expect(first).toBeFocused();
}

/**
 * Language matters: the middleware negotiates Accept-Language on `/`, so a default (en-US)
 * browser context sees the ENGLISH pages — and overflow is string-length-dependent (the original
 * hero defect only manifested with the longer French version pill; the English row fits and
 * masks it). The deep animated/scrolled passes therefore pin French — the product's default
 * locale and the one the bug shipped in — and a dedicated static pass sweeps ALL 6 locales so a
 * long German or Spanish string can never regress unseen.
 */
test.describe('public pages — no horizontal overflow on mobile (fr)', () => {
  test.use({
    viewport: { width: 375, height: 812 },
    contextOptions: { reducedMotion: 'no-preference' },
    locale: 'fr-FR',
  });

  for (const width of [375, 320]) {
    test(`keeps the home's duel readable without page overflow at ${width}px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 812 });
      await page.goto('/');
      await awaitStyledPage(page, `${width}px home duel`);
      await expectNoOverflow(page, `${width}px home initial render`);
      await exerciseDuel(page, width);
    });

    test(`keeps the presentation's comparison usable without page overflow at ${width}px`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height: 812 });
      await page.goto('/presentation');
      await awaitStyledPage(page, `${width}px comparison`);
      await expectNoOverflow(page, `${width}px presentation initial render`);
      await exerciseComparison(page, width);
    });

    test(`keeps the demo page readable at ${width}px, paused then open`, async ({
      page,
      mockApi,
    }) => {
      await page.setViewportSize({ width, height: 812 });
      // Nothing answers for the demonstrator (the API catch-all refuses the read): paused.
      await page.goto('/demo');
      await awaitStyledPage(page, `${width}px demo paused`);
      await expect(
        page.getByRole('button', { name: fr.showroom.access.paused, exact: true }).first()
      ).toBeVisible();
      await expectNoOverflow(page, `${width}px demo paused`);
      await expectUnclippedScene(page.locator('main'), `${width}px demo paused`);

      await mockApi([OPEN_DEMONSTRATOR]);
      await page.reload();
      await awaitStyledPage(page, `${width}px demo open`);
      await exerciseOpenDemo(page, width);
    });
  }

  test('stays within 375px across every section and state of the home', async ({ page }) => {
    await page.goto('/');
    await awaitStyledPage(page, 'home sections');

    const sections = page.locator('main > section');
    // The hero, the days, why LIA, the capabilities, the duel, the questions, the ways in.
    expect(await sections.count(), 'the home keeps its sections').toBeGreaterThanOrEqual(7);
    for (const section of await sections.all()) {
      const name = await section.evaluate(element => {
        element.scrollIntoView();
        return element.id || element.getAttribute('aria-labelledby');
      });
      // Let the one-shot entrance observers fire and settle.
      await page.waitForTimeout(400);
      await expectNoOverflow(page, `home section ${name}`);
    }

    // Each replayed day, and every answer open: a hidden panel or a closed answer has no width.
    const days = fr.landing.home.day.days;
    for (const day of Object.values(days)) {
      const tab = page.getByRole('tab', { name: day, exact: true });
      await tab.click();
      await expect(tab).toHaveAttribute('aria-selected', 'true');
      await expectNoOverflow(page, `home day « ${day} »`);
    }
    expect(await unfoldLandingDetails(page), 'the home asks its questions').toBeGreaterThan(0);
    await expectNoOverflow(page, 'home with every answer open');
  });

  test('stays within 375px across every section of the presentation', async ({ page }) => {
    await page.goto('/presentation');
    await awaitStyledPage(page, 'presentation sections');

    const sectionIds = await page.evaluate(() =>
      Array.from(document.querySelectorAll('section[id], div#features section'), s => s.id).filter(
        Boolean
      )
    );
    expect(sectionIds.length).toBeGreaterThanOrEqual(10);
    // Folded on arrival: a collapsed catalog has no width to overflow with.
    expect(await unfoldCatalogs(page)).toBeGreaterThan(0);
    expect(await unfoldLandingDetails(page)).toBeGreaterThan(0);

    for (const id of sectionIds) {
      await page.evaluate(sectionId => {
        document.getElementById(sectionId)?.scrollIntoView();
      }, id);
      // Let the one-shot stage/fade-in observers fire and settle.
      await page.waitForTimeout(700);
      await expectNoOverflow(page, `presentation section #${id}`);
    }
  });
});

test.describe('public pages — every locale stays within 375px', () => {
  // fr-FR context so the unprefixed paths negotiate to French; the 5 prefixed paths win over
  // Accept-Language anyway (URL path is the middleware's first priority), so one context
  // covers all six.
  test.use({ viewport: { width: 375, height: 812 }, locale: 'fr-FR' });

  // fr is the unprefixed default; the 5 others live under their prefix.
  const LOCALE_PREFIXES: Array<[string, string]> = [
    ['fr', ''],
    ['en', '/en'],
    ['de', '/de'],
    ['es', '/es'],
    ['it', '/it'],
    ['zh', '/zh'],
  ];

  test('static render of both pages in all 6 locales has no horizontal overflow', async ({
    page,
  }) => {
    for (const [lng, prefix] of LOCALE_PREFIXES) {
      for (const path of [prefix || '/', `${prefix}/presentation`]) {
        await page.goto(path);
        await awaitStyledPage(page, `${path} (${lng})`);
        const lang = await page.evaluate(() => document.documentElement.lang);
        expect(lang, `${path} should serve ${lng}`).toBe(lng);
        await expectNoOverflow(page, `${path} initial render`);
        // Quick sweep: reveal every section (short settle — the static layout is what varies
        // per locale; the animated deep-dive runs in fr above).
        await page.evaluate(async () => {
          for (const section of Array.from(document.querySelectorAll('main section'))) {
            section.scrollIntoView();
            await new Promise(resolve => setTimeout(resolve, 120));
          }
        });
        await unfoldCatalogs(page);
        await unfoldLandingDetails(page);
        await expectNoOverflow(page, `${path} after full scroll`);
      }
    }
  });
});

test.describe('public pages — WCAG reflow floor', () => {
  test.use({ viewport: { width: 320, height: 700 }, locale: 'fr-FR' });

  test('renders the home and the presentation without horizontal overflow at 320px', async ({
    page,
  }) => {
    for (const path of ['/', '/presentation']) {
      await page.goto(path);
      await awaitStyledPage(page, `320px floor ${path}`);
      await expectNoOverflow(page, `320px initial render of ${path}`);
    }
  });
});

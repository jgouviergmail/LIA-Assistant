/**
 * Accessibility smoke for the public pages (2026-07): the home page (`/` —
 * the hero, the replayed days, the duel, the questions as native <details>),
 * the full presentation (`/presentation` — every section the home carried
 * until 2026-12-19: scroll-scrubbed sections, ghost words, planetarium, and
 * both gallery carousels: a hidden tab panel scans as invisible, so each tab
 * needs its own pass), the landing
 * FAQ (`/faq` — icon section headers, chip anchor rail, native <details>
 * accordions, grouped long answers), the release history (`/changelog` — the
 * series rail and 166 native <details>) and the demo page (`/demo` — the
 * demonstrator's access page and its screens). Same AC-002 policy as
 * axe-smoke: EVERY critical/serious violation blocks, color-contrast
 * included, light AND dark (the theme is user-toggled — the stored
 * next-themes localStorage key drives it; the cosmos dark-first script only
 * fires when that key is absent, so seeding it pins each pass).
 *
 * All pages are anonymous: no auth harness, the API catch-all (auto fixture)
 * proves no backend dependency beyond the expected /auth/me 401 probe.
 */
import { test, expect } from '../fixtures';
import { unfoldCatalogs, unfoldLandingDetails } from '../smoke/landing-catalogs';
import { scanPage } from './scan';

const THEMES = ['light', 'dark'] as const;

for (const theme of THEMES) {
  test.describe(`public pages (axe WCAG 2.x A/AA, ${theme})`, () => {
    test.beforeEach(async ({ page }) => {
      await page.addInitScript(storedTheme => {
        try {
          window.localStorage.setItem('theme', storedTheme);
        } catch {
          // Storage may be unavailable (privacy mode) — default theme then.
        }
      }, theme);
    });

    test(`home page scans clean, every answer open (${theme})`, async ({ page }, testInfo) => {
      await page.goto('/');
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible();

      // Scroll through every section so the entrances reach their revealed
      // state — an opacity-0 block would be scanned as invisible, making the
      // sweep vacuously clean.
      const sections = page.locator('main > section');
      expect(await sections.count(), 'the home keeps its sections').toBeGreaterThanOrEqual(7);
      for (const section of await sections.all()) {
        await section.evaluate(element => element.scrollIntoView());
        await page.waitForTimeout(200);
      }
      // The questions are folded on arrival: open them, or their answers
      // (the bulk of the page's text) would never be scanned. Reduced motion
      // (the suite's default) lays the shown day's four moments out at once.
      expect(
        await unfoldLandingDetails(page),
        'the home must expose its questions'
      ).toBeGreaterThan(0);
      await expect(
        page.locator('#everyday [role="tabpanel"]:not([hidden]) [data-testid="replay-scene"]')
      ).toHaveCount(4);

      const { blocking, summary } = await scanPage(page, testInfo, `/home-${theme}`);
      expect(blocking, `axe violations on / (${theme}):\n${summary}`).toHaveLength(0);
    });

    test(`presentation scans clean after a full scroll-through (${theme})`, async ({
      page,
    }, testInfo) => {
      await page.goto('/presentation');
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible();

      // Scroll through every section so the scroll-scrubbed tiles reach their
      // revealed state (--sp → 1) — an opacity-0 tile would be scanned as
      // invisible, making the sweep vacuously clean.
      const ids = await page.evaluate(() =>
        Array.from(document.querySelectorAll('section[id]'), s => s.id).filter(Boolean)
      );
      expect(ids.length, 'the presentation must expose its section anchors').toBeGreaterThanOrEqual(
        10
      );
      for (const id of ids) {
        await page.evaluate(sectionId => {
          document.getElementById(sectionId)?.scrollIntoView();
        }, id);
        await page.waitForTimeout(200);
      }
      // The catalogs are folded on arrival: unfold them, or the feature cards
      // (the bulk of the page's text) would never be scanned.
      expect(await unfoldCatalogs(page), 'the presentation must hold its catalogs').toBeGreaterThan(
        0
      );
      expect(
        await unfoldLandingDetails(page),
        'the presentation must expose its optional explanations'
      ).toBeGreaterThan(0);

      // The chapters wear their infographics (ADR-330 amendment 2026-12-05; the home chapter's
      // proposal card left with its scene): every one stays in the scan, named for the ear.
      const infographics = page.locator('section[id] img[src*="/landing/chapters/"]');
      expect(
        await infographics.count(),
        'the chapters must wear their infographics'
      ).toBeGreaterThan(0);
      for (const alt of await infographics.evaluateAll(images =>
        images.map(image => image.getAttribute('alt') ?? '')
      )) {
        expect(alt.trim().length, 'an infographic is named').toBeGreaterThan(0);
      }

      const { blocking, summary } = await scanPage(page, testInfo, `/presentation-${theme}`);
      expect(blocking, `axe violations on /presentation (${theme}):\n${summary}`).toHaveLength(0);

      // Second pass on the other gallery tab. A hidden panel is scanned as
      // invisible, so the arrival tab (application captures) is all the pass
      // above covers. Select the slides to scan both galleries.
      // Selected by position, not by label: the page is
      // served in the browser's negotiated locale.
      const galleryTabs = page.locator('#gallery [role="tab"]');
      await expect(galleryTabs.first()).toHaveAttribute('aria-selected', 'true');
      const slidesTab = galleryTabs.nth(1);
      await slidesTab.click();
      await expect(slidesTab).toHaveAttribute('aria-selected', 'true');
      const slides = await scanPage(page, testInfo, `/presentation-slides-${theme}`);
      expect(
        slides.blocking,
        `axe violations on the /presentation gallery's second tab (${theme}):\n${slides.summary}`
      ).toHaveLength(0);
    });

    test(`FAQ page scans clean with a long grouped answer open (${theme})`, async ({
      page,
    }, testInfo) => {
      await page.goto('/faq');
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible();

      // Open one question card AND one grouped sub-accordion so the scan
      // covers the answer typography (prose links) and the nested summaries.
      await page.evaluate(() => {
        const cards = Array.from(document.querySelectorAll('details'));
        for (const card of cards) {
          if (card.querySelector('details')) {
            card.open = true;
            (card.querySelector('details') as HTMLDetailsElement).open = true;
            return;
          }
        }
        // Fallback: open the first card (grouped answer absent in this locale).
        if (cards[0]) cards[0].open = true;
      });

      const { blocking, summary } = await scanPage(page, testInfo, `/faq-${theme}`);
      expect(blocking, `axe violations on /faq (${theme}):\n${summary}`).toHaveLength(0);
    });

    test(`changelog page scans clean with releases open (${theme})`, async ({ page }, testInfo) => {
      await page.goto('/changelog');
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible();

      // A closed <details> is scanned as invisible, so the release bodies
      // (bullet lists, <b> emphasis, muted date lines) would never be covered.
      // Open a sample across the page rather than all 166 — the scan cost is
      // linear and the markup is identical from one release to the next.
      const opened = await page.evaluate(() => {
        const cards = Array.from(document.querySelectorAll('main details'));
        [0, Math.floor(cards.length / 2), cards.length - 1]
          .filter(index => index >= 0 && cards[index])
          .forEach(index => {
            (cards[index] as HTMLDetailsElement).open = true;
          });
        return cards.length;
      });
      expect(opened, 'the changelog page must render its releases').toBeGreaterThan(10);

      const { blocking, summary } = await scanPage(page, testInfo, `/changelog-${theme}`);
      expect(
        blocking,
        `axe violations on /changelog (${theme}):
${summary}`
      ).toHaveLength(0);
    });

    test(`maps pages scan clean, a brick detail open (${theme})`, async ({ page }, testInfo) => {
      for (const path of ['/maps', '/maps/technical', '/maps/history']) {
        await page.goto(path);
        await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
        const { blocking, summary } = await scanPage(page, testInfo, `${path}-${theme}`);
        expect(
          blocking,
          `axe violations on ${path} (${theme}):
${summary}`
        ).toHaveLength(0);
      }
      // The functional map, with a brick's detail open (a portaled dialog that
      // carries the section's own scope, tones included).
      await page.goto('/maps/functional#f.memory');
      await expect(page.getByRole('dialog')).toBeVisible();
      const detail = await scanPage(page, testInfo, `/maps/functional-detail-${theme}`);
      expect(
        detail.blocking,
        `axe violations on /maps/functional with a detail open (${theme}):
${detail.summary}`
      ).toHaveLength(0);
    });

    test(`demo page scans clean (${theme})`, async ({ page }, testInfo) => {
      await page.goto('/demo');
      // Page-ready marker: the screens a visitor can try on the demonstrator,
      // one button each (since 2026-12-20 the page is the demonstrator's access
      // page; the product demo and the guided missions it carried are gone).
      // The axe scan below stays the real oracle and always covers the whole
      // document.
      await expect(page.locator('#demo-screens button').first()).toBeVisible();

      const { blocking, summary } = await scanPage(page, testInfo, `/demo-${theme}`);
      expect(blocking, `axe violations on /demo (${theme}):\n${summary}`).toHaveLength(0);
    });

    test(`more page scans clean, animating and paused (${theme})`, async ({ page }, testInfo) => {
      await page.goto('/more');
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible();

      // Reveal every section so the FadeInOnScroll content is visible (an
      // opacity-0 card would be scanned as invisible — vacuously clean).
      const ids = await page.evaluate(() =>
        Array.from(document.querySelectorAll('section[id^="more-"]'), s => s.id).filter(Boolean)
      );
      for (const id of ids) {
        await page.evaluate(sectionId => {
          document.getElementById(sectionId)?.scrollIntoView();
        }, id);
        await page.waitForTimeout(200);
      }

      // Pass 1 — scenes running (contrast of every animated frame class mix
      // is token-driven; the scan samples whatever frame is current).
      const animated = await scanPage(page, testInfo, `/more-animating-${theme}`);
      expect(
        animated.blocking,
        `axe on /more animating (${theme}):\n${animated.summary}`
      ).toHaveLength(0);

      // Pass 2 — the WCAG 2.2.2 pause mechanism itself, then the frozen page.
      const toggle = page.getByTestId('more-pause-toggle');
      await expect(toggle).toHaveAttribute('aria-pressed', 'false');
      await toggle.click();
      await expect(toggle).toHaveAttribute('aria-pressed', 'true');

      const paused = await scanPage(page, testInfo, `/more-paused-${theme}`);
      expect(paused.blocking, `axe on /more paused (${theme}):\n${paused.summary}`).toHaveLength(0);
    });
  });
}

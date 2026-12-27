/**
 * The narrowest supported reading width (WCAG reflow, 320 CSS px), in the six languages.
 *
 * The home page fits with every answer open, and no word of its titles, cards, questions or
 * duel runs past its own box: the duel's frame clips (`overflow-hidden`), so a long translated
 * word cut there would never widen the page. The arguments, their vignettes and the platform
 * cards moved to the full presentation when the home became a short answer (owner,
 * 2026-12-19); they keep their checks there.
 */
import type { Page } from '@playwright/test';

import { test, expect } from '../fixtures';
import { awaitStyledPage, expectNoOverflow } from './overflow-report';

test.use({ viewport: { width: 320, height: 700 }, locale: 'fr-FR' });

/** The blocks of text whose content runs past their own box, by tag and first words. */
async function textsPastTheirBox(page: Page, selector: string): Promise<string[]> {
  return page.locator(selector).evaluateAll(elements =>
    elements
      .filter(element => {
        // An inline box has no width of its own to compare; a hidden one is not read.
        const { display } = getComputedStyle(element);
        if (display === 'inline' || display === 'contents' || display === 'none') return false;
        return element.scrollWidth > element.clientWidth + 1;
      })
      .map(
        element => `${element.tagName.toLowerCase()}: ${element.textContent?.trim().slice(0, 60)}`
      )
  );
}

for (const [language, prefix] of [
  ['fr', ''],
  ['en', '/en'],
  ['de', '/de'],
  ['es', '/es'],
  ['it', '/it'],
  ['zh', '/zh'],
]) {
  test(`${language} keeps the home and the presentation's arguments within 320px`, async ({
    page,
    mockApi,
  }) => {
    await mockApi([{ url: '**/api/v1/auth/me', status: 401, json: { detail: 'anonymous' } }]);

    await page.goto(prefix || '/');
    await awaitStyledPage(page, `${language} home at 320px`);
    await expect(page.locator('html')).toHaveAttribute('lang', language);
    // Every answer open: a closed one has no width to overflow with.
    const opened = await page.locator('#questions details').evaluateAll(details => {
      for (const detail of details) (detail as HTMLDetailsElement).open = true;
      return details.length;
    });
    expect(opened, `${language}: the home asks its questions`).toBeGreaterThan(0);
    await expectNoOverflow(page, `${language} home at 320px`);
    expect(
      await textsPastTheirBox(page, 'main :is(h1, h2, h3, p, li, details, th, td)'),
      `${language}: every text of the home wraps within its box`
    ).toEqual([]);

    await page.goto(`${prefix}/presentation`);
    await awaitStyledPage(page, `${language} arguments at 320px`);
    await expect(page.locator('html')).toHaveAttribute('lang', language);
    await expect(page.locator('#arguments article')).toHaveCount(5);
    await expect(page.locator('#arguments [data-vignette]')).toHaveCount(5);
    await expectNoOverflow(page, `${language} arguments at 320px`);

    // A constrained grid must also wrap long translated words inside its cards.
    const platformTitles = page.locator('#platform article h3');
    await expect(platformTitles).toHaveCount(5);
    expect(
      await textsPastTheirBox(page, '#platform article h3'),
      `${language}: platform titles wrap within their cards`
    ).toEqual([]);

    // The section must fit by reflow, not by clipping a decorative diagram.
    // Check the actual boxes of every visible glyph and bar within its frame.
    const clipped = await page.locator('#arguments [data-vignette]').evaluateAll(frames => {
      return frames.flatMap(frame => {
        const bounds = frame.getBoundingClientRect();
        return Array.from(frame.querySelectorAll('*')).flatMap(part => {
          const box = part.getBoundingClientRect();
          if (!box.width || !box.height) return [];
          const fits =
            box.left >= bounds.left - 1 &&
            box.right <= bounds.right + 1 &&
            box.top >= bounds.top - 1 &&
            box.bottom <= bounds.bottom + 1;
          return fits ? [] : [{ vignette: frame.getAttribute('data-vignette'), tag: part.tagName }];
        });
      });
    });
    expect(clipped, `${language}: every vignette stays complete`).toEqual([]);
  });
}

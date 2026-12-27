/**
 * The landing header's desktop link row, at its tightest.
 *
 * Compact navigation remains below 1024px. The desktop row begins at 1024px;
 * release and maps links join it at 1280px. Check every locale at those
 * boundaries, including text spilling from a shrinking flex group.
 *
 * The existing landing overflow specs run at 375px and 320px, where this row
 * is `hidden` — they could never have caught it.
 */
import { test, expect } from '../fixtures';

import { awaitStyledPage, expectNoOverflow } from './overflow-report';

const LOCALE_PATHS: ReadonlyArray<readonly [string, string]> = [
  ['fr', '/fr'],
  ['en', '/en'],
  ['de', '/de'],
  ['es', '/es'],
  ['it', '/it'],
  ['zh', '/zh'],
];

test.describe('landing header — navigation fits at its responsive boundaries', () => {
  test.use({ viewport: { width: 880, height: 900 }, locale: 'fr-FR' });

  for (const [lng, path] of LOCALE_PATHS) {
    test(`${lng} keeps the logo, links and account controls separate`, async ({ page }) => {
      await page.goto(path);
      await awaitStyledPage(page, `nav row ${lng}`);
      for (const width of [880, 1024, 1280]) {
        await page.setViewportSize({ width, height: 900 });
        await expectNoOverflow(page, `${lng} header row at ${width}px`);
        const overlaps = await page
          .locator('header nav > div')
          .first()
          .evaluate(row => {
            const groups = Array.from(row.children)
              .map(element => element.getBoundingClientRect())
              .filter(rect => rect.width > 0 && rect.height > 0);
            return groups.flatMap((left, index) =>
              groups
                .slice(index + 1)
                .filter(right => left.right > right.left && left.left < right.right)
            ).length;
          });
        expect(overlaps, `${lng} header groups at ${width}px`).toBe(0);
        const spills = await page
          .locator('header nav > div')
          .first()
          .evaluate(
            row =>
              Array.from(row.children).flatMap(group => {
                const bounds = group.getBoundingClientRect();
                if (!bounds.width || !bounds.height) return [];
                return Array.from(group.querySelectorAll('a, span')).filter(element => {
                  const rect = element.getBoundingClientRect();
                  return (
                    rect.width > 0 &&
                    rect.height > 0 &&
                    (rect.left < bounds.left - 1 || rect.right > bounds.right + 1)
                  );
                });
              }).length
          );
        expect(spills, `${lng} header content at ${width}px`).toBe(0);
      }
    });
  }

  test('the release entry stays out of the saturated row, and in the menu', async ({ page }) => {
    // Measured: adding it to the row ran the French row 96px past the viewport.
    // It joins the row at `xl`; below that the release page is reached from the
    // mobile menu or the footers.
    await page.setViewportSize({ width: 1024, height: 900 });
    await page.goto('/fr');
    await awaitStyledPage(page, 'nav row fr at lg');

    const header = page.getByRole('banner').or(page.locator('header')).first();
    await expect(header.getByRole('link', { name: 'Présentation' })).toBeVisible();
    await expect(header.getByRole('link', { name: 'Nouveautés' })).toBeHidden();
    // The maps entry shares the release entry's fate below xl (same saturation).
    await expect(header.getByRole('link', { name: 'Cartes' })).toBeHidden();

    // Below the row, the menu carries every page, the release history included.
    await page.setViewportSize({ width: 880, height: 900 });
    await header.getByRole('button', { name: 'Menu' }).click();
    const menu = page.locator('#landing-mobile-menu');
    await expect(menu.getByRole('link', { name: 'Nouveautés' })).toHaveAttribute(
      'href',
      '/changelog'
    );
    await expect(menu.getByRole('link', { name: 'Présentation' })).toHaveAttribute(
      'href',
      '/presentation'
    );
  });
});

test.describe('landing header — the product pages, from xl up', () => {
  test.use({ viewport: { width: 1280, height: 900 }, locale: 'fr-FR' });

  test('opens the presentation, then the release history', async ({ page }) => {
    await page.goto('/fr');
    await awaitStyledPage(page, 'nav row fr at xl');
    await expectNoOverflow(page, 'header row at 1280px');

    const header = page.getByRole('banner').or(page.locator('header')).first();
    const labels = await header.getByRole('link').allInnerTexts();
    // Listed immediately after "Présentation" (owner arbitration 2026-08-19,
    // superseding "après Encore +"): the product is introduced, then what just
    // shipped. Asserted as a RELATION rather than a fixed position — the logo
    // and the right-hand account actions are links too.
    expect(labels.indexOf('Nouveautés')).toBe(labels.indexOf('Présentation') + 1);
    // "Cartes" opens the page links, between "Nouveautés" and "Story" (owner
    // arbitration 2026-09-24).
    expect(labels.indexOf('Cartes')).toBe(labels.indexOf('Nouveautés') + 1);
    expect(labels.indexOf('Story')).toBe(labels.indexOf('Cartes') + 1);

    // Both were anchors of the long home page; since the home became a short
    // answer (owner, 2026-12-19) they are pages of their own.
    await header.getByRole('link', { name: 'Présentation' }).click();
    await expect(page).toHaveURL(/\/presentation$/);
    await awaitStyledPage(page, 'presentation at xl');
    await expect(header.getByRole('link', { name: 'Présentation' })).toHaveAttribute(
      'aria-current',
      'page'
    );
    await expectNoOverflow(page, 'presentation header row at 1280px');
    // The presentation's band quotes releases, and hands the full history to
    // `/changelog` (the public FAQ never carried one). Scoped: the shuffled blog
    // grid can surface a post whose title also contains the word, and the pick
    // changes between runs.
    await expect(
      page.locator('#changelog').getByRole('link', { name: /historique/i })
    ).toHaveAttribute('href', '/changelog');

    await header.getByRole('link', { name: 'Nouveautés' }).click();
    await expect(page).toHaveURL(/\/changelog$/);
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  });
});

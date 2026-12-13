/**
 * The memory screen's four parts stand on alternating grounds, as the browser paints
 * them (charter « Grounds alternate », ADR-415, ADR-416): the section is the card; each
 * part — the rules, the facts that last, the facts that pass, what was said — stands in
 * it on the page's background; what a part holds is the card again (a count's field, a
 * fact's row, the fold of the faded facts, an exchange), and what that fold holds the
 * page's background once more — in light and in dark, on a phone and on a desktop.
 */
import { test, expect, idleNotificationStream } from '../fixtures';
import { surfaceExchanges, surfaceRoutes } from '../fixtures/settings-surfaces';
import { awaitStyledPage } from './overflow-report';

/** Mirrors `ForgottenMemory` as the API sends it (`lib/memories/lifetimes.ts`). */
const faded = {
  id: '00000000-0000-4000-8000-000000000415',
  content: 'A fictional fact that faded.',
  category: 'event',
  forgotten_at: '2026-12-08T03:00:00Z',
  restorable_until: '2027-03-08T03:00:00Z',
};

for (const scheme of ['light', 'dark'] as const) {
  for (const width of [390, 1280]) {
    test(`memory grounds alternate in ${scheme} at ${width}px`, async ({
      page,
      authenticate,
      mockApi,
    }, testInfo) => {
      // The theme is the app's own choice (next-themes, `theme` in local storage).
      await page.addInitScript(theme => localStorage.setItem('theme', theme), scheme);
      await page.setViewportSize({ width, height: 900 });
      await authenticate({ language: 'fr' });
      await mockApi([
        ...surfaceRoutes,
        idleNotificationStream,
        { url: '**/api/v1/memories/forgotten', json: { items: [faded], total: 1 } },
      ]);
      await page.goto('/fr/dashboard/settings?section=memories');
      await awaitStyledPage(page, 'Memory parts');

      const section = page.locator('#settings-section-memories');
      /** A part of the screen, by the title it folds under. */
      const part = (title: string) =>
        section.locator('details').filter({
          has: page.locator(':scope > summary', { hasText: title }),
        });
      const rules = part('Règles et directives');
      const lasting = part('Faits pérennes');
      const passing = part('Faits ponctuels');
      const history = part('Historique des échanges');
      // Folded, each part states its exact size: the API's, never a count of rows.
      await expect(rules.locator(':scope > summary')).toContainText('1');
      await expect(lasting.locator(':scope > summary')).toContainText('1');
      await expect(passing.locator(':scope > summary')).toContainText('5');
      await expect(history.locator(':scope > summary')).toContainText('134');

      // The four parts are ONE list: folded, they follow one another at the same step.
      const boxes = await Promise.all(
        [rules, lasting, passing, history].map(block => block.boundingBox())
      );
      const steps = boxes.slice(1).map((box, index) => {
        const above = boxes[index];
        if (!box || !above) throw new Error('A part of the memory screen is not drawn');
        return Math.round(box.y - (above.y + above.height));
      });
      expect(new Set(steps).size, `steps between the four parts: ${steps.join(', ')}`).toBe(1);

      const ground = (locator: typeof section) =>
        locator.evaluate(element => getComputedStyle(element).backgroundColor);
      /** The ground a block stands ON: its nearest ancestor that paints one. */
      const holder = (locator: typeof section) =>
        locator.evaluate(element => {
          for (let up = element.parentElement; up; up = up.parentElement) {
            const color = getComputedStyle(up).backgroundColor;
            if (color !== 'rgba(0, 0, 0, 0)' && color !== 'transparent') return color;
          }
          return null;
        });
      // The two grounds as this theme resolves them, read on probes.
      const tokens = await page.evaluate(() => {
        const probe = (className: string) => {
          const element = document.createElement('div');
          element.className = className;
          document.body.appendChild(element);
          const color = getComputedStyle(element).backgroundColor;
          element.remove();
          return color;
        };
        return { background: probe('bg-background'), card: probe('bg-card') };
      });
      expect(tokens.card).not.toBe(tokens.background);

      // The section is the card: every part stands in it, on the page's background.
      for (const block of [rules, lasting, passing, history]) {
        expect(await holder(block)).toBe(tokens.card);
        expect(await ground(block)).toBe(tokens.background);
      }

      // The facts that pass: their count's field, a fact's row and the fold of the faded
      // facts hold the card again; a faded fact, the page's background once more.
      await passing.locator(':scope > summary').click();
      const field = passing.getByLabel('Jours sans rappel avant effacement');
      await expect(field).toHaveValue('180');
      expect(await ground(field)).toBe(tokens.card);
      await passing.getByRole('button', { name: /Préférences/ }).click();
      const row = passing.locator('[data-focus-key]').first();
      await expect(row).toBeVisible();
      expect(await holder(row)).toBe(tokens.background);
      expect(await ground(row)).toBe(tokens.card);
      const trail = passing.locator('details').filter({
        has: page.locator(':scope > summary', { hasText: 'Faits effacés' }),
      });
      expect(await holder(trail)).toBe(tokens.background);
      expect(await ground(trail)).toBe(tokens.card);
      await trail.locator(':scope > summary').click();
      const fact = trail.locator('li').filter({ hasText: faded.content });
      await expect(fact).toBeVisible();
      expect(await ground(fact)).toBe(tokens.background);

      // What was said: the count's field and an exchange hold the card on the part's
      // ground, the same way.
      await history.locator(':scope > summary').click();
      const historyField = history.getByLabel("Jours de conservation d'un échange");
      await expect(historyField).toHaveValue('90');
      await expect(history.getByText('134 échanges gardés')).toBeVisible();
      expect(await ground(historyField)).toBe(tokens.card);
      const exchange = history.locator('li').filter({ hasText: surfaceExchanges[1].words });
      await expect(exchange).toBeVisible();
      expect(await holder(exchange)).toBe(tokens.background);
      expect(await ground(exchange)).toBe(tokens.card);
      expect(await ground(history.getByRole('searchbox'))).toBe(tokens.card);

      await page.screenshot({
        path: testInfo.outputPath(`memory-grounds-${scheme}-${width}.png`),
        fullPage: true,
      });
    });
  }
}

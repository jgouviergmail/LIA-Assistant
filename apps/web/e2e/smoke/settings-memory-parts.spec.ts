/**
 * The memory screen in four parts, as a person meets it in a real browser (ADR-415,
 * ADR-416): what was said is listed once its part is opened, searched, read whole and
 * continued by pages; and a fact whose lifetime changes leaves its part without taking
 * the keyboard with it. Controlled API traffic only; a phone and a desktop.
 */
import { test, expect, idleNotificationStream } from '../fixtures';
import {
  surfaceExchanges,
  surfaceExchangesCursor,
  surfaceRoutes,
} from '../fixtures/settings-surfaces';
import { awaitStyledPage, expectNoOverflow } from './overflow-report';

const LIST = /\/api\/v1\/exchange-history(?:\?.*)?$/;
const [answer, question] = surfaceExchanges;
/** The answer whole, as `GET /exchange-history/{id}` sends it: its Markdown, its lines. */
const WHOLE = `${answer.words}.\n\n- copper: heavy, steady\n- paper: light, sheltered`;
const older = {
  id: '00000000-0000-4000-8000-000000000414',
  author: 'person',
  written_at: '2026-11-28T18:05:00Z',
  words: 'Remind me to water the lemon tree.',
  cut_before: false,
  cut_after: false,
  automated: true,
};

for (const width of [390, 1280]) {
  test(`what was said is listed, searched, read whole and continued at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await authenticate({ language: 'fr' });
    const asked: string[] = [];
    await mockApi([
      ...surfaceRoutes,
      idleNotificationStream,
      {
        url: LIST,
        handler: async route => {
          const query = new URL(route.request().url()).searchParams;
          asked.push(query.toString());
          if (query.get('cursor') === surfaceExchangesCursor) {
            await route.fulfill({ json: { items: [older], has_more: false, next_cursor: null } });
            return;
          }
          const words = query.get('q');
          const found = words ? [answer] : [answer, question];
          await route.fulfill({
            json: {
              items: found,
              has_more: !words,
              next_cursor: words ? null : surfaceExchangesCursor,
            },
          });
        },
      },
      {
        url: `**/api/v1/exchange-history/${answer.id}`,
        json: { ...answer, words: WHOLE, cut_after: false },
      },
    ]);
    await page.goto('/fr/dashboard/settings?section=memories');
    await awaitStyledPage(page, 'Memory parts');

    const section = page.locator('#settings-section-memories');
    const history = section.locator('details').filter({
      has: page.locator(':scope > summary', { hasText: 'Historique des échanges' }),
    });
    // Folded, the part is an index entry: it has asked for no list.
    await expect(history.locator(':scope > summary')).toContainText('134');
    expect(asked).toEqual([]);

    await history.locator(':scope > summary').click();
    const rows = history.locator('ul > li');
    await expect(rows).toHaveCount(2);
    expect(asked).toEqual(['']);
    // Each exchange: who said it, when, and the words — an answer's marks are not words.
    await expect(rows.nth(0)).toContainText('LIA');
    await expect(rows.nth(0)).toContainText('the copper lantern holds best');
    await expect(rows.nth(0)).not.toContainText('**');
    await expect(rows.nth(1)).toContainText('Toi');
    await expect(rows.nth(1)).toContainText(question.words);
    await expect(rows.nth(1).locator('time')).toHaveAttribute('datetime', question.written_at);
    // A text that is whole offers nothing; a cut one is read whole on demand, by keyboard.
    await expect(rows.nth(1).getByRole('button')).toHaveCount(0);
    const whole = rows.nth(0).getByRole('button', { name: 'Tout lire' });
    await whole.focus();
    await page.keyboard.press('Enter');
    await expect(rows.nth(0)).toContainText('paper: light, sheltered');
    const less = rows.nth(0).getByRole('button', { name: 'Réduire' });
    await expect(less).toBeFocused();
    await expectNoOverflow(page, `Exchange read whole at ${width}px`);
    await page.keyboard.press('Enter');
    await expect(rows.nth(0)).not.toContainText('paper: light, sheltered');

    // Older exchanges follow: asked for by keyboard, appended under the others. The
    // control leaves with the last page, and the keyboard stays in the list.
    const more = history.getByRole('button', { name: 'Échanges plus anciens' });
    await more.focus();
    await page.keyboard.press('Enter');
    await expect(rows).toHaveCount(3);
    await expect(rows.nth(2)).toContainText(older.words);
    await expect(rows.nth(2)).toContainText('Routine');
    await expect(more).toHaveCount(0);
    expect(asked.at(-1)).toBe(`cursor=${surfaceExchangesCursor}`);
    expect(await page.evaluate(() => document.activeElement === document.body)).toBe(false);

    // The words searched narrow the list, whatever their case, and are marked in it.
    const search = history.getByRole('searchbox', {
      name: "Chercher dans l'historique des échanges",
    });
    await search.fill('LANTERN');
    await expect(rows).toHaveCount(1);
    await expect(rows.nth(0).locator('mark')).toHaveText('lantern');
    expect(asked.at(-1)).toBe('q=LANTERN');
    // One character is fewer than the API searches by: the whole list again.
    await search.fill('l');
    await expect(rows).toHaveCount(2);
    expect(asked.at(-1)).toBe('');
    await expectNoOverflow(page, `Exchange list at ${width}px`);
  });

  test(`a fact made lasting leaves its part and the keyboard stays in it at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await authenticate({ language: 'fr' });
    const pinned: string[] = [];
    await mockApi([
      ...surfaceRoutes,
      idleNotificationStream,
      {
        url: /\/api\/v1\/memories\/[^/]+\/pin$/,
        method: 'PATCH',
        handler: async route => {
          const id = new URL(route.request().url()).pathname.split('/').at(-2) ?? '';
          pinned.push(id);
          await route.fulfill({ json: { id, pinned: true, fades_at: null } });
        },
      },
    ]);
    await page.goto('/fr/dashboard/settings?section=memories');
    await awaitStyledPage(page, 'Memory lifetimes');

    const section = page.locator('#settings-section-memories');
    const part = (title: string) =>
      section.locator('details').filter({
        has: page.locator(':scope > summary', { hasText: title }),
      });
    const passing = part('Faits ponctuels');
    const lasting = part('Faits pérennes');
    await expect(passing.locator(':scope > summary')).toContainText('5');
    await expect(lasting.locator(':scope > summary')).toContainText('1');

    await passing.locator(':scope > summary').click();
    await passing.getByRole('button', { name: /Préférences/ }).click();
    const row = passing.locator('[data-focus-key]').first();
    await expect(row).toBeVisible();
    // Below `sm` a row's acts live in its « ⋮ » menu (ADR-208); from `sm` up they are icons.
    if (width < 640) {
      await row.getByRole('button', { name: /^Actions/ }).click();
      await page.getByRole('menuitem', { name: 'Rendre pérenne (épingler)' }).click();
    } else {
      await row.getByRole('button', { name: 'Rendre pérenne (épingler)' }).focus();
      await page.keyboard.press('Enter');
    }

    // The API confirmed: the fact now lasts. Each part states its new exact size, the
    // row left the passing facts, and the keyboard is still in their part.
    await expect(page.getByText('Fait rendu pérenne')).toBeVisible();
    expect(pinned).toHaveLength(1);
    await expect(passing.locator(':scope > summary')).toContainText('4');
    await expect(lasting.locator(':scope > summary')).toContainText('2');
    await expect(passing.getByRole('button', { name: /Préférences/ })).toHaveCount(0);
    await expect
      .poll(() =>
        passing.evaluate(
          node => node.contains(document.activeElement) && document.activeElement !== document.body
        )
      )
      .toBe(true);
    await expectNoOverflow(page, `Memory parts after a lifetime change at ${width}px`);
  });
}

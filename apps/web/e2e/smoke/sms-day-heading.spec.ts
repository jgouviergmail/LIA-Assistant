/**
 * A day of the SMS archive names itself once, as the browser lays it out (owner
 * request 2026-11-24): the calendar glyph stands before the date, the day's
 * deletion sits under the date on a phone and beside it on a desk, and the day's
 * tile is as tall as what it dates.
 */
import { test, expect, idleNotificationStream } from '../fixtures';
import { appConfig } from '../fixtures/dashboard-shell';
import { smsSendingOff } from '../fixtures/sms-sending';

const sms = {
  id: '5b0f1c1e-6a84-4c5b-9f0e-2f1f0b6f4a01',
  sender: '+33612345678',
  display_name: 'Camille',
  identity_source: 'contact',
  identity_state: 'resolved',
  relation_key: null,
  body: 'Dîner demain à 20 h ?',
  received_at: '2026-10-19T12:00:00Z',
  date_kind: 'received',
  origin: 'iphone',
};
const page1 = { total: 1, revision: 1, as_of: '2026-10-19T13:00:00Z', next_cursor: null };

for (const width of [390, 1280]) {
  test(`an SMS day names itself once, its tile as tall as its heading @ ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await authenticate({ language: 'fr', timezone: 'Europe/Paris' });
    await mockApi([
      idleNotificationStream,
      smsSendingOff,
      {
        url: '**/api/v1/config',
        json: { ...appConfig, features: { ...appConfig.features, sms_enabled: true } },
      },
      { url: '**/api/v1/sms/{search,display-search}', json: { items: [sms], ...page1 } },
      {
        url: '**/api/v1/sms/senders**',
        json: { items: [{ ...sms, total: 1, latest_at: sms.received_at }], ...page1 },
      },
      {
        url: '**/api/v1/sms/blocked-senders**',
        json: { blocks: [], total: 0, as_of: sms.received_at, next_cursor: null },
      },
    ]);
    await page.goto('/fr/dashboard/sms');
    const main = page.locator('main');
    await expect(main.getByText(sms.body, { exact: true })).toBeVisible();

    const heading = main.getByRole('heading', { level: 2 }).filter({ hasText: /2026|octobre/ });
    await expect(heading).toHaveCount(1);
    const erase = main.getByRole('button', { name: /^Supprimer les SMS de ce jour ·/ });
    // The heading is named by the date alone: the deletion is beside it, never inside.
    await expect(heading.getByRole('button')).toHaveCount(0);

    const box = async (locator: typeof main) => {
      const result = await locator.boundingBox();
      expect(result).not.toBeNull();
      return result!;
    };
    const glyph = await box(heading.locator('svg'));
    const date = await page.evaluate(
      element => {
        const range = document.createRange();
        const text = [...element.childNodes].find(node => node.nodeType === Node.TEXT_NODE);
        if (!text) return null;
        range.selectNodeContents(text);
        const rect = range.getBoundingClientRect();
        return { x: rect.x, y: rect.y, width: rect.width, height: rect.height };
      },
      await heading.elementHandle()
    );
    expect(date).not.toBeNull();
    expect(glyph.x + glyph.width, 'the glyph stands before the date').toBeLessThanOrEqual(date!.x);
    expect(
      Math.abs(glyph.y + glyph.height / 2 - (date!.y + date!.height / 2)),
      'the glyph sits on the date’s line'
    ).toBeLessThanOrEqual(2);

    const button = await box(erase);
    const title = await box(heading);
    if (width < 640) {
      expect(button.y, 'the deletion sits under the date on a phone').toBeGreaterThanOrEqual(
        title.y + title.height
      );
    } else {
      expect(
        Math.abs(button.y + button.height / 2 - (title.y + title.height / 2)),
        'the deletion sits beside the date on a desk'
      ).toBeLessThanOrEqual(2);
    }
    const tile = await box(
      main.locator('section > div > span[aria-hidden="true"]').filter({ hasText: '19' }).first()
    );
    const top = Math.min(title.y, button.y);
    const bottom = Math.max(title.y + title.height, button.y + button.height);
    expect(tile.y, 'the tile starts with what it dates').toBeLessThanOrEqual(top + 1);
    expect(tile.y + tile.height, 'the tile ends with what it dates').toBeGreaterThanOrEqual(
      bottom - 1
    );
  });
}

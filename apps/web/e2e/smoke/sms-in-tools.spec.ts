/**
 * The SMS inside « Tools » (owner, 2026-12-02): where the instance offers the Tools, the
 * SMS are one of their pages — at the mailbox's place in the row — and no longer a
 * destination of the header. The address the SMS had still leads there, with what it named.
 */
import AxeBuilder from '@axe-core/playwright';
import { test, expect, idleNotificationStream } from '../fixtures';
import { appConfig } from '../fixtures/dashboard-shell';
import { smsSendingOff } from '../fixtures/sms-sending';
import { keepShot } from '../fixtures/evidence';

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

/** The Tools and the SMS both offered: the widest case, the one this lot changed. */
const CONFIG = {
  ...appConfig,
  features: { ...appConfig.features, sms_enabled: true, workbench_enabled: true },
  capabilities: {
    workbench: { enabled: true, family: 'work' },
    sms: { enabled: true, family: 'communication' },
  },
};

/** The contacts connected, the mailbox not: the SMS still stand where the mailbox would. */
const RAIL = {
  tools: ['mail', 'calendar', 'tasks', 'contacts', 'files', 'lights'].map(tool =>
    tool === 'contacts'
      ? {
          tool,
          state: 'ready',
          provider: 'google_contacts',
          features: ['multi_valued', 'contact_groups', 'other_contacts'],
          bounds: {
            name_max_chars: 512,
            notes_max_chars: 8192,
            value_max_chars: 320,
            values_max: 20,
            groups_max: 20,
            photo_max_bytes: 10485760,
            history_addresses: 3,
            history_phones: 5,
            export_max_contacts: 1000,
            import_max_cards: 100,
            import_max_bytes: 5242880,
          },
        }
      : { tool, state: 'not_connected', provider: null, features: [], bounds: {} }
  ),
  limits: {
    page_size: 25,
    bulk_max_items: 50,
    download_max_bytes: 26214400,
    upload_max_bytes: 26214400,
    calendar_window_max_events: 500,
    send_undo_seconds: 0,
    draft_autosave_seconds: 0,
    search_max_chars: 500,
    assist_text_max_chars: 8000,
    assist_instruction_max_chars: 500,
  },
};

for (const width of [390, 1280]) {
  test(`the SMS are a page of the Tools, at the mailbox's place in the row @ ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await authenticate({ language: 'fr', timezone: 'Europe/Paris' });
    await mockApi([
      idleNotificationStream,
      smsSendingOff,
      { url: '**/api/v1/config', json: CONFIG },
      { url: '**/api/v1/workbench', json: RAIL },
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

    // The address the SMS had leads to their page of the Tools, with what it named.
    await page.goto(`/fr/dashboard/sms?message=${sms.id}`);
    // French is the default language: its addresses may stand without their prefix.
    await expect(page).toHaveURL(new RegExp(`/(?:fr/)?dashboard/tools/sms\\?message=${sms.id}$`));
    const main = page.locator('main');
    await expect(main.getByText(sms.body, { exact: true })).toBeVisible();

    // In the row of the Tools the SMS stand where the mailbox stands, the reminders where
    // the tasks do, both before the contacts; the SMS are the page on screen.
    const rail = page.getByRole('navigation', { name: 'Tes outils' });
    const pills = rail.getByRole('list').first().getByRole('link');
    await expect(pills).toHaveText(['SMS', 'Rappels', 'Contacts']);
    await expect(pills.first()).toHaveAttribute('aria-current', 'page');
    await expect(pills.first()).toHaveAttribute('href', /\/dashboard\/tools\/sms$/);

    // One title for the page: the SMS', under the Tools' row.
    await expect(main.getByRole('heading', { level: 1 })).toHaveText(['Mes SMS']);

    // The header no longer lists the SMS beside the Tools: the Tools are their door.
    const header = page.locator('header');
    if (width >= 1184) {
      await expect(header.locator('nav').getByRole('link', { name: 'SMS' })).toHaveCount(0);
      await expect(
        header.locator('nav').getByRole('link', { name: 'Outils', exact: true })
      ).toHaveAttribute('aria-current', 'page');
    } else {
      await header.getByRole('button', { name: 'Menu', exact: true }).click();
      await expect(page.getByRole('menuitem', { name: 'SMS', exact: true })).toHaveCount(0);
      await expect(page.getByRole('menuitem', { name: 'Outils', exact: true })).toBeVisible();
      await page.keyboard.press('Escape');
    }

    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
      true
    );
    expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
    await keepShot(page, `tools-sms-${width}.png`, { fullPage: true });
  });
}

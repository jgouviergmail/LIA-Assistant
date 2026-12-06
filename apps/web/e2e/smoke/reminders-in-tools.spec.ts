/**
 * The reminders inside « Tools » (owner, 2026-12-02): one of the Tools' pages, right after the
 * tasks in the row. The page is the reminders' own board — the list, the form — with its
 * leading act where every tool draws its own. The settings keep their section.
 */
import AxeBuilder from '@axe-core/playwright';
import { test, expect, idleNotificationStream } from '../fixtures';
import { appConfig } from '../fixtures/dashboard-shell';
import { keepShot } from '../fixtures/evidence';

const RECURRENCE = {
  freq: 'daily',
  interval: 1,
  anchor_date: '2026-12-02',
  byweekday: [],
  bymonthday: [],
  nth_weekday: null,
  bymonth: [],
  times: { mode: 'at', at: [{ hour: 8, minute: 0 }], step_minutes: null, start: null, end: null },
  end: { kind: 'never', on_date: null, after_count: null },
};

const REMINDERS = [
  {
    id: '7f1d6a52-0f0f-4c0e-9a51-1d9d5b7a1c01',
    content: 'Prendre les vitamines',
    trigger_at: '2026-12-03T07:00:00Z',
    user_timezone: 'Europe/Paris',
    recurrence: RECURRENCE,
    schedule_display: 'Tous les jours, à 08:00',
    times_of_day: ['08:00'],
    runs_per_day: 1,
    next_occurrences: ['2026-12-03T07:00:00Z'],
    created_at: '2026-12-01T10:00:00Z',
  },
  {
    id: '7f1d6a52-0f0f-4c0e-9a51-1d9d5b7a1c02',
    content: 'Rappeler le garage pour le contrôle technique de la voiture avant la fin du mois',
    trigger_at: '2026-12-05T09:30:00Z',
    user_timezone: 'Europe/Paris',
    recurrence: { ...RECURRENCE, freq: 'once', anchor_date: '2026-12-05' },
    schedule_display: 'Le 5 décembre 2026 à 10:30',
    times_of_day: ['10:30'],
    runs_per_day: 1,
    next_occurrences: ['2026-12-05T09:30:00Z'],
    created_at: '2026-12-01T10:05:00Z',
  },
];

const CONFIG = {
  ...appConfig,
  features: { ...appConfig.features, workbench_enabled: true },
  capabilities: { workbench: { enabled: true, family: 'work' } },
};

/** The tasks and the contacts connected: the reminders stand between them. */
const RAIL = {
  tools: ['mail', 'calendar', 'tasks', 'contacts', 'files', 'lights'].map(tool => ({
    tool,
    state: ['tasks', 'contacts'].includes(tool) ? 'ready' : 'not_connected',
    provider: tool === 'tasks' ? 'google_tasks' : tool === 'contacts' ? 'google_contacts' : null,
    features: [],
    bounds: {},
  })),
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
  test(`the reminders are a page of the Tools, right after the tasks @ ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await authenticate({ language: 'fr', timezone: 'Europe/Paris' });
    const written: Record<string, unknown>[] = [];
    await mockApi([
      idleNotificationStream,
      { url: '**/api/v1/config', json: CONFIG },
      { url: '**/api/v1/workbench', json: RAIL },
      { url: '**/api/v1/workbench/record-sources*', json: { items: [] } },
      {
        url: '**/api/v1/reminders/detail*',
        method: 'GET',
        json: { reminders: REMINDERS, total: REMINDERS.length },
      },
      {
        url: '**/api/v1/reminders',
        method: 'POST',
        handler: async route => {
          const body: Record<string, unknown> = route.request().postDataJSON();
          written.push(body);
          await route.fulfill({ status: 201, json: { ...REMINDERS[0], ...body, id: 'created' } });
        },
      },
    ]);

    await page.goto('/fr/dashboard/tools/reminders');
    const main = page.locator('main');
    await expect(main.getByText(REMINDERS[0].content, { exact: true })).toBeVisible();
    await expect(main.getByText(REMINDERS[1].schedule_display, { exact: true })).toBeVisible();

    // In the row of the Tools the reminders stand right after the tasks, and they are the
    // page on screen.
    const rail = page.getByRole('navigation', { name: 'Tes outils' });
    const pills = rail.getByRole('list').first().getByRole('link');
    await expect(pills).toHaveText(['Tâches', 'Rappels', 'Contacts']);
    await expect(pills.nth(1)).toHaveAttribute('aria-current', 'page');
    await expect(pills.nth(1)).toHaveAttribute('href', /\/dashboard\/tools\/reminders$/);
    await expect(pills.nth(0)).not.toHaveAttribute('aria-current', 'page');

    // One title for the page, and one leading act: the list does not repeat it.
    await expect(main.getByRole('heading', { level: 1 })).toHaveText(['Rappels']);
    const create = page.getByRole('button', { name: 'Nouveau rappel', exact: true });
    await expect(create).toHaveCount(1);
    // As tall as the search before it, at the row's right end, a phone included (owner,
    // 2026-12-05).
    const search = page.getByRole('button', { name: 'Chercher dans tes outils', exact: true });
    const [searchBox, createBox] = [(await search.boundingBox())!, (await create.boundingBox())!];
    expect(Math.round(createBox.height)).toBe(Math.round(searchBox.height));
    expect(createBox.x + createBox.width).toBeGreaterThan(width - 40);
    await keepShot(page, `tools-reminders-head-${width}.png`);
    await expect(main.getByText('2 rappels', { exact: true })).toBeVisible();

    // The act opens the reminders' own form; what is typed is what is written.
    await create.click();
    const form = page.getByRole('dialog', { name: 'Nouveau rappel', exact: true });
    await expect(form).toBeVisible();
    await form.getByRole('textbox', { name: 'Me rappeler de', exact: true }).fill('Arroser');
    expect(
      (await new AxeBuilder({ page }).include('[role="dialog"]').analyze()).violations
    ).toEqual([]);
    await page.keyboard.press('Escape');
    await expect(form).not.toBeVisible();
    expect(written).toEqual([]);

    // The header's destination is the Tools': the reminders are no destination of their own.
    const header = page.locator('header');
    if (width >= 1184) {
      await expect(
        header.locator('nav').getByRole('link', { name: 'Outils', exact: true })
      ).toHaveAttribute('aria-current', 'page');
    }

    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
      true
    );
    expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
    await keepShot(page, `tools-reminders-${width}.png`, { fullPage: true });
  });
}

test('the settings keep the reminders’ section, with the same board', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await authenticate({ language: 'fr', timezone: 'Europe/Paris' });
  await mockApi([
    idleNotificationStream,
    { url: '**/api/v1/config', json: CONFIG },
    { url: '**/api/v1/workbench', json: RAIL },
    { url: '**/api/v1/workbench/record-sources*', json: { items: [] } },
    {
      url: '**/api/v1/reminders/detail*',
      method: 'GET',
      json: { reminders: REMINDERS, total: REMINDERS.length },
    },
  ]);
  await page.goto('/fr/dashboard/settings?section=reminders');
  await expect(page.getByText(REMINDERS[0].content, { exact: true })).toBeVisible();
  // There, the act stands beside the count: the section has no header of its own for it.
  await expect(page.getByRole('button', { name: 'Nouveau rappel', exact: true })).toHaveCount(1);
});

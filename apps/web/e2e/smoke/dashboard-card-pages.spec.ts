/**
 * A home card's icon opens its section's page, and the tasks card reads its window (owner,
 * 2026-12-02), hermetic.
 *
 * Every card with a page names its icon for where it leads and opens it, the Tools' pages
 * through the Tools; a card with no page keeps a mark. The tasks card shows the late tasks it
 * holds, says right under them how many more wait (the door to them in the Tools), then today
 * and the coming days, never cut, and states its window — at 390 and 320 px too, light and dark,
 * nothing past the right edge.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import type { Page } from '@playwright/test';

import { test, expect, waitForHydration } from '../fixtures';
import type { MockRoute } from '../fixtures/api-mock';
import { HOME_TIMEZONE, homeBriefing, homeItemName, homeRoutes } from '../fixtures/dashboard-home';
import { appConfig } from '../fixtures/dashboard-shell';
import { keepShot } from '../fixtures/evidence';
import { expectNoOverflow, prepareTheme } from './overflow-report';

interface Words {
  dashboard: {
    briefing: {
      open_card_page: string;
      cards: {
        birthdays: { title: string };
        for_you: { title: string };
        tasks: { title: string; more_overdue_other: string; window_other: string };
      };
    };
  };
  navigation: Record<'weather' | 'health' | 'workboard', string>;
  workbench: { tools: Record<'mail' | 'calendar' | 'tasks' | 'files', { label: string }> };
  reminders: { settings: { title: string } };
}

const EN: Words = JSON.parse(
  readFileSync(join(__dirname, '../../locales/en/translation.json'), 'utf8')
);
const OPEN = (page: string) => EN.dashboard.briefing.open_card_page.replace('{{page}}', page);

/** The Tools and the workboard offered, as the header offers them. */
const OFFERED: MockRoute = {
  url: '**/api/v1/config',
  json: {
    ...appConfig,
    features: { ...appConfig.features, workbench_enabled: true, workboard_enabled: true },
    capabilities: {
      workbench: { enabled: true, family: 'work' },
      workboard: { enabled: true, family: 'work' },
    },
  },
};

const LATE = 10;
const MORE_LATE = 3;

/** The home's tasks as the server cuts them: ten late, today's and the week's, all late counted. */
function windowBriefing() {
  const briefing = homeBriefing();
  const task = (title: string, days: number) => ({
    title,
    due_date_iso: null,
    days_until_due: days,
    overdue: days < 0,
    id: title,
    list_id: 'list-home',
    list_name: 'Household',
  });
  briefing.cards.tasks.data = {
    items: [
      ...Array.from({ length: LATE }, (_, index) =>
        task(homeItemName('tasks', index), -30 + index)
      ),
      task('Pay the electricity bill today', 0),
      task('Book the garage for the tyres', 3),
      task('Prepare the quarterly review', 7),
    ],
    overdue_count: LATE + MORE_LATE,
    partial: false,
    horizon_days: 7,
  };
  return briefing;
}

async function readyHome(page: Page) {
  await page.goto('/en/dashboard');
  await waitForHydration(page, 'main');
  await expect(page.getByText(homeItemName('tasks', 0), { exact: true })).toBeVisible();
}

test('every card with a page opens it from its icon, the others keep a mark', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  const user = await authenticate({ language: 'en', timezone: HOME_TIMEZONE });
  await mockApi([...homeRoutes(user, windowBriefing()), OFFERED]);
  await readyHome(page);

  const expected: [string, string][] = [
    [OPEN(EN.navigation.weather), '/en/dashboard/weather'],
    [OPEN(EN.reminders.settings.title), '/en/dashboard/tools/reminders'],
    [OPEN(EN.navigation.health), '/en/dashboard/health'],
    [OPEN(EN.workbench.tools.calendar.label), '/en/dashboard/tools/calendar'],
    [OPEN(EN.workbench.tools.mail.label), '/en/dashboard/tools/mail'],
    [OPEN(EN.workbench.tools.tasks.label), '/en/dashboard/tools/tasks?view=timeline'],
    [OPEN(EN.workbench.tools.files.label), '/en/dashboard/tools/files'],
    [OPEN(EN.navigation.workboard), '/en/dashboard/workboard'],
  ];
  for (const [name, href] of expected) {
    const link = page.getByRole('link', { name, exact: true });
    await expect(link, name).toHaveAttribute('href', href);
    await expect(link, name).toHaveAttribute('title', name);
    // The badge keeps its 40 px: a touch target, never shrunk to a glyph.
    const box = await link.boundingBox();
    expect(box?.width, name).toBeGreaterThanOrEqual(40);
    expect(box?.height, name).toBeGreaterThanOrEqual(40);
  }
  for (const title of [
    EN.dashboard.briefing.cards.birthdays.title,
    EN.dashboard.briefing.cards.for_you.title,
  ]) {
    const card = page.getByRole('region', { name: title, exact: true });
    await expect(card.getByRole('link', { name: /^Open the .* page$/ })).toHaveCount(0);
  }

  // A keyboard reaches the icon and opens its page.
  const tasks = page.getByRole('link', { name: OPEN(EN.workbench.tools.tasks.label), exact: true });
  await tasks.focus();
  await expect(tasks).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(/\/en\/dashboard\/tools\/tasks\?view=timeline$/);
});

test('the late tasks are counted under them, and the week stands after, never cut', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  const user = await authenticate({ language: 'en', timezone: HOME_TIMEZONE });
  await mockApi([...homeRoutes(user, windowBriefing()), OFFERED]);
  await readyHome(page);

  const card = page.getByRole('region', { name: EN.dashboard.briefing.cards.tasks.title });
  const rows = card.getByRole('listitem');
  const more = EN.dashboard.briefing.cards.tasks.more_overdue_other.replace(
    '{{count}}',
    String(MORE_LATE)
  );
  await expect(rows).toHaveCount(LATE + 1 + 3);
  await expect(rows.nth(LATE)).toHaveText(more);
  await expect(rows.nth(LATE + 1)).toContainText('Pay the electricity bill today');
  await expect(rows.nth(LATE + 3)).toContainText('Prepare the quarterly review');
  await expect(card.getByRole('link', { name: more })).toHaveAttribute(
    'href',
    '/en/dashboard/tools/tasks?view=overdue'
  );
  await expect(
    card.getByText(EN.dashboard.briefing.cards.tasks.window_other.replace('{{count}}', '7'))
  ).toBeVisible();
});

for (const sample of [
  { width: 390, theme: 'light' },
  { width: 390, theme: 'dark' },
  { width: 320, theme: 'oled' },
  { width: 1280, theme: 'dark' },
] as const) {
  test(`the card heads and the tasks window read whole — ${sample.width}px ${sample.theme}`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await prepareTheme(page, sample.theme);
    await page.setViewportSize({ width: sample.width, height: 900 });
    const user = await authenticate({ language: 'en', timezone: HOME_TIMEZONE });
    await mockApi([...homeRoutes(user, windowBriefing()), OFFERED]);
    await readyHome(page);

    const card = page.getByRole('region', { name: EN.dashboard.briefing.cards.tasks.title });
    await card.scrollIntoViewIfNeeded();
    const icon = card.getByRole('link', { name: OPEN(EN.workbench.tools.tasks.label) });
    await expect(icon).toBeVisible();
    await expectNoOverflow(page, `home card heads ${sample.width} ${sample.theme}`);
    await keepShot(card, `home-tasks-card-${sample.width}-${sample.theme}.png`);
    const more = card.getByRole('listitem').nth(LATE);
    await more.scrollIntoViewIfNeeded();
    await keepShot(card, `home-tasks-card-more-${sample.width}-${sample.theme}.png`);
    await keepShot(page, `home-cards-${sample.width}-${sample.theme}.png`, { fullPage: true });
  });
}

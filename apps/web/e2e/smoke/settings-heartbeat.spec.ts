/**
 * The proactive-notifications panel — the vocabulary the SERVER publishes.
 *
 * ADR-184 applied to a settings list: the client never re-declares which
 * sources exist, it renders `all_sources` in the server's order, so a source
 * added on the API side (habits, then the workboard) appears here with no
 * frontend release. Three claims only a browser proves:
 *
 * - every published source is a named switch, in the published order, and a
 *   source added on the API side (Media and News, ADR-423) answers the keyboard
 *   like the first one;
 * - availability is a fact ABOUT a source, never its state: a source the
 *   account cannot produce still renders ON with a « Not connected » note
 *   attached through `aria-describedby`, while an available one carries no
 *   note at all — a screen reader must never announce « Habits Not connected »
 *   as the switch's own state;
 * - refusing one source is ONE write carrying the FULL sorted refusal set,
 *   and the moment kinds (ADR-281) sit in their own block beside the sources.
 */
import { readFileSync } from 'node:fs';
import path from 'node:path';

import type { Page } from '@playwright/test';

import { test, expect, type MockRoute } from '../fixtures';
import { awaitStyledPage, expectNoOverflow, prepareTheme } from './overflow-report';

/** The server's own display order (heartbeat/source_policy.py, `HEARTBEAT_SOURCE_ORDER`). */
const ALL_SOURCES = [
  'calendar',
  'emails',
  'tasks',
  'weather',
  'interests',
  'memories',
  'journals',
  'health_signals',
  'sms',
  'birthdays',
  'open_loops',
  'departure',
  'habits',
  'workboard',
  'focus',
  'theatre',
  'media',
  'news',
];

/** The names the page renders, read from the English catalogue itself. */
const english = JSON.parse(
  readFileSync(path.join(__dirname, '../../locales/en/translation.json'), 'utf8')
) as { heartbeat: Record<string, unknown> };
const labelOf = (source: string): string => String(english.heartbeat[`source_${source}`]);

/** Mirrors `HeartbeatSettings` (src/hooks/useHeartbeatSettings.ts). */
const SETTINGS = {
  heartbeat_enabled: true,
  heartbeat_notify_start_hour: 8,
  heartbeat_notify_end_hour: 22,
  // Habits ARE available (the profile computed); health signals are not.
  available_sources: ALL_SOURCES.filter(source => source !== 'health_signals'),
  disabled_sources: ['emails'],
  all_sources: ALL_SOURCES,
  source_dependencies: { departure: ['calendar'] },
  moment_kinds_disabled: [],
  all_moment_kinds: ['event_followup', 'invitation_pending', 'absence_return'],
  moment_kind_dependencies: {},
  moment_kind_switched_off: {},
};

const ROUTES: MockRoute[] = [
  { url: '**/api/v1/heartbeat/settings', method: 'GET', json: SETTINGS },
  { url: '**/api/v1/heartbeat/history**', json: { notifications: [], total: 0 } },
];

async function openTopics(page: Page): Promise<void> {
  const summary = page.locator('summary', { hasText: 'Notification topics' });
  await expect(summary).toBeVisible({ timeout: 20_000 });
  await summary.click();
  await expect(page.getByRole('switch', { name: 'Calendar' })).toBeVisible();
}

test.describe('heartbeat settings panel', () => {
  test('the published sources are named switches in the published order', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate({ language: 'en' });
    await mockApi(ROUTES);
    await page.goto('/en/dashboard/settings?section=heartbeat');
    await openTopics(page);

    // Order and count come from the payload, never from the client.
    const names = await page
      .locator('[role="switch"][id^="heartbeat-source-"]')
      .evaluateAll(nodes => nodes.map(node => node.id.replace('heartbeat-source-', '')));
    expect(names).toEqual(ALL_SOURCES);
    for (const source of ALL_SOURCES) {
      await expect(page.getByRole('switch', { name: labelOf(source), exact: true })).toBeVisible();
    }

    // The one refusal in the payload is the one switch that is off.
    await expect(page.getByRole('switch', { name: 'Emails' })).toHaveAttribute(
      'aria-checked',
      'false'
    );
    await expect(page.getByRole('switch', { name: 'Habits' })).toHaveAttribute(
      'aria-checked',
      'true'
    );
  });

  test('availability is a note about the source, never the name of its switch', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate({ language: 'en' });
    await mockApi(ROUTES);
    await page.goto('/en/dashboard/settings?section=heartbeat');
    await openTopics(page);

    // Available: no note, nothing described.
    const habits = page.getByRole('switch', { name: 'Habits' });
    await expect(habits).not.toHaveAttribute('aria-describedby', /.+/);
    await expect(page.locator('#heartbeat-source-habits-note')).toHaveCount(0);

    // Unavailable: still ON (not refused), with the note attached by id.
    const health = page.getByRole('switch', { name: 'Health' });
    await expect(health).toHaveAttribute('aria-checked', 'true');
    await expect(health).toHaveAttribute(
      'aria-describedby',
      'heartbeat-source-health_signals-note'
    );
    await expect(page.locator('#heartbeat-source-health_signals-note')).toHaveText('Not connected');
    // Exactly one source is unavailable in the payload — exactly one note.
    await expect(page.getByText('Not connected', { exact: true })).toHaveCount(1);

    // The moment kinds (ADR-281) are a block of their own beside the sources.
    const moments = page.locator('summary', { hasText: 'Anticipated moments' });
    await expect(moments).toBeVisible();
    await moments.click();
    // Three instants, each said in a line under its name and described to its switch.
    for (const [name, line] of [
      ['After a meeting', 'shortly after it ends'],
      ['Unanswered invitation', 'As its start approaches'],
      ['Back from time away', 'The day you are back'],
    ]) {
      const control = page.getByRole('switch', { name });
      await expect(control).toBeVisible();
      await expect(control).toHaveAccessibleDescription(new RegExp(line));
    }
  });

  test('refusing habits is one write carrying the full sorted refusal set', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const writes: unknown[] = [];
    let settings = structuredClone(SETTINGS);
    let reads = 0;
    await authenticate({ language: 'en' });
    await mockApi([
      ...ROUTES,
      {
        url: '**/api/v1/heartbeat/settings',
        method: 'GET',
        handler: async route => {
          reads++;
          await route.fulfill({ json: settings });
        },
      },
      {
        url: '**/api/v1/heartbeat/settings',
        method: 'PATCH',
        handler: async route => {
          const body = route.request().postDataJSON() as { heartbeat_disabled_sources: string[] };
          writes.push(body);
          settings = { ...settings, disabled_sources: body.heartbeat_disabled_sources };
          await route.fulfill({
            status: 200,
            contentType: 'application/json',
            body: JSON.stringify(settings),
          });
        },
      },
    ]);
    await page.goto('/en/dashboard/settings?section=heartbeat');
    await openTopics(page);

    await page.getByRole('switch', { name: 'Habits' }).click();

    await expect.poll(() => writes.length, { timeout: 10_000 }).toBe(1);
    expect(writes[0]).toEqual({ heartbeat_disabled_sources: ['emails', 'habits'] });
    await expect.poll(() => reads).toBeGreaterThan(1);
    await expect(page.getByRole('switch', { name: 'Habits' })).toHaveAttribute(
      'aria-checked',
      'false'
    );
    // The fold's badge counts what is refused now.
    await expect(page.locator('summary', { hasText: 'Notification topics' })).toContainText('2');

    // The newest sources answer the keyboard: the focus stays on the switch just pressed.
    const news = page.getByRole('switch', { name: labelOf('news'), exact: true });
    await news.focus();
    await page.keyboard.press('Space');
    await expect.poll(() => writes.length, { timeout: 10_000 }).toBe(2);
    expect(writes[1]).toEqual({ heartbeat_disabled_sources: ['emails', 'habits', 'news'] });
    await expect(news).toHaveAttribute('aria-checked', 'false');
    await expect(news).toBeFocused();
  });
});

for (const sample of [
  { width: 320, theme: 'oled', language: 'fr' },
  { width: 1280, theme: 'light', language: 'de' },
] as const) {
  test(`the three moments read in a line each at ${sample.width}px ${sample.theme}`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width: sample.width, height: 900 });
    await prepareTheme(page, sample.theme);
    await authenticate({ language: sample.language, theme: sample.theme });
    await mockApi(ROUTES);
    await page.goto(`/${sample.language}/dashboard/settings?section=heartbeat`);
    await awaitStyledPage(page, 'Heartbeat moments');

    const block = page.locator('details').filter({
      has: page.locator(':scope > summary', {
        hasText: /Moments anticipés|Vorausgesehene Momente/,
      }),
    });
    await block.locator(':scope > summary').click();
    await expect(block.getByRole('switch')).toHaveCount(3);
    for (const control of await block.getByRole('switch').all()) {
      // Each kind is described by the line that says what it does.
      await expect(control).toHaveAccessibleDescription(/\S.{20,}/);
    }
    await expectNoOverflow(page, `Moments at ${sample.width}px`);
    await block.screenshot({
      path: test.info().outputPath(`moments-${sample.width}-${sample.theme}.png`),
    });
  });
}

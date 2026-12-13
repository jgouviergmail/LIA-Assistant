/**
 * The notification settings (ADR-406, owner requests of 2026-12-07), in a browser.
 *
 * Three panels — the registered devices, ntfy, the grid by event — and a sub-panel per section
 * of the grid; the grounds alternate level by level, measured as the browser paints them (a
 * panel the colour of its parent disappears); on a computer a section's title stands on the
 * channels' header row; on a phone each event's three switches stand in three equal cells,
 * with nothing past the right edge; a switch saves its own channel.
 */
import { readFileSync } from 'node:fs';
import path from 'node:path';
import type { Locator, Page } from '@playwright/test';

import {
  test,
  expect,
  waitForHydration,
  idleNotificationStream,
  type MockRoute,
} from '../fixtures';
import { appConfig } from '../fixtures/dashboard-shell';
import { expectNoOverflow, prepareTheme } from './overflow-report';

const translations: unknown = JSON.parse(
  readFileSync(path.join(__dirname, '../../locales/fr/translation.json'), 'utf8')
);

function copy(key: string, values: Record<string, string> = {}): string {
  let value: unknown = translations;
  for (const part of key.split('.')) {
    if (!value || typeof value !== 'object') throw new Error(`Missing label: ${key}`);
    value = (value as Record<string, unknown>)[part];
  }
  if (typeof value !== 'string') throw new Error(`Missing label: ${key}`);
  return Object.entries(values).reduce(
    (text, [name, replacement]) => text.replace(`{{${name}}}`, replacement),
    value
  );
}

const GRID = {
  banner_enabled: true,
  events: [
    { event: 'heartbeat', group: 'initiative', push: true, toast: true, banner: true },
    { event: 'interest', group: 'initiative', push: true, toast: false, banner: true },
    { event: 'reminder', group: 'scheduled', push: true, toast: true, banner: true },
    { event: 'routine', group: 'scheduled', push: false, toast: true, banner: true },
    { event: 'sms', group: 'messages', push: true, toast: true, banner: false },
  ],
};

function routes(patched: unknown[]): MockRoute[] {
  return [
    {
      url: '**/api/v1/config',
      method: 'GET',
      json: {
        ...appConfig,
        features: {
          ...appConfig.features,
          notification_banner_enabled: true,
          ntfy_enabled: true,
          sms_enabled: true,
        },
        capabilities: {
          ntfy: { enabled: true, family: 'reach' },
          sms: { enabled: true, family: 'reach' },
        },
      },
    },
    { url: '**/api/v1/notifications/broadcasts/unread', method: 'GET', json: { broadcasts: [] } },
    { url: '**/api/v1/agents/runs/active', method: 'GET', json: { active: false } },
    {
      url: '**/api/v1/system-settings/debug-panel-status',
      method: 'GET',
      json: { enabled: false, user_access_available: false },
    },
    {
      url: '**/api/v1/habits/presence',
      method: 'POST',
      handler: route => route.fulfill({ status: 204, body: '' }),
    },
    idleNotificationStream,
    { url: '**/api/v1/notifications/tokens', method: 'GET', json: { tokens: [] } },
    {
      url: '**/api/v1/notifications/ntfy',
      method: 'GET',
      json: {
        instance_url: 'https://ntfy.example.test',
        custom_servers_enabled: true,
        max_subscriptions: 3,
        subscriptions: [],
      },
    },
    {
      url: '**/api/v1/notifications/notices?*',
      method: 'GET',
      json: { items: [], total: 0, as_of: '2026-12-07T09:00:00Z' },
    },
    { url: '**/api/v1/notifications/preferences', method: 'GET', json: GRID },
    {
      url: '**/api/v1/notifications/preferences',
      method: 'PATCH',
      handler: route => {
        const body = route.request().postDataJSON() as {
          event: string;
          channel: string;
          enabled: boolean;
        };
        patched.push(body);
        const row = GRID.events.find(item => item.event === body.event);
        return route.fulfill({ json: { ...row, [body.channel]: body.enabled } });
      },
    },
  ];
}

/** The grounds the theme paints, read from two probes of the page itself. */
async function grounds(page: Page): Promise<{ page: string; card: string }> {
  return page.evaluate(() => {
    const probe = (className: string) => {
      const element = document.createElement('div');
      element.className = className;
      document.body.append(element);
      const colour = getComputedStyle(element).backgroundColor;
      element.remove();
      return colour;
    };
    return { page: probe('bg-background'), card: probe('bg-card') };
  });
}

const background = (locator: Locator) =>
  locator.evaluate(element => getComputedStyle(element).backgroundColor);

async function open(
  page: Page,
  width: number,
  theme: string,
  patched: unknown[],
  mockApi: (routes: MockRoute[]) => Promise<void>
) {
  await page.setViewportSize({ width, height: 1000 });
  await prepareTheme(page, theme);
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await mockApi(routes(patched));
  await page.goto('/fr/dashboard/settings?section=notifications');
  await waitForHydration(page, '#settings-section-notifications');
  return page.locator('#settings-section-notifications');
}

for (const [width, theme] of [
  [1280, 'light'],
  [1280, 'dark'],
  [390, 'light'],
  [390, 'oled'],
  [320, 'dark'],
] as const) {
  test(`${width}px ${theme}: three panels, grounds alternating, the grid readable`, async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    await authenticate({ language: 'fr', theme: theme === 'oled' ? 'dark' : theme });
    const patched: unknown[] = [];
    const section = await open(page, width, theme, patched, mockApi);

    const devices = section.getByRole('group', {
      name: copy('settings.notifications.registered_devices'),
    });
    const ntfy = section.getByRole('group', { name: copy('settings.notifications.ntfy.title') });
    const byEvent = section.getByRole('group', { name: copy('notifications.grid.title') });
    await expect(devices).toBeVisible();
    await expect(ntfy).toBeVisible();
    await expect(byEvent).toBeVisible();

    // Grounds alternate: the panels on the page's ground, a section of the grid on the card,
    // a phone's switch cells on the page's ground again.
    const painted = await grounds(page);
    expect(painted.page).not.toBe(painted.card);
    for (const panel of [devices, ntfy, byEvent]) {
      expect(await background(panel.locator('xpath=..'))).toBe(painted.page);
    }
    const scheduled = section.getByRole('group', { name: copy('notifications.groups.scheduled') });
    expect(await background(scheduled)).toBe(painted.card);

    const pushName = copy('notifications.channels.push');
    const push = section.getByRole('switch', {
      name: copy('notifications.grid.switch', {
        channel: pushName,
        event: copy('notifications.events.reminder.title'),
      }),
      exact: true,
    });
    const header = scheduled.getByText(pushName, { exact: true }).first();
    const title = scheduled.getByText(copy('notifications.groups.scheduled'), { exact: true });
    if (width >= 640) {
      // A computer: the section's title on the channels' header row.
      const [titleBox, headerBox] = [await title.boundingBox(), await header.boundingBox()];
      expect(titleBox && headerBox).toBeTruthy();
      expect(
        Math.abs(titleBox!.y + titleBox!.height / 2 - (headerBox!.y + headerBox!.height / 2))
      ).toBeLessThan(6);
    } else {
      // A phone: three equal cells on the page's ground, each named above its switch.
      const cells = push.locator('xpath=ancestor::div[contains(@class, "grid-cols-3")][1]');
      expect(await background(cells)).toBe(painted.page);
      const widths = await cells.evaluate(element =>
        Array.from(element.children).map(child => Math.round(child.getBoundingClientRect().width))
      );
      expect(widths).toHaveLength(3);
      expect(Math.max(...widths) - Math.min(...widths)).toBeLessThanOrEqual(1);
    }
    await expectNoOverflow(page, `notification settings at ${width}px ${theme}`);
    await section.screenshot({
      path: testInfo.outputPath(`notification-settings-${width}-${theme}.png`),
    });

    await push.click();
    await expect(push).toHaveAttribute('aria-checked', 'false');
    expect(patched).toEqual([{ event: 'reminder', channel: 'push', enabled: false }]);
  });
}

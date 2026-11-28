/**
 * The weather alerts settings (2026-11-20) — hermetic journey.
 *
 * The section reads `GET /weather-alerts` where the deployment mounts weather
 * alerts and shows the person's switch, places, official level, quiet hours and
 * rules. Proven in a browser at a phone's width and a desktop one, light, dark
 * and OLED: nothing past the right edge (a long rule name included), no
 * blocking axe finding; a rule is created from a preset by keyboard alone, its
 * request carrying exactly the form's values, and the list adopts the server's
 * answer; the operator's switch keeps the record readable and closes the acts.
 */
import type { Page } from '@playwright/test';
import { test, expect, type MockRoute } from '../fixtures';
import { appConfig } from '../fixtures/dashboard-shell';
import { scanPage } from '../a11y/scan';
import { awaitStyledPage, expectNoOverflow, prepareTheme } from './overflow-report';
import type {
  WeatherAlertFiringPage,
  WeatherAlertRule,
  WeatherAlertPreview,
  WeatherAlertsOverview,
} from '../../src/types/weather-alerts';

const LONG_NAME =
  'Rafales exceptionnellement violentes sur toute la façade atlantique pendant la nuit';

function rule(overrides: Partial<WeatherAlertRule> = {}): WeatherAlertRule {
  return {
    id: '00000000-0000-4000-8000-0000000000a1',
    name: LONG_NAME,
    metric: 'wind_gust',
    operator: 'gte',
    threshold: 90,
    window: 'next_24h',
    place: 'all',
    severity: 'critical',
    enabled: true,
    created_at: '2026-11-20T08:00:00Z',
    updated_at: '2026-11-20T08:00:00Z',
    ...overrides,
  };
}

function overview(rules: WeatherAlertRule[]): WeatherAlertsOverview {
  return {
    preferences: {
      enabled: true,
      official_level: 'severe',
      notify_start_hour: 7,
      notify_end_hour: 22,
    },
    rules,
    max_rules: 20,
    name_max_length: 80,
    metrics: [
      { metric: 'temperature', unit: '°C', minimum: -50, maximum: 60, step: 0.5 },
      { metric: 'precipitation_probability', unit: '%', minimum: 0, maximum: 100, step: 5 },
      { metric: 'wind_gust', unit: 'km/h', minimum: 0, maximum: 250, step: 5 },
    ],
    presets: [
      {
        key: 'frost',
        metric: 'temperature',
        operator: 'lte',
        threshold: 0,
        window: 'next_24h',
        severity: 'warning',
      },
      {
        key: 'rain',
        metric: 'precipitation_probability',
        operator: 'gte',
        threshold: 70,
        window: 'next_24h',
        severity: 'info',
      },
    ],
    position: 'known',
    home: 'unknown',
  };
}

const HISTORY: WeatherAlertFiringPage = {
  items: [
    {
      id: '00000000-0000-4000-8000-0000000000f1',
      kind: 'official',
      rule_id: null,
      title: 'Vigilance orange vent violent sur le département pour la nuit de samedi à dimanche',
      severity: 'severe',
      place: 'position',
      metric: null,
      operator: null,
      threshold: null,
      observed: null,
      event_at: '2026-11-21T22:00:00Z',
      status: 'delivered',
      claimed_at: '2026-11-21T15:00:00Z',
    },
  ],
  total: 1,
};

function routes({
  rules = [rule()],
  operatorOn = true,
}: { rules?: WeatherAlertRule[]; operatorOn?: boolean } = {}): MockRoute[] {
  return [
    {
      url: '**/api/v1/config',
      json: {
        ...appConfig,
        features: { ...appConfig.features, weather_alerts_enabled: true },
        ...(operatorOn
          ? {}
          : { capabilities: { weather_alerts: { enabled: false, family: 'work' } } }),
      },
    },
    { url: '**/api/v1/weather-alerts', method: 'GET', json: overview(rules) },
    { url: '**/api/v1/weather-alerts/history**', method: 'GET', json: HISTORY },
  ];
}

async function openSection(page: Page, lng: string) {
  await page.goto(`/${lng}/dashboard/settings?section=weather-alerts`);
  await awaitStyledPage(page, `weather alerts settings (${lng})`);
  await expect(page.locator('#settings-section-weather-alerts')).toBeVisible({ timeout: 20_000 });
}

for (const sample of [
  { width: 320, theme: 'light', lng: 'de' },
  { width: 390, theme: 'dark', lng: 'fr' },
  { width: 1440, theme: 'oled', lng: 'fr' },
  { width: 1280, theme: 'light', lng: 'en' },
] as const) {
  test(`the weather alerts section reads whole @ ${sample.width}px ${sample.theme} ${sample.lng}`, async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    await page.setViewportSize({ width: sample.width, height: 900 });
    await prepareTheme(page, sample.theme);
    await authenticate({ language: sample.lng });
    await mockApi(routes());
    await openSection(page, sample.lng);
    await expect(page.getByText(LONG_NAME)).toBeVisible();

    // The two folds open too: what they hold must fit as well.
    for (const summary of await page.locator('#settings-section-weather-alerts summary').all()) {
      await summary.click();
    }
    await expect(page.getByText(HISTORY.items[0].title)).toBeVisible();

    await expectNoOverflow(page, `weather alerts @${sample.width} ${sample.theme}`);
    const { blocking, summary } = await scanPage(
      page,
      testInfo,
      `weather alerts @${sample.width} ${sample.theme}`
    );
    expect(blocking, summary).toEqual([]);
  });
}

test('a rule is created from a preset by keyboard alone, and joins the list as the server returned it', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 390, height: 900 });
  await authenticate({ language: 'en' });
  const sent: unknown[] = [];
  await mockApi([
    ...routes({ rules: [] }),
    {
      url: '**/api/v1/weather-alerts/rules',
      method: 'POST',
      handler: async route => {
        const body: unknown = route.request().postDataJSON();
        sent.push(body);
        await route.fulfill({
          status: 201,
          contentType: 'application/json',
          body: JSON.stringify(rule({ id: '00000000-0000-4000-8000-0000000000a2', name: 'Frost' })),
        });
      },
    },
  ]);
  await openSection(page, 'en');

  const add = page.getByRole('button', { name: 'Add a rule' });
  await add.focus();
  await page.keyboard.press('Enter');
  const form = page.getByRole('form', { name: 'New rule' });
  await expect(form).toBeVisible();

  const frost = form.getByRole('button', { name: 'Frost' });
  await frost.focus();
  await page.keyboard.press('Enter');
  await expect(form.getByLabel('Name')).toHaveValue('Frost');

  const save = form.getByRole('button', { name: 'Save' });
  await save.focus();
  await page.keyboard.press('Enter');

  await expect(form).toBeHidden();
  await expect(page.getByText('Frost', { exact: true })).toBeVisible();
  expect(sent).toEqual([
    {
      name: 'Frost',
      metric: 'temperature',
      operator: 'lte',
      threshold: 0,
      window: 'next_24h',
      place: 'all',
      severity: 'warning',
      enabled: true,
    },
  ]);
});

test("under the operator's switch the record stays readable and the acts close", async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await authenticate({ language: 'en' });
  await mockApi(routes({ operatorOn: false }));
  await openSection(page, 'en');

  await expect(page.getByRole('status').filter({ hasText: 'switched off' })).toBeVisible();
  await expect(page.getByText(LONG_NAME)).toBeVisible();
  await expect(page.getByRole('switch', { name: 'Watch the weather' })).toBeDisabled();
  await expect(page.getByRole('button', { name: 'Add a rule' })).toBeDisabled();
  await expect(page.getByRole('button', { name: `Delete the rule ${LONG_NAME}` })).toBeEnabled();
});

test('a partial preview names its limit and a failed history can be retried on a phone', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 320, height: 900 });
  await authenticate({ language: 'en' });
  let historyReads = 0;
  await mockApi([
    ...routes(),
    {
      url: '**/api/v1/weather-alerts/preview',
      method: 'POST',
      json: {
        triggers: [],
        home: 'no_place',
        position: 'incomplete',
      } satisfies WeatherAlertPreview,
    },
    {
      url: '**/api/v1/weather-alerts/history**',
      method: 'GET',
      handler: async route => {
        historyReads += 1;
        await route.fulfill({
          status: historyReads === 1 ? 503 : 200,
          contentType: 'application/json',
          body: JSON.stringify(historyReads === 1 ? { detail: 'unavailable' } : HISTORY),
        });
      },
    },
  ]);
  await openSection(page, 'en');
  const section = page.locator('#settings-section-weather-alerts');
  for (const summary of await section.locator('summary').all()) await summary.click();
  const preview = section.getByRole('button', { name: 'Check now' });
  await preview.focus();
  await page.keyboard.press('Enter');
  await expect(
    section.getByText('The check is incomplete. An empty result does not rule out an alert.')
  ).toBeVisible();
  await expect(section.getByText('Nothing would be notified right now.')).toBeHidden();
  await expect(section.getByRole('alert')).toBeVisible();
  const retry = section.getByRole('button', { name: 'Retry', exact: true });
  await retry.focus();
  await page.keyboard.press('Enter');
  await expect(section.getByText(HISTORY.items[0].title)).toBeVisible();
  expect(historyReads).toBe(2);
  await expectNoOverflow(page, 'partial weather and history retry at 320px');
});

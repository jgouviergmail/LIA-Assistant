/**
 * The « Météo » destination — hermetic journey (2026-11-20).
 *
 * The header offers the page; the page reads `GET /briefing/weather` and lays
 * the person's place out: the opening, four tiles of measures, the hours (a
 * native button per hour, reachable by keyboard), the provider's days, the
 * official alerts and the ephemerides. Proven at a phone's width and a desktop
 * one, in light and dark: no element past the right edge, no blocking axe
 * finding, and the reading stays readable when a measure is missing.
 */
import type { Page } from '@playwright/test';
import { test, expect, waitForHydration, type MockRoute } from '../fixtures';
import { HOME_TIMEZONE, homeBriefing, homeRoutes } from '../fixtures/dashboard-home';
import { appConfig } from '../fixtures/dashboard-shell';
import { scanPage } from '../a11y/scan';
import { keepShot } from '../fixtures/evidence';
import { expectOpenedUnderNotice, unreadNotice } from '../fixtures/unread-notice';
import { awaitStyledPage, expectNoOverflow, prepareTheme } from './overflow-report';
import type { WeatherPageResponse } from '../../src/types/weather-page';

const NOW = '2026-11-20T17:30:00Z';

function weatherAnswer(): WeatherPageResponse {
  return {
    status: 'ok',
    error_code: null,
    generated_at: NOW,
    // The reading billed one Google Weather request (`RunCost`, the chat meter's figures).
    cost: { tokens_in: 0, tokens_out: 0, tokens_cache: 0, google_requests: 1, cost_eur: 0.004275 },
    data: {
      place: { name: 'Saint-Rémy-en-Bouzemont-Saint-Genest-et-Isson', source: 'last_known' },
      today_iso: '2026-11-20',
      now: {
        temperature_c: 11.6,
        feels_like_c: 9.2,
        condition_code: 'Clouds',
        description: 'Überwiegend bewölkt mit gelegentlichen Aufheiterungen am Nachmittag',
        is_day: false,
        humidity_percent: 78,
        dew_point_c: 6.1,
        pressure_hpa: 1004,
        visibility_km: 16,
        uv_index: 0,
        cloud_cover_percent: 88,
        wind_kmh: 23,
        gust_kmh: 41,
        wind_degrees: 225,
        wind_cardinal: 'SW',
        precipitation_percent: 14,
        rain_last_hour_mm: 0,
        thunderstorm_percent: 4,
        wind_chill_c: 9,
        heat_index_c: null,
        change_24h_c: 0.8,
        precipitation_24h_mm: 3,
      },
      today: {
        temp_min_c: 6.4,
        temp_max_c: 12.6,
        sunrise_local: '08:06',
        sunset_local: '17:04',
        moon_phase: 'waxing_gibbous',
      },
      hours: Array.from({ length: 24 }, (_, index) => ({
        starts_at: new Date(Date.UTC(2026, 10, 20, 17 + index)).toISOString(),
        time_local: `${String((18 + index) % 24).padStart(2, '0')}:00`,
        temperature_c: 11 - Math.sin((index / 24) * Math.PI) * 5,
        feels_like_c: 9,
        condition_code: index >= 6 && index <= 9 ? 'Rain' : 'Clouds',
        description: index >= 6 && index <= 9 ? 'Averses' : 'Couvert',
        is_day: index >= 14 && index <= 23,
        precipitation_percent: index >= 6 && index <= 9 ? 55 + index : 10,
        wind_kmh: 18,
      })),
      days: Array.from({ length: 10 }, (_, index) => ({
        date_iso: `2026-11-${String(20 + index).padStart(2, '0')}`,
        temp_min_c: 3 + (index % 4),
        temp_max_c: 8 + (index % 5),
        condition_code: index % 3 === 1 ? 'Rain' : 'Clouds',
        description: index % 3 === 1 ? 'Averses de pluie modérées' : 'Très nuageux',
        precipitation_percent: index % 3 === 1 ? 60 : 15,
        thunderstorm_percent: 0,
        sunrise_local: '08:06',
        sunset_local: '17:04',
      })),
      official_alerts: {
        state: 'used',
        truncated: false,
        alerts: [
          {
            title:
              'Unwetterwarnung vor schweren Sturmböen mit Geschwindigkeiten über 100 km/h im gesamten Küstenbereich',
            severity: 'SEVERE',
            event_type: 'WIND',
            starts_at: '2026-11-20T05:00:00Z',
            ends_at: '2026-11-21T05:00:00Z',
            starts_local: '06:00',
            starts_date_iso: '2026-11-20',
            ends_local: '06:00',
            ends_date_iso: '2026-11-21',
            in_force: true,
            source_name: 'Deutscher Wetterdienst',
            source_url: 'https://www.dwd.de/',
          },
        ],
      },
    },
  };
}

const weatherRoutes: MockRoute[] = [{ url: '**/api/v1/briefing/weather', json: weatherAnswer() }];

for (const width of [1440, 1920]) {
  test(`the home weather opening ends at the hourly heading at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    await page.setViewportSize({ width, height: 1000 });
    const user = await authenticate({ language: 'fr', timezone: HOME_TIMEZONE });
    const briefing = homeBriefing();
    const weather = briefing.cards.weather.data;
    if (!weather) throw new Error('The home fixture requires weather');
    weather.official_alerts = { state: 'empty', alerts: [], truncated: false };
    weather.location_city = 'Example-sur-Rivière';
    weather.humidity_percent = 82;
    weather.pressure_hpa = 1017;
    weather.uv_index = 2;
    await mockApi(homeRoutes(user, briefing));
    await page.goto('/fr/dashboard');
    await awaitStyledPage(page, 'home weather opening');
    const card = page.getByRole('region', { name: 'Météo', exact: true });
    await expect(card.getByText('1017 hPa')).toBeVisible();
    await card.screenshot({ path: testInfo.outputPath('home-weather.png') });
    const boundary = await card.evaluate(node => {
      const scroll = node.querySelector('[role="group"]')!.getBoundingClientRect();
      const heading = node.querySelector('figcaption')!.getBoundingClientRect();
      const chart = node.querySelector('figure svg[role="img"]')!.getBoundingClientRect();
      return {
        bottom: scroll.bottom,
        headingTop: heading.top,
        headingBottom: heading.bottom,
        chartTop: chart.top,
      };
    });
    expect(boundary.headingTop).toBeLessThan(boundary.bottom);
    expect(boundary.headingBottom).toBeLessThanOrEqual(boundary.bottom);
    expect(boundary.chartTop).toBeGreaterThanOrEqual(boundary.bottom - 2);
  });
}

async function openWeather(page: Page, lng: string) {
  await page.goto(`/${lng}/dashboard/weather`);
  await awaitStyledPage(page, `weather page (${lng})`);
  await expect(
    page.getByRole('heading', { level: 2, name: 'Saint-Rémy-en-Bouzemont-Saint-Genest-et-Isson' })
  ).toBeVisible({ timeout: 15_000 });
}

for (const sample of [
  { width: 320, theme: 'light', lng: 'de' },
  { width: 390, theme: 'dark', lng: 'fr' },
  { width: 1440, theme: 'oled', lng: 'fr' },
  { width: 1280, theme: 'light', lng: 'en' },
] as const) {
  test(`the weather page reads whole @ ${sample.width}px ${sample.theme} ${sample.lng}`, async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    await page.setViewportSize({ width: sample.width, height: 900 });
    await prepareTheme(page, sample.theme);
    await authenticate({ language: sample.lng });
    await mockApi(weatherRoutes);
    await openWeather(page, sample.lng);

    // The page closes on what its reading cost, as a chat answer does (owner, 2026-12-14).
    await expect(page.getByText(/1 GOOGLE/)).toBeVisible();
    await expectNoOverflow(page, `weather page @${sample.width} ${sample.theme}`);
    const { blocking, summary } = await scanPage(
      page,
      testInfo,
      `weather page @${sample.width} ${sample.theme}`
    );
    expect(blocking, summary).toEqual([]);
    await keepShot(page, `weather-${sample.width}-${sample.theme}.png`, { fullPage: true });
  });
}

test('reads where the browser is, once, with no home and nothing remembered', async ({
  page,
  authenticate,
  mockApi,
}) => {
  // The browser's geolocation on in LIA, a position the browser gives (owner, 2026-12-14): the
  // page sends it with its ONE reading, rounded to the place, never stored.
  await page.setViewportSize({ width: 1280, height: 900 });
  await authenticate({ language: 'en' });
  const asked: string[] = [];
  const answer = weatherAnswer();
  const live: WeatherPageResponse = answer.data
    ? { ...answer, data: { ...answer.data, place: { ...answer.data.place, source: 'live' } } }
    : answer;
  await mockApi([
    {
      url: /\/api\/v1\/briefing\/weather(\?[^/]*)?$/,
      handler: async route => {
        asked.push(route.request().url());
        await route.fulfill({ json: live });
      },
    },
  ]);
  await page.context().grantPermissions(['geolocation']);
  await page.context().setGeolocation({ latitude: 45.899123, longitude: 6.129876 });
  await page.addInitScript(key => localStorage.setItem(key, 'true'), 'geolocation_enabled');
  await openWeather(page, 'en');

  await expect(page.getByText('Your current position', { exact: true })).toBeVisible();
  expect(asked).toHaveLength(1);
  const sent = new URL(asked[0]).searchParams;
  expect([sent.get('lat'), sent.get('lon')]).toEqual(['45.9', '6.13']);
});

test('the header offers the weather, and an hour is chosen by keyboard', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await authenticate({ language: 'en' });
  await mockApi(weatherRoutes);
  await page.goto('/en/dashboard/weather');
  await awaitStyledPage(page, 'weather page (en)');

  const destination = page.getByRole('navigation').getByRole('link', { name: 'Weather' });
  await expect(destination).toHaveAttribute('href', /\/en\/dashboard\/weather$/);
  await expect(destination).toHaveAttribute('aria-current', 'page');

  const hours = page.getByRole('group', { name: 'Choose an hour' });
  const sixth = hours.getByRole('button').nth(6);
  await sixth.focus();
  await page.keyboard.press('Enter');
  await expect(sixth).toHaveAttribute('aria-pressed', 'true');
  await expect(
    page.getByRole('region', { name: 'Hour by hour' }).getByText('Averses').first()
  ).toBeVisible();

  // The hero's chip leads to the alerts panel.
  await page.getByRole('link', { name: '1 official alert' }).click();
  await expect(page).toHaveURL(/#weather-alerts$/);
});

for (const sample of [
  { width: 390, alertsFirst: true },
  { width: 1440, alertsFirst: false },
] as const) {
  test(`the official alerts come ${sample.alertsFirst ? 'first on a phone' : 'beside the days, under the full-width hours, on a desktop'}`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width: sample.width, height: 900 });
    await authenticate({ language: 'en' });
    await mockApi(weatherRoutes);
    await openWeather(page, 'en');

    const alerts = await page.getByRole('region', { name: 'Official alerts' }).boundingBox();
    const hours = await page.getByRole('region', { name: 'Hour by hour' }).boundingBox();
    const days = await page.getByRole('region', { name: '10-day forecast' }).boundingBox();
    const ephemeris = await page
      .getByRole('region', { name: 'Ephemerides and last 24 hours' })
      .boundingBox();
    expect(alerts && hours && days && ephemeris).toBeTruthy();
    if (sample.alertsFirst) {
      // A phone reads the alerts, then the ephemerides and the last 24 hours, then the
      // hours and the days (owner request 2026-11-24).
      expect(alerts!.y + alerts!.height).toBeLessThanOrEqual(ephemeris!.y);
      expect(ephemeris!.y + ephemeris!.height).toBeLessThanOrEqual(hours!.y);
      expect(hours!.y + hours!.height).toBeLessThanOrEqual(days!.y);
    } else {
      // The hours span the whole row: as wide as the days and the right column together.
      expect(hours!.y + hours!.height).toBeLessThanOrEqual(days!.y);
      expect(Math.abs(hours!.x - days!.x)).toBeLessThan(2);
      expect(Math.abs(hours!.x + hours!.width - (alerts!.x + alerts!.width))).toBeLessThan(2);
      // The alerts, then the ephemerides, stand to the right of the days, from their top.
      expect(alerts!.x).toBeGreaterThanOrEqual(days!.x + days!.width);
      expect(Math.abs(alerts!.y - days!.y)).toBeLessThan(2);
      expect(ephemeris!.x).toBeCloseTo(alerts!.x, 0);
      expect(ephemeris!.y).toBeGreaterThanOrEqual(alerts!.y + alerts!.height);
    }
  });
}

test('the alerts chip opens the official alerts under an unread notice', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 390, height: 900 });
  await authenticate({ language: 'en' });
  await mockApi([...unreadNotice, ...weatherRoutes]);
  await openWeather(page, 'en');
  const notice = page.getByRole('region', { name: '1 unread notification' });
  await expect(notice).toBeVisible();

  await page.locator('a[href="#weather-alerts"]').click();

  await expectOpenedUnderNotice(page.getByRole('heading', { name: 'Official alerts' }), notice);
});

test('the home weather card opens the weather page', async ({ page, authenticate, mockApi }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const user = await authenticate({ language: 'fr', timezone: HOME_TIMEZONE });
  await mockApi([...homeRoutes(user), ...weatherRoutes]);
  await page.goto('/fr/dashboard');
  await waitForHydration(page, 'main');

  const card = page.getByRole('region', { name: 'Météo', exact: true });
  const door = card.getByRole('link', { name: /Voir la météo détaillée/ });
  // Its name, never a line of the card (owner request 2026-11-21).
  await expect(card.getByText('Voir la météo détaillée')).toHaveCount(0);
  await door.scrollIntoViewIfNeeded();
  await expect(door).toHaveAttribute('href', '/fr/dashboard/weather');
  // The reading is the door, named for the page with no visible words: a click on
  // it (its top-left corner: the place, the figure) opens the page.
  await door.click({ position: { x: 12, y: 12 } });
  await expect(page).toHaveURL(/\/fr\/dashboard\/weather$/);
  await expect(
    page.getByRole('heading', { level: 2, name: 'Saint-Rémy-en-Bouzemont-Saint-Genest-et-Isson' })
  ).toBeVisible({ timeout: 15_000 });
});

test("the official alerts lead to the person's own weather alerts where they are mounted", async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 390, height: 900 });
  await authenticate({ language: 'en' });
  await mockApi([
    ...weatherRoutes,
    {
      url: '**/api/v1/config',
      json: { ...appConfig, features: { ...appConfig.features, weather_alerts_enabled: true } },
    },
    {
      url: '**/api/v1/weather-alerts',
      method: 'GET',
      json: {
        preferences: {
          enabled: false,
          official_level: 'severe',
          notify_start_hour: 7,
          notify_end_hour: 22,
        },
        rules: [],
        max_rules: 20,
        name_max_length: 80,
        metrics: [],
        presets: [],
        position: 'known',
        home: 'unknown',
      },
    },
  ]);
  await openWeather(page, 'en');

  const door = page
    .getByRole('region', { name: 'Official alerts' })
    .getByRole('link', { name: 'Set up my alerts' });
  await door.focus();
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(/\/en\/dashboard\/settings\?section=weather-alerts$/);
  await expect(page.locator('#settings-section-weather-alerts')).toBeVisible({ timeout: 20_000 });
});

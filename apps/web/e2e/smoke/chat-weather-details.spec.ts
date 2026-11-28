/**
 * The weather card's « See more » tiles and its official alerts (owner request 2026-11-20).
 *
 * On the renderer's own HTML (`weather_details_corpus.json`, pinned by the API on
 * its clock):
 * - the readings are a grid of tiles: two columns on a phone, more on a desktop,
 *   nothing past the right edge, opened by the keyboard;
 * - the authorities' alerts open the card, above the reading, each level in its
 *   own ink (moderate's yellow is not severe's orange), the level also written;
 * - no blocking accessibility finding, in light, dark and OLED.
 * Hermetic: mocked history, no provider request.
 */
import { readFileSync } from 'node:fs';
import path from 'node:path';
import type { Page } from '@playwright/test';
import { test, expect, waitForHydration } from '../fixtures';
import type { MockRoute } from '../fixtures/api-mock';
import { loadedChatRoutes } from '../fixtures/chat';
import type { TestUser } from '../fixtures/test-user';
import { scanPage } from '../a11y/scan';
import { awaitStyledPage, expectNoOverflow, prepareTheme } from './overflow-report';

interface Case {
  id: string;
  html: string;
}
const corpus: Case[] = JSON.parse(
  readFileSync(
    path.join(
      __dirname,
      '../../../api/tests/unit/domains/agents/display/weather_details_corpus.json'
    ),
    'utf8'
  )
);

interface Harness {
  authenticate: (overrides?: Partial<TestUser>) => Promise<TestUser>;
  mockApi: (routes: MockRoute[]) => Promise<void>;
}

async function showCorpus(page: Page, theme: string, harness: Harness): Promise<void> {
  await prepareTheme(page, theme);
  await harness.authenticate({
    language: 'fr',
    theme: theme === 'light' ? 'light' : 'dark',
    response_display_mode: 'html_cards',
  });
  await harness.mockApi([
    ...loadedChatRoutes(),
    {
      url: '**/api/v1/conversations/me/messages*',
      json: {
        messages: [
          {
            id: '00000000-0000-4000-8000-00000000ca21',
            role: 'assistant',
            content: corpus.map(value => value.html).join('\n'),
            created_at: '2026-11-20T17:30:00Z',
            metadata: null,
          },
        ],
        conversation_id: '00000000-0000-4000-8000-000000000021',
        total_count: 1,
        has_more: false,
        next_cursor: null,
      },
    },
  ]);
  await page.goto('/fr/dashboard/chat', { waitUntil: 'domcontentloaded' });
  await waitForHydration(page);
  await awaitStyledPage(page, 'weather details cards');
}

/** How many tiles share the grid's first row. */
async function firstRowTiles(page: Page): Promise<number> {
  return page
    .locator('.lia-card.lia-weather')
    .first()
    .locator('dl.lia-weather-details > .lia-weather-detail')
    .evaluateAll(tiles => {
      const top = tiles[0].getBoundingClientRect().top;
      return tiles.filter(tile => Math.abs(tile.getBoundingClientRect().top - top) < 1).length;
    });
}

for (const sample of [
  { width: 320, theme: 'light' },
  { width: 390, theme: 'dark' },
  { width: 390, theme: 'oled' },
  { width: 1280, theme: 'light' },
  { width: 1280, theme: 'dark' },
]) {
  test(`weather tiles and official alerts at ${sample.width}px in ${sample.theme}`, async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    await page.setViewportSize({ width: sample.width, height: 1400 });
    const providerRequests: string[] = [];
    page.on('request', request => {
      if (/\/connectors\/(?:google-weather|weather)(?:\/|\?)/.test(request.url()))
        providerRequests.push(request.url());
    });
    await showCorpus(page, sample.theme, { authenticate, mockApi });

    const current = page.locator('.lia-card.lia-weather').first();
    await expect(current).toBeVisible();

    // The alerts open the card, above its reading.
    const alerts = current.getByRole('region', { name: 'Alertes officielles' });
    await expect(alerts).toBeVisible();
    const order = await current.evaluate(card => {
      const first = [...card.children].find(child => child.getClientRects().length > 0);
      const banner = card.querySelector('.lia-weather-alerts')!.getBoundingClientRect();
      const reading = card.querySelector('.lia-weather__layout')!.getBoundingClientRect();
      return {
        first: first?.className ?? '',
        above: banner.bottom <= reading.top,
      };
    });
    expect(order.first).toContain('lia-weather-alerts');
    expect(order.above).toBe(true);
    await expect(alerts.getByRole('listitem')).toHaveCount(2);
    await expect(alerts.getByRole('link', { name: 'Météo-France' }).first()).toHaveAttribute(
      'href',
      'https://vigilance.meteofrance.fr/'
    );

    // Each level in its own ink: moderate's yellow is never severe's orange.
    const inks = await alerts
      .locator('.lia-weather-alert__level')
      .evaluateAll(levels => levels.map(level => getComputedStyle(level).color));
    expect(inks).toHaveLength(2);
    expect(inks[0]).not.toBe(inks[1]);

    // « See more » opens by the keyboard on a grid of tiles.
    const more = current.locator(':scope > .lia-collapsible-wrapper summary');
    await more.focus();
    await more.press('Enter');
    const grid = current.locator('dl.lia-weather-details');
    await expect(grid).toBeVisible();
    await expect(grid.getByText('41 km/h')).toBeVisible();
    const columns = await firstRowTiles(page);
    if (sample.width < 500) expect(columns).toBe(2);
    else expect(columns).toBeGreaterThanOrEqual(3);

    // A forecast states its alerts once, at its head; a failed read is said.
    const series = page.locator('.lia-card.lia-weather--forecast');
    await expect(series.locator('.lia-weather-alerts')).toHaveCount(1);
    await expect(page.getByText('Alertes officielles indisponibles pour le moment')).toBeVisible();

    await expectNoOverflow(page, `weather details ${sample.width} ${sample.theme}`);
    const { blocking, summary } = await scanPage(
      page,
      testInfo,
      `weather details ${sample.width} ${sample.theme}`,
      '.lia-response-wrapper'
    );
    expect(blocking, summary).toEqual([]);
    expect(providerRequests).toEqual([]);
  });
}

/** Compare the three Media journeys in one visit, through the real application shell. */
import AxeBuilder from '@axe-core/playwright';
import { test, expect, idleNotificationStream, waitForMockGate, type MockRoute } from '../fixtures';
import { appConfig } from '../fixtures/app-config';
import { minimizeCompanion } from '../fixtures/companion';
import { mediaProofImage } from '../fixtures/media-proof-image';
import { platformRoutes } from '../fixtures/media-platforms';
import {
  broadcast,
  channel,
  cinemaPage,
  film,
  guide,
  preferences,
  schedule,
  watchlist,
  watchlistItem,
} from '../../src/components/media/__tests__/fixtures';
import { streamRead, streamWork } from '../../src/components/media/__tests__/stream-fixtures';
import type { WorkSnapshot } from '../../src/types/media-stream';

const TITLE = 'The extraordinary voyage through distant cities and forgotten stories';
const poster = '/api/v1/media/images/unified-proof';
const browserErrors = new WeakMap<import('@playwright/test').Page, string[]>();
test.beforeEach(async ({ page }) => {
  const errors: string[] = [];
  browserErrors.set(page, errors);
  page.on('pageerror', error => errors.push(error.message));
  page.on('response', response => {
    if (response.status() >= 500) errors.push(`${response.status()} ${response.url()}`);
  });
  page.on('console', message => {
    if (message.type() === 'error') errors.push(message.text());
  });
});
test.afterEach(async ({ page }, info) => {
  const errors = browserErrors.get(page) ?? [];
  await info.attach('browser-errors', {
    body: JSON.stringify(errors),
    contentType: 'application/json',
  });
  expect(errors).toEqual([]);
});

function routes(reads: URL[]): MockRoute[] {
  const saved = streamWork('movie', {
    title: TITLE,
    poster_url: poster,
    release_date: '2026-11-25',
  });
  return [
    idleNotificationStream,
    {
      url: '**/api/v1/config',
      json: {
        ...appConfig,
        features: { ...appConfig.features, media_enabled: true, media_ai_enabled: true },
        capabilities: {
          media: { enabled: true, family: 'media' },
          media_ai: { enabled: true, family: 'media' },
        },
      },
    },
    { url: '**/api/v1/media/preferences', json: preferences() },
    {
      url: '**/api/v1/media/ai/metadata',
      json: {
        timeout_seconds: { tonight: 180, search: 180, why: 240, translate: 600 },
        poll_budget_seconds: 60,
      },
    },
    {
      url: /\/api\/v1\/media\/watchlist\/works\/ids/,
      json: { refs: [saved.ref], total: 1, maximum: 200 },
    },
    {
      url: /\/api\/v1\/media\/watchlist\/works\?/,
      json: { items: [saved], total: 1, offset: 0, limit: 24 },
    },
    {
      url: /\/api\/v1\/media\/watchlist(?:\?|$)/,
      json: watchlist({
        items: [
          watchlistItem({
            tmdb_id: saved.ref.tmdb_id,
            title: TITLE,
            poster_url: poster,
            release_date: saved.release_date,
          }),
        ],
      }),
    },
    { url: '**/api/v1/media/cinema/genres', json: [{ id: 99, name: 'Documentaire' }] },
    {
      url: /\/api\/v1\/media\/cinema(?:\?|$)/,
      json: cinemaPage({ items: [film({ title: TITLE, poster_url: poster })] }),
    },
    {
      url: /\/api\/v1\/media\/cinema\/search\?/,
      handler: route => {
        reads.push(new URL(route.request().url()));
        return route.fulfill({
          json: {
            country: 'FR',
            items: [film({ tmdb_id: 99, title: 'Moon', poster_url: poster })],
            total: 40,
            truncated: true,
          },
        });
      },
    },
    ...platformRoutes(),
    {
      url: '**/api/v1/media/stream/genres',
      json: {
        movie: [{ id: 99, name: 'Documentaire' }],
        tv: [
          { id: 99, name: 'Documentaire' },
          { id: 10764, name: 'Télé-réalité' },
        ],
      },
    },
    {
      url: /\/api\/v1\/media\/stream\?/,
      handler: route => {
        const read = streamRead();
        if (read.page) read.page.items = [{ work: saved, platforms: saved.platforms }];
        reads.push(new URL(route.request().url()));
        return route.fulfill({ json: read });
      },
    },
    {
      url: /\/api\/v1\/media\/tv\/channels/,
      json: { country: 'FR', zone: 'Europe/Paris', state: 'ready', channels: [channel()] },
    },
    {
      url: /\/api\/v1\/media\/tv\/guide/,
      json: guide({ channels: [schedule({ broadcasts: [broadcast({ image_url: poster })] })] }),
    },
    {
      url: /\/api\/v1\/media\/images\/unified-proof(?:\?.*)?$/,
      handler: route =>
        route.fulfill({
          ...mediaProofImage(0, true),
          headers: { 'Cross-Origin-Resource-Policy': 'cross-origin' },
        }),
    },
  ];
}

for (const layout of [
  { width: 390, lng: 'fr', theme: 'light' },
  { width: 320, lng: 'fr', theme: 'dark' },
  { width: 1280, lng: 'en', theme: 'light' },
] as const) {
  test(`one Media command order and saved-row presentation: ${layout.lng} ${layout.width}`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const errors: string[] = [];
    page.on('pageerror', error => errors.push(error.message));
    const reads: URL[] = [];
    const french = layout.lng === 'fr';
    await minimizeCompanion(page);
    await authenticate({ language: layout.lng, theme: layout.theme });
    await mockApi(routes(reads));
    await page.setViewportSize({ width: layout.width, height: 844 });
    await page.goto(`/${layout.lng}/dashboard/media`);
    const rowHeights: number[] = [];
    for (const section of ['TV', french ? 'Cinéma' : 'Cinema', 'Stream']) {
      const tab = page.getByRole('tab', { name: section, exact: true });
      await tab.click();
      await expect(tab.locator('svg').first()).toBeVisible();
      const panel = page.getByRole('tabpanel', { name: section, exact: true });
      await expect(panel.getByRole('searchbox')).toBeVisible();
      const ai = panel.getByRole('button', {
        name: french ? 'Demande avec tes mots' : 'Ask in your own words',
        exact: true,
      });
      const filters = panel.locator('[data-focus-key="filters:button"]');
      await expect(ai).toBeVisible();
      await expect(filters).toBeVisible();
      const order = await panel.evaluate(root =>
        Array.from(root.querySelectorAll('input[type="search"], button[aria-controls]')).map(
          el => el.tagName
        )
      );
      expect(order.indexOf('INPUT')).toBeLessThan(order.lastIndexOf('BUTTON'));
      await ai.click();
      await expect(ai).toHaveAttribute('aria-expanded', 'true');
      await expect(panel.getByRole('search').last()).toBeVisible();
      await ai.click();
      await filters.click();
      await expect(
        panel.getByRole('region', { name: french ? 'Filtres' : 'Filters', exact: true })
      ).toBeVisible();
      if (section === 'Stream') {
        const group = panel.getByRole('group', {
          name: french ? 'Genres des séries et émissions' : 'Series and programme genres',
        });
        await group.getByRole('button', { name: 'Documentaire', exact: true }).click();
        await expect
          .poll(() =>
            reads
              .filter(url => url.pathname.endsWith('/stream'))
              .at(-1)
              ?.searchParams.getAll('genres')
          )
          .toEqual(['tv:99']);
      }
      await filters.click();
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= document.documentElement.clientWidth
        )
      ).toBe(true);
      expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
      await page.screenshot({ path: test.info().outputPath(`${section}-browse.png`) });
      if (section === 'TV') continue;
      await panel
        .getByRole('button', { name: french ? 'Ma liste' : 'My list', exact: true })
        .click();
      const title = panel.getByRole('button', { name: TITLE, exact: true });
      await expect(title).toBeVisible();
      const row = panel
        .locator('article')
        .filter({ has: page.getByRole('button', { name: TITLE, exact: true }) });
      await expect(row.getByText('Film', { exact: true })).toBeVisible();
      await expect(row.getByText(/2026/)).toBeVisible();
      const geometry = await row.boundingBox();
      if (!geometry) throw new Error('Saved row is not rendered');
      rowHeights.push(geometry.height);
      await page.screenshot({ path: test.info().outputPath(`${section}-saved.png`) });
    }
    expect(Math.abs(rowHeights[0] - rowHeights[1])).toBeLessThan(2);
    expect(errors).toEqual([]);
  });
}

test('Cinema title search is explicit, announces its scope and cut, and restores keyboard focus', async ({
  page,
  authenticate,
  mockApi,
}) => {
  const reads: URL[] = [];
  await authenticate();
  await mockApi(routes(reads));
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/en/dashboard/media?tab=cinema');
  const input = page.getByRole('searchbox', { name: 'Search for a film' });
  await input.fill('Moon');
  expect(reads.filter(url => url.pathname.endsWith('/search'))).toHaveLength(0);
  await input.press('Enter');
  await expect(page.getByRole('button', { name: 'Moon', exact: true })).toBeVisible();
  await expect(page.getByText('1 of 40 matches shown.', { exact: false })).toBeVisible();
  await expect(page.getByRole('button', { name: TITLE, exact: true })).toHaveCount(0);
  await expect(page.locator('[data-focus-key="filters:button"]:visible')).toHaveCount(0);
  await page.getByRole('button', { name: 'Close search results' }).click();
  // No search button any more (Enter asks): the keyboard goes back to « Filters ».
  await expect(page.locator('[data-focus-key="filters:button"]:visible')).toBeFocused();
  await expect(page.getByRole('button', { name: TITLE, exact: true })).toBeVisible();
  expect(reads.filter(url => url.pathname.endsWith('/search'))).toHaveLength(1);
});

test('Cinema retires previous title matches while loading and ignores a closed search response', async ({
  page,
  authenticate,
  mockApi,
}) => {
  const reads: URL[] = [];
  let release: (() => void) | undefined;
  const gate = new Promise<void>(resolve => {
    release = resolve;
  });
  let answered = false;
  await authenticate();
  await mockApi([
    ...routes(reads),
    {
      url: /\/api\/v1\/media\/cinema\/search\?/,
      handler: async (route, signal) => {
        const url = new URL(route.request().url());
        reads.push(url);
        const title = url.searchParams.get('q');
        if (title === 'Sun' && !(await waitForMockGate(gate, signal))) return;
        await route.fulfill({
          json: {
            country: 'FR',
            items: [film({ title: title ?? '', poster_url: poster })],
            total: 1,
            truncated: false,
          },
        });
        if (title === 'Sun') answered = true;
      },
    },
  ]);
  await page.goto('/en/dashboard/media?tab=cinema');
  const input = page.getByRole('searchbox', { name: 'Search for a film' });
  await input.fill('Moon');
  await input.press('Enter');
  await expect(page.getByRole('button', { name: 'Moon', exact: true })).toBeVisible();
  await input.fill('Sun');
  await input.press('Enter');
  await expect.poll(() => reads.filter(url => url.pathname.endsWith('/search')).length).toBe(2);
  await expect(page.getByRole('button', { name: 'Moon', exact: true })).toHaveCount(0);
  await page.getByRole('button', { name: 'Close search results' }).click();
  // No search button any more (Enter asks): the keyboard goes back to « Filters ».
  await expect(page.locator('[data-focus-key="filters:button"]:visible')).toBeFocused();
  if (!release) throw new Error('Pending search gate missing');
  release();
  await expect.poll(() => answered).toBe(true);
  await expect(page.getByRole('button', { name: TITLE, exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Sun', exact: true })).toHaveCount(0);
});

for (const lng of ['en', 'fr'] as const) {
  for (const empty of [false, true]) {
    test(`Stream saved counts and format reset: ${lng}, empty match ${empty}`, async ({
      page,
      authenticate,
      mockApi,
    }) => {
      const french = lng === 'fr';
      const saved: WorkSnapshot[] = [
        { ...streamWork('movie'), title: 'Saved film' },
        {
          ...streamWork(empty ? 'movie' : 'tv'),
          ref: { kind: empty ? 'movie' : 'tv', tmdb_id: 43 },
          title: 'Another saved title',
        },
      ];
      await authenticate({ language: lng });
      await mockApi([
        ...routes([]),
        { url: '**/api/v1/media/preferences', json: preferences({ stream_kind: 'movie' }) },
        {
          url: /\/api\/v1\/media\/watchlist\/works\/ids/,
          json: { refs: saved.map(work => work.ref), total: saved.length, maximum: 200 },
        },
        {
          url: /\/api\/v1\/media\/watchlist\/works\?/,
          handler: route => {
            const kind = new URL(route.request().url()).searchParams.get('kind');
            const items = saved.filter(work => !kind || work.ref.kind === kind);
            return route.fulfill({ json: { items, total: items.length, offset: 0, limit: 24 } });
          },
        },
      ]);
      await page.setViewportSize({ width: 390, height: 844 });
      await page.goto(`/${lng}/dashboard/media?tab=stream&view=watchlist`);
      const panel = page.getByRole('tabpanel', { name: 'Stream', exact: true });
      const list = panel.getByRole('region', {
        name: french ? 'Ma liste' : 'My list',
        exact: true,
      });
      const matches = empty ? 2 : 1;
      const summary = french
        ? `${matches} titre${empty ? 's' : ''} enregistré${empty ? 's' : ''} correspond${empty ? 'ent' : ''} à ce format`
        : `${matches} saved title${empty ? 's match' : ' matches'} this format`;
      await expect(list.getByText(summary, { exact: true })).toBeVisible();
      await expect(list.getByRole('article')).toHaveCount(matches);
      await panel.locator('[data-focus-key="filters:button"]').click();
      await panel.getByRole('combobox', { name: 'Format', exact: true }).selectOption('tv');
      if (empty) {
        await expect(
          list.getByText(
            french
              ? 'Aucun titre enregistré ne correspond à ce format.'
              : 'No saved title matches this format.',
            { exact: true }
          )
        ).toBeVisible();
        await expect(list.getByRole('article')).toHaveCount(0);
        const reset = list.getByRole('button', {
          name: french ? 'Tout afficher' : 'Show everything',
          exact: true,
        });
        await reset.focus();
        await reset.press('Enter');
        await expect(panel.locator('[data-focus-key="filters:button"]')).toBeFocused();
      } else {
        await expect(list.getByRole('article')).toHaveCount(1);
        await expect(
          list.getByRole('button', { name: 'Another saved title', exact: true })
        ).toBeVisible();
        await panel.getByRole('combobox', { name: 'Format', exact: true }).selectOption('all');
      }
      await expect(
        list.getByText(
          french ? '2 titres dans ta liste (200 au plus)' : '2 titles in your list (200 at most)',
          { exact: true }
        )
      ).toBeVisible();
      await expect(list.getByRole('article')).toHaveCount(2);
      await expect(panel.getByRole('combobox', { name: 'Format', exact: true })).toHaveValue('all');
    });
  }
}

/**
 * One platform chosen under « All » is that platform's own catalogue (owner, 2026-12-02:
 * « All should show the whole catalogue »): a page of the source's listing, read by a job the
 * first time, counted on the source's positions, saying what it left out, turned in place and
 * checked again as itself — never the selection it used to be mistaken for.
 */
import AxeBuilder from '@axe-core/playwright';
import { test, expect, idleNotificationStream, type MockRoute } from '../fixtures';
import { appConfig } from '../fixtures/app-config';
import { minimizeCompanion } from '../fixtures/companion';
import { platformRoutes } from '../fixtures/media-platforms';
import { mediaProofImage } from '../fixtures/media-proof-image';
import { keepShot } from '../fixtures/evidence';
import { preferences } from '../../src/components/media/__tests__/fixtures';
import { streamRead, streamWork } from '../../src/components/media/__tests__/stream-fixtures';
import type { StreamRead } from '../../src/types/media-stream';
import { prepareTheme } from './overflow-report';

const WINDOW = 'c'.repeat(64);
const LISTED = 335;
const ARTE = 234;

/** The works a window of the listing holds: its positions, less what it set aside. */
function shelf(offset: number, cards: number) {
  return Array.from({ length: cards }, (_, index) => {
    const position = offset + index;
    const kind = position % 2 ? 'tv' : 'movie';
    return streamWork(kind, {
      title: `Catalogue ${position + 1}`,
      ref: { kind, tmdb_id: 1000 + position },
      poster_url: `/api/v1/media/images/stream-proof?poster=${position % 6}`,
      platforms: [{ platform: 'arte', provider_ids: [ARTE], monetizations: ['free'] }],
      provider_logos: [{ provider_id: ARTE, logo_url: '/api/v1/media/images/platform-arte' }],
    });
  });
}

function catalogue(offset: number, limit: number): StreamRead {
  const read = streamRead({ platform_window: WINDOW });
  // The first page set two listed works aside; the others show every position.
  const aside = offset === 0 ? 2 : 0;
  const works = shelf(offset, Math.min(limit, LISTED - offset) - aside);
  if (read.page) {
    read.page.generation = 'platform';
    read.page.catalogue_exhaustive = true;
    read.page.items = works.map(work => ({ work, platforms: work.platforms }));
    read.page.offset = offset;
    read.page.limit = limit;
    read.page.total = LISTED;
    read.page.set_aside = aside;
  }
  return read;
}

interface Seen {
  reads: URLSearchParams[];
  refreshes: unknown[];
}

function routes(seen: Seen): MockRoute[] {
  const selection = streamRead();
  let platformReads = 0;
  return [
    idleNotificationStream,
    {
      url: '**/api/v1/config',
      json: {
        ...appConfig,
        features: { ...appConfig.features, media_enabled: true, media_ai_enabled: false },
        capabilities: { media: { enabled: true, family: 'media' } },
      },
    },
    { url: '**/api/v1/media/preferences', json: preferences() },
    { url: '**/api/v1/media/stream/genres', json: { movie: [], tv: [] } },
    {
      url: /\/api\/v1\/media\/stream\?/,
      handler: route => {
        const asked = new URL(route.request().url()).searchParams;
        seen.reads.push(asked);
        if (!asked.get('platform')) return route.fulfill({ json: selection });
        platformReads += 1;
        // The first reading of a page is a job's: the request says so and the page waits.
        if (platformReads === 1)
          return route.fulfill({
            json: streamRead({
              status: 'preparing',
              page: null,
              retry_after_seconds: 1,
              platform_window: WINDOW,
            }),
          });
        return route.fulfill({
          json: catalogue(Number(asked.get('offset') ?? 0), Number(asked.get('limit') ?? 40)),
        });
      },
    },
    {
      url: '**/api/v1/media/stream/refresh',
      handler: route => {
        seen.refreshes.push(route.request().postDataJSON());
        return route.fulfill({
          json: {
            state: { status: 'queued', attempt: 'a', epoch: 'e', reason: null, updated: 0 },
            reason: null,
            server_now: '2026-12-01T10:00:00Z',
          },
        });
      },
    },
    {
      url: /\/api\/v1\/media\/watchlist\/works\/ids(\?.*)?$/,
      json: { refs: [], total: 0, maximum: 200 },
    },
    {
      url: /\/api\/v1\/media\/images\/stream-proof(?:\?.*)?$/,
      handler: route =>
        route.fulfill({
          ...mediaProofImage(
            Number(new URL(route.request().url()).searchParams.get('poster') ?? 0),
            true
          ),
          headers: { 'Cross-Origin-Resource-Policy': 'cross-origin' },
        }),
    },
    ...platformRoutes(() => []),
  ];
}

for (const [width, theme] of [
  [1280, 'light'],
  [390, 'dark'],
] as const) {
  test(`a chosen platform shows its own catalogue at ${width}px in ${theme}`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const seen: Seen = { reads: [], refreshes: [] };
    await page.setViewportSize({ width, height: 900 });
    await prepareTheme(page, theme);
    await authenticate({ language: 'en', theme });
    await mockApi(routes(seen));
    await page.goto('/en/dashboard/media?tab=stream');
    await minimizeCompanion(page);
    await expect(page.getByRole('button', { name: 'Film Forty Two', exact: true })).toBeVisible();
    // Without a platform, « All » is a selection and says so.
    await expect(page.getByText(/A selection, not the full catalogue\./)).toBeVisible();

    await page.getByRole('button', { name: /^Filters/ }).click();
    await page.getByLabel('Platform', { exact: true }).click();
    await page.getByRole('option', { name: 'Arte', exact: true }).click();

    // The page is being read: said as such, and nothing passes for an empty catalogue.
    await expect(page.getByText('Reading this page of the catalogue…')).toBeVisible();
    await expect(page.getByText(/No title matches these choices/)).toHaveCount(0);

    // Then it is the platform's catalogue: its note, the source's total, what was left out.
    const first = page.getByRole('button', { name: 'Catalogue 1', exact: true });
    await expect(first).toBeVisible();
    await expect(
      page.getByText(/This platform's catalogue as TMDB lists it for your country/)
    ).toBeVisible();
    await expect(page.getByText(/A selection, not the full catalogue\./)).toHaveCount(0);
    await expect(page.getByText(`1–40 of ${LISTED}`)).toBeVisible();
    await expect(
      page.getByText(
        '2 titles listed on this page are left out: their offers no longer confirm this platform.'
      )
    ).toBeVisible();
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)
    ).toBe(true);
    await keepShot(page, `stream-platform-catalogue-${theme}-${width}.png`);

    // The next page starts where this one ends in the source's listing.
    const next = page.getByRole('button', { name: 'Next', exact: true });
    await next.scrollIntoViewIfNeeded();
    await keepShot(page, `stream-platform-catalogue-pager-${theme}-${width}.png`);
    await next.click();
    await expect(page.getByText(`41–80 of ${LISTED}`)).toBeVisible();
    await expect(page.getByRole('button', { name: 'Catalogue 41', exact: true })).toBeVisible();
    const turned = seen.reads.at(-1);
    expect(turned?.get('platform')).toBe('arte');
    expect(turned?.get('offset')).toBe('40');
    expect(turned?.get('generation')).toBe('platform');

    // « Check again » reads THIS page again: its window is named, and the reader stays on it.
    await page.getByRole('button', { name: 'Check again', exact: true }).click();
    await expect.poll(() => seen.refreshes.length).toBe(1);
    expect(seen.refreshes[0]).toEqual({ country: 'FR', window: WINDOW });
    await expect(page.getByText(`41–80 of ${LISTED}`)).toBeVisible();
    expect(seen.reads.at(-1)?.get('offset')).toBe('40');
    expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
  });
}

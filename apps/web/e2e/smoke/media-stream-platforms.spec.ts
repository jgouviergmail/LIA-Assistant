/**
 * Stream's platforms as a person meets them (owner, 2026-12-01): each one named with its
 * mark, a list mixed or grouped by platform, « My list » saying where a kept work can be
 * watched, and four list filters that keep the width of what they hold.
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
import type { StreamPlatform, WorkRef } from '../../src/types/media-stream';
import { prepareTheme } from './overflow-report';

const PROVIDERS: Record<string, number> = { netflix: 8, arte: 234, disney: 337 };
/** Six works: two on Netflix, two on Arte, one on Disney+ AND Netflix, one on no followed brand. */
const SHELF: readonly (readonly StreamPlatform[])[] = [
  ['netflix'],
  ['arte'],
  ['disney', 'netflix'],
  [],
  ['arte'],
  ['netflix'],
];
const works = SHELF.map((brands, index) => {
  const kind = index % 2 ? 'tv' : 'movie';
  return streamWork(kind, {
    title: `Story ${index + 1}`,
    ref: { kind, tmdb_id: 100 + index },
    poster_url: `/api/v1/media/images/stream-proof?poster=${index}`,
    platforms: brands.map(platform => ({
      platform,
      provider_ids: [PROVIDERS[platform]],
      monetizations: ['flatrate'],
    })),
    provider_logos: brands.map(platform => ({
      provider_id: PROVIDERS[platform],
      logo_url: `/api/v1/media/images/platform-${platform}`,
    })),
  });
});
/** Kept: one on Netflix, one on no followed platform, one whose offers could not be read. */
const KEPT: readonly { ref: WorkRef; platform?: StreamPlatform | null }[] = [
  { ref: works[0].ref, platform: 'netflix' },
  { ref: works[3].ref, platform: null },
  { ref: works[4].ref },
];

function routes(): MockRoute[] {
  const refs = KEPT.map(item => item.ref);
  const page = streamRead();
  if (page.page) {
    page.page.items = works.map(work => ({ work, platforms: work.platforms }));
    page.page.total = works.length;
    page.page.limit = 20;
  }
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
    { url: /\/api\/v1\/media\/stream\?/, json: page },
    {
      url: /\/api\/v1\/media\/watchlist\/works\/ids(\?.*)?$/,
      handler: route =>
        route.fulfill({
          json:
            new URL(route.request().url()).searchParams.get('scope') === 'cinema'
              ? { refs: [], total: 0, maximum: 200 }
              : { refs, total: refs.length, maximum: 200 },
        }),
    },
    {
      url: /\/api\/v1\/media\/watchlist\/works\?/,
      json: {
        items: KEPT.map(({ ref }) => ({
          ...works.find(work => work.ref.tmdb_id === ref.tmdb_id),
          added_at: '2026-12-01T10:00:00Z',
        })),
        total: KEPT.length,
        offset: 0,
        limit: 24,
      },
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
    ...platformRoutes(() => KEPT),
  ];
}

for (const [width, theme] of [
  [1280, 'light'],
  [390, 'dark'],
] as const) {
  test(`Stream marks, groups and kept offers at ${width}px in ${theme}`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await prepareTheme(page, theme);
    await authenticate({ language: 'en', theme });
    await mockApi(routes());
    await page.goto('/en/dashboard/media?tab=stream');
    await minimizeCompanion(page);
    const first = page.getByRole('button', { name: 'Story 1', exact: true });
    await expect(first).toBeVisible();

    // Every platform a work is on is drawn with its mark, loaded through the image proxy.
    const marks = page.getByRole('list', { name: 'Available on' });
    await expect(marks.first().locator('img')).toHaveJSProperty('complete', true);
    expect(
      await marks
        .first()
        .locator('img')
        .evaluate(image => (image as HTMLImageElement).naturalWidth)
    ).toBeGreaterThan(0);
    // A clickable title changes colour under the pointer and is never underlined.
    expect(
      await page
        .locator('main a, main button')
        .evaluateAll(
          nodes => nodes.filter(node => getComputedStyle(node).textDecorationLine !== 'none').length
        )
    ).toBe(0);

    // « My genres » (here, where to choose them) stands on the page itself, before the
    // filters are opened (owner, 2026-12-02).
    await expect(page.getByRole('region', { name: 'Filters' })).toHaveCount(0);
    await expect(page.getByRole('link', { name: 'Choose my genres' })).toBeInViewport({
      ratio: 1,
    });
    await keepShot(page, `stream-my-genres-${theme}-${width}.png`);

    // The filters: four lists, the platform's choices carrying their marks.
    await page.getByRole('button', { name: /^Filters/ }).click();
    const fields = ['Format', 'Platform', 'Country', 'Origin'];
    const boxes = await Promise.all(
      fields.map(async label => {
        const box = await page.getByLabel(label, { exact: true }).boundingBox();
        return box!;
      })
    );
    if (width >= 1280) {
      // Kept to what they hold on a desktop, never stretched across it.
      for (const box of boxes) expect(box.width).toBeLessThanOrEqual(288);
      // Platform under Format, Origin under Country.
      expect(Math.abs(boxes[1].x - boxes[0].x)).toBeLessThan(2);
      expect(boxes[1].y).toBeGreaterThan(boxes[0].y);
      expect(Math.abs(boxes[3].x - boxes[2].x)).toBeLessThan(2);
      expect(boxes[3].y).toBeGreaterThan(boxes[2].y);
      expect(boxes[2].x).toBeGreaterThan(boxes[0].x);
    }
    await page.getByLabel('Platform', { exact: true }).click();
    const arte = page.getByRole('option', { name: 'Arte', exact: true });
    await expect(arte.locator('img')).toHaveJSProperty('complete', true);
    await keepShot(page, `stream-filters-${theme}-${width}.png`);
    await page.keyboard.press('Escape');
    await page.getByRole('button', { name: /^Filters/ }).click();

    // The catalogue is one list: a page grouped by platform passed for a platform's own
    // offers, so it has no such layout. It says what the selection holds, each work says
    // when it was released, and a page is as long as its reader wants.
    await expect(page.getByRole('group', { name: 'List layout' })).toHaveCount(0);
    await expect(page.locator('main h3[id^="stream-group-"]')).toHaveCount(0);
    await expect(
      page.getByText(/The recent and the best-rated titles of each platform together/)
    ).toBeVisible();
    await expect(page.getByText(/^Out on .*2026$/).first()).toBeVisible();
    const size = page.getByLabel('Titles per page');
    await expect(size).toHaveValue('40');
    await size.selectOption('100');
    await expect(size).toHaveValue('100');
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)
    ).toBe(true);
    await keepShot(page, `stream-catalogue-${theme}-${width}.png`, { fullPage: true });

    // « My list » says where each kept work can be watched. It is read whole, so there a
    // layout by platform shows every kept work of each platform: it keeps that choice.
    await page.getByRole('button', { name: 'My list', exact: true }).click();
    const list = page.getByRole('region', { name: 'My list', exact: true });
    const layout = page.getByRole('group', { name: 'List layout' });
    await expect(list.locator('h3[id^="stream-group-"]')).toHaveCount(0);
    await expect(list.getByRole('list', { name: 'Available on' })).toHaveCount(1);
    await expect(list.getByText('On no followed platform', { exact: true })).toBeVisible();
    await expect(list.getByText('Offers not verified', { exact: true })).toBeVisible();
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)
    ).toBe(true);
    expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
    await keepShot(page, `stream-my-list-${theme}-${width}.png`, { fullPage: true });
    await layout.getByText('By platform', { exact: true }).click();
    await expect(list.locator('h3[id^="stream-group-"]')).toHaveText([
      /^Netflix\s*1$/,
      /^On no followed platform\s*1$/,
      /^Offers not verified\s*1$/,
    ]);
    // The layout is the device's: it is found again after a reload.
    await page.reload();
    await page.getByRole('button', { name: 'My list', exact: true }).click();
    await expect(page.locator('main h3[id^="stream-group-"]').first()).toBeVisible();
  });
}

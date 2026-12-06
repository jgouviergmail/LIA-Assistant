/** Stream's actual browser journeys under the shared hermetic API/network boundary. */
import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';
import { test, expect, idleNotificationStream, type MockRoute } from '../fixtures';
import { appConfig } from '../fixtures/app-config';
import { mediaProofImage } from '../fixtures/media-proof-image';
import { platformRoutes } from '../fixtures/media-platforms';
import { minimizeCompanion } from '../fixtures/companion';
import {
  cinemaPage,
  film,
  preferences,
  watchlist,
  watchlistItem,
} from '../../src/components/media/__tests__/fixtures';
import {
  streamDetail,
  streamRead,
  streamWork,
} from '../../src/components/media/__tests__/stream-fixtures';
import type { StreamSearch, WorkRef } from '../../src/types/media-stream';
import { FONT_SIZE_MAX_PX } from '../../src/constants/fonts';
import type { MediaAIReceipt, MediaAIResults, MediaOperation } from '../../src/types/media-ai';

const browserErrors = new WeakMap<Page, string[]>();
test.beforeEach(async ({ page, mockApi }) => {
  const errors: string[] = [];
  browserErrors.set(page, errors);
  page.on('pageerror', error => errors.push(error.message));
  page.on('response', response => {
    if (response.status() >= 500) errors.push(`${response.status()} ${response.url()}`);
  });
  page.on('console', message => {
    if (message.type() === 'error') errors.push(`${message.text()} ${message.location().url}`);
  });
  await mockApi([idleNotificationStream]);
});
test.afterEach(async ({ page }) => {
  expect(browserErrors.get(page)).toEqual([]);
});

const TITLE = 'The extraordinary voyage through distant cities and forgotten stories';

test('Tonight opens each typed Stream pick in its country and restores its paid receipt', async ({
  page,
  authenticate,
  mockApi,
}) => {
  const seen: URL[] = [];
  let saved: MediaAIReceipt<'tonight'> | null = null;
  let posts = 0;
  let enabled = true;
  const [pickedMovie, pickedSeries] = [streamWork(), streamWork('tv')];
  for (const work of [pickedMovie, pickedSeries]) {
    if (work.availability) work.availability.country = 'IT';
  }
  const answer: MediaAIResults['tonight'] = {
    usage: {
      tokens_in: 100,
      tokens_out: 20,
      tokens_cache: 0,
      cost_eur: 0.001,
      model_name: 'fixture',
    },
    held: false,
    answer: {
      country: 'IT',
      zone: 'Europe/Rome',
      day: null,
      guide_state: 'unavailable',
      pool: null,
      broadcasts: [],
      cinema_state: 'unavailable',
      film: null,
      stream: {
        state: 'used',
        complete: false,
        fresh_until: '2026-12-01T13:00:00Z',
        picks: [
          { work: pickedMovie, source: 'kept', reason: 'One exact film.' },
          { work: pickedSeries, source: 'selection', reason: 'One exact series.' },
        ],
      },
    },
  };
  await page.clock.install({ time: new Date('2026-12-01T10:00:00Z') });
  await page.setViewportSize({ width: 390, height: 844 });
  await authenticate();
  await mockApi([
    ...routes([], seen),
    aiMetadata,
    { url: '**/api/v1/config', handler: route => route.fulfill({ json: aiConfig(enabled) }) },
    {
      url: '**/api/v1/media/ai/tonight',
      handler: route => {
        posts += 1;
        saved = aiReceipt(route.request().postDataJSON().request_id, 'tonight', answer);
        return route.fulfill({ json: { ...saved, replayed: false } });
      },
    },
    {
      url: /\/api\/v1\/media\/ai\/requests\/[^/]+$/,
      handler: route => route.fulfill({ json: saved }),
    },
  ]);
  await page.goto('/en/dashboard/media?tab=stream');
  await page.getByRole('button', { name: 'Ask in your own words' }).click();
  await page.getByRole('button', { name: 'Suggest my evening', exact: true }).click();
  const card = page.getByRole('region', { name: 'Tonight for me' });
  await expect(card.getByText('One exact series.')).toBeVisible();
  await expect(card.getByText('Original cost · this reading is free')).toHaveCount(0);
  await card.getByRole('button', { name: /Series Forty Two/ }).click();
  await expect(page.getByRole('dialog')).toBeVisible();
  expect(
    seen.some(
      url =>
        url.pathname.endsWith('/stream/works/tv/42') && url.searchParams.get('country') === 'IT'
    )
  ).toBe(true);
  await page.keyboard.press('Escape');
  await card.getByRole('button', { name: /Film Forty Two/ }).click();
  await expect(page.getByRole('dialog')).toBeVisible();
  expect(
    seen.some(
      url =>
        url.pathname.endsWith('/stream/works/movie/42') && url.searchParams.get('country') === 'IT'
    )
  ).toBe(true);
  await page.keyboard.press('Escape');
  expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= document.documentElement.clientWidth
    )
  ).toBe(true);
  await page.screenshot({
    path: test.info().outputPath('stream-tonight-phone.png'),
    fullPage: false,
  });
  enabled = false;
  await page.reload();
  await expect(card.getByText('One exact series.')).toBeVisible();
  await expect(card.getByText('Original cost · this reading is free')).toBeVisible();
  expect(posts).toBe(1);
});

function aiReceipt<K extends MediaOperation>(
  id: string,
  operation: K,
  result: MediaAIResults[K] | null,
  state: MediaAIReceipt<K>['state'] = 'succeeded'
): MediaAIReceipt<K> {
  return {
    request_id: id,
    operation,
    state,
    deadline: '2026-12-01T10:00:00Z',
    result,
    result_available: result !== null,
    original_usage: result?.usage ?? null,
    cost_known: state === 'succeeded',
    replayed: true,
    response_origin: result ? 'generated' : null,
    error_code: null,
  };
}
const aiMetadata: MockRoute = {
  url: '**/api/v1/media/ai/metadata',
  json: {
    timeout_seconds: { tonight: 180, search: 180, why: 240, translate: 600 },
    poll_budget_seconds: 60,
  },
};
function aiConfig(enabled = true): object {
  return {
    ...appConfig,
    features: { ...appConfig.features, media_enabled: true, media_ai_enabled: enabled },
    capabilities: {
      media: { enabled: true, family: 'media' },
      media_ai: { enabled, family: 'media' },
    },
  };
}
function routes(saved: WorkRef[], seen: URL[]): MockRoute[] {
  const savedFor = (url: string): WorkRef[] =>
    new URL(url).searchParams.get('scope') === 'cinema' ? [] : saved;
  return [
    {
      url: '**/api/v1/config',
      json: {
        ...appConfig,
        features: { ...appConfig.features, media_enabled: true, media_ai_enabled: false },
        capabilities: { media: { enabled: true, family: 'media' } },
      },
    },
    { url: '**/api/v1/media/preferences', json: preferences() },
    ...platformRoutes(() => saved.map(ref => ({ ref, platform: 'netflix' as const }))),
    {
      url: '**/api/v1/media/stream/genres',
      json: { movie: [{ id: 18, name: 'Drama films' }], tv: [{ id: 18, name: 'Drama series' }] },
    },
    {
      url: /\/api\/v1\/media\/watchlist\/works\/ids(\?.*)?$/,
      handler: route => {
        const refs = savedFor(route.request().url());
        return route.fulfill({ json: { refs, total: refs.length, maximum: 200 } });
      },
    },
    {
      url: /\/api\/v1\/media\/watchlist\/works\?/,
      handler: route => {
        const refs = savedFor(route.request().url());
        return route.fulfill({
          json: {
            items: refs.map(ref => ({
              ...streamWork(ref.kind),
              ref,
              added_at: '2026-12-01T10:00:00Z',
            })),
            total: refs.length,
            offset: 0,
            limit: 24,
          },
        });
      },
    },
    {
      url: /\/api\/v1\/media\/watchlist\/works\/(movie|tv)\/\d+$/,
      handler: route => {
        const parts = new URL(route.request().url()).pathname.split('/');
        const ref: WorkRef = {
          kind: parts.at(-2) === 'tv' ? 'tv' : 'movie',
          tmdb_id: Number(parts.at(-1)),
        };
        if (route.request().method() === 'PUT') saved.push(ref);
        else {
          const index = saved.findIndex(
            item => item.kind === ref.kind && item.tmdb_id === ref.tmdb_id
          );
          if (index >= 0) saved.splice(index, 1);
        }
        return route.fulfill({
          json: { ...streamWork(ref.kind), added_at: '2026-12-01T10:00:00Z' },
        });
      },
    },
    {
      url: /\/api\/v1\/media\/stream\?/,
      handler: route => {
        const url = new URL(route.request().url());
        seen.push(url);
        if (url.searchParams.get('country') === 'CN')
          return route.fulfill({
            json: streamRead({ status: 'unavailable', reason: 'country_unsupported', page: null }),
          });
        const answer = streamRead();
        if (answer.page)
          answer.page.items = Array.from({ length: 12 }, (_, index) => {
            const work = streamWork(index % 2 ? 'tv' : 'movie', {
              title: index === 0 ? TITLE : `Story ${index + 1}`,
              ref: { kind: index % 2 ? 'tv' : 'movie', tmdb_id: 42 + Math.floor(index / 2) },
              poster_url: `/api/v1/media/images/stream-proof?poster=${index}`,
            });
            return { work, platforms: work.platforms };
          });
        if (answer.page) {
          answer.page.total = answer.page.items.length;
          answer.page.limit = 20;
        }
        return route.fulfill({ json: answer });
      },
    },
    {
      url: /\/api\/v1\/media\/stream\/works\/(movie|tv)\/\d+\?/,
      handler: route => {
        const url = new URL(route.request().url());
        seen.push(url);
        const detail = streamDetail(url.pathname.includes('/tv/') ? 'tv' : 'movie');
        detail.work = {
          ...detail.work,
          title: TITLE,
          poster_url: '/api/v1/media/images/stream-proof',
        };
        return route.fulfill({ json: detail });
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
  ];
}

const layouts = [
  { lng: 'en', width: 390, theme: 'light', font: 'inter', zoom: false },
  { lng: 'fr', width: 390, theme: 'dark', font: 'inter', zoom: false },
  { lng: 'fr', width: 390, theme: 'oled', font: 'inter', zoom: false },
  { lng: 'en', width: 1280, theme: 'light', font: 'inter', zoom: false },
  { lng: 'de', width: 320, theme: 'light', font: 'merriweather', zoom: false },
  { lng: 'es', width: 768, theme: 'dark', font: 'inter', zoom: false },
  { lng: 'it', width: 1280, theme: 'light', font: 'fira-code', zoom: false },
  { lng: 'zh', width: 390, theme: 'dark', font: 'inter', zoom: false },
  { lng: 'en', width: 1280, theme: 'light', font: 'inter', zoom: true },
] as const;

for (const layout of layouts) {
  test(`Stream ${layout.lng} ${layout.width} ${layout.theme} zoom=${layout.zoom}`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    test.setTimeout(180_000);
    await minimizeCompanion(page);
    await authenticate({ language: layout.lng, theme: layout.theme, font_family: layout.font });
    await mockApi(routes([], []));
    await page.setViewportSize({ width: layout.width, height: 844 });
    await page.goto(`/${layout.lng}/dashboard/media?tab=stream`);
    await expect(page.getByRole('tab', { name: 'Stream', exact: true })).toHaveAttribute(
      'aria-selected',
      'true'
    );
    const first = page.getByRole('button', { name: TITLE, exact: true });
    await expect(first).toBeVisible();
    if (layout.zoom)
      await page.evaluate(() => {
        document.documentElement.style.zoom = '2';
      });
    // The card's first picture is its poster; the marks of its platforms follow it.
    const poster = page.locator('article').filter({ has: first }).locator('img').first();
    await expect
      .poll(() =>
        poster.evaluate(
          img => img instanceof HTMLImageElement && img.complete && img.naturalWidth > 0
        )
      )
      .toBe(true);
    const box = await first.boundingBox();
    expect(box).not.toBeNull();
    const titleGeometry = await first.evaluate(button => ({
      height: button.getBoundingClientRect().height,
      line: Number.parseFloat(getComputedStyle(button).lineHeight),
    }));
    expect(titleGeometry.height).toBeLessThanOrEqual(
      titleGeometry.line * (layout.zoom ? 6 : 3) + 1
    );
    if (layout.width <= 390) {
      const picture = await poster.boundingBox();
      expect(picture?.width).toBeGreaterThanOrEqual(128);
    }
    if (layout.width === 390) expect(box!.y).toBeLessThan(844);
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= document.documentElement.clientWidth
      )
    ).toBe(true);
    await page.screenshot({ path: test.info().outputPath('stream-first.png'), fullPage: false });
    await first.focus();
    await page.keyboard.press('Enter');
    await expect(page.getByRole('dialog')).toBeVisible();
    await expect(page.getByRole('dialog').getByRole('heading', { name: TITLE })).toBeVisible();
    expect(
      (await new AxeBuilder({ page }).include('[role="dialog"]').analyze()).violations
    ).toEqual([]);
    await page.screenshot({ path: test.info().outputPath('stream-detail.png'), fullPage: false });
    await page.keyboard.press('Escape');
    await expect(first).toBeFocused();
    await page.locator('button[data-focus-key="filters:button"]').click();
    expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= document.documentElement.clientWidth
      )
    ).toBe(true);
    await page.screenshot({ path: test.info().outputPath('stream-filters.png'), fullPage: false });
  });
}

test('Cinema and Stream keep the same film independently across tabs and reload', async ({
  page,
  authenticate,
  mockApi,
}) => {
  const saved: WorkRef[] = [];
  const cinema = [42];
  await authenticate();
  await mockApi([
    ...routes(saved, []),
    { url: '**/api/v1/media/cinema/genres', json: [] },
    {
      url: /\/api\/v1\/media\/cinema(?:\?.*)?$/,
      json: cinemaPage({
        items: [
          film({ tmdb_id: 42, title: TITLE, poster_url: '/api/v1/media/images/stream-proof' }),
        ],
      }),
    },
    {
      url: /\/api\/v1\/media\/watchlist\/works\/ids\?/,
      handler: route => {
        const scope = new URL(route.request().url()).searchParams.get('scope');
        const refs: WorkRef[] =
          scope === 'cinema' ? cinema.map(tmdb_id => ({ kind: 'movie', tmdb_id })) : saved;
        return route.fulfill({ json: { refs, total: refs.length, maximum: 200 } });
      },
    },
    {
      url: /\/api\/v1\/media\/watchlist\?/,
      handler: route =>
        route.fulfill({
          json: watchlist({
            items: cinema.map(tmdb_id =>
              watchlistItem({
                tmdb_id,
                title: TITLE,
                poster_url: '/api/v1/media/images/stream-proof',
              })
            ),
          }),
        }),
    },
    {
      url: /\/api\/v1\/media\/watchlist\/42$/,
      handler: route => {
        expect(route.request().method()).toBe('DELETE');
        cinema.splice(0);
        return route.fulfill({ status: 204, body: '' });
      },
    },
  ]);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/en/dashboard/media?tab=cinema&view=watchlist');
  await expect(page.getByRole('button', { name: TITLE, exact: true })).toBeVisible();
  await expect(page.getByText('Arte, Sat, Nov 28 at 8:55 PM')).toHaveCount(0);
  await page.getByRole('tab', { name: 'Stream', exact: true }).click();
  const streamToggle = page.getByRole('button', { name: `To watch: ${TITLE}`, exact: true });
  await expect(streamToggle).toHaveAttribute('aria-pressed', 'false');
  await streamToggle.focus();
  await page.keyboard.press('Enter');
  await expect.poll(() => saved).toEqual([{ kind: 'movie', tmdb_id: 42 }]);
  await page.getByRole('button', { name: 'My list', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Film Forty Two', exact: true })).toBeVisible();
  await page.getByRole('tab', { name: 'Cinema', exact: true }).click();
  const cinemaToggle = page.getByRole('button', { name: `To watch: ${TITLE}`, exact: true });
  await cinemaToggle.focus();
  await page.keyboard.press('Enter');
  await expect.poll(() => cinema.length).toBe(0);
  await expect(page.getByText('Your list is empty', { exact: true })).toBeVisible();
  await page.getByRole('tab', { name: 'Stream', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Film Forty Two', exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByRole('button', { name: 'Film Forty Two', exact: true })).toBeVisible();
  await page.getByRole('tab', { name: 'Cinema', exact: true }).click();
  await page.getByRole('button', { name: 'My list', exact: true }).click();
  await expect(page.getByText('Your list is empty', { exact: true })).toBeVisible();
  const audit = await new AxeBuilder({ page }).analyze();
  expect(audit.violations).toEqual([]);
});

test('closing a deep Stream detail keeps the list position and selected filters', async ({
  page,
  authenticate,
  mockApi,
}) => {
  const seen: URL[] = [];
  await authenticate();
  await mockApi(routes([], seen));
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/en/dashboard/media?tab=stream');
  await page.getByRole('button', { name: /^Filters/ }).click();
  await page.getByRole('combobox', { name: 'Format', exact: true }).selectOption('tv');
  await expect.poll(() => seen.some(url => url.searchParams.get('kind') === 'tv')).toBe(true);
  const last = page.getByRole('button', { name: 'Story 12', exact: true });
  await last.scrollIntoViewIfNeeded();
  await last.focus();
  const before = await last.boundingBox();
  expect(before).not.toBeNull();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('dialog')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(last).toBeFocused();
  await expect
    .poll(async () => Math.abs((await last.boundingBox())!.y - before!.y))
    .toBeLessThan(2);
  await expect(page.getByRole('combobox', { name: 'Format', exact: true })).toHaveValue('tv');
});

test('Stream keeps typed list membership and reports unsupported coverage', async ({
  page,
  authenticate,
  mockApi,
}) => {
  const saved: WorkRef[] = [];
  const seen: URL[] = [];
  await authenticate();
  await mockApi(routes(saved, seen));
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/en/dashboard/media?tab=stream');
  const title = page.getByRole('button', { name: TITLE, exact: true });
  await title.click();
  await page.getByRole('dialog').getByRole('button', { name: 'To watch', exact: true }).click();
  await expect.poll(() => saved).toEqual([{ kind: 'movie', tmdb_id: 42 }]);
  await page.keyboard.press('Escape');
  await page.getByRole('button', { name: 'Filters', exact: true }).click();
  await page.getByRole('button', { name: 'Drama series', exact: true }).click();
  await expect
    .poll(() =>
      seen
        .filter(url => url.pathname.endsWith('/stream'))
        .at(-1)
        ?.searchParams.getAll('genres')
    )
    .toEqual(['tv:18']);
  await page.getByRole('combobox', { name: 'Country', exact: true }).selectOption('CN');
  await expect(
    page.getByText(
      'No supported streaming coverage for this country. Choose another country in Filters.'
    )
  ).toBeVisible();
  await page.screenshot({ path: test.info().outputPath('stream-unsupported.png') });
});

test('Stream consumes a typed deep link once and preserves its country', async ({
  page,
  authenticate,
  mockApi,
}) => {
  const seen: URL[] = [];
  await authenticate();
  await mockApi(routes([], seen));
  const companion = page
    .waitForResponse(response => response.url().endsWith('/briefing/companion-context'))
    .then(response => response.finished());
  await page.goto('/en/dashboard/media?tab=stream&kind=tv&work=42&country=IT');
  await expect(page.getByRole('dialog')).toBeVisible();
  await expect
    .poll(() =>
      seen.find(url => url.pathname.endsWith('/works/tv/42'))?.searchParams.get('country')
    )
    .toBe('IT');
  expect(new URL(page.url()).searchParams.has('work')).toBe(false);
  await page.keyboard.press('Escape');
  await companion;
  const reloadedCompanion = page
    .waitForResponse(response => response.url().endsWith('/briefing/companion-context'))
    .then(response => response.finished());
  await page.reload();
  await reloadedCompanion;
  await expect(page.getByRole('button', { name: TITLE, exact: true })).toBeVisible();
  await expect(page.getByRole('dialog')).toHaveCount(0);
});

test('Stream keeps film and series memberships distinct and preserves focus on removal', async ({
  page,
  authenticate,
  mockApi,
}) => {
  const saved: WorkRef[] = [{ kind: 'tv', tmdb_id: 42 }];
  await authenticate();
  await mockApi(routes(saved, []));
  await page.goto('/en/dashboard/media?tab=stream');
  const streamPanel = page.getByRole('tabpanel');
  const movieToggle = streamPanel
    .locator('article')
    .filter({ has: page.getByRole('button', { name: TITLE, exact: true }) })
    .getByRole('button', { name: /To watch/ });
  await movieToggle.click();
  await expect.poll(() => saved.length).toBe(2);
  await expect(movieToggle).toHaveAttribute('aria-pressed', 'true');
  await movieToggle.focus();
  await page.keyboard.press('Enter');
  await expect.poll(() => saved).toEqual([{ kind: 'tv', tmdb_id: 42 }]);
  await expect(movieToggle).toHaveAttribute('aria-pressed', 'false');
  await expect(movieToggle).toBeFocused();
  const seriesToggle = page
    .getByRole('tabpanel')
    .locator('article')
    .filter({ has: page.getByRole('button', { name: 'Story 2', exact: true }) })
    .getByRole('button', { name: /To watch/ });
  await expect(seriesToggle).toHaveAttribute('aria-pressed', 'true');
  await page.getByRole('button', { name: 'My list', exact: true }).click();
  const list = page.getByRole('region', { name: 'My list', exact: true });
  await list.getByRole('button', { name: /To watch/ }).click();
  await expect.poll(() => saved).toEqual([]);
  await expect.poll(() => list.evaluate(node => node.contains(document.activeElement))).toBe(true);
});

test('Stream fits the largest account text setting on a narrow phone', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'de', font_size: FONT_SIZE_MAX_PX, font_family: 'merriweather' });
  await mockApi(routes([], []));
  await page.setViewportSize({ width: 320, height: 844 });
  await page.goto('/de/dashboard/media?tab=stream');
  await expect(page.getByRole('button', { name: TITLE, exact: true })).toBeVisible();
  await page.locator('button[data-focus-key="filters:button"]').click();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= document.documentElement.clientWidth
    )
  ).toBe(true);
  expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
  await page.screenshot({ path: test.info().outputPath('stream-largest-text.png') });
  const title = page.getByRole('button', { name: TITLE, exact: true });
  await title.click();
  const dialog = page.getByRole('dialog');
  const heading = dialog.getByRole('heading', { name: TITLE, exact: true });
  await expect(heading).toBeVisible();
  // At the largest text size the title needs the whole row, rather than a narrow
  // column that splits its words beside the poster.
  const pictureBox = await dialog.locator('img').first().boundingBox();
  const headingBox = await heading.boundingBox();
  expect(pictureBox).not.toBeNull();
  expect(headingBox!.y).toBeGreaterThanOrEqual(pictureBox!.y + pictureBox!.height);
  expect(await dialog.evaluate(node => node.scrollWidth <= node.clientWidth)).toBe(true);
  expect((await new AxeBuilder({ page }).include('[role="dialog"]').analyze()).violations).toEqual(
    []
  );
  await page.screenshot({ path: test.info().outputPath('stream-detail-largest-text.png') });
  await page.keyboard.press('Escape');
  await expect(title).toBeFocused();
});

test('a title lookup starts only on submit and dates an expired offer', async ({
  page,
  authenticate,
  mockApi,
}) => {
  const searches: URL[] = [];
  const work = streamWork('tv', { title: 'The searched series' });
  if (!work.availability) throw new Error('Offer fixture required');
  work.availability.expires_at = '2026-12-01T10:00:00Z';
  const answer: StreamSearch = {
    state: { status: 'succeeded', attempt: 'one', epoch: 'one', reason: null, updated: 1 },
    reason: null,
    server_now: '2026-12-01T10:00:00Z',
    retry_after_seconds: null,
    poll_max_seconds: 60,
    result: {
      works: [work],
      provider_totals: { tv: 1 },
      examined: 1,
      rejected: 0,
      truncated: false,
      offer_failures: [],
      failed_sources: [],
    },
  };
  await authenticate();
  await mockApi([
    ...routes([], []),
    {
      url: /\/api\/v1\/media\/stream\/search\?/,
      handler: route => {
        searches.push(new URL(route.request().url()));
        return route.fulfill({ json: answer });
      },
    },
  ]);
  await page.goto('/en/dashboard/media?tab=stream');
  await page.getByRole('searchbox').fill('The searched series');
  expect(searches).toHaveLength(0);
  // No button asks the read: Enter does (owner, 2026-12-05).
  await expect(page.getByRole('button', { name: 'Search', exact: true })).toHaveCount(0);
  await page.getByRole('searchbox').press('Enter');
  await expect(
    page.getByRole('button', { name: 'The searched series', exact: true })
  ).toBeVisible();
  const section = page.getByRole('region', { name: 'Search by title', exact: true });
  await expect(section.getByText('Offers to recheck')).toBeVisible();
  expect(searches).toHaveLength(1);
  expect(searches[0].searchParams.get('request_id')).toMatch(/^[a-f0-9-]{36}$/);
  await page.screenshot({ path: test.info().outputPath('stream-search-dated.png') });
  await page.getByRole('button', { name: 'Close search results' }).click();
  // The keyboard goes back to « Filters », never to the field where typing would begin.
  await expect(page.locator('[data-focus-key="filters:button"]:visible')).toBeFocused();
  await page.getByRole('button', { name: 'Clear the search' }).focus();
  await page.keyboard.press('Shift+Tab');
  await expect(page.getByRole('searchbox', { name: 'Search by title' })).toBeFocused();
});

test('Stream AI receipt survives close, reload and a disabled producer without a second POST', async ({
  page,
  authenticate,
  mockApi,
}) => {
  const posts: string[] = [];
  let enabled = true;
  let complete = false;
  const answer: MediaAIResults['why'] = {
    answer: { brief: 'A measured reason for this exact series.' },
    held: false,
    usage: {
      tokens_in: 100,
      tokens_out: 20,
      tokens_cache: 0,
      cost_eur: 0.001,
      model_name: 'fixture',
    },
  };
  await authenticate();
  await mockApi([
    ...routes([], []),
    aiMetadata,
    { url: '**/api/v1/config', handler: route => route.fulfill({ json: aiConfig(enabled) }) },
    {
      url: '**/api/v1/media/ai/why',
      handler: route => {
        const body = route.request().postDataJSON();
        expect(body.work).toEqual({ kind: 'tv', tmdb_id: 42 });
        posts.push(body.request_id);
        return route.fulfill({ json: aiReceipt(body.request_id, 'why', null, 'admitted') });
      },
    },
    {
      url: /\/api\/v1\/media\/ai\/requests\/[^/]+$/,
      handler: route => {
        const id = new URL(route.request().url()).pathname.split('/').pop()!;
        return route.fulfill({
          json: aiReceipt(id, 'why', complete ? answer : null, complete ? 'succeeded' : 'admitted'),
        });
      },
    },
  ]);
  await page.goto('/en/dashboard/media?tab=stream&kind=tv&work=42');
  await page.getByRole('button', { name: 'Why watch it?', exact: true }).click();
  await expect.poll(() => posts.length).toBe(1);
  await page.keyboard.press('Escape');
  complete = true;
  await page.goto('/en/dashboard/media?tab=stream&kind=tv&work=42');
  await expect(page.getByText(answer.answer.brief)).toBeVisible();
  await expect(page.getByText('Original cost · this reading is free')).toBeVisible();
  enabled = false;
  await page.goto('/en/dashboard/media?tab=stream&kind=tv&work=42');
  await expect(page.getByText(answer.answer.brief)).toBeVisible();
  expect(posts).toHaveLength(1);
  await expect(page.getByRole('button', { name: 'Why watch it?' })).toHaveCount(0);
});

test('Stream AI unknown outcome is explicit and only another gesture may send a new identity', async ({
  page,
  authenticate,
  mockApi,
}) => {
  const posts: string[] = [];
  await authenticate();
  await mockApi([
    ...routes([], []),
    aiMetadata,
    { url: '**/api/v1/config', json: aiConfig() },
    {
      url: '**/api/v1/media/ai/why',
      handler: route => {
        const id: string = route.request().postDataJSON().request_id;
        posts.push(id);
        return route.fulfill({ json: aiReceipt(id, 'why', null, 'unknown') });
      },
    },
    {
      url: /\/api\/v1\/media\/ai\/requests\/[^/]+$/,
      handler: route =>
        route.fulfill({
          json: aiReceipt(
            new URL(route.request().url()).pathname.split('/').pop()!,
            'why',
            null,
            'unknown'
          ),
        }),
    },
  ]);
  await page.goto('/en/dashboard/media?tab=stream&kind=tv&work=42');
  await page.getByRole('button', { name: 'Why watch it?', exact: true }).click();
  await expect(page.getByText(/The outcome and cost are uncertain/)).toBeVisible();
  await page.goto('/en/dashboard/media?tab=stream&kind=tv&work=42');
  await expect(page.getByText(/The outcome and cost are uncertain/)).toBeVisible();
  expect(posts).toHaveLength(1);
  await page.getByRole('button', { name: 'Why watch it?', exact: true }).click();
  await expect.poll(() => posts.length).toBe(2);
  expect(posts[0]).not.toBe(posts[1]);
});

test('Stream AI search applies typed filters, resumes read-only and never restarts a title after changing kind', async ({
  page,
  authenticate,
  mockApi,
}) => {
  let posts = 0;
  let aiEnabled = true;
  const searches: URL[] = [];
  let saved: MediaAIReceipt<'search'> | null = null;
  const answer: MediaAIResults['search'] = {
    held: false,
    usage: null,
    answer: {
      tab: 'stream',
      unmatched: 0,
      tv: null,
      cinema: null,
      stream: {
        kind: 'tv',
        platform: 'netflix',
        view: 'best_rated',
        genres: [{ kind: 'tv', tmdb_id: 18 }],
        origin: 'fr',
        title_words: 'Voyage',
      },
    },
  };
  const empty: StreamSearch = {
    state: { status: 'succeeded', attempt: 'one', epoch: 'one', reason: null, updated: 1 },
    reason: null,
    server_now: '2026-12-01T10:00:00Z',
    retry_after_seconds: null,
    poll_max_seconds: 60,
    result: {
      works: [],
      provider_totals: { tv: 0 },
      examined: 0,
      rejected: 0,
      truncated: false,
      offer_failures: [],
      failed_sources: [],
    },
  };
  await authenticate();
  await mockApi([
    ...routes([], []),
    aiMetadata,
    { url: '**/api/v1/config', handler: route => route.fulfill({ json: aiConfig(aiEnabled) }) },
    {
      url: '**/api/v1/media/ai/search',
      handler: route => {
        posts += 1;
        const body = route.request().postDataJSON();
        expect(body.tab).toBe('stream');
        saved = aiReceipt(body.request_id, 'search', answer);
        return route.fulfill({ json: saved });
      },
    },
    {
      url: /\/api\/v1\/media\/ai\/requests\/[^/]+$/,
      handler: route => route.fulfill({ json: saved }),
    },
    {
      url: /\/api\/v1\/media\/stream\/search\?/,
      handler: route => {
        searches.push(new URL(route.request().url()));
        return route.fulfill({ json: empty });
      },
    },
  ]);
  await page.goto('/en/dashboard/media?tab=stream');
  await page.getByRole('button', { name: 'Ask in your own words', exact: true }).click();
  await page
    .getByRole('textbox', { name: 'Ask in your own words' })
    .fill('A private search for Voyage on Netflix');
  await page.getByRole('button', { name: 'Ask LIA', exact: true }).click();
  await expect.poll(() => searches.length).toBe(1);
  expect(searches[0].searchParams.get('kind')).toBe('tv');
  await page.getByRole('button', { name: 'Close search results' }).click();
  await page.getByRole('button', { name: /^Filters/ }).click();
  await page.getByRole('combobox', { name: 'Format', exact: true }).selectOption('movie');
  await expect(page.getByRole('searchbox')).toHaveValue('');
  expect(searches).toHaveLength(1);
  await page.reload();
  await page.getByRole('button', { name: 'Ask in your own words', exact: true }).click();
  await expect(
    page.getByText('Filters set from your words: change them below as you like.')
  ).toBeVisible();
  expect(posts).toBe(1);
  await expect.poll(() => searches.length).toBe(2);
  expect(searches[1].searchParams.get('request_id')).toBe(
    searches[0].searchParams.get('request_id')
  );
  expect(await page.evaluate(() => JSON.stringify(sessionStorage))).not.toContain('private search');
  aiEnabled = false;
  await page.reload();
  await expect(
    page.getByText('Filters set from your words: change them below as you like.')
  ).toBeVisible();
  await expect(page.getByRole('textbox', { name: 'Ask in your own words' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Ask LIA', exact: true })).toHaveCount(0);
  expect(posts).toBe(1);
});

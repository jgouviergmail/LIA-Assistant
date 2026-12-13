/**
 * The News feed as a reader uses it: the Media layout, three ways to draw the list, filters
 * folded behind one button, icon acts on each article, and a neutral cover without a picture.
 */
import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';
import { test, expect } from '../fixtures';
import { newsRoutes } from '../fixtures/news';
import { feedItems, feedPage, feedPicture, feedSources } from '../fixtures/news-feed';
import { readingRevision } from '../fixtures/news-reading';
import { keepShot } from '../fixtures/evidence';
import { prepareTheme } from './overflow-report';

const FIRST = feedItems[0];
const UNPICTURED = feedItems[2];
const FAILING = feedItems[1];

/** Every element of `main` that runs past the window, by its tag and words. */
async function overflowing(page: Page): Promise<string[]> {
  return page.locator('main').evaluate(main =>
    [...main.querySelectorAll('a,button,h1,h2,h3,p,li,article')]
      .filter(node => {
        const box = node.getBoundingClientRect();
        return box.width > 0 && (box.left < -1 || box.right > window.innerWidth + 1);
      })
      .map(node => `${node.tagName}: ${(node.textContent ?? '').slice(0, 40)}`)
  );
}

for (const width of [390, 1280]) {
  test(`News feed: layout, filters and article acts at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await authenticate({ language: 'en', timezone: 'Europe/Paris' });
    await mockApi(newsRoutes());
    const queries: Record<string, unknown>[] = [];
    const saves: unknown[] = [];
    await mockApi([
      { url: '**/api/v1/news/sources', json: feedSources },
      { url: '**/api/v1/news/assists/feed', json: [] },
      {
        url: '**/api/v1/news/query',
        handler: async route => {
          queries.push(route.request().postDataJSON());
          await route.fulfill({ json: feedPage });
        },
      },
      {
        url: '**/api/v1/news/articles/*/image?*',
        handler: async route => {
          const index = feedItems.findIndex(item => route.request().url().includes(item.id));
          await route.fulfill(
            feedItems[index]?.id === FAILING.id
              ? { status: 503, json: { detail: 'NEWS_BUSY' } }
              : { contentType: 'image/svg+xml', body: feedPicture(index) }
          );
        },
      },
      {
        url: '**/api/v1/news/saved',
        handler: async route => {
          saves.push(route.request().postDataJSON());
          await route.fulfill(
            saves.length === 1
              ? { status: 503, json: { detail: 'NEWS_BUSY' } }
              : { json: { id: 'kept-copy', origin_revision_id: readingRevision } }
          );
        },
      },
    ]);
    await page.goto('/en/dashboard/news');
    const card = page.getByRole('article', { name: FIRST.title ?? '' });
    await expect(card).toBeVisible();

    // The views stand on their own line under the title's, right above the search, as the
    // cinema's modes do (owner, 2026-12-05), at every width.
    const heading = page.getByRole('heading', { level: 1, name: 'News' });
    const views = page.getByRole('group', { name: 'News views' });
    await expect(views.getByRole('button')).toHaveText(['Latest', 'My topics', 'Saved']);
    const search = page.getByRole('searchbox', { name: 'Search the articles' });
    const [headBox, viewsBox, searchBox] = [
      await heading.boundingBox(),
      await views.boundingBox(),
      await search.boundingBox(),
    ];
    expect(viewsBox!.y).toBeGreaterThanOrEqual(headBox!.y + headBox!.height);
    const gap = searchBox!.y - (viewsBox!.y + viewsBox!.height);
    expect(gap).toBeGreaterThanOrEqual(0);
    expect(gap).toBeLessThan(16);
    await expect(page.getByText('148 articles · 81 unread')).toBeVisible();
    // A feed's excerpt carries no mark (owner, 2026-12-02), though this page holds one.
    await expect(page.getByText('Excerpt', { exact: true })).toHaveCount(0);

    // The hour of publication stands before its date, in the account's time zone.
    await expect(card.locator('time')).toHaveText('09:30 AM Dec 1, 2026');
    // A publisher's bare day is given no hour.
    await expect(
      page.getByRole('article', { name: feedItems[5].title ?? '' }).locator('time')
    ).toHaveText('Nov 30, 2026');

    // A clickable title changes colour under the pointer and is never underlined.
    const title = card.getByRole('heading').getByRole('link');
    const resting = await title.evaluate(node => getComputedStyle(node).color);
    await title.hover();
    await expect.poll(() => title.evaluate(node => getComputedStyle(node).color)).not.toBe(resting);
    expect(await title.evaluate(node => getComputedStyle(node).textDecorationLine)).toBe('none');

    // An article without a picture, and one whose picture fails, wear the same neutral cover.
    for (const bare of [UNPICTURED, FAILING]) {
      const cover = page
        .getByRole('article', { name: bare.title ?? '' })
        .locator('[data-news-cover="placeholder"]');
      await expect(cover).toBeVisible();
    }
    await expect(page.getByText('No illustration')).toHaveCount(0);
    await expect(card.locator('img')).toHaveJSProperty('complete', true);
    expect(await card.locator('img').evaluate(node => getComputedStyle(node).objectFit)).toBe(
      'cover'
    );

    // The ways to draw the list: same articles, same order, the keyboard stays on its toggle.
    // The magazine is the desk's (owner, 2026-12-03): a phone offers the list and the cards.
    const layouts = page.getByRole('group', { name: 'Layout' });
    const shown = () =>
      page.getByRole('article').evaluateAll(nodes => nodes.map(node => node.ariaLabel));
    const order = await shown();
    expect(order).toEqual(feedItems.map(item => item.title));
    const modes = width >= 1024 ? ['List', 'Magazine', 'Cards'] : ['List', 'Cards'];
    await expect(layouts.getByRole('button')).toHaveCount(modes.length);
    for (const mode of modes) {
      const control = layouts.getByRole('button', { name: mode, exact: true });
      await control.focus();
      await page.keyboard.press('Enter');
      await expect(control).toHaveAttribute('aria-pressed', 'true');
      await expect(control).toBeFocused();
      expect(await shown()).toEqual(order);
      expect(await overflowing(page)).toEqual([]);
      await keepShot(page, `news-feed-${mode.toLowerCase()}-${width}.png`, { fullPage: true });
    }
    expect(queries).toHaveLength(1);

    // The filters wait behind one button; the retired ones are gone.
    const filtersButton = page.getByRole('button', { name: /^Filters/ });
    await expect(filtersButton).toHaveAttribute('aria-expanded', 'false');
    await filtersButton.click();
    const panel = page.getByRole('region', { name: 'Filters' });
    await expect(panel.getByRole('group')).toHaveCount(3);
    for (const retired of ['Translation', 'Available content', 'Order', 'Newest first'])
      await expect(panel.getByText(retired, { exact: true })).toHaveCount(0);
    await panel.getByRole('button', { name: 'Unread', exact: true }).click();
    await expect.poll(() => queries.at(-1)?.read).toBe('unread');
    await expect(page).toHaveURL(/read=unread/);
    await panel.getByRole('button', { name: 'Today', exact: true }).click();
    // Midnight in Paris, whatever the browser's own zone.
    await expect.poll(() => String(queries.at(-1)?.since)).toMatch(/T23:00:00\.000Z$/);
    await panel.getByRole('button', { name: 'The Harbour Post', exact: true }).click();
    await expect.poll(() => queries.at(-1)?.source_ids).toEqual([feedSources[1].id]);
    const applied = page.getByRole('group', { name: 'Filters applied' });
    await expect(applied.getByRole('button')).toHaveText([
      'Unread',
      'Today',
      'The Harbour Post',
      'Reset the filters',
    ]);
    await expect(filtersButton).toContainText('3');
    await keepShot(page, `news-feed-filters-${width}.png`, { fullPage: true });
    expect(await overflowing(page)).toEqual([]);
    // A chip takes its own filter away; the keyboard goes to the next one.
    await applied.getByRole('button', { name: 'Remove the filter Unread' }).press('Enter');
    await expect.poll(() => queries.at(-1)?.read).toBe('all');
    expect(await page.evaluate(() => document.activeElement === document.body)).toBe(false);
    await applied.getByRole('button', { name: 'Reset the filters', exact: true }).click();
    await expect(page).toHaveURL(/\/en\/dashboard\/news$/);
    await filtersButton.click();
    await expect(panel).toHaveCount(0);

    // Keep is an icon named with its article: a refusal is said, the control stays in place.
    const keep = card.getByRole('button', { name: `Keep: ${FIRST.title}` });
    await keep.focus();
    await page.keyboard.press('Enter');
    await expect.poll(() => saves.length).toBe(1);
    await expect(page.locator('[data-sonner-toast]').first()).toBeVisible();
    await expect(keep).not.toHaveAttribute('aria-busy', 'true');
    await expect(keep).toBeFocused();
    await page.keyboard.press('Enter');
    const kept = card.getByRole('button', { name: `Kept: ${FIRST.title}` });
    await expect(kept).toHaveAttribute('aria-pressed', 'true');
    expect(saves).toEqual([FIRST.ref, FIRST.ref]);
    await expect(
      card.getByRole('link', { name: `Open at the source: ${FIRST.title}` })
    ).toHaveAttribute(
      'href',
      `/api/v1/news/articles/${FIRST.id}/source?revision_id=${readingRevision}`
    );
    // An article with no usable address offers none.
    await expect(
      page.getByRole('article', { name: feedItems[5].title ?? '' }).getByRole('link')
    ).toHaveCount(1);

    expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
  });
}

for (const [width, theme] of [
  [320, 'dark'],
  [1280, 'dark'],
] as const) {
  test(`News feed keeps every layout readable in ${theme} at ${width}px with enlarged text`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await prepareTheme(page, theme);
    await authenticate({ language: 'en', theme, timezone: 'Europe/Paris' });
    await mockApi(newsRoutes());
    await mockApi([
      { url: '**/api/v1/news/sources', json: feedSources },
      { url: '**/api/v1/news/assists/feed', json: [] },
      { url: '**/api/v1/news/query', json: feedPage },
      {
        url: '**/api/v1/news/articles/*/image?*',
        handler: async route => {
          const index = feedItems.findIndex(item => route.request().url().includes(item.id));
          await route.fulfill({ contentType: 'image/svg+xml', body: feedPicture(index) });
        },
      },
    ]);
    await page.goto('/en/dashboard/news');
    // The magazine is offered on a wide screen only (owner, 2026-12-03).
    const modes = width >= 1024 ? ['Cards', 'List', 'Magazine'] : ['Cards', 'List'];
    for (const mode of modes) {
      await page.getByRole('button', { name: mode, exact: true }).click();
      for (const item of feedItems)
        await expect(page.getByRole('article', { name: item.title ?? '' })).toBeVisible();
      await page.evaluate(() => window.scrollTo(0, 0));
      await keepShot(page, `news-feed-${mode.toLowerCase()}-${theme}-${width}.png`, {
        fullPage: true,
      });
    }
    await page.evaluate(() => {
      document.documentElement.style.fontSize = '24px';
    });
    for (const mode of modes) {
      await page.getByRole('button', { name: mode, exact: true }).click();
      expect(await overflowing(page)).toEqual([]);
      // Nothing an article shows is cut by the frame that holds it.
      const clipped = await page.locator('main article').evaluateAll(cards => {
        const defects: string[] = [];
        for (const card of cards) {
          for (const node of card.querySelectorAll('button, a, time')) {
            const box = node.getBoundingClientRect();
            if (!box.width || !box.height) continue;
            for (let parent = node.parentElement; parent && parent !== card; ) {
              const style = getComputedStyle(parent);
              const bound = parent.getBoundingClientRect();
              if (
                ['hidden', 'clip'].includes(style.overflowX) &&
                (box.left < bound.left - 1 || box.right > bound.right + 1)
              )
                defects.push(
                  node.textContent?.trim() || node.getAttribute('aria-label') || node.tagName
                );
              parent = parent.parentElement;
            }
          }
        }
        return defects;
      });
      expect(clipped).toEqual([]);
    }
    expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
  });
}

// Production, 2026-12-13: 103 titles « awaiting translation », 98 of them refusals nothing
// would ever retry. The page says apart what waits and what only the person can retry.
for (const [width, theme, language] of [
  [320, 'light', 'fr'],
  [390, 'oled', 'fr'],
  [1280, 'dark', 'en'],
] as const) {
  test(`News feed says apart what waits and what only the person retries, ${theme} at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await prepareTheme(page, theme);
    await authenticate({ language, timezone: 'Europe/Paris' });
    await mockApi(newsRoutes());
    await mockApi([
      { url: '**/api/v1/news/sources', json: feedSources },
      { url: '**/api/v1/news/assists/feed', json: [] },
      // The page answers in the account's language, or the feed waits for it.
      {
        url: '**/api/v1/news/query',
        json: { ...feedPage, language, unsearchable: 103, untranslatable: 98 },
      },
      {
        url: '**/api/v1/news/articles/*/image?*',
        handler: async route => {
          const index = feedItems.findIndex(item => route.request().url().includes(item.id));
          await route.fulfill({ contentType: 'image/svg+xml', body: feedPicture(index) });
        },
      },
    ]);
    await page.goto(`/${language}/dashboard/news`);
    const waiting =
      language === 'fr' ? /En attente de traduction.*: 5\./ : /Awaiting translation.*: 5\./;
    const failed =
      language === 'fr' ? /Traduction impossible.*: 98\./ : /Translation failed.*: 98\./;
    // One announced region holds both lines.
    const status = page.getByRole('status').filter({ hasText: failed });
    await expect(status.getByText(waiting)).toBeVisible();
    await expect(status.getByText(failed)).toBeVisible();
    expect(await overflowing(page)).toEqual([]);
    await keepShot(page, `news-feed-split-${theme}-${width}.png`);
    expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
  });
}

for (const width of [390, 1280]) {
  test(`News feed: a page's length is chosen on the page and kept on the device at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await authenticate({ language: 'en', timezone: 'Europe/Paris' });
    await mockApi(newsRoutes());
    const queries: Record<string, unknown>[] = [];
    await mockApi([
      { url: '**/api/v1/news/sources', json: feedSources },
      { url: '**/api/v1/news/assists/feed', json: [] },
      {
        url: '**/api/v1/news/query',
        handler: async route => {
          queries.push(route.request().postDataJSON());
          await route.fulfill({ json: feedPage });
        },
      },
      {
        url: '**/api/v1/news/articles/*/image?*',
        handler: async route => {
          const index = feedItems.findIndex(item => route.request().url().includes(item.id));
          await route.fulfill({ contentType: 'image/svg+xml', body: feedPicture(index) });
        },
      },
    ]);
    await page.goto('/en/dashboard/news');
    const card = page.getByRole('article', { name: FIRST.title ?? '' });
    await expect(card).toBeVisible();
    const size = page.getByRole('combobox', { name: 'Articles per page' });
    await expect(size).toHaveValue('30');
    // The lengths offered stop at the longest page the server serves.
    await expect(size.getByRole('option')).toHaveText(['10', '20', '30', '50', '100']);
    expect(queries.at(-1)).toMatchObject({ limit: 30, cursor: null });

    // A page turned first: another length starts over, a cursor continues its own.
    await page.getByRole('button', { name: 'Next', exact: true }).click();
    await expect.poll(() => queries.at(-1)?.cursor).toBe('next-page');
    await expect(card).toBeVisible();
    await size.focus();
    await size.selectOption('100');
    await expect.poll(() => queries.at(-1)).toMatchObject({ limit: 100, cursor: null });
    await expect(card).toBeVisible();
    // The list was read again under the control: the keyboard is still on it, in a browser
    // that blurs a node the moment it leaves the page.
    await expect(size).toBeFocused();
    await expect(size).toHaveValue('100');
    expect(await page.evaluate(() => localStorage.getItem('lia_news_page_size'))).toBe('100');
    // Neither a filter nor the address moved: the length is the device's.
    expect(new URL(page.url()).search).toBe('');
    expect(await overflowing(page)).toEqual([]);
    await size.scrollIntoViewIfNeeded();
    await keepShot(page, `news-page-size-${width}.png`);

    // Kept: the page asks that length again when it is opened next.
    await page.reload();
    await expect(card).toBeVisible();
    expect(queries.at(-1)).toMatchObject({ limit: 100, cursor: null });
    expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
  });
}

test('News feed: « My topics » with no topic followed leads to where one is created', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 390, height: 900 });
  await authenticate({ language: 'en', timezone: 'Europe/Paris' });
  await mockApi(newsRoutes());
  const queries: unknown[] = [];
  await mockApi([
    { url: '**/api/v1/news/sources', json: feedSources },
    { url: '**/api/v1/news/topics', json: [] },
    {
      url: '**/api/v1/news/query',
      handler: async route => {
        queries.push(route.request().postDataJSON());
        await route.fulfill({ json: feedPage });
      },
    },
  ]);
  await page.goto('/en/dashboard/news?view=topics');
  await expect(page.getByText('No topic followed yet', { exact: true })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Add a topic', exact: true })).toHaveAttribute(
    'href',
    /settings\?section=news/
  );
  // Nothing was matched against nothing: the feed is not read for this view.
  expect(queries).toEqual([]);
  expect(await overflowing(page)).toEqual([]);
  expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
  await keepShot(page, 'news-no-topic-390.png', { fullPage: true });
});

/** A portrait photograph: three times as tall as it is wide, as a phone's picture often is. */
const PORTRAIT =
  '<svg xmlns="http://www.w3.org/2000/svg" width="300" height="900" viewBox="0 0 300 900">' +
  '<rect width="300" height="900" fill="hsl(150 40% 55%)"/></svg>';

for (const width of [768, 1280]) {
  test(`News list: a picture is as tall as its words, never taller, at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await authenticate({ language: 'en', timezone: 'Europe/Paris' });
    await mockApi(newsRoutes());
    await mockApi([
      { url: '**/api/v1/news/sources', json: feedSources },
      { url: '**/api/v1/news/assists/feed', json: [] },
      { url: '**/api/v1/news/query', json: feedPage },
      {
        url: '**/api/v1/news/articles/*/image?*',
        handler: route => route.fulfill({ contentType: 'image/svg+xml', body: PORTRAIT }),
      },
    ]);
    await page.goto('/en/dashboard/news');
    const layouts = page.getByRole('group', { name: 'Layout' });
    await layouts.getByRole('button', { name: 'List', exact: true }).click();
    await expect(page.getByRole('article', { name: FIRST.title ?? '' })).toBeVisible();

    // Every picture painted, then each row's frame against the words beside it: a portrait
    // photograph and a mark under the words (an update, item 4) leave it the words' height.
    const pictured = feedItems.filter(item => item.has_image);
    for (const item of pictured) {
      const row = page.getByRole('article', { name: item.title ?? '' });
      await expect(row.locator('img')).toHaveJSProperty('complete', true);
    }
    const measures = await page.getByRole('article').evaluateAll(rows =>
      rows.map(row => {
        const frame = row.querySelector(':scope > span[aria-hidden="true"]');
        const words = row.querySelector(':scope > div');
        return {
          title: row.getAttribute('aria-label'),
          frame: frame?.getBoundingClientRect().height ?? 0,
          words: words?.getBoundingClientRect().height ?? 0,
        };
      })
    );
    expect(measures).toHaveLength(feedItems.length);
    for (const { title, frame, words } of measures) {
      // Never under the 6.5rem a picture still reads in.
      expect(Math.abs(frame - Math.max(words, 104)), title ?? '').toBeLessThanOrEqual(1);
    }
    await expect(
      page.getByRole('article', { name: feedItems[4].title ?? '' }).getByText('Updated')
    ).toBeVisible();
    await keepShot(page, `news-list-pictures-${width}.png`, { fullPage: true });
  });
}

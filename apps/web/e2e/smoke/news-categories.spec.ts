/**
 * What the articles are filed under, and the advertising set aside (owner, 2026-12-02): a
 * fourth view for the account's favourite categories, a filter by category, the categories
 * said on each article, and an exact word for what a selection leaves out.
 */
import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';
import type { NewsItem, NewsPageData } from '../../src/types/news';
import { test, expect } from '../fixtures';
import { newsPreferences, newsRoutes } from '../fixtures/news';
import { feedItems, feedPage, feedPicture, feedSources } from '../fixtures/news-feed';
import { keepShot } from '../fixtures/evidence';

/** What the instance judged each article of the page to be; the fifth is not judged yet. */
const FILED: NewsItem['categories'][] = [
  ['science', 'planet'],
  ['news'],
  ['politics', 'economy'],
  ['politics', 'planet'],
  [],
  ['culture'],
  ['economy'],
  ['culture', 'entertainment'],
  ['economy', 'planet'],
];
const labelled: NewsItem[] = feedItems.map((item, index) => ({
  ...item,
  categories: FILED[index] ?? [],
  commercial: FILED[index]?.length ? false : null,
}));
/** A buying guide the instance judged advertising: shown only when asked for. */
const advert: NewsItem = {
  ...feedItems[6],
  id: '7895b6ec-4975-44fd-85c3-349899c5b33b',
  title: 'The ten best winter jackets to buy this week, from 89 euros',
  preview: 'Our selection at partner shops, with the discount codes of the moment.',
  categories: ['misc'],
  commercial: true,
};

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

/** The server's reading of a query: what it selects, and what it says it leaves out. */
function answer(query: Record<string, unknown>): NewsPageData {
  if (query.set_aside)
    return { ...feedPage, items: [advert], total: 1, unread: 1, next_cursor: null };
  const named = (query.categories as string[] | undefined) ?? [];
  const wanted = named.length > 0 ? named : query.my_categories ? ['science', 'culture'] : [];
  const items =
    wanted.length > 0
      ? labelled.filter(item => item.categories.some(category => wanted.includes(category)))
      : labelled;
  return {
    ...feedPage,
    items,
    total: wanted.length > 0 ? items.length : feedPage.total,
    unread: wanted.length > 0 ? items.length : feedPage.unread,
    unlabelled: 1,
    set_aside: 2,
    next_cursor: wanted.length > 0 ? null : feedPage.next_cursor,
  };
}

for (const width of [390, 1280]) {
  test(`News categories: a view, a filter and what is left out at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await authenticate({ language: 'en', timezone: 'Europe/Paris' });
    await mockApi(newsRoutes(true, [], false, true));
    const queries: Record<string, unknown>[] = [];
    await mockApi([
      { url: '**/api/v1/news/sources', json: feedSources },
      {
        url: '**/api/v1/news/preferences',
        json: {
          ...newsPreferences,
          curation_enabled: true,
          favourite_categories: ['science', 'culture'],
        },
      },
      {
        url: '**/api/v1/news/query',
        handler: async route => {
          const query = route.request().postDataJSON() as Record<string, unknown>;
          queries.push(query);
          await route.fulfill({ json: answer(query) });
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
    const first = page.getByRole('article', { name: labelled[0].title ?? '' });
    await expect(first).toBeVisible();

    // A fourth view, right after the latest (owner, 2026-12-05: the categories before the
    // subjects), drawn as the cinema's modes; none runs past the window.
    const views = page.getByRole('group', { name: 'News views' });
    await expect(views.getByRole('button')).toHaveText([
      'Latest',
      'My categories',
      'My topics',
      'Saved',
    ]);
    expect(await overflowing(page)).toEqual([]);

    // Each article says what it is filed under, as chips of their own under its line.
    await expect(first.locator('p').first()).toHaveText(/^Public Science.*2026$/);
    await expect(first.getByRole('list', { name: 'Categories' }).getByRole('listitem')).toHaveText([
      'Science',
      'Planet',
    ]);
    // The one nobody judged yet says nothing of it.
    const pending = page.getByRole('article', { name: labelled[4].title ?? '' });
    await expect(pending.locator('p').first()).toHaveText(/^Public Science.*2026$/);
    await expect(pending.getByRole('list', { name: 'Categories' })).toHaveCount(0);

    // What curation set aside is counted exactly, and one press away. On a plain feed the
    // article not filed yet is in the list: nothing says it is left out.
    // ONE button at the end of the count's line, « Show 2 ads » (owner, 2026-12-05), its
    // sentence as its tooltip.
    const showAds = page.getByRole('button', { name: 'Show 2 ads' });
    await expect(showAds).toHaveAttribute(
      'title',
      '2 advertisements set aside from this selection.'
    );
    const [countLine, adsBox] = await Promise.all([
      page.getByText(/^\d+ articles · \d+ unread$/).boundingBox(),
      showAds.boundingBox(),
    ]);
    expect(
      Math.abs(countLine!.y + countLine!.height / 2 - (adsBox!.y + adsBox!.height / 2))
    ).toBeLessThan(6);
    expect(adsBox!.x).toBeGreaterThan(countLine!.x + countLine!.width);
    await expect(page.getByText(/not filed yet/)).toHaveCount(0);
    await keepShot(page, `news-categories-${width}.png`, { fullPage: true });

    // « My categories » reads the account's favourites, and nothing chosen elsewhere
    // follows into it: a filter of the feed is dropped by the press that opens the view.
    await page.goto('/en/dashboard/news?read=unread&category=politics');
    await expect.poll(() => queries.at(-1)).toMatchObject({ categories: ['politics'] });
    await expect(page.getByRole('article').first()).toBeVisible();
    await views.getByRole('button', { name: 'My categories' }).click();
    await expect(page).toHaveURL(/\/news\?view=categories$/);
    await expect
      .poll(() => queries.at(-1))
      .toMatchObject({ my_categories: true, categories: [], read: 'all' });
    await expect(page.getByRole('article')).toHaveCount(3);
    // There, the article nobody judged cannot appear: the page says so.
    await expect(page.getByText('1 article not filed yet cannot appear here.')).toBeVisible();
    // The favourites are the categories chosen: the filters show them as such, and no other.
    await page.getByRole('button', { name: /^Filters/ }).click();
    const group = page.getByRole('group', { name: 'Categories' });
    await expect(group.getByRole('button', { pressed: true })).toHaveText(['Culture', 'Science']);
    await keepShot(page, `news-my-categories-${width}.png`, { fullPage: true });
    // One set aside names the other; both again is the view's own selection.
    await group.getByRole('button', { name: 'Culture' }).click();
    await expect(page).toHaveURL(/view=categories&category=science$/);
    await group.getByRole('button', { name: 'Culture' }).click();
    await expect(page).toHaveURL(/\/news\?view=categories$/);
    await page.getByRole('button', { name: /^Filters/ }).click();

    // A category is a filter of the address, taken away by a press.
    await views.getByRole('button', { name: 'Latest' }).click();
    await page.getByRole('button', { name: /^Filters/ }).click();
    await expect(group.getByRole('button')).toHaveCount(14);
    await group.getByRole('button', { name: 'Politics' }).click();
    await expect(page).toHaveURL(/category=politics/);
    await expect.poll(() => queries.at(-1)).toMatchObject({ categories: ['politics'] });
    await expect(page.getByRole('article')).toHaveCount(2);
    const applied = page.getByRole('group', { name: 'Filters applied' });
    await expect(applied.getByText('Politics')).toBeVisible();
    await keepShot(page, `news-category-filter-${width}.png`, { fullPage: true });
    await applied.getByRole('button', { name: /Politics/ }).click();
    await expect(page).not.toHaveURL(/category=/);

    // The advertising set aside is shown when asked, and says what it is.
    await page.getByRole('button', { name: 'Show 2 ads' }).click();
    await expect(page).toHaveURL(/aside=1/);
    await expect.poll(() => queries.at(-1)).toMatchObject({ set_aside: true });
    const shown = page.getByRole('article', { name: advert.title ?? '' });
    await expect(shown.getByText('Advertising', { exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: /^Show \d+ ads?$/ })).toHaveCount(0);
    expect(await overflowing(page)).toEqual([]);
    expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
    await keepShot(page, `news-set-aside-${width}.png`, { fullPage: true });
  });
}

// The longest view names of the six languages, on a phone: a fourth view must not cut one.
for (const [lng, width] of [
  ['fr', 390],
  ['fr', 320],
  ['de', 320],
  ['it', 320],
] as const) {
  test(`News categories: the four views hold in ${lng} at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width, height: 700 });
    await authenticate({ language: lng, timezone: 'Europe/Paris' });
    await mockApi(newsRoutes(true, [], false, true));
    await mockApi([
      { url: '**/api/v1/news/sources', json: feedSources },
      { url: '**/api/v1/news/query', json: { ...feedPage, language: lng, items: labelled } },
      {
        url: '**/api/v1/news/articles/*/image?*',
        handler: async route => {
          const index = feedItems.findIndex(item => route.request().url().includes(item.id));
          await route.fulfill({ contentType: 'image/svg+xml', body: feedPicture(index) });
        },
      },
    ]);
    await page.goto(`/${lng}/dashboard/news`);
    await expect(page.getByRole('article').first()).toBeVisible();
    // The views' group, whatever its name in this language: the segmented row of the head.
    const viewsGroup = page.locator('main [role="group"][data-cells]').first();
    const tabs = viewsGroup.getByRole('button');
    await expect(tabs).toHaveCount(4);
    // No view's name is cut, and none runs past the window.
    const cut = await tabs.evaluateAll(nodes =>
      nodes.filter(node => node.scrollWidth > node.clientWidth + 1).map(node => node.textContent)
    );
    expect(cut).toEqual([]);
    // On a phone the settings stand beside the title, never alone on a line of their own, and
    // the views take the line under them.
    const boxes = await Promise.all([
      page.getByRole('heading', { level: 1 }).boundingBox(),
      page.locator('main a[href*="section=news"]').first().boundingBox(),
      viewsGroup.boundingBox(),
    ]);
    const [title, settings, list] = boxes.map(box => box!);
    expect(Math.abs(title.y + title.height / 2 - (settings.y + settings.height / 2))).toBeLessThan(
      12
    );
    expect(list.y).toBeGreaterThanOrEqual(title.y + title.height - 1);
    expect(await overflowing(page)).toEqual([]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)).toBe(
      false
    );
    await keepShot(page, `news-views-${lng}-${width}.png`);
  });
}
test('News categories: « My categories » with none chosen leads to where they are', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 390, height: 900 });
  await authenticate({ language: 'en', timezone: 'Europe/Paris' });
  await mockApi(newsRoutes(true, [], false, true));
  let asked = 0;
  await mockApi([
    { url: '**/api/v1/news/sources', json: feedSources },
    {
      url: '**/api/v1/news/query',
      handler: async route => {
        asked += 1;
        await route.fulfill({ json: feedPage });
      },
    },
  ]);
  await page.goto('/en/dashboard/news?view=categories');
  await expect(page.getByText('No favourite category yet')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Choose my categories' })).toHaveAttribute(
    'href',
    /settings/
  );
  // Nothing to match yet: nothing is asked of the server.
  expect(asked).toBe(0);
  await keepShot(page, 'news-no-category-390.png', { fullPage: true });
});

test('News categories are not offered where the instance files no article', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'en', timezone: 'Europe/Paris' });
  await mockApi(newsRoutes());
  await mockApi([
    { url: '**/api/v1/news/sources', json: feedSources },
    { url: '**/api/v1/news/query', json: feedPage },
  ]);
  await page.goto('/en/dashboard/news');
  await expect(page.getByRole('article', { name: feedItems[0].title ?? '' })).toBeVisible();
  await expect(page.getByRole('group', { name: 'News views' }).getByRole('button')).toHaveText([
    'Latest',
    'My topics',
    'Saved',
  ]);
  await page.getByRole('button', { name: /^Filters/ }).click();
  await expect(page.getByRole('group', { name: 'Categories' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Advertising set aside' })).toHaveCount(0);
});

/**
 * News › Magazine at the image (owner, 2026-12-03): the page composed as a front page on ONE
 * sheet, offered from 1 024 px only, in the feed's order, holding at every desk width and theme,
 * with a serif or a monospace font and enlarged text, and keeping the keyboard when the window
 * changes its columns.
 */
import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';
import type { NewsItem } from '../../src/types/news';
import { test, expect, type MockRoute, type TestUser } from '../fixtures';
import { minimizeCompanion } from '../fixtures/companion';
import { keepShot } from '../fixtures/evidence';
import { newsRoutes } from '../fixtures/news';
import {
  magazineItems,
  magazinePage,
  magazinePicture,
  magazineSources,
} from '../fixtures/news-magazine';
import { prepareTheme } from './overflow-report';

type Theme = 'light' | 'dark' | 'oled';
type Layout = 'list' | 'cards' | 'magazine';

const LAYOUT_KEY = 'lia_news_layout';
/** A column's foot may end this far above its row's, no more: past it the eye reads a hole. */
const VOID_MAX_PX = 48;
/** The proxy serves pictures 960 px wide at most. */
const PICTURE_MAX_PX = 960;

function routes(items: readonly NewsItem[]): MockRoute[] {
  return [
    { url: '**/api/v1/news/sources', json: magazineSources },
    { url: '**/api/v1/news/assists/feed', json: [] },
    { url: '**/api/v1/news/query', json: magazinePage([...items]) },
    {
      url: '**/api/v1/news/articles/*/image?*',
      handler: async route => {
        const index = magazineItems.findIndex(item => route.request().url().includes(item.id));
        const picture = magazinePicture(index);
        await route.fulfill(
          picture === null
            ? { status: 503, json: { detail: 'NEWS_BUSY' } }
            : { contentType: 'image/svg+xml', body: picture }
        );
      },
    },
  ];
}

interface Opening {
  width: number;
  theme?: Theme;
  font?: string;
  layout?: Layout;
  items?: readonly NewsItem[];
}

async function open(
  page: Page,
  authenticate: (overrides?: Partial<TestUser>) => Promise<TestUser>,
  mockApi: (routes: MockRoute[]) => Promise<void>,
  { width, theme = 'light', font, layout = 'magazine', items = magazineItems }: Opening
): Promise<void> {
  await page.setViewportSize({ width, height: 1000 });
  await prepareTheme(page, theme);
  // Not a journey about the companion: its face stays out of the pictures.
  await minimizeCompanion(page);
  await page.addInitScript(([key, value]) => localStorage.setItem(key, value), [LAYOUT_KEY, layout]);
  await authenticate({
    language: 'en',
    theme,
    timezone: 'Europe/Paris',
    ...(font ? { font_family: font } : {}),
  });
  await mockApi(newsRoutes());
  await mockApi(routes(items));
  await page.goto('/en/dashboard/news');
  for (const item of items)
    await expect(page.getByRole('article', { name: item.title ?? '' })).toBeVisible();
  // Every picture asked for now, not when scrolled to: a full-page picture is taken at once.
  await page.evaluate(() => {
    for (const img of document.querySelectorAll<HTMLImageElement>('main img')) img.loading = 'eager';
  });
  await expect
    .poll(() =>
      page.evaluate(() =>
        [...document.querySelectorAll<HTMLImageElement>('main img')].every(img => img.complete)
      )
    )
    .toBe(true);
}

/** Every element of `main` that runs past the window, by its tag and words. */
async function overflowing(page: Page): Promise<string[]> {
  return page.locator('main').evaluate(main =>
    [...main.querySelectorAll('a,button,h1,h2,h3,p,li,article,img')]
      .filter(node => {
        const box = node.getBoundingClientRect();
        return box.width > 0 && (box.left < -1 || box.right > window.innerWidth + 1);
      })
      .map(node => `${node.tagName}: ${(node.textContent ?? '').slice(0, 40)}`)
  );
}

/** The controls and dates an article shows that a frame of it cuts. */
async function clipped(page: Page): Promise<string[]> {
  return page.locator('[data-news-magazine] article').evaluateAll(stories => {
    const defects: string[] = [];
    for (const story of stories) {
      for (const node of story.querySelectorAll('button, a, time')) {
        const box = node.getBoundingClientRect();
        if (!box.width || !box.height) continue;
        for (let parent = node.parentElement; parent && parent !== story; ) {
          const style = getComputedStyle(parent);
          const bound = parent.getBoundingClientRect();
          if (
            ['hidden', 'clip'].includes(style.overflowX) &&
            (box.left < bound.left - 1 || box.right > bound.right + 1)
          )
            defects.push(node.textContent?.trim() || node.getAttribute('aria-label') || node.tagName);
          parent = parent.parentElement;
        }
      }
    }
    return defects;
  });
}

interface Geometry {
  sheets: number;
  order: string[];
  sizes: Record<string, number>;
  boxed: string[];
  wide: string[];
  frames: string[];
  voids: string[];
  rules: string[];
}

/** What the sheet draws, measured: each list names its defects, empty when there are none. */
async function measure(page: Page, pictures: number): Promise<Geometry> {
  return page.locator('[data-news-magazine]').evaluate(
    (sheet, { picturesMax, voidMax }) => {
      const stories = [...sheet.querySelectorAll<HTMLElement>('article[data-news-role]')];
      const name = (node: Element | null) => node?.getAttribute('aria-label') ?? '';
      const sizes: Record<string, number> = {};
      for (const story of stories) {
        const role = story.dataset.newsRole ?? '';
        const heading = story.querySelector('h2');
        if (heading && !(role in sizes)) sizes[role] = parseFloat(getComputedStyle(heading).fontSize);
      }
      const boxed = stories
        .filter(story => {
          const style = getComputedStyle(story);
          return (
            style.borderTopWidth !== '0px' ||
            style.borderLeftWidth !== '0px' ||
            style.boxShadow !== 'none' ||
            style.backgroundColor !== 'rgba(0, 0, 0, 0)'
          );
        })
        .map(name);
      const wide = [...sheet.querySelectorAll('img')]
        .filter(img => img.getBoundingClientRect().width > picturesMax + 1)
        .map(img => name(img.closest('article')));
      // A frame is the picture's place: 3:2 at the least, growing with its row to about a
      // square (a narrow sheet's tall stack of headlines), never to a portrait.
      const frames = [...sheet.querySelectorAll('[data-news-frame]')]
        .map(frame => frame.getBoundingClientRect())
        .filter(box => box.width / box.height > 1.52 || box.width / box.height < 0.9)
        .map(box => `${Math.round(box.width)}x${Math.round(box.height)}`);
      const voids: string[] = [];
      for (const cell of sheet.querySelectorAll(
        ['front', 'feature', 'columns']
          .map(kind => `[data-news-module="${kind}"] [data-news-cell]`)
          .join(', ')
      )) {
        const last = [...cell.querySelectorAll('article')].at(-1);
        if (!last) continue;
        // What the story draws, not its box: a story fills its cell, its content may not.
        const drawn = Math.max(...[...last.children].map(part => part.getBoundingClientRect().bottom));
        const gap = cell.getBoundingClientRect().bottom - drawn;
        if (gap > voidMax) voids.push(`${name(last)}: ${Math.round(gap)}px`);
      }
      const rules: string[] = [];
      for (const row of sheet.querySelectorAll('[data-news-row]')) {
        [...row.querySelectorAll(':scope > [data-news-cell]')].forEach((cell, index) => {
          const rule = getComputedStyle(cell, '::before');
          const drawn = rule.position === 'absolute' && rule.width === '1px';
          if (drawn !== index > 0) rules.push(`${name(cell.querySelector('article'))}: ${drawn}`);
        });
      }
      return {
        sheets: document.querySelectorAll('[data-news-magazine]').length,
        order: stories.map(name),
        sizes,
        boxed,
        wide,
        frames,
        voids,
        rules,
      };
    },
    { picturesMax: pictures, voidMax: VOID_MAX_PX }
  );
}

test('the magazine is offered from 1 024 px, and a narrower window draws the cards without forgetting it', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await open(page, authenticate, mockApi, { width: 390 });
  const layouts = page.getByRole('group', { name: 'Layout' });
  const drawn = page.locator('[data-news-layout]');
  await expect(layouts.getByRole('button')).toHaveCount(2);
  await expect(layouts.getByRole('button', { name: 'Magazine', exact: true })).toHaveCount(0);
  await expect(drawn).toHaveAttribute('data-news-layout', 'cards');
  await page.setViewportSize({ width: 1000, height: 1000 });
  await expect(layouts.getByRole('button')).toHaveCount(2);
  await expect(drawn).toHaveAttribute('data-news-layout', 'cards');
  await page.setViewportSize({ width: 1024, height: 1000 });
  await expect(drawn).toHaveAttribute('data-news-layout', 'magazine');
  const magazine = layouts.getByRole('button', { name: 'Magazine', exact: true });
  await expect(magazine).toHaveAttribute('aria-pressed', 'true');
  expect(await page.evaluate(key => localStorage.getItem(key), LAYOUT_KEY)).toBe('magazine');
  // The window narrows under the keyboard: the toggle leaves and hands it on.
  await magazine.focus();
  await page.setViewportSize({ width: 1000, height: 1000 });
  await expect(magazine).toHaveCount(0);
  await expect
    .poll(() => layouts.evaluate(group => group.contains(document.activeElement)))
    .toBe(true);
  await page.setViewportSize({ width: 1280, height: 1000 });
  await expect(drawn).toHaveAttribute('data-news-layout', 'magazine');
});

for (const [width, theme] of [
  [1024, 'light'],
  [1280, 'light'],
  [1280, 'dark'],
  [1567, 'light'],
  [1568, 'light'],
  [1920, 'light'],
  [1920, 'dark'],
  [1920, 'oled'],
] as const) {
  test(`the magazine composes the page at ${width}px in ${theme}`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await open(page, authenticate, mockApi, { width, theme });
    // Kept first: the picture is looked at whatever the oracles below say.
    await keepShot(page, `news-magazine-${width}-${theme}.png`, { fullPage: true });
    const geometry = await measure(page, PICTURE_MAX_PX);
    expect(geometry.sheets).toBe(1);
    expect(geometry.order).toEqual(magazineItems.map(item => item.title));
    expect(geometry.boxed).toEqual([]);
    expect(geometry.wide).toEqual([]);
    expect(geometry.frames).toEqual([]);
    expect(geometry.rules).toEqual([]);
    expect(geometry.voids).toEqual([]);
    // One scale: the lead's title the largest, a brief's the smallest.
    const { lead, feature, column, side, brief } = geometry.sizes;
    expect(lead).toBeGreaterThan(feature);
    expect(feature).toBeGreaterThan(column);
    expect(column).toBeGreaterThan(brief);
    expect(side).toBeLessThan(feature);
    // An article whose source declares no picture is set as text, never on the cover.
    for (const item of magazineItems.filter(one => one.has_image === false)) {
      const story = page.getByRole('article', { name: item.title ?? '' });
      await expect(story.locator('[data-news-cover], img')).toHaveCount(0);
    }
    expect(await overflowing(page)).toEqual([]);
    expect(await clipped(page)).toEqual([]);
    if (width === 1280)
      expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
  });
}

for (const [font, width] of [
  ['libre-baskerville', 1024],
  ['fira-code', 1024],
  ['libre-baskerville', 1920],
  ['fira-code', 1920],
] as const) {
  test(`the magazine holds in the person's ${font} at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await open(page, authenticate, mockApi, { width, font });
    await keepShot(page, `news-magazine-${font}-${width}.png`, { fullPage: true });
    expect(await overflowing(page)).toEqual([]);
    expect(await clipped(page)).toEqual([]);
  });
}

test('the magazine holds with the text enlarged by half', async ({ page, authenticate, mockApi }) => {
  await open(page, authenticate, mockApi, { width: 1280 });
  await page.evaluate(() => {
    document.documentElement.style.fontSize = '24px';
  });
  await keepShot(page, 'news-magazine-text-150-1280.png', { fullPage: true });
  expect(await overflowing(page)).toEqual([]);
  expect(await clipped(page)).toEqual([]);
});

test('a selection of three articles opens with its lead across the sheet', async ({
  page,
  authenticate,
  mockApi,
}) => {
  const items = magazineItems.slice(0, 3);
  await open(page, authenticate, mockApi, { width: 1280, items });
  await keepShot(page, 'news-magazine-three-1280.png', { fullPage: true });
  const geometry = await measure(page, PICTURE_MAX_PX);
  expect(geometry.order).toEqual(items.map(item => item.title));
  expect(geometry.rules).toEqual([]);
  await expect(page.locator('[data-news-cell]:not(:has(article))')).toHaveCount(0);
});

test('a lead whose source has no picture opens the page on a plate holding its title', async ({
  page,
  authenticate,
  mockApi,
}) => {
  // The third article declares no picture: it opens this page.
  const items = [magazineItems[2], ...magazineItems.filter((_, index) => index !== 2)];
  await open(page, authenticate, mockApi, { width: 1280, items });
  await keepShot(page, 'news-magazine-text-lead-1280.png', { fullPage: true });
  const lead = page.locator('article[data-news-role="lead"]');
  await expect(lead).toHaveAttribute('aria-label', items[0].title ?? '');
  await expect(lead.locator('[data-news-cover], img')).toHaveCount(0);
  await expect(lead.locator('[data-news-plate] h2')).toContainText(items[0].title ?? '');
  expect((await measure(page, PICTURE_MAX_PX)).voids).toEqual([]);
});

test('a window crossing 98rem keeps the keyboard on its article', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await open(page, authenticate, mockApi, { width: 1567 });
  // The tenth article's way in: its title's link, not its publisher's.
  const link = page.locator(`#news-link-${magazineItems[9].id}`);
  const place = () =>
    link.evaluate(node => node.closest('[data-news-module]')?.getAttribute('data-news-module'));
  // Three columns: the tenth article closes the first feature; four: it is in the front.
  expect(await place()).toBe('feature');
  await link.focus();
  await page.setViewportSize({ width: 1568, height: 1000 });
  await expect.poll(place).toBe('front');
  await expect(link).toBeFocused();
});

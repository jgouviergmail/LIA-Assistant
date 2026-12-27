/**
 * « Figure to check » in the six languages, on every surface that shows an article's words in
 * small: the sign beside a title, a lead or a quoted passage whose translation holds a figure its
 * checks could not find in the publisher's text (ADR-402 amendment (t)).
 *
 * Which words carry it is each component's unit test. Here the surfaces are read as they are
 * drawn: on a phone, then on the narrowest one at twice the text's size, the sign stands whole
 * beside its words, over no others, and never widens the page. The article's own page says more,
 * under each block: `news-reader-marks.spec.ts`.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';

import type {
  NewsAssistCommand,
  NewsAssistView,
  NewsItem,
  NewsListedPart,
} from '../../src/types/news';
import { expect, test, type MockRoute } from '../fixtures';
import { homeRoutes } from '../fixtures/dashboard-home';
import { keepShot } from '../fixtures/evidence';
import { FEED_CARDS, feedApi, type ServerFeedCard } from '../fixtures/feed';
import { newsRoutes } from '../fixtures/news';
import { assistLimits, assistView } from '../fixtures/news-assists';
import { factCheckView, factClaimsView } from '../fixtures/news-fact-check';
import {
  feedAssists,
  feedComparison,
  feedItems,
  feedPage,
  feedPicture,
  feedSources,
  feedTopic,
} from '../fixtures/news-feed';
import { newsHome } from '../fixtures/news-home';
import { magazineItems, magazinePage, magazineSources } from '../fixtures/news-magazine';
import { readingArticle, readingRevision, readingView } from '../fixtures/news-reading';
import { prepareTheme } from './overflow-report';

/** The sign in each language, and the theme that language is read in: the three are covered. */
const READERS = {
  en: { sign: 'Figure to check', theme: 'light' },
  fr: { sign: 'Chiffre à vérifier', theme: 'dark' },
  de: { sign: 'Zahl zu prüfen', theme: 'oled' },
  es: { sign: 'Cifra por verificar', theme: 'light' },
  it: { sign: 'Cifra da verificare', theme: 'dark' },
  zh: { sign: '数字待核实', theme: 'oled' },
} as const;
type Lng = keyof typeof READERS;

const PHONE = { width: 390, height: 844 };
const NARROW = { width: 320, height: 844 };
const DESK = { width: 1280, height: 1000 };

/** The controls the journey presses, by the names the page gives them. */
interface Names {
  layout: { label: string; list: string; cards: string; magazine: string };
  ai: { article_title: string; compare: string; passages_show: string; actions: ActionNames };
}
interface ActionNames {
  summarize: string;
  fact_check: string;
}
function namesIn(lng: Lng): Names {
  const locale = join(__dirname, '../../locales', lng, 'translation.json');
  return (JSON.parse(readFileSync(locale, 'utf8')) as { news: Names }).news;
}

/** An answer in the reader's language, with a figure in doubt in the blocks named by article. */
function answered(
  view: NewsAssistView,
  language: string,
  doubts: Record<number, readonly string[]>
): NewsAssistView {
  return {
    ...view,
    language,
    answer: view.answer ? { ...view.answer, language } : view.answer,
    sources: view.sources.map(source =>
      doubts[source.id]
        ? {
            ...source,
            marks: doubts[source.id].map(block_id => ({
              kind: 'figures' as const,
              block_id,
              original: '調査には1200人が参加しました。',
            })),
          }
        : source
    ),
  };
}

/** What LIA writes on a press: each answer given to its request, then to the page that reads it. */
function writes(...views: NewsAssistView[]): MockRoute[] {
  return [
    ...views.map(view => ({ url: `**/api/v1/news/assists/${view.job.job_id}`, json: view })),
    {
      url: '**/api/v1/news/assists',
      handler: route => {
        const { action } = route.request().postDataJSON() as NewsAssistCommand;
        return route.fulfill({ status: 202, json: views.find(view => view.action === action) });
      },
    },
  ];
}

/** Articles with a figure in doubt in the title, in the lead, in both, or in neither. */
function doubted(items: readonly NewsItem[]): NewsItem[] {
  const turns: NewsListedPart[][] = [['title'], ['preview'], [], ['title', 'preview']];
  return items.map((item, index) => ({ ...item, figures_to_check: turns[index % turns.length] }));
}

/** The articles whose sign disagrees with the words their card shows. */
async function disagreeing(page: Page, items: readonly NewsItem[], sign: string) {
  const wrong: string[] = [];
  for (const item of items) {
    const card = page.getByRole('article', { name: item.title ?? '', exact: true });
    const leadShown =
      !!item.preview && (await card.getByText(item.preview, { exact: true }).isVisible());
    const due = item.figures_to_check?.some(part => part === 'title' || leadShown) ?? false;
    const said = (await card.getByText(sign, { exact: true }).count()) > 0;
    if (said !== due) wrong.push(`${item.title}: ${said ? 'said' : 'silent'}`);
  }
  return wrong;
}

/**
 * What keeps a sign from being read: cut by its frame or by the window, words wider than it,
 * laid over other words — and a page it makes scroll sideways.
 */
async function misplaced(page: Page, sign: string): Promise<string[]> {
  return page.locator('main').evaluate((main, words) => {
    interface Box {
      left: number;
      top: number;
      right: number;
      bottom: number;
    }
    const meet = (a: Box, b: Box): Box => ({
      left: Math.max(a.left, b.left),
      top: Math.max(a.top, b.top),
      right: Math.min(a.right, b.right),
      bottom: Math.min(a.bottom, b.bottom),
    });
    const holds = (outer: Box, inner: Box) =>
      inner.left >= outer.left - 1 &&
      inner.top >= outer.top - 1 &&
      inner.right <= outer.right + 1 &&
      inner.bottom <= outer.bottom + 1;
    /** What the frames around an element let through. */
    const seenThrough = (element: Element | null): Box => {
      let seen: Box = { left: -1e6, top: -1e6, right: 1e6, bottom: 1e6 };
      for (let frame = element; frame; frame = frame.parentElement) {
        if (getComputedStyle(frame).overflowX !== 'visible')
          seen = meet(seen, frame.getBoundingClientRect());
      }
      return seen;
    };
    const defects: string[] = [];
    const wide = document.documentElement.scrollWidth;
    if (wide > window.innerWidth) defects.push(`the page is ${wide}px wide`);
    const signs = [...main.querySelectorAll('span')].filter(
      node => node.childElementCount === 0 && node.textContent === words
    );
    const others: Array<{ said: string; boxes: Box[] }> = [];
    const walker = document.createTreeWalker(main, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const parent = node.parentElement;
      const said = node.textContent?.trim() ?? '';
      if (!parent || !said || said === words || parent.closest('.sr-only')) continue;
      if (getComputedStyle(parent).visibility !== 'visible') continue;
      const range = document.createRange();
      range.selectNodeContents(node);
      const seen = seenThrough(parent);
      others.push({ said, boxes: [...range.getClientRects()].map(box => meet(box, seen)) });
    }
    for (const node of signs) {
      const box = node.getBoundingClientRect();
      if (node.scrollWidth > node.clientWidth + 1) defects.push('words wider than their sign');
      if (box.left < -1 || box.right > window.innerWidth + 1)
        defects.push(`a sign from ${Math.round(box.left)} to ${Math.round(box.right)}px`);
      if (!holds(seenThrough(node.parentElement), box)) defects.push('a sign cut by its frame');
      for (const other of others) {
        const over = other.boxes.some(one => {
          const common = meet(one, box);
          return common.right - common.left > 2 && common.bottom - common.top > 2;
        });
        if (over) defects.push(`a sign over « ${other.said.slice(0, 40)} »`);
      }
    }
    return defects;
  }, sign);
}

/** One surface read where it stands, then on the narrowest phone at twice the text's size. */
async function readSurface(page: Page, lng: Lng, surface: string, signs: number): Promise<void> {
  const { sign } = READERS[lng];
  const said = page.locator('main').getByText(sign, { exact: true });
  await expect(said, surface).toHaveCount(signs);
  const scan = await new AxeBuilder({ page }).include('main').analyze();
  expect.soft(scan.violations, `${surface}: axe`).toEqual([]);
  expect.soft(await misplaced(page, sign), surface).toEqual([]);
  await keepShot(page, `figure-sign-${surface}-${lng}.png`, { fullPage: true });

  await page.setViewportSize(NARROW);
  await page.evaluate(() => {
    document.documentElement.style.fontSize = '32px';
  });
  await expect(said.first(), surface).toBeVisible();
  expect.soft(await misplaced(page, sign), `${surface}: 320 px, text doubled`).toEqual([]);
  await keepShot(page, `figure-sign-${surface}-${lng}-large-text.png`, { fullPage: true });
  await page.evaluate(() => {
    document.documentElement.style.fontSize = '';
  });
  await page.setViewportSize(PHONE);
}

const pictures: MockRoute = {
  url: '**/api/v1/news/articles/*/image?*',
  handler: route => route.fulfill({ contentType: 'image/svg+xml', body: feedPicture(3) }),
};

for (const lng of Object.keys(READERS) as Lng[]) {
  const { sign, theme } = READERS[lng];
  const language = lng === 'zh' ? 'zh-CN' : lng;

  test.describe(`« ${sign} » (${lng})`, () => {
    test.beforeEach(async ({ page }) => {
      await page.setViewportSize(PHONE);
      await prepareTheme(page, theme);
    });

    test('stands with the words each layout of the page shows', async ({
      page,
      authenticate,
      mockApi,
    }) => {
      const names = namesIn(lng);
      const items = doubted(feedItems);
      const stories = doubted(magazineItems);
      let wide = false;
      await authenticate({ language: lng, theme, timezone: 'Europe/Paris' });
      await mockApi([
        ...newsRoutes(),
        pictures,
        {
          url: '**/api/v1/news/sources',
          handler: route => route.fulfill({ json: wide ? magazineSources : feedSources }),
        },
        {
          url: '**/api/v1/news/query',
          handler: route =>
            route.fulfill({
              json: { ...(wide ? magazinePage(stories) : { ...feedPage, items }), language },
            }),
        },
      ]);
      await page.goto(`/${lng}/dashboard/news`);
      const layouts = page.getByRole('group', { name: names.layout.label });
      const lead = page.getByText(items[1].preview ?? '', { exact: true });
      await layouts.getByRole('button', { name: names.layout.cards }).click();
      await expect(lead).toBeVisible();
      expect(await disagreeing(page, items, sign)).toEqual([]);
      await readSurface(page, lng, 'cards', 7);
      // A phone's list shows no lead, and says nothing of a doubt in it.
      await layouts.getByRole('button', { name: names.layout.list }).click();
      await expect(lead).toBeHidden();
      expect(await disagreeing(page, items, sign)).toEqual([]);
      await readSurface(page, lng, 'list', 5);

      // The desk's magazine: a story without its standfirst says nothing of a doubt in it.
      wide = true;
      await page.setViewportSize(DESK);
      await page.reload();
      await layouts.getByRole('button', { name: names.layout.magazine }).click();
      await expect(page.locator('[data-news-magazine]')).toBeVisible();
      for (const width of [DESK.width, 1024]) {
        await page.setViewportSize({ ...DESK, width });
        await expect(page.locator('main').getByText(sign, { exact: true }).first()).toBeVisible();
        expect(await disagreeing(page, stories, sign), `magazine at ${width}px`).toEqual([]);
        expect.soft(await misplaced(page, sign), `magazine at ${width}px`).toEqual([]);
        await keepShot(page, `figure-sign-magazine-${width}-${lng}.png`, { fullPage: true });
      }
    });

    test('stands with what LIA wrote from the feed', async ({ page, authenticate, mockApi }) => {
      const names = namesIn(lng);
      // Two of the nine articles read are in doubt, in their title and in their lead.
      const doubts = { 4: ['news_title', 'preview'], 9: ['news_title', 'preview'] };
      await authenticate({ language: lng, theme, timezone: 'Europe/Paris' });
      await mockApi([
        ...newsRoutes(true, [], true),
        pictures,
        { url: '**/api/v1/news/limits', json: { ...assistLimits, comparison_articles: 5 } },
        { url: '**/api/v1/news/sources', json: feedSources },
        { url: '**/api/v1/news/topics', json: [feedTopic] },
        { url: '**/api/v1/news/query', json: { ...feedPage, language, items: [] } },
        {
          url: '**/api/v1/news/assists/feed',
          json: feedAssists.map(assist => ({
            ...assist,
            current: assist.current ? answered(assist.current, language, doubts) : null,
          })),
        },
        ...writes(answered(feedComparison, language, doubts)),
      ]);
      await page.goto(`/${lng}/dashboard/news`);
      const main = page.locator('main');
      // The brief's sources, the event's articles, the followed subject's: two of each.
      await expect(main.getByText(sign, { exact: true })).toHaveCount(6);
      await main.getByRole('button', { name: names.ai.compare }).click();
      const passages = main.getByRole('button', { name: names.ai.passages_show });
      await expect(passages).toHaveCount(2);
      await passages.first().click();
      await passages.first().click();
      await expect(passages).toHaveCount(0);
      // With the comparison's three sources, and five passages quoted from the two leads.
      await readSurface(page, lng, 'readings', 14);
    });

    test('stands with an article’s passages and its claims', async ({
      page,
      authenticate,
      mockApi,
    }) => {
      const names = namesIn(lng);
      await authenticate({ language: lng, theme, timezone: 'Europe/Paris' });
      await mockApi([
        ...newsRoutes(true, [], true),
        { url: '**/api/v1/news/limits', json: assistLimits },
        {
          url: `**/api/v1/news/articles/${readingArticle}?*`,
          json: {
            ...readingView,
            is_read: true,
            metadata: readingView.metadata && { ...readingView.metadata, language },
            body: readingView.body && { ...readingView.body, language },
          },
        },
        ...writes(
          answered(assistView, language, { 1: ['ocean'] }),
          // The second claim and the opinion flagged are quoted from this block.
          answered(factClaimsView, language, { 1: ['b2'] }),
          answered(factCheckView, language, { 1: ['b2'] })
        ),
        { url: '**/api/v1/news/assists/history', json: { total: 0, items: [] } },
      ]);
      await page.goto(`/${lng}/dashboard/news/${readingArticle}?revision=${readingRevision}`);
      const panel = page.getByRole('region', { name: names.ai.article_title });
      await panel.getByRole('button', { name: names.ai.actions.summarize, exact: true }).click();
      await panel.getByRole('button', { name: names.ai.passages_show }).click();
      await readSurface(page, lng, 'passages', 2);
      await panel.getByRole('button', { name: names.ai.actions.fact_check, exact: true }).click();
      await expect(panel.getByText('National index, all households.')).toBeVisible();
      await readSurface(page, lng, 'claims', 2);
    });

    test('stands on the home and in the feed', async ({ page, authenticate, mockApi }) => {
      const user = await authenticate({ language: lng, theme, timezone: 'Europe/Paris' });
      const home = newsHome();
      const shown = home.cards.news?.data;
      if (!shown?.brief) throw new Error('The home fixture holds no News page');
      shown.brief = { ...shown.brief, language };
      shown.page = { ...shown.page, language, items: doubted(shown.page.items) };
      await mockApi([
        ...homeRoutes(user, home),
        ...newsRoutes(false),
        pictures,
        {
          url: '**/api/v1/briefing/preferences',
          json: { hidden: [], order: ['news'] },
        },
        {
          url: '**/api/v1/meetings/active',
          method: 'GET',
          handler: route => route.fulfill({ status: 204, body: '' }),
        },
      ]);
      await page.goto(`/${lng}/dashboard`);
      // The card shows titles alone: of its four articles, the two whose title is in doubt.
      await readSurface(page, lng, 'home', 2);

      const { routes, state } = feedApi();
      const news = FEED_CARDS.find(card => card.kind === 'news');
      if (!news) throw new Error('The feed fixture holds no News card');
      const reserved: ServerFeedCard = {
        ...news,
        item_key: '7d4e2b10-9a3c-4c55-8e21-0b6f5a2d9c32', // gitleaks:allow
        title: 'Two hundred night trains return on three European routes',
        facts: news.facts.map(fact => ({
          ...fact,
          values: { ...fact.values, figures_to_check: true },
        })),
      };
      state.arrived = [reserved];
      await mockApi(routes);
      await page.goto(`/${lng}/dashboard/feed`);
      await expect(page.getByRole('article', { name: reserved.title })).toContainText(sign);
      await readSurface(page, lng, 'feed', 1);
    });
  });
}

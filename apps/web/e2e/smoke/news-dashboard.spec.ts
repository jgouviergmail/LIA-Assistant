/** Passive News at home: exact totals, honest states, reflow and a native settings entry. */
import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';
import type { WorkbenchAvailability } from '../../src/lib/workbench/types';
import { test, expect } from '../fixtures';
import { homeBriefing, homeRoutes } from '../fixtures/dashboard-home';
import { newsRoutes } from '../fixtures/news';
import { FEED_BRIEF_LINES, feedBrief, feedItems, feedPicture } from '../fixtures/news-feed';
import {
  readingPage,
  readingTitle,
  readingArticle,
  readingRevision,
} from '../fixtures/news-reading';
import { keepShot } from '../fixtures/evidence';
import {
  BRIEFING_SECTION_NAMES,
  type BriefingResponse,
  type CardSection,
  type NewsData,
} from '../../src/types/briefing';

const browserErrors = new WeakMap<Page, string[]>();
test.beforeEach(async ({ page, mockApi }) => {
  const errors: string[] = [];
  browserErrors.set(page, errors);
  page.on('pageerror', error => errors.push(error.stack ?? error.message));
  page.on('console', message => {
    if (message.type() === 'error') errors.push(`${message.text()} ${message.location().url}`);
  });
  const availability: WorkbenchAvailability = {
    tools: [],
    limits: {
      page_size: 25,
      bulk_max_items: 25,
      download_max_bytes: 10000000,
      upload_max_bytes: 10000000,
      calendar_window_max_events: 500,
      send_undo_seconds: 5,
      draft_autosave_seconds: 10,
      search_max_chars: 300,
      assist_text_max_chars: 20000,
      assist_instruction_max_chars: 1000,
    },
  };
  await mockApi([
    { url: '**/api/v1/workbench', json: availability },
    {
      url: '**/api/v1/meetings/active',
      method: 'GET',
      handler: route => route.fulfill({ status: 204, body: '' }),
    },
  ]);
});
test.afterEach(async ({ page }) => {
  expect(browserErrors.get(page)).toEqual([]);
});

function newsCard(): CardSection<NewsData> {
  return {
    status: 'ok',
    generated_at: '2026-12-01T10:00:00Z',
    from_cache: false,
    error_code: null,
    error_message: null,
    last_attempt_at: null,
    stale_generated_at: null,
    data: {
      collection: 'paused',
      page: {
        ...readingPage,
        unread: 99,
        total: 105,
        unsearchable: 20,
        // Of those, two refusals nothing will retry by itself (production, 2026-12-13).
        untranslatable: 2,
        // The newest articles as the feed draws them: the first pictured, one without a picture.
        items: [readingPage.items[0], ...feedItems.slice(1, 4)].map((item, index) => ({
          ...item,
          has_image: index !== 2,
        })),
      },
      brief: feedBrief,
      sources: {
        total: 4,
        paused: 1,
        unavailable: 2,
        unread: 1,
        last_success_at: '2026-12-01T09:00:00Z',
      },
    },
  };
}

function newsHome(): BriefingResponse {
  const bundle = homeBriefing();
  for (const name of BRIEFING_SECTION_NAMES) {
    const section = bundle.cards[name];
    if (section) {
      section.status = 'hidden';
      section.data = null;
    }
  }
  bundle.cards.news = newsCard();
  bundle.greeting = { text: 'Good morning.', generated_at: '2026-12-01T10:00:00Z', usage: null };
  bundle.synthesis = null;
  return bundle;
}

for (const width of [320, 390, 1280]) {
  test(`News home remains passive and readable at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    const user = await authenticate({ language: 'en', timezone: 'Pacific/Honolulu' });
    await mockApi([...homeRoutes(user, newsHome()), ...newsRoutes(false)]);
    const reads: string[] = [];
    let textReads = 0;
    page.on('request', request => {
      const path = new URL(request.url()).pathname;
      if (path.includes('/api/v1/news/')) reads.push(path.replace(/^.*\/api\/v1\/news\//, ''));
      if (request.url().includes('/briefing/text')) textReads++;
    });
    await mockApi([
      {
        url: '**/api/v1/briefing/preferences',
        json: { hidden: BRIEFING_SECTION_NAMES.filter(n => n !== 'news'), order: ['news'] },
      },
      { url: '**/api/v1/briefing/sections/news/refresh', method: 'POST', json: newsCard() },
      { url: '**/api/v1/news/query', json: readingPage },
      {
        url: '**/api/v1/news/articles/*/image?*',
        handler: route => route.fulfill({ contentType: 'image/svg+xml', body: feedPicture(2) }),
      },
    ]);
    await page.goto('/en/dashboard');
    const card = page.getByRole('region', { name: 'News', exact: true });
    await expect(card).toBeVisible();
    // The card opens on how many articles wait, a link to exactly those.
    const unread = card.getByRole('link', { name: '99 unread articles', exact: true });
    await expect(unread).toBeVisible();
    // LIA's newest brief: its first points, and how many the feed still holds.
    const brief = card.getByRole('region', { name: 'The essentials' });
    // Each point is a line beside the picture of its article, and opens that article.
    const line = brief.getByRole('link', { name: FEED_BRIEF_LINES[0], exact: true });
    await expect(line).toHaveAttribute('href', new RegExp(`/en/dashboard/news/${feedItems[3].id}`));
    await expect(
      brief.getByRole('listitem').filter({ hasText: FEED_BRIEF_LINES[0] }).locator('img')
    ).toHaveJSProperty('complete', true);
    await expect(brief.getByText(FEED_BRIEF_LINES[1])).toBeVisible();
    await expect(brief.getByText(FEED_BRIEF_LINES[2])).toHaveCount(0);
    await expect(brief.getByRole('link', { name: 'Read on (3 more points)' })).toHaveAttribute(
      'href',
      '/en/dashboard/news'
    );
    // Its icon opens the News page (owner, 2026-12-02).
    await expect(
      card.getByRole('link', { name: 'Open the News page', exact: true })
    ).toHaveAttribute('href', '/en/dashboard/news');
    await expect(card.getByText('Sources temporarily unavailable: 2')).toBeVisible();
    // What waits for a translation, and what only the person can retry, said apart.
    await expect(card.getByText('Articles awaiting preparation: 18')).toBeVisible();
    await expect(card.getByText('Articles whose translation failed: 2')).toBeVisible();
    await keepShot(card, `news-card-split-${width}.png`);
    const first = card.getByRole('link', { name: readingTitle, exact: true });
    await expect(first).toHaveAttribute(
      'href',
      `/en/dashboard/news/${readingArticle}?revision=${readingRevision}`
    );
    // Its source and hour are read after the title, in the account's time zone (Honolulu).
    await expect(first.locator('time')).toHaveText('10:30 PM Nov 30, 2026');
    await expect(first.locator('img')).toHaveJSProperty('complete', true);
    // What has no picture wears the neutral cover, as in the feed: one article of the list,
    // and the brief's second point, whose articles declared none.
    await expect(card.locator('[data-news-cover="placeholder"]:visible')).toHaveCount(2);
    await expect(card.getByRole('link', { name: 'Saved', exact: true })).toHaveAttribute(
      'href',
      '/en/dashboard/news?view=saved'
    );
    await expect(card.getByRole('link', { name: 'My sources', exact: true })).toHaveAttribute(
      'href',
      '/en/dashboard/settings?section=news'
    );
    // No title of the card is underlined, at rest or under the pointer.
    await first.hover();
    expect(
      await card
        .locator('a')
        .evaluateAll(
          links => links.filter(link => getComputedStyle(link).textDecorationLine !== 'none').length
        )
    ).toBe(0);
    await expect.poll(() => textReads).toBe(1);
    await card.getByRole('button', { name: /Refresh/ }).click();
    await expect(card).toHaveAttribute('aria-busy', 'false');
    expect(textReads).toBe(1);
    // The home reads nothing of News but the pictures of the articles it shows: no feed, no
    // preparation, no model.
    expect(reads.filter(path => !/^articles\/[^/]+\/image$/.test(path))).toEqual([]);
    expect(new Set(reads).size).toBe(3);
    await page.evaluate(() => {
      document.documentElement.style.fontSize = '32px';
    });
    await expect(card.getByRole('link', { name: readingTitle, exact: true })).toBeVisible();
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)
    ).toBe(true);
    const outside = await card.locator('a').evaluateAll(nodes =>
      nodes.flatMap(node => {
        const bounds = node.getBoundingClientRect();
        // The words a reader sees: a screen reader's own sentence (`sr-only`, the card icon's
        // name since 2026-12-02) is clipped by design.
        const walker = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
        const rects: DOMRect[] = [];
        for (let text = walker.nextNode(); text; text = walker.nextNode()) {
          if (text.parentElement?.closest('.sr-only')) continue;
          const range = document.createRange();
          range.selectNodeContents(text);
          rects.push(...range.getClientRects());
        }
        return rects.some(rect => rect.left < bounds.left - 1 || rect.right > bounds.right + 1)
          ? [node.textContent]
          : [];
      })
    );
    expect(outside).toEqual([]);
    if (width < 640) {
      const body = card.getByRole('group', { name: 'News', exact: true });
      expect(await body.evaluate(node => node.scrollHeight <= node.clientHeight + 1)).toBe(true);
    }
    expect(
      (await new AxeBuilder({ page }).include('[role="region"][aria-label="News"]').analyze())
        .violations
    ).toEqual([]);
    await page.evaluate(() => {
      document.documentElement.style.fontSize = '';
    });
    await keepShot(card, `news-dashboard-${width}.png`);
    await unread.click();
    await expect(page).toHaveURL(/\/en\/dashboard\/news\?read=unread$/);
    await expect(page.getByRole('heading', { name: 'News', exact: true })).toBeVisible();
  });
}

test('a first News source is discoverable in the native setup line', async ({
  page,
  authenticate,
  mockApi,
}) => {
  const user = await authenticate({ language: 'en' });
  const bundle = newsHome();
  bundle.cards.news = {
    ...newsCard(),
    status: 'not_configured',
    data: null,
    error_code: 'news_sources_not_configured',
  };
  await mockApi([...homeRoutes(user, bundle), ...newsRoutes()]);
  await mockApi([
    {
      url: '**/api/v1/briefing/preferences',
      json: { hidden: [], order: [...BRIEFING_SECTION_NAMES] },
    },
  ]);
  await page.goto('/en/dashboard');
  const setup = page.getByRole('link', { name: 'Set up the My sources card', exact: true });
  await expect(setup).toBeVisible();
  await setup.click();
  await expect(page).toHaveURL(/section=news/);
  await expect(page.locator('#settings-section-news')).toBeVisible();
});

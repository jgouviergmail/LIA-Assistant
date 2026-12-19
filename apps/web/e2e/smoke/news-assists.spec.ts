/**
 * LIA in News, through the real interface: what was written is read for nothing, and a model
 * is asked only by a press — in an article, under an event, and on what the page shows.
 */
import AxeBuilder from '@axe-core/playwright';
import { test, expect } from '../fixtures';
import { appConfig } from '../fixtures/dashboard-shell';
import { newsRoutes } from '../fixtures/news';
import {
  readingArticle,
  readingRevision,
  readingText,
  readingView,
} from '../fixtures/news-reading';
import {
  ASSIST_QUOTES,
  assistLimits,
  assistView,
  explainPage,
  explainView,
} from '../fixtures/news-assists';
import {
  FEED_BRIEF_LINES,
  feedAssists,
  feedComparison,
  feedDigest,
  feedItems,
  feedPage,
  feedPicture,
  feedSources,
  feedTopic,
} from '../fixtures/news-feed';
import { keepShot } from '../fixtures/evidence';
import type { NewsAssistCommand, NewsAssistView } from '../../src/types/news';

const ANSWER = 'These local observations do not establish a global trend.';
const noOverflow = (page: import('@playwright/test').Page) =>
  page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);

for (const width of [320, 390, 1280]) {
  test(`LIA beside an article asks only on a press and shows its sources at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await authenticate({ language: 'en', timezone: 'Europe/Paris' });
    await mockApi(newsRoutes(true, [], true));
    const sent: NewsAssistCommand[] = [];
    const question: NewsAssistView = {
      ...assistView,
      action: 'question',
      job: { ...assistView.job, job_id: 'aa7c3799-bf14-4252-84d0-76e315f2c99e' },
      answer: { language: 'en', absent: true, points: [], groups: [], matches: [] },
    };
    await mockApi([
      { url: '**/api/v1/news/limits', json: assistLimits },
      {
        url: `**/api/v1/news/articles/${readingArticle}?*`,
        json: { ...readingView, is_read: true, has_image: true },
      },
      {
        url: '**/api/v1/news/articles/*/image?*',
        handler: route => route.fulfill({ contentType: 'image/svg+xml', body: feedPicture(0) }),
      },
      {
        url: '**/api/v1/news/assists/history',
        json: {
          total: 1,
          items: [
            {
              job_id: assistView.job.job_id,
              action: 'explain',
              question: null,
              scope: 'body',
              state: 'succeeded',
              created_at: '2026-11-30T18:00:00Z',
            },
          ],
        },
      },
      { url: `**/api/v1/news/assists/${assistView.job.job_id}`, json: assistView },
      { url: `**/api/v1/news/assists/${explainView.job.job_id}`, json: explainView },
      { url: `**/api/v1/news/assists/${question.job.job_id}`, json: question },
      {
        url: '**/api/v1/news/assists',
        handler: async route => {
          const command: NewsAssistCommand = route.request().postDataJSON();
          sent.push(command);
          const answers = { question, explain: explainView };
          await route.fulfill({
            status: 202,
            json: answers[command.action as keyof typeof answers] ?? assistView,
          });
        },
      },
    ]);
    await page.goto(`/en/dashboard/news/${readingArticle}?revision=${readingRevision}`);
    const panel = page.getByRole('region', { name: 'LIA and this article' });
    await expect(panel).toBeVisible();
    const offered = panel.getByRole('group', { name: 'LIA and this article' }).getByRole('button');
    await expect(offered).toHaveText(['In brief', 'Explain', 'Check the facts', 'Ask a question']);
    // What the first two do is said before a press: an explanation searches the web.
    await expect(
      panel.getByText(/with web searches and what the model knows itself/)
    ).toBeVisible();
    expect(sent).toHaveLength(0);

    // On a wide page the panel stands beside the text; otherwise before it.
    const text = page.getByText(readingText, { exact: true });
    const [panelBox, textBox] = [await panel.boundingBox(), await text.boundingBox()];
    if (width >= 1280) expect(panelBox!.x).toBeGreaterThan(textBox!.x + textBox!.width - 1);
    else expect(panelBox!.y).toBeLessThan(textBox!.y);

    await panel.getByRole('button', { name: 'In brief', exact: true }).click();
    await expect(panel.getByText(ANSWER, { exact: true })).toBeVisible();
    expect(sent).toHaveLength(1);
    expect(sent[0]).toMatchObject({ action: 'summarize', refs: [readingView.ref], scope: 'body' });
    // The quoted passages are one press away; the cost is said.
    await expect(panel.getByText(readingText, { exact: true })).toHaveCount(0);
    // « In brief » is a list of the article's facts, one per line.
    await expect(panel.getByRole('listitem').filter({ hasText: ANSWER })).toHaveCount(1);
    await panel.getByRole('button', { name: 'Show the passages' }).click();
    await expect(panel.locator('q')).toHaveText([...ASSIST_QUOTES]);
    await expect(panel.getByText('From 1 article')).toBeVisible();
    await expect(panel.getByText(/0\.002/)).toBeVisible();

    // « Explain » reads in three parts — the subject's context, the information itself, where
    // it may lead (the owner's method, 2026-12-05) — and names the page its context comes from.
    await panel.getByRole('button', { name: 'Explain', exact: true }).click();
    await expect(panel.getByRole('heading', { level: 4 })).toHaveText([
      'The subject’s context',
      'The information',
      'Outlook',
    ]);
    // What the model adds of its own stands apart from what is quoted, and says whose it is:
    // what it knows with the context, the scenarios it foresees with the outlook.
    const known = panel.getByRole('group', { name: 'What the model knows of the subject' });
    await expect(
      known.getByText(/only a long series separates a trend from a season/)
    ).toBeVisible();
    await expect(
      known.getByText(/stops at its training date and is not verified here/)
    ).toBeVisible();
    const foreseen = panel.getByRole('group', { name: 'Scenarios the model foresees' });
    await expect(foreseen.getByRole('listitem')).toHaveCount(2);
    await expect(foreseen.getByText(/neither facts nor sourced forecasts/)).toBeVisible();
    await expect(known.getByRole('link')).toHaveCount(0);
    // A part is the section its heading opens.
    const part = (name: string) =>
      panel.getByRole('heading', { level: 4, name, exact: true }).locator('..');
    // The context under the dimension each piece tells, in the listed order.
    await expect(part('The subject’s context').getByRole('heading', { level: 5 })).toHaveText([
      'Science',
      'Environment',
    ]);
    // The information said plainly, as the article states it, then decoded; the model's
    // reading between the lines framed as its own.
    const information = part('The information');
    await expect(information.getByRole('heading', { level: 5 })).toHaveText([
      'In plain words',
      'What the article says',
      'Decoding',
    ]);
    await expect(
      information.getByRole('group', { name: 'Between the lines, as the model reads it' })
    ).toContainText('answers in advance');
    // The outlook's frames in their reading order, whatever order the model wrote them in.
    const frames = part('Outlook').getByRole('group');
    const order = [
      'Possible consequences, as the model sees them',
      'Scenarios the model foresees',
      'Worth following, according to the model',
      'The model’s view',
    ];
    await expect(frames).toHaveCount(order.length);
    for (const [index, name] of order.entries()) {
      await expect(frames.nth(index)).toHaveAccessibleName(name);
    }
    expect(sent).toHaveLength(2);
    expect(sent[1]).toMatchObject({ action: 'explain', refs: [readingView.ref], scope: 'body' });
    // The page quoted opens outside LIA, in a new tab; the page the search read without
    // using is no source.
    const quoted = panel.getByRole('list', { name: 'Web pages quoted' }).getByRole('link');
    await expect(quoted).toHaveCount(1);
    await expect(quoted).toHaveAttribute('href', explainPage.url);
    await expect(quoted).toHaveAttribute('target', '_blank');
    await expect(quoted).toHaveAttribute('rel', 'noopener noreferrer');
    await expect(quoted).toHaveAccessibleName(/coastal-institute\.example.*opens in a new tab/);
    // What became of the search is said: pages LIA quotes and did not verify.
    await expect(panel.getByText(/Context drawn from 2 web pages/)).toBeVisible();
    await expect(panel.getByText(/LIA has not verified/)).toBeVisible();
    expect(await noOverflow(page)).toBe(true);
    // Beside the text, a panel longer than the article's head opens no hole in the article:
    // the first paragraph still follows the picture.
    if (width >= 1280) {
      const picture = await page.getByRole('article').locator('img').first().boundingBox();
      const paragraph = await text.boundingBox();
      expect(paragraph!.y - (picture!.y + picture!.height)).toBeLessThan(48);
    }
    await panel.scrollIntoViewIfNeeded();
    await keepShot(page, `news-explain-${width}.png`, { fullPage: true });

    // What was already asked is read again without a new act.
    await panel.getByRole('button', { name: /^Explain ·/ }).click();
    await expect(panel.getByText(ANSWER, { exact: true })).toBeVisible();
    expect(sent).toHaveLength(2);

    // A question is asked in a field of its own; an answer the article does not hold is said so.
    const ask = panel.getByRole('button', { name: 'Ask a question', exact: true });
    await ask.click();
    await expect(ask).toHaveAttribute('aria-expanded', 'true');
    const field = panel.getByRole('textbox', { name: 'Your question about this article' });
    await expect(field).toBeFocused();
    await field.fill('Who financed the study?');
    await panel.getByRole('button', { name: 'Ask', exact: true }).click();
    await expect(
      panel.getByText('The article does not hold the answer to this question.')
    ).toBeVisible();
    expect(sent).toHaveLength(3);
    expect(sent[2]).toMatchObject({ action: 'question', question: 'Who financed the study?' });
    expect(page.url()).not.toContain('financed');

    await page.evaluate(() => {
      document.documentElement.style.fontSize = '24px';
    });
    expect(await noOverflow(page)).toBe(true);
    for (const chip of await offered.all()) {
      const fits = await chip.evaluate(element => {
        const box = element.getBoundingClientRect();
        const parent = element.parentElement!.getBoundingClientRect();
        return box.left >= parent.left - 1 && box.right <= parent.right + 1;
      });
      expect(fits).toBe(true);
    }
    expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
    await page.evaluate(() => {
      document.documentElement.style.fontSize = '';
      window.scrollTo(0, 0);
    });
    await keepShot(page, `news-assist-${width}.png`, { fullPage: true });
  });
}

/** The width a text is read at (`--container-reading`), in pixels. */
const READING = 1024;

for (const ai of [true, false]) {
  test(`an article's sheet on a wide window ${ai ? 'runs the page beside LIA' : 'keeps the reading width without LIA'}`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width: 1920, height: 1000 });
    await authenticate({ language: 'en', timezone: 'Europe/Paris' });
    await mockApi(newsRoutes(true, [], ai));
    await mockApi([
      { url: '**/api/v1/news/limits', json: assistLimits },
      {
        url: `**/api/v1/news/articles/${readingArticle}?*`,
        json: { ...readingView, is_read: true, has_image: true },
      },
      {
        url: '**/api/v1/news/articles/*/image?*',
        handler: route => route.fulfill({ contentType: 'image/svg+xml', body: feedPicture(0) }),
      },
      { url: '**/api/v1/news/assists/history', json: { total: 0, items: [] } },
    ]);
    // An instance that does not publish the section's AI at all: switched off, its records
    // stay readable and its column stays.
    if (!ai)
      await mockApi([
        {
          url: '**/api/v1/config',
          json: {
            ...appConfig,
            features: { ...appConfig.features, news_enabled: true },
            capabilities: { news: { enabled: true, family: 'knowledge' } },
          },
        },
      ]);
    await page.goto(`/en/dashboard/news/${readingArticle}?revision=${readingRevision}`);
    const sheet = page.locator('main article').first();
    const text = page.getByText(readingText, { exact: true });
    await expect(text).toBeVisible();
    // The illustration is decorative (an empty alternative): it is held by its element.
    const picture = sheet.locator('img').first();
    await expect(picture).toBeVisible();
    const [sheetBox, textBox, pictureBox, mainBox] = [
      await sheet.boundingBox(),
      await text.boundingBox(),
      await picture.boundingBox(),
      await page.locator('main').boundingBox(),
    ];
    // The words and the picture keep the width a text is read at, whatever the window.
    expect(textBox!.width).toBeLessThanOrEqual(READING);
    expect(pictureBox!.width).toBeLessThanOrEqual(READING);
    const panel = page.getByRole('region', { name: 'LIA and this article' });
    if (ai) {
      // The sheet runs the page, as the other screens do; what the window has beyond the
      // text goes to LIA's column, beside it.
      const panelBox = await panel.boundingBox();
      expect(sheetBox!.width).toBeGreaterThan(mainBox!.width - 2 * 64);
      expect(textBox!.width).toBeGreaterThan(READING - 2 * 48);
      expect(panelBox!.x).toBeGreaterThan(textBox!.x + textBox!.width - 1);
      expect(panelBox!.width).toBeGreaterThan(400);
      expect(panelBox!.x + panelBox!.width).toBeLessThanOrEqual(sheetBox!.x + sheetBox!.width);
      // Always in sight, and scrolled on its own (owner, 2026-12-05): its end never waits for
      // the article's.
      const column = panel.locator('xpath=ancestor::aside[1]');
      const held = await column.evaluate(node => {
        const css = getComputedStyle(node);
        return { position: css.position, overflow: css.overflowY, max: parseFloat(css.maxHeight) };
      });
      expect(held).toEqual({
        position: 'sticky',
        overflow: 'auto',
        max: page.viewportSize()!.height - 96,
      });
    } else {
      // With no such column nothing would fill the rest: the sheet is the reading width,
      // centred in the page.
      await expect(panel).toHaveCount(0);
      expect(sheetBox!.width).toBeLessThanOrEqual(READING);
      const left = sheetBox!.x - mainBox!.x;
      const right = mainBox!.x + mainBox!.width - (sheetBox!.x + sheetBox!.width);
      expect(Math.abs(left - right)).toBeLessThan(2);
    }
    expect(await noOverflow(page)).toBe(true);
    await keepShot(page, `news-reader-1920-${ai ? 'lia' : 'plain'}.png`);
  });
}
for (const width of [390, 1280]) {
  test(`The essentials are read for nothing and compare only when asked at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await authenticate({ language: 'en', timezone: 'Europe/Paris' });
    await mockApi(newsRoutes(true, [], true));
    const sent: NewsAssistCommand[] = [];
    const point: NewsAssistView = {
      ...feedDigest,
      job: { ...feedDigest.job, job_id: '0d1c2b3a-0000-4000-8000-000000000009' },
      covered_articles: feedItems.length,
      total_articles: feedItems.length,
    };
    await mockApi([
      { url: '**/api/v1/news/limits', json: { ...assistLimits, comparison_articles: 5 } },
      { url: '**/api/v1/news/sources', json: feedSources },
      { url: '**/api/v1/news/topics', json: [feedTopic] },
      { url: '**/api/v1/news/query', json: feedPage },
      {
        url: '**/api/v1/news/articles/*/image?*',
        handler: async route => {
          const index = feedItems.findIndex(item => route.request().url().includes(item.id));
          await route.fulfill({ contentType: 'image/svg+xml', body: feedPicture(index) });
        },
      },
      { url: '**/api/v1/news/assists/feed', json: feedAssists },
      { url: `**/api/v1/news/assists/${feedComparison.job.job_id}`, json: feedComparison },
      { url: `**/api/v1/news/assists/${point.job.job_id}`, json: point },
      {
        url: '**/api/v1/news/assists',
        handler: async route => {
          const command: NewsAssistCommand = route.request().postDataJSON();
          sent.push(command);
          await route.fulfill({
            status: 202,
            json: command.action === 'compare' ? feedComparison : point,
          });
        },
      },
    ]);
    await page.goto('/en/dashboard/news');
    // The card's name says which day the essentials are those of.
    const essentials = page.getByRole('region', { name: 'The essentials of the last 24 hours' });
    // A line of the brief is the link to the article it rests on, pictured beside it.
    const line = essentials.getByRole('link', { name: FEED_BRIEF_LINES[0], exact: true });
    await expect(line).toHaveAttribute('href', new RegExp(`/en/dashboard/news/${feedItems[3].id}`));
    // A filter's inner locator is read from the row itself: the row is found by its words.
    const row = essentials.getByRole('listitem').filter({ hasText: FEED_BRIEF_LINES[0] });
    await expect(row.locator('img')).toHaveJSProperty('complete', true);
    await expect(row.locator('[data-news-cover="placeholder"]')).toHaveCount(0);
    // One line per sentence: the second sentence of a point starts under the first.
    const sentences = essentials.getByRole('link', { name: FEED_BRIEF_LINES[1] }).locator('span');
    await expect(sentences).toHaveText([
      'The grid operator warns of a tight January if the cold lasts.',
      'The central bank points at energy prices too.',
    ]);
    const [above, below] = [
      await sentences.nth(0).boundingBox(),
      await sentences.nth(1).boundingBox(),
    ];
    expect(below!.y).toBeGreaterThanOrEqual(above!.y + above!.height - 1);
    // That point rests on two articles of one publisher: two links, each saying its title;
    // neither is pictured, so the line wears the neutral cover.
    const cited = essentials.getByRole('list', { name: 'Articles cited' }).nth(1).getByRole('link');
    await expect(cited).toHaveText([
      /^Open Economy Review Grid operator warns/,
      /^Open Economy Review Central bank holds/,
    ]);
    await expect(cited.nth(0)).toHaveAccessibleName(/^Open Economy Review, Grid operator warns/);
    await expect(cited.nth(1)).toHaveAccessibleName(/^Open Economy Review, Central bank holds/);
    await expect(
      essentials
        .getByRole('listitem')
        .filter({ hasText: 'The grid operator warns' })
        .locator('[data-news-cover="placeholder"]')
    ).toHaveCount(1);
    // A brief of the day it is shown in says nothing of its age.
    await expect(essentials.getByRole('note')).toHaveCount(0);
    const events = essentials.getByRole('region', { name: 'One event, several sources' });
    await expect(events.getByText('A tight winter for the power grid')).toBeVisible();
    const subjects = essentials.getByRole('region', { name: 'Your topics in the feed' });
    await expect(subjects.getByText('Energy', { exact: true })).toBeVisible();
    await expect(subjects.getByText(/financed by the grid fund/)).toBeVisible();
    // The person's topics first — the left column on a wide page, above on a phone — then the
    // events several sources tell (owner, 2026-12-15).
    const [topicsBox, eventsBox] = [await subjects.boundingBox(), await events.boundingBox()];
    if (width >= 1280) {
      expect(topicsBox!.x + topicsBox!.width).toBeLessThanOrEqual(eventsBox!.x + 1);
      expect(Math.abs(topicsBox!.y - eventsBox!.y)).toBeLessThan(2);
    } else {
      expect(topicsBox!.y + topicsBox!.height).toBeLessThanOrEqual(eventsBox!.y + 1);
    }
    expect(sent).toHaveLength(0);
    await keepShot(page, `news-essentials-${width}.png`, { fullPage: true });

    // A comparison is a paid act of its own: asked by its button, sorted by what it found.
    // Pressed from the keyboard, the button gives way to the comparison and hands the
    // keyboard on inside the event, never to the page.
    await events.getByRole('button', { name: 'Compare the sources' }).focus();
    await page.keyboard.press('Enter');
    await expect(events.getByText('What the sources agree on')).toBeVisible();
    await expect(events.getByText('Where they differ')).toBeVisible();
    await expect(events.getByText('What one leaves out')).toBeVisible();
    expect(sent).toHaveLength(1);
    expect(sent[0]).toMatchObject({ action: 'compare', scope: 'preview' });
    expect(sent[0].refs).toEqual([feedItems[2].ref, feedItems[3].ref, feedItems[8].ref]);
    await expect(events.getByRole('button', { name: 'Compare the sources' })).toHaveCount(0);
    await expect(events.locator(':focus')).toHaveCount(1);
    expect(await noOverflow(page)).toBe(true);
    await events.scrollIntoViewIfNeeded();
    await keepShot(page, `news-comparison-${width}.png`, { fullPage: true });

    // « Sum up » reads the previews of the articles the page shows.
    const sumUp = page.getByRole('button', { name: 'Sum up', exact: true });
    await expect(sumUp).toHaveAttribute(
      'title',
      `A summary, on request, of the ${feedItems.length} articles shown here: your filters decide which.`
    );
    // Its mark alone, on the search's own line with the filters, a phone's included; the
    // layouts stand in the page's head, right before the way to the settings (owner,
    // 2026-12-02).
    await expect(sumUp).toHaveText('');
    const middle = async (name: 'search' | 'sum' | 'filters' | 'layouts' | 'settings') => {
      const box = await {
        search: page.getByRole('searchbox', { name: 'Search the articles' }),
        sum: sumUp,
        filters: page.getByRole('button', { name: /^Filters/ }),
        layouts: page.getByRole('group', { name: 'Layout' }),
        settings: page.getByRole('link', { name: 'News settings' }),
      }[name].boundingBox();
      return { y: box!.y + box!.height / 2, left: box!.x, right: box!.x + box!.width };
    };
    const [search, sum, filters] = [
      await middle('search'),
      await middle('sum'),
      await middle('filters'),
    ];
    expect(Math.abs(sum.y - search.y)).toBeLessThan(4);
    expect(Math.abs(filters.y - search.y)).toBeLessThan(4);
    expect(search.right).toBeLessThanOrEqual(sum.left);
    expect(sum.right).toBeLessThanOrEqual(filters.left);
    const [layouts, settings] = [await middle('layouts'), await middle('settings')];
    expect(Math.abs(layouts.y - settings.y)).toBeLessThan(4);
    expect(layouts.right).toBeLessThanOrEqual(settings.left);
    expect(await noOverflow(page)).toBe(true);
    // The narrowest phone keeps the line too, at the reader's own text size.
    await page.setViewportSize({ width: 320, height: 800 });
    const [narrowSearch, narrowFilters] = [await middle('search'), await middle('filters')];
    expect(Math.abs(narrowFilters.y - narrowSearch.y)).toBeLessThan(4);
    expect(Math.abs((await middle('sum')).y - narrowSearch.y)).toBeLessThan(4);
    expect(await noOverflow(page)).toBe(true);
    await page.setViewportSize({ width, height: 900 });
    await page.getByRole('heading', { level: 1, name: 'News' }).scrollIntoViewIfNeeded();
    await keepShot(page, `news-head-${width}.png`);
    // The bar's own line, with the first articles under it.
    await page
      .getByRole('searchbox', { name: 'Search the articles' })
      .evaluate(node => node.scrollIntoView({ block: 'start' }));
    await page.mouse.wheel(0, -96);
    await keepShot(page, `news-bar-${width}.png`);
    await sumUp.click();
    // Its title says its own perimeter: the articles the page shows, not the feed's day.
    const pointPanel = page.getByRole('region', {
      name: `A point on the ${feedItems.length} articles shown`,
    });
    await expect(pointPanel.getByText(FEED_BRIEF_LINES[0], { exact: true })).toBeVisible();
    expect(sent).toHaveLength(2);
    expect(sent[1]).toMatchObject({ action: 'digest', scope: 'preview' });
    expect(sent[1].refs).toEqual(feedItems.map(item => item.ref));
    await pointPanel.getByRole('button', { name: 'Close the point' }).press('Enter');
    await expect(pointPanel).toHaveCount(0);
    expect(await page.evaluate(() => document.activeElement === document.body)).toBe(false);

    // Folded, the card stays folded on this device and reads nothing.
    const fold = essentials.getByRole('button', { name: 'The essentials' });
    await fold.click();
    await expect(fold).toHaveAttribute('aria-expanded', 'false');
    await page.reload();
    await expect(page.getByRole('article').first()).toBeVisible();
    await expect(
      page.getByRole('region', { name: 'The essentials' }).getByRole('button', {
        name: 'The essentials',
      })
    ).toHaveAttribute('aria-expanded', 'false');
    expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
  });
}

test('The essentials keep the last written brief while a new one fails, and say what is off', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'en' });
  await mockApi(newsRoutes(true, [], true));
  let reads = 0;
  let assists: unknown[] = [
    {
      action: 'digest',
      current: { ...feedDigest, answer: null, job: { ...feedDigest.job, state: 'failed' } },
      // Written on an earlier day: kept on screen, and said so.
      previous: { ...feedDigest, created_at: '2026-11-20T09:05:00Z' },
    },
  ];
  await mockApi([
    { url: '**/api/v1/news/limits', json: assistLimits },
    { url: '**/api/v1/news/query', json: feedPage },
    {
      url: '**/api/v1/news/assists/feed',
      handler: async route => {
        reads++;
        await route.fulfill({ json: assists });
      },
    },
  ]);
  await page.goto('/en/dashboard/news');
  const essentials = page.getByRole('region', { name: 'The essentials' });
  await expect(essentials.getByText(FEED_BRIEF_LINES[0], { exact: true })).toBeVisible();
  await expect(essentials.getByRole('note')).toHaveText(
    'Written more than 24 hours ago: nothing newer yet.'
  );
  expect(reads).toBeGreaterThan(0);
  // Nothing switched on: the card says what LIA can write, and where to choose it.
  assists = [];
  await page.reload();
  await expect(
    page.getByRole('region', { name: 'The essentials' }).getByRole('link', {
      name: 'Choose in the settings',
    })
  ).toBeVisible();
});

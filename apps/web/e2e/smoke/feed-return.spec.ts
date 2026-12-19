/**
 * The feed's search and its round trip through a card (ADR-422 amendment 2026-12-17), in a
 * browser: a search narrows the cards to those that say the words and marks them; a card opened,
 * its page left by the frame's way back or by the browser's back, and the feed comes back to the
 * card at the height it stood, with the words as they were left — at 390 px and 1280 px, the
 * frame's way back clean for axe. The API is the server's answers (`fixtures/feed.ts`).
 */
import AxeBuilder from '@axe-core/playwright';
import type { Locator, Page } from '@playwright/test';

import { expect, idleNotificationStream, test, waitForHydration } from '../fixtures';
import { keepShot } from '../fixtures/evidence';
import { feedApi } from '../fixtures/feed';
import type { HealthMetricsAggregateResponse } from '../../src/hooks/useHealthMetrics';
import { expectNoOverflow } from './overflow-report';

/** The page's present, fixed: 10:10 in Paris, ten minutes after the feed's update. */
const NOW = new Date('2026-12-14T09:10:00Z');

const AGGREGATE: HealthMetricsAggregateResponse = {
  period: 'day',
  from_ts: '2026-12-13T00:00:00Z',
  to_ts: '2026-12-14T00:00:00Z',
  averages: { heart_rate_avg: 64, steps_per_day_avg: 8400 },
  points: [],
};

/** What the health page reads, so the destination of the health card is whole. */
const HEALTH_ROUTES = [
  { url: '**/api/v1/health-metrics/aggregate*', json: AGGREGATE },
  { url: '**/api/v1/health-metrics/tokens', json: { tokens: [] } },
];

async function openFeed(page: Page): Promise<void> {
  await page.clock.setFixedTime(NOW);
  await page.goto('/en/dashboard/feed');
  await waitForHydration(page, 'main');
  await expect(page.getByRole('heading', { level: 1, name: 'Feed' })).toBeVisible();
}

/** The health card: the last of the feed, below the fold on a phone. */
function healthCard(page: Page): Locator {
  return page.locator('[data-feed-kind="health"]');
}

async function topOf(card: Locator): Promise<number> {
  return card.evaluate(node => node.getBoundingClientRect().top);
}

async function applyTheme(page: Page, theme: 'light' | 'dark' | 'oled'): Promise<void> {
  await page.evaluate(value => {
    document.documentElement.classList.toggle('dark', value !== 'light');
    document.documentElement.toggleAttribute('data-oled', value === 'oled');
  }, theme);
}

for (const width of [320, 390, 1280]) {
  test.describe(`the feed's search and round trip at ${width}px`, () => {
    test.beforeEach(async ({ page, authenticate, mockApi }) => {
      await page.setViewportSize({ width, height: 844 });
      await authenticate({ timezone: 'Europe/Paris' });
      const { routes } = feedApi();
      await mockApi([...routes, ...HEALTH_ROUTES, idleNotificationStream]);
    });

    test('narrows the cards to those that say the words, and marks them', async ({ page }) => {
      await openFeed(page);

      const search = page.getByRole('searchbox', { name: 'Search the feed' });
      await search.fill('train');

      await expect(page.getByRole('status').filter({ hasText: '2 cards found' })).toBeVisible();
      const card = page.getByRole('article', {
        name: 'Night trains return on three European routes',
      });
      await expect(card).toBeVisible();
      // The field runs the list's whole width, as its cards do (owner request 2026-12-17).
      const [field, row] = await Promise.all([search.boundingBox(), card.boundingBox()]);
      expect(field?.width ?? 0).toBeGreaterThan(0);
      expect(Math.abs((field?.width ?? 0) - (row?.width ?? 0))).toBeLessThanOrEqual(2);
      await expect(
        page.getByRole('article', { name: 'Contract renewal: your signature is needed' })
      ).toHaveCount(0);
      await expect(page.locator('main mark').first()).toHaveText(/train/i);
      await expectNoOverflow(page, `feed search @${width}`);
      for (const theme of width === 390
        ? (['light', 'dark', 'oled'] as const)
        : (['light'] as const)) {
        await applyTheme(page, theme);
        await keepShot(page, `feed-search-${width}-${theme}.png`, { fullPage: true });
      }
    });

    test('comes back to the card by the frame’s way back, at the height it stood', async ({
      page,
    }) => {
      await openFeed(page);
      const card = healthCard(page);
      await card.scrollIntoViewIfNeeded();
      const before = await topOf(card);

      await card.getByRole('link').click();
      await page.waitForURL('**/en/dashboard/health');
      const back = page.getByRole('link', { name: 'Back to the feed' });
      await expect(back).toBeVisible();
      const scan = await new AxeBuilder({ page }).include('[data-slot="feed-return"]').analyze();
      expect(scan.violations).toEqual([]);
      await expectNoOverflow(page, `health page with the way back @${width}`);
      await keepShot(page, `feed-return-frame-${width}.png`);
      await back.click();

      await page.waitForURL('**/en/dashboard/feed');
      await expect(card).toBeVisible();
      await expect.poll(async () => Math.abs((await topOf(card)) - before)).toBeLessThanOrEqual(2);
      await keepShot(page, `feed-return-back-${width}.png`);
      // On the feed itself the frame draws no way back.
      await expect(page.getByRole('link', { name: 'Back to the feed' })).toHaveCount(0);
    });

    test('comes back to the card by the browser’s back, the words as they were left', async ({
      page,
    }) => {
      await openFeed(page);
      await page.getByRole('searchbox', { name: 'Search the feed' }).fill('health');
      const card = healthCard(page);
      await expect(card).toBeVisible();
      const before = await topOf(card);

      await card.getByRole('link').click();
      await page.waitForURL('**/en/dashboard/health');
      await page.goBack();

      await page.waitForURL('**/en/dashboard/feed');
      await expect(page.getByRole('searchbox', { name: 'Search the feed' })).toHaveValue('health');
      await expect(card).toBeVisible();
      await expect.poll(async () => Math.abs((await topOf(card)) - before)).toBeLessThanOrEqual(2);
    });

    test('comes back to the card from the header’s link too: it leaves the card’s page', async ({
      page,
    }) => {
      // The header's row of destinations shows on a computer; a phone reaches it by the logo.
      test.skip(width < 1280, 'the header’s destinations are a computer’s row');
      await openFeed(page);
      await page.getByRole('searchbox', { name: 'Search the feed' }).fill('health');
      await healthCard(page).getByRole('link').click();
      await page.waitForURL('**/en/dashboard/health');

      await page.locator('header nav').getByRole('link', { name: 'Feed' }).click();

      await page.waitForURL('**/en/dashboard/feed');
      await expect(page.getByRole('searchbox', { name: 'Search the feed' })).toHaveValue('health');
      await expect(healthCard(page)).toBeVisible();
    });
  });
}

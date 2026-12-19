/**
 * The feed opens at once (ADR-422 amendment 2026-12-19), in a browser: reloaded, the page shows
 * the cards of the last visit before the server answers — never a skeleton —, without the card
 * removed on that visit, the read on its way said by the refresh control; the server's answer
 * replaces them when it lands, the card its update added on top. Back from a card, the page lands
 * on that card at once, and stays on it when the answer adds a card above. The API is the server's
 * answers (`fixtures/feed.ts`), slow on demand.
 */
import type { Locator, Page } from '@playwright/test';

import { expect, idleNotificationStream, test, waitForHydration } from '../fixtures';
import { keepShot } from '../fixtures/evidence';
import { feedApi, type FeedApiState, type ServerFeedCard } from '../fixtures/feed';
import type { HealthMetricsAggregateResponse } from '../../src/hooks/useHealthMetrics';

/** The page's present, fixed: 10:10 in Paris, ten minutes after the feed's update. */
const NOW = new Date('2026-12-14T09:10:00Z');
const MAIL_TITLE = 'Contract renewal: your signature is needed';
const NEWS_TITLE = 'Night trains return on three European routes';

/** A card an update added after the last visit, as the server serializes it. */
const ARRIVED: ServerFeedCard = {
  kind: 'news',
  item_key: 'news:arrived-after-the-visit',
  variant: null,
  occurred_at: '2026-12-14T09:04:00Z',
  title: 'A new bridge opens over the river',
  excerpt: null,
  facts: [],
  illustration: null,
  links: [],
  cost: null,
  target: null,
  added_at: '2026-12-14T09:05:00Z',
};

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

function card(page: Page, title: string): Locator {
  return page.getByRole('article', { name: title });
}

async function openFeed(page: Page): Promise<void> {
  await page.clock.setFixedTime(NOW);
  await page.goto('/en/dashboard/feed');
  await waitForHydration(page, 'main');
  await expect(card(page, MAIL_TITLE)).toBeVisible();
}

/** From now on the server answers the feed only when released, and its answer opens with ARRIVED. */
function slowServer(state: FeedApiState): () => void {
  let release = () => {};
  state.held = new Promise<void>(resolve => {
    release = resolve;
  });
  state.arrived = [ARRIVED];
  return () => {
    state.held = null;
    release();
  };
}

/**
 * The last visit is on screen while the server's answer has not landed, and nothing says a read
 * is on its way but to assistive technologies: the update is the person's to see, not to wait for.
 */
async function expectLastVisitAtOnce(page: Page, state: FeedApiState, reads: number) {
  await expect(card(page, MAIL_TITLE)).toBeVisible();
  // The read left and the server holds it: what shows is the last visit, never a skeleton.
  await expect.poll(() => state.reads).toBe(reads);
  await expect(page.locator('[data-slot="feed-skeleton"]')).toHaveCount(0);
  await expect(card(page, ARRIVED.title)).toHaveCount(0);
  await expect(page.locator('main [aria-busy="true"]')).toHaveCount(1);
  await expect(page.getByRole('button', { name: 'Refresh', exact: true })).not.toHaveAttribute(
    'aria-busy',
    'true'
  );
}

test.describe('the feed kept from the last visit', () => {
  test.beforeEach(async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
  });

  test('a reload shows the last visit at once, then the server’s answer', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate({ timezone: 'Europe/Paris' });
    const { routes, state } = feedApi();
    await mockApi([...routes, idleNotificationStream]);
    await openFeed(page);
    // Removed on this visit, the server confirming it.
    await card(page, NEWS_TITLE).getByRole('button', { name: 'Remove from the feed' }).click();
    await expect.poll(() => state.dismissed.length).toBe(1);
    await expect(card(page, NEWS_TITLE)).toHaveCount(0);

    const release = slowServer(state);
    await page.reload();
    await waitForHydration(page, 'main');

    await expectLastVisitAtOnce(page, state, 2);
    // The card removed on the last visit does not come back while the answer is on its way.
    await expect(card(page, NEWS_TITLE)).toHaveCount(0);
    await keepShot(page, 'feed-kept-at-once-1280.png');

    release();
    await expect(card(page, ARRIVED.title)).toBeVisible();
    await expect(card(page, MAIL_TITLE)).toBeVisible();
    await expect(card(page, NEWS_TITLE)).toHaveCount(0);
    await expect(page.locator('main [aria-busy="true"]')).toHaveCount(0);
  });

  test('back from a card, the page lands on it at once and stays on it when the answer lands', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate({ timezone: 'Europe/Paris' });
    const { routes, state } = feedApi();
    await mockApi([...routes, ...HEALTH_ROUTES, idleNotificationStream]);
    await openFeed(page);
    const health = page.locator('[data-feed-kind="health"]');
    await health.scrollIntoViewIfNeeded();
    const before = await health.evaluate(node => node.getBoundingClientRect().top);

    await health.getByRole('link').click();
    await page.waitForURL('**/en/dashboard/health');
    const release = slowServer(state);
    await page.getByRole('link', { name: 'Back to the feed' }).click();
    await page.waitForURL('**/en/dashboard/feed');

    await expectLastVisitAtOnce(page, state, 2);
    await expect
      .poll(async () =>
        Math.abs((await health.evaluate(node => node.getBoundingClientRect().top)) - before)
      )
      .toBeLessThanOrEqual(2);

    release();
    await expect(card(page, ARRIVED.title)).toHaveCount(1);
    // The card added above does not move the card the person came back to.
    await expect
      .poll(async () =>
        Math.abs((await health.evaluate(node => node.getBoundingClientRect().top)) - before)
      )
      .toBeLessThanOrEqual(2);
  });
});

/**
 * The feed (ADR-422) in a browser: its place in the header between Home and Chat and in the
 * logo's menu, its cards under the days they were added on with the person's last visit marked,
 * a source that could not be read said, one kind at a time, a refresh and one asked too soon, a
 * card removed with the keyboard and put back with « Undo », a card slid away under a finger and
 * found again in Settings › Feed — with no horizontal scroll down to 320 px, in light, dark and
 * OLED. The API is the server's answers (`fixtures/feed.ts`).
 */
import AxeBuilder from '@axe-core/playwright';
import type { Locator, Page } from '@playwright/test';

import { expect, idleNotificationStream, test, waitForHydration } from '../fixtures';
import { keepShot } from '../fixtures/evidence';
import { FEED_CARDS, feedApi } from '../fixtures/feed';
import { slideFinger } from '../fixtures/touch';
import { expectNoOverflow } from './overflow-report';

/** The page's present, fixed: 10:10 in Paris, ten minutes after the feed's update. */
const NOW = new Date('2026-12-14T09:10:00Z');
const MAIL_TITLE = 'Contract renewal: your signature is needed';
const NEWS_TITLE = 'Night trains return on three European routes';
const INITIATIVE_TITLE = 'Your train leaves earlier tomorrow';

async function openFeed(page: Page): Promise<void> {
  // « today », « tomorrow » and the days' headings read the present: fixed, the timers running.
  await page.clock.setFixedTime(NOW);
  await page.goto('/en/dashboard/feed');
  await waitForHydration(page, 'main');
  await expect(page.getByRole('heading', { level: 1, name: 'Feed' })).toBeVisible();
}

function card(page: Page, title: string): Locator {
  return page.getByRole('article', { name: title });
}

async function applyTheme(page: Page, theme: 'light' | 'dark' | 'oled'): Promise<void> {
  await page.evaluate(value => {
    document.documentElement.classList.toggle('dark', value !== 'light');
    document.documentElement.toggleAttribute('data-oled', value === 'oled');
  }, theme);
}

async function expectAxeClean(page: Page, scope: string): Promise<void> {
  const scan = await new AxeBuilder({ page }).include('main').analyze();
  expect(scan.violations, scope).toEqual([]);
}

test.describe('the feed on a computer', () => {
  test.beforeEach(async ({ page, authenticate, mockApi }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    await authenticate({ timezone: 'Europe/Paris' });
    const { routes } = feedApi();
    await mockApi([...routes, idleNotificationStream]);
  });

  test('stands between Home and Chat, and shows what it holds under its days', async ({ page }) => {
    await openFeed(page);

    const labels = await page
      .locator('header nav [data-dock-item]')
      .evaluateAll(items => items.map(item => item.getAttribute('aria-label')));
    const feedAt = labels.indexOf('Feed');
    expect(feedAt).toBe(1);
    expect(labels[feedAt + 1]).toBe('Chat');

    await expect(
      page.getByRole('heading', { level: 2, name: /Monday, December 14/ })
    ).toBeVisible();
    await expect(
      page.getByRole('heading', { level: 2, name: /Sunday, December 13/ })
    ).toBeVisible();
    await expect(card(page, MAIL_TITLE)).toContainText(
      'Ana Lopez · Received today · 09:40 AM · Urgent · due tomorrow · Reply expected'
    );
    await expect(card(page, 'Weather — today')).toContainText('3 to 10 °C');
    // An instant of the card's own, on the person's wall: 13:00 UTC is 2 PM in Paris.
    await expect(card(page, 'Team review')).toContainText('today · 02:00 PM–03:00 PM');
    await expect(card(page, 'Your day — Sat, Dec 12')).toContainText('8,421 steps');

    // The last visit: the cards added since above it, the ones already seen below.
    const milestone = page.locator('[data-slot="feed-last-visit"]');
    await expect(milestone).toHaveText('Your last visit');
    const above = await card(page, 'Team review').boundingBox();
    const mark = await milestone.boundingBox();
    const below = await card(page, NEWS_TITLE).boundingBox();
    expect(above && mark && below && above.y < mark.y && mark.y < below.y).toBe(true);

    await expect(page.getByText('Could not be read: SMS.')).toBeVisible();
    // The catalogue the feed's update asked Media for is being prepared: said, never « nothing ».
    await expect(page.getByText('Being prepared: Streaming.')).toBeVisible();

    // Each kind wears the ground chosen for it: before any choice, LIA's notifications in red.
    await expect(card(page, INITIATIVE_TITLE)).toHaveAttribute('data-ground', 'red');
    await expect(card(page, NEWS_TITLE)).toHaveAttribute('data-ground', 'none');

    // A billed read shows what it cost on the card it fed, in the chat meter's own line.
    await expect(card(page, 'Weather — today')).toContainText('1 GOOGLE');
    await expect(card(page, 'Weather — today')).toContainText('€0.004275');
    await expect(card(page, NEWS_TITLE)).not.toContainText('GOOGLE');

    // The kind's icon is large enough to be seen, its name at the line's size beside it, the two
    // on one centre line (owner, 2026-12-14).
    const mailCard = card(page, MAIL_TITLE);
    const kindIcon = await mailCard.locator('svg').first().boundingBox();
    const kindName = await mailCard.getByText('Emails', { exact: true }).boundingBox();
    expect(kindIcon?.height).toBe(20);
    const centre = (box: { y: number; height: number }) => box.y + box.height / 2;
    expect(
      kindIcon && kindName && Math.abs(centre(kindIcon) - centre(kindName))
    ).toBeLessThanOrEqual(1);

    // Every card opens on its kind, at its top left, a picture under it (owner, 2026-12-14).
    const weather = card(page, 'Weather — today');
    const kindLine = await weather.locator('time').boundingBox();
    const picture = await weather.getByTestId('weather-landscape').boundingBox();
    expect(kindLine && picture && kindLine.y + kindLine.height <= picture.y).toBe(true);

    for (const theme of ['light', 'dark', 'oled'] as const) {
      await applyTheme(page, theme);
      await expectAxeClean(page, `feed in ${theme}`);
      await keepShot(page, `feed-1280-${theme}.png`, { fullPage: true });
    }
  });

  test('shows one kind at a time, refreshes, and says a refresh asked too soon', async ({
    page,
  }) => {
    await openFeed(page);
    // The kinds wait behind « Filters » at every width: the cards come first.
    await expect(page.getByRole('group', { name: 'Kinds of cards' })).toHaveCount(0);
    await page.locator('summary').filter({ hasText: 'Filters' }).click();
    const kinds = page.getByRole('group', { name: 'Kinds of cards' });
    await kinds.getByRole('button', { name: /News/ }).click();
    await expect(card(page, NEWS_TITLE)).toBeVisible();
    await expect(card(page, MAIL_TITLE)).toHaveCount(0);
    await kinds.getByRole('button', { name: 'All', exact: true }).click();
    await expect(card(page, MAIL_TITLE)).toBeVisible();

    const refresh = page.getByRole('button', { name: 'Refresh', exact: true });
    await refresh.click();
    await expect(page.getByText('The feed was just updated. Try again in a moment.')).toHaveCount(
      0
    );
    await refresh.click();
    await expect(page.getByText('The feed was just updated. Try again in a moment.')).toBeVisible();
    // The cards stay on screen through both.
    await expect(card(page, MAIL_TITLE)).toBeVisible();

    // The article opens in News as News opens it: the article at its revision (the article
    // alone opened News' « no longer available » page, 2026-12-16).
    await card(page, NEWS_TITLE).getByRole('link', { name: NEWS_TITLE }).click();
    await expect(page).toHaveURL(
      new RegExp(
        `/en/dashboard/news/${FEED_CARDS[3].item_key}\\?revision=0e9a7c55-3b1d-4f20-a6c4-2d8e1f0b7a92$`
      )
    );
  });

  test('removes a card with the keyboard, hands the focus on, and puts it back with Undo', async ({
    page,
  }) => {
    await openFeed(page);
    const remove = card(page, MAIL_TITLE).getByRole('button', { name: 'Remove from the feed' });
    await remove.focus();
    await page.keyboard.press('Enter');

    await expect(card(page, MAIL_TITLE)).toHaveCount(0);
    // The keyboard stays in the list: on the card now at the removed one's place.
    await expect(card(page, 'Weather — today').locator(':focus')).toHaveCount(1);

    const toast = page.getByText('Card removed from the feed.');
    await expect(toast).toBeVisible();
    await page.getByRole('button', { name: 'Undo', exact: true }).click();
    await expect(card(page, MAIL_TITLE)).toBeVisible();
  });
});

test.describe('the feed settings on a computer', () => {
  test('lays each kind’s colours on two columns, each list showing the colours themselves', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    await authenticate({ timezone: 'Europe/Paris' });
    const { routes } = feedApi();
    await mockApi([...routes, idleNotificationStream]);
    await page.goto('/en/dashboard/settings?section=feed');

    const lists = page.getByRole('group', { name: 'Card colours' }).getByRole('combobox');
    await expect(lists.first()).toBeVisible();
    // Two columns from `sm`: the first two kinds side by side (owner, 2026-12-14).
    const [one, two] = [await lists.nth(0).boundingBox(), await lists.nth(1).boundingBox()];
    expect(one && two && Math.abs(one.y - two.y) < 2 && two.x > one.x).toBe(true);
    await expectAxeClean(page, 'feed settings');
    await keepShot(page, 'feed-settings-1280.png', { fullPage: true });

    // The open list shows the colours: seven, each named for assistive technologies.
    await lists.nth(0).click();
    await expect(page.getByRole('option')).toHaveCount(7);
    await expect(page.getByRole('option', { name: 'Light violet' })).toBeVisible();
    await keepShot(page, 'feed-settings-colours-1280.png');
    await page.keyboard.press('Escape');
  });
});

test.describe('the feed on a phone', () => {
  test.use({ hasTouch: true, isMobile: true, viewport: { width: 390, height: 844 } });

  test('is in the logo’s menu, slides a card away, and finds it again in its settings', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate({ timezone: 'Europe/Paris' });
    const { routes, state } = feedApi();
    await mockApi([...routes, idleNotificationStream]);
    await openFeed(page);

    // Phone first: the first card is on the first screen.
    const first = await card(page, MAIL_TITLE).boundingBox();
    expect(first && first.y < 844).toBe(true);
    await expectNoOverflow(page, 'feed at 390px');
    await keepShot(page, 'feed-390.png', { fullPage: true });

    const menuButton = page.locator('header').getByRole('button', { name: 'Menu', exact: true });
    await menuButton.click();
    await expect(page.getByRole('menu').getByRole('menuitem', { name: 'Feed' })).toHaveAttribute(
      'aria-current',
      'page'
    );
    await page.keyboard.press('Escape');

    const surface = card(page, INITIATIVE_TITLE).locator(
      'xpath=ancestor::*[@data-swipe-surface][1]'
    );
    // A finger slides what the screen shows: the card is brought into view first.
    await surface.scrollIntoViewIfNeeded();
    await slideFinger(page, surface, -240);
    await expect(card(page, INITIATIVE_TITLE)).toHaveCount(0);
    await expect.poll(() => state.dismissed).toEqual([`initiative:${FEED_CARDS[4].item_key}`]);

    await page.goto('/en/dashboard/settings?section=feed');
    const removed = page.getByRole('listitem').filter({ hasText: INITIATIVE_TITLE });
    await expect(removed).toBeVisible();
    await removed.getByRole('button', { name: 'Put back' }).click();
    await expect.poll(() => state.restored).toEqual([`initiative:${FEED_CARDS[4].item_key}`]);
    await expect(page.getByText('No removed card.')).toBeVisible();

    // A colour chosen for a kind reaches every card of it, those already in the feed too.
    // The list's items are the colours themselves; their names are for assistive technologies.
    await page.getByRole('combobox', { name: 'News' }).click();
    await page.getByRole('option', { name: 'Light green' }).click();
    await expect.poll(() => state.saved).toEqual([{ grounds: { news: 'green' } }]);
    await keepShot(page, 'feed-settings-390.png', { fullPage: true });
    await page.goto('/en/dashboard/feed');
    await expect(card(page, NEWS_TITLE)).toHaveAttribute('data-ground', 'green');
  });

  test('keeps every card within a 320 px screen', async ({ page, authenticate, mockApi }) => {
    await page.setViewportSize({ width: 320, height: 720 });
    await authenticate({ timezone: 'Europe/Paris' });
    const { routes } = feedApi();
    await mockApi([...routes, idleNotificationStream]);
    await openFeed(page);
    await expectNoOverflow(page, 'feed at 320px');
    await keepShot(page, 'feed-320.png', { fullPage: true });
  });
});

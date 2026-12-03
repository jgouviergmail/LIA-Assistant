/** News reading: actual routing, mobile reflow, stable private search and competing read intents. */
import AxeBuilder from '@axe-core/playwright';
import { test, expect } from '../fixtures';
import { newsRoutes } from '../fixtures/news';
import { feedPicture } from '../fixtures/news-feed';
import {
  readingArticle,
  readingRevision,
  readingTitle,
  readingText,
  readingPage,
  readingView,
} from '../fixtures/news-reading';
import { waitForMockGate } from '../fixtures/api-mock';
import { keepShot } from '../fixtures/evidence';

for (const width of [320, 390, 1280]) {
  test(`News preserves private selection and deliberate unread at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width, height: 844 });
    await authenticate({ language: 'en', timezone: 'Europe/Paris' });
    await mockApi(newsRoutes());
    const writes: { revision_id: string; expected_version: number; patch: { read: boolean } }[] =
      [];
    const searches: string[] = [];
    const release = Promise.withResolvers<void>();
    await mockApi([
      {
        url: '**/api/v1/news/query',
        handler: async route => {
          searches.push(String(route.request().postDataJSON().search ?? ''));
          await route.fulfill({ json: readingPage });
        },
      },
      {
        url: `**/api/v1/news/articles/${readingArticle}?*`,
        json: { ...readingView, has_image: true, categories: ['science', 'planet'] },
      },
      {
        url: '**/api/v1/news/articles/*/image?*',
        handler: route => route.fulfill({ contentType: 'image/svg+xml', body: feedPicture(0) }),
      },
      {
        url: `**/api/v1/news/articles/${readingArticle}/state`,
        handler: async (route, signal) => {
          const command = route.request().postDataJSON();
          writes.push(command);
          if (writes.length === 1 && !(await waitForMockGate(release.promise, signal))) return;
          await route.fulfill({
            json: {
              version: command.expected_version + 1,
              read_revision_id: command.patch.read ? readingRevision : null,
              hidden: false,
            },
          });
        },
      },
    ]);
    await page.goto('/en/dashboard/news?read=unread');
    const link = page.locator('main article h2 a');
    await expect(link).toBeVisible();
    const box = await link.boundingBox();
    expect(box && box.y < 844).toBeTruthy();
    const search = page.getByRole('searchbox', { name: 'Search the articles' });
    await search.fill('private ocean');
    await expect.poll(() => searches.at(-1)).toBe('private ocean');
    expect(page.url()).not.toContain('private');
    await expect(link).toBeVisible();
    const overflowing = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth
    );
    expect(overflowing).toBe(false);
    await link.click();
    await expect(page.getByRole('heading', { name: readingTitle, exact: true })).toBeVisible();
    // The reader opens on who published it and when, the hour first, then its by-line.
    await expect(page.locator('main header time')).toHaveText('09:30 AM Dec 1, 2026');
    // What the article is filed under stands as chips under that line, as on its card.
    await expect(
      page.locator('main header').getByRole('list', { name: 'Categories' }).getByRole('listitem')
    ).toHaveText(['Science', 'Planet']);
    await expect(page.getByText('By Ada Example')).toBeVisible();
    await page.getByText(readingText, { exact: true }).scrollIntoViewIfNeeded();
    await expect.poll(() => writes.length).toBe(1);
    // Read once its text was shown: the icon is pressed; a press marks it unread again.
    const read = page.getByRole('button', { name: 'Mark as unread', exact: true });
    await expect(read).toHaveAttribute('aria-pressed', 'true');
    await read.click();
    const unread = page.getByRole('button', { name: 'Mark as read', exact: true });
    await expect(unread).toHaveAttribute('aria-pressed', 'false');
    release.resolve();
    await expect
      .poll(() => writes)
      .toEqual([
        { revision_id: readingRevision, expected_version: 0, patch: { read: true } },
        { revision_id: readingRevision, expected_version: 1, patch: { read: false } },
      ]);
    await expect(unread).toBeFocused();
    await expect(unread).toHaveAttribute('aria-pressed', 'false');
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)
    ).toBe(false);
    const accessibility = await new AxeBuilder({ page }).include('main').analyze();
    expect(accessibility.violations).toEqual([]);
    await page.evaluate(() => window.scrollTo(0, 0));
    await keepShot(page, `news-reader-${width}.png`, { fullPage: true });
    await page.getByRole('link', { name: 'Back to news' }).click();
    await expect(link).toBeVisible();
    await expect(link).toBeFocused();
    await expect(search).toHaveValue('private ocean');
    expect(new URL(page.url()).searchParams.get('read')).toBe('unread');
    await keepShot(page, `news-reading-${width}.png`, { fullPage: true });
  });
}

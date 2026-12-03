/** News settings: keyboard, localization, refusal, mobile reflow and a real isolated network. */
import AxeBuilder from '@axe-core/playwright';
import { test, expect } from '../fixtures';
import { newsRoutes, newsSource } from '../fixtures/news';
import { probeControls, waitForStableControls } from './control-probe';

for (const width of [320, 390, 1280]) {
  test(`News settings remain usable at ${width}px`, async ({ page, authenticate, mockApi }) => {
    await page.setViewportSize({ width, height: 900 });
    await authenticate({ language: 'en', timezone: 'Europe/Paris' });
    const writes: unknown[] = [];
    await mockApi(newsRoutes(true, writes));
    let checks = 0;
    let subscribed = false;
    await mockApi([
      {
        url: '**/api/v1/news/sources/discover',
        handler: async route => {
          checks += 1;
          await route.fulfill(
            checks === 1
              ? { status: 503, json: {} }
              : {
                  json: {
                    status: 'ready',
                    attempted_candidates: 1,
                    limited: false,
                    candidates: [
                      {
                        receipt: 'verified-proof',
                        url: 'https://biology.example/rss',
                        kind: 'rss',
                        article_count: 7,
                        expires_at: '2099-01-01T00:00:00Z',
                        samples: [
                          {
                            url: 'https://biology.example/article/1',
                            published_at: '2026-12-01T09:00:00Z',
                          },
                        ],
                      },
                    ],
                  },
                }
          );
        },
      },
      {
        url: '**/api/v1/news/sources',
        handler: async route => {
          if (route.request().method() === 'POST') {
            expect(route.request().postDataJSON()).toEqual({
              receipt: 'verified-proof',
              command_id: expect.any(String),
            });
            subscribed = true;
            await route.fulfill({
              status: 201,
              json: { ...newsSource, id: 'new-source', label: 'Biology' },
            });
          } else
            await route.fulfill({
              json: subscribed
                ? [newsSource, { ...newsSource, id: 'new-source', label: 'Biology' }]
                : [newsSource],
            });
        },
      },
    ]);
    await page.goto('/en/dashboard/settings?section=news');
    // The pace is a list saved as it is picked: nothing is typed, nothing waits for a button.
    const pace = page.getByLabel('Refresh', { exact: true });
    await expect(pace).toHaveValue('60');
    // An AI choice the instance closed is shown and focusable, and refuses to be taken.
    await expect(
      page.getByRole('switch', { name: 'Write the essentials of my feed' })
    ).toHaveAttribute('aria-disabled', 'true');
    await pace.focus();
    await pace.selectOption('30');
    await expect
      .poll(() => writes)
      .toEqual([{ expected_version: 1, patch: { frequency_minutes: 30 } }]);
    await expect(pace).toBeFocused();
    await expect(
      page.getByText('The display could not be refreshed. Reload the page.')
    ).toHaveCount(0);
    await page.getByRole('button', { name: 'Add a source', exact: true }).click();
    const dialog = page.getByRole('dialog');
    await expect(dialog.getByLabel('Website or feed address')).toBeVisible();
    await dialog.getByLabel('Website or feed address').fill('https://biology.example');
    await dialog.getByRole('button', { name: 'Check this address' }).click();
    await expect(dialog.getByRole('alert')).toBeVisible();
    await expect(dialog.getByLabel('Website or feed address')).toHaveValue(
      'https://biology.example'
    );
    await dialog.getByRole('button', { name: 'Check this address' }).click();
    await expect(dialog.getByRole('link', { name: /Article 1:/ })).toHaveAttribute(
      'href',
      'https://biology.example/article/1'
    );
    await expect(dialog.getByText('Articles in this snapshot: 7')).toBeVisible();
    await expect
      .poll(() => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth))
      .toBe(true);
    expect(
      (await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze()).violations
    ).toEqual([]);
    await page.screenshot({
      path: test.info().outputPath(`news-settings-${width}.png`),
      fullPage: true,
    });
    await page.keyboard.press('Escape');
    await expect(dialog).not.toBeVisible();
    await expect(page.getByRole('button', { name: 'Add a source', exact: true })).toBeFocused();
    // A dismissed preview does not subscribe. A second verified preview is an explicit new choice.
    expect(subscribed).toBe(false);
    await page.getByRole('button', { name: 'Add a source', exact: true }).click();
    await dialog.getByLabel('Website or feed address').fill('https://biology.example');
    await dialog.getByRole('button', { name: 'Check this address' }).click();
    await dialog.getByRole('button', { name: 'Add this source' }).click();
    await expect(dialog).not.toBeVisible();
    await expect(page.getByText('Biology', { exact: true })).toBeVisible();
    await page.screenshot({
      path: test.info().outputPath(`news-settings-complete-${width}.png`),
      fullPage: true,
    });
  });
}

test('French settings keep archives and choices accessible when collection is switched off', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'fr' });
  await mockApi(newsRoutes(false));
  await page.goto('/fr/dashboard/settings?section=news');
  await expect(page.getByText('Science and discovery', { exact: true })).toBeVisible();
  await expect(page.getByRole('switch', { name: 'Collecter les actualités' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Ajouter une source', exact: true })).toHaveCount(
    0
  );
});

test('News remains reachable without header overlap at the dock boundary', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1184, height: 900 });
  await authenticate();
  await mockApi(newsRoutes());
  await page.goto('/en/dashboard/settings?section=news');
  await expect(page.getByLabel('Refresh', { exact: true })).toBeVisible();
  // News stands under « Stay informed », with the weather and Media (owner, 2026-12-02):
  // the row shows the rubric, and the rubric opens its doors.
  const rubric = page
    .locator('header nav')
    .getByRole('button', { name: 'Stay informed', exact: true });
  await expect(rubric).toBeVisible();
  await rubric.click();
  await expect(page.getByRole('menuitem', { name: 'News', exact: true })).toHaveAttribute(
    'href',
    /\/dashboard\/news$/
  );
  await page.keyboard.press('Escape');
  await expect(page.getByRole('menu')).toHaveCount(0);
  await waitForStableControls(page, 'dashboard-header');
  const controls = await probeControls(page, 'dashboard-header');
  expect(controls.clipped).toEqual([]);
  expect(controls.overlaps).toEqual([]);
  const overlaps = await page.locator('header [data-dock-item]').evaluateAll(items =>
    items.some(item => {
      const r = item.getBoundingClientRect();
      const x = r.x + r.width / 2;
      const y = r.y + r.height / 2;
      return (
        r.left < 0 || r.right > window.innerWidth || !item.contains(document.elementFromPoint(x, y))
      );
    })
  );
  expect(overlaps).toBe(false);
  await page.screenshot({ path: test.info().outputPath('news-dock-1184.png') });
  await page.setViewportSize({ width: 1183, height: 900 });
  await expect(rubric).toBeHidden();
  await page.locator('header').getByRole('button', { name: 'Menu', exact: true }).click();
  // In the logo's menu the rubric is one folded entry, which unfolds in place.
  await page.getByRole('menuitem', { name: 'Stay informed', exact: true }).click();
  await expect(page.getByRole('menuitem', { name: 'News', exact: true })).toBeVisible();
});

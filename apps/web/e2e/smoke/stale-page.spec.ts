/**
 * A page opened before a deployment says so, and reloads on the person's act alone.
 *
 * The build under test is stamped (`NEXT_PUBLIC_BUILD_STAMP`, `task test:e2e`), as
 * every production build is: the first assertion reads the stamp from the real
 * server, so a build that stops stamping itself reds here instead of leaving the
 * watch inert. The server is then made to name another build, as it does once a
 * deployment replaced it under an open tab.
 */
import { test, expect } from '../fixtures';
import { suiteNow } from '../fixtures/clock';

const NOTICE = 'A new version of LIA is available';

async function comeBackToTheTab(page: import('@playwright/test').Page): Promise<void> {
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
}

test('a stale page offers the reload on a phone and reloads on the keyboard act alone', async ({
  page,
  authenticate,
}) => {
  test.setTimeout(240_000);
  await page.setViewportSize({ width: 390, height: 844 });
  await authenticate({ theme: 'light', voice_enabled: false });
  let documents = 0;
  page.on('load', () => documents++);
  await page.goto('/en/dashboard/settings?section=theme', { timeout: 180_000 });
  await expect(page.locator('#settings-section-theme')).toBeVisible();

  // What the real server answers, asked as the page asks it (the suite's own request
  // context is closed to the application's origin).
  const real = await page.evaluate(async () => {
    const answer = await fetch('/api/build-stamp');
    const body: unknown = await answer.json();
    return { kept: answer.headers.get('cache-control'), body };
  });
  expect(real.kept).toBe('no-store');
  const own = (real.body as { build: string | null }).build;
  expect(own, 'the build under test carries no stamp: nothing could ever be compared').toBeTruthy();

  let served = own;
  let asked = 0;
  await page.route('**/api/build-stamp', async route => {
    asked++;
    await route.fulfill({ json: { build: served }, headers: { 'Cache-Control': 'no-store' } });
  });
  const notice = page.getByRole('listitem').filter({ hasText: NOTICE });

  // The server still serves this page's build: coming back to the tab says nothing.
  await comeBackToTheTab(page);
  await expect.poll(() => asked).toBe(1);
  await expect(notice).toHaveCount(0);

  // A deployment replaced the server under the open tab.
  served = `${own}-next`;
  await page.clock.install({ time: suiteNow() });
  await page.clock.fastForward(61_000);
  await comeBackToTheTab(page);
  await expect(notice).toBeVisible();
  await expect(notice).toContainText('This page was opened before the last update');
  const reload = notice.getByRole('button', { name: 'Reload', exact: true });
  await expect(reload).toBeVisible();

  // It stays until it is answered, fits a phone, and never reloads by itself.
  await page.clock.fastForward(10 * 60_000);
  await expect(notice).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true
  );
  const box = await notice.boundingBox();
  expect(box && box.x >= 0 && box.x + box.width <= 390).toBe(true);
  await page.screenshot({ path: test.info().outputPath('stale-page-phone.png') });
  const before = documents;

  // The reload is the person's act, by keyboard as by pointer.
  served = own;
  await reload.focus();
  await expect(reload).toBeFocused();
  await page.keyboard.press('Enter');
  await expect.poll(() => documents).toBe(before + 1);
  await expect(page.locator('#settings-section-theme')).toBeVisible();

  // The reloaded page runs the build its server serves: asked again, it says nothing.
  const askedBefore = asked;
  await comeBackToTheTab(page);
  await expect.poll(() => asked).toBe(askedBefore + 1);
  await expect(notice).toHaveCount(0);
});

test('the notice fits the narrowest phone, in French and in the dark', async ({
  page,
  authenticate,
}) => {
  test.setTimeout(240_000);
  await page.setViewportSize({ width: 320, height: 640 });
  await authenticate({ theme: 'dark', language: 'fr', voice_enabled: false });
  await page.goto('/fr/dashboard/settings?section=theme', { timeout: 180_000 });
  await expect(page.locator('#settings-section-theme')).toBeVisible();
  await page.route('**/api/build-stamp', route =>
    route.fulfill({ json: { build: 'another-build' }, headers: { 'Cache-Control': 'no-store' } })
  );

  await comeBackToTheTab(page);

  const notice = page
    .getByRole('listitem')
    .filter({ hasText: 'Une nouvelle version de LIA est disponible' });
  await expect(notice).toBeVisible();
  await expect(notice).toContainText('Recharge-la pour utiliser la version actuelle');
  const reload = notice.getByRole('button', { name: 'Recharger', exact: true });
  await expect(reload).toBeVisible();
  // Nothing is cut: the notice and its act stay inside the screen.
  for (const part of [notice, reload]) {
    const box = await part.boundingBox();
    expect(box && box.x >= 0 && box.x + box.width <= 320).toBe(true);
  }
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true
  );
  await page.screenshot({ path: test.info().outputPath('stale-page-320-fr-dark.png') });
});

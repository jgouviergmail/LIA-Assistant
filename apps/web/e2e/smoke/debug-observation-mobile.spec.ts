import { test, expect, idleNotificationStream } from '../fixtures';
import { discussionFixture } from '../fixtures/discussions';
import { debugObservationFixture } from '../fixtures/debug-observation';
import { scanPage } from '../a11y/scan';

const cases = [
  { width: 320, height: 844, lng: 'fr', title: 'Diagnostic d’exécution', execution: 'Exécution' },
  { width: 390, height: 844, lng: 'fr', title: 'Diagnostic d’exécution', execution: 'Exécution' },
  { width: 844, height: 390, lng: 'de', title: 'Ausführungsdiagnose', execution: 'Ausführung' },
  { width: 390, height: 844, lng: 'zh', title: '执行诊断', execution: '执行' },
  { width: 640, height: 450, lng: 'en', title: 'Execution diagnostics', execution: 'Execution' },
] as const;
for (const { width, height, lng, title, execution } of cases)
  test(`diagnostic dialog reflows at ${width}x${height} ${lng} and closes with Escape`, async ({
    page,
    authenticate,
    mockApi,
    apiNetworkGuard,
  }, testInfo) => {
    await page.setViewportSize({ width, height });
    const account = await authenticate({ language: lng, is_superuser: true });
    const debug = debugObservationFixture(page, apiNetworkGuard);
    await mockApi([
      ...discussionFixture(account.id).routes,
      idleNotificationStream,
      ...debug.routes,
    ]);
    await page.goto(`/${lng}/dashboard/chat`);
    // Text enlargement is distinct from a small viewport; exercise both together.
    if (width === 640)
      await page.evaluate(() => {
        document.documentElement.style.fontSize = '200%';
      });
    const toggle = page.getByRole('button', { name: title, exact: true });
    await expect(toggle).toBeVisible();
    await toggle.click();
    const panel = page.getByRole('dialog');
    await expect(panel.getByRole('combobox', { name: execution })).toBeVisible();
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)
    ).toBe(true);
    expect(await panel.evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true);
    await page.screenshot({ path: testInfo.outputPath(`debug-mobile-${width}.png`) });
    const scan = await scanPage(page, testInfo, `debug-mobile-${width}`);
    expect(scan.blocking, scan.summary).toEqual([]);
    const event = panel.getByRole('button', { name: /React agent/ });
    await event.click();
    await expect(event).toHaveAttribute('aria-expanded', 'true');
    await expect(panel.getByText('synthetic-model', { exact: true }).first()).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(panel).not.toBeVisible();
    await expect(toggle).toBeFocused();
    if (width === 640) {
      // Enlarged chrome must remain reachable in BOTH directions, without a
      // sticky header/composer covering the other's controls.
      const composer = page.getByRole('textbox', { name: 'Type your message...' });
      await composer.click();
      await expect(composer).toBeFocused();
      await toggle.click();
      await expect(panel).toBeVisible();
      await page.keyboard.press('Escape');
    }
    await expect.poll(() => debug.counts().closed).toBe(width === 640 ? 4 : 2);
    const after = debug.counts();
    await page.waitForTimeout(5500);
    expect(debug.counts()).toEqual(after);
  });

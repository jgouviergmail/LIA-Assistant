import { test, expect, idleNotificationStream } from '../fixtures';
import { discussionFixture } from '../fixtures/discussions';
import {
  debugObservationFixture,
  diagnosticEvent,
  diagnosticFrame,
} from '../fixtures/debug-observation';
import { scanPage } from '../a11y/scan';

test('an older server leaves diagnostics unavailable and the conversation operational', async ({
  page,
  authenticate,
  mockApi,
}) => {
  const account = await authenticate({ language: 'en', is_superuser: true });
  const discussion = discussionFixture(account.id);
  let attempts = 0;
  await mockApi([
    ...discussion.routes,
    idleNotificationStream,
    {
      url: '**/api/v1/debug/observations',
      method: 'POST',
      handler: async route => {
        attempts++;
        await route.fulfill({ status: 404, json: { detail: 'Not Found' } });
      },
    },
  ]);
  await page.goto('/en/dashboard/chat');
  const toggle = page.getByRole('button', { name: 'Execution diagnostics', exact: true });
  await toggle.click();
  const panel = page.getByRole('complementary', { name: 'Execution diagnostics' });
  await expect(panel.getByRole('status')).toContainText('unavailable');
  const input = page.getByRole('textbox').last();
  await input.fill('Chat still works with the previous server');
  await input.press('Enter');
  await expect.poll(() => discussion.turns.length).toBe(1);
  await expect(page.getByText('Réponse dans la bonne discussion', { exact: true })).toBeVisible();
  await toggle.click();
  await page.waitForTimeout(5500);
  expect(attempts).toBe(2);
});

test('diagnostic timeline is optional, chronological and isolated from chat', async ({
  page,
  authenticate,
  mockApi,
  apiNetworkGuard,
}, testInfo) => {
  const account = await authenticate({
    language: 'en',
    is_superuser: true,
    timezone: 'Asia/Tokyo',
  });
  const discussion = discussionFixture(account.id);
  const debug = debugObservationFixture(page, apiNetworkGuard);
  await mockApi([
    ...discussion.routes,
    idleNotificationStream,
    ...debug.routes,
    { url: '**/api/v1/auth/me', handler: route => route.fulfill({ json: account }) },
    {
      url: `**/api/v1/users/${account.id}`,
      method: 'PATCH',
      handler: async route => {
        const patch: unknown = route.request().postDataJSON();
        if (
          typeof patch !== 'object' ||
          patch === null ||
          !('theme' in patch) ||
          (patch.theme !== 'dark' && patch.theme !== 'oled')
        )
          throw new Error('Unexpected preference write');
        account.theme = patch.theme;
        await route.fulfill({ json: account });
      },
    },
  ]);
  const errors: string[] = [];
  const externalRequests: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('request', request => {
    if (/google(?:apis)?\.com$/.test(new URL(request.url()).hostname))
      externalRequests.push(request.url());
  });
  await page.goto('/en/dashboard/chat');
  const toggle = page.getByRole('button', { name: 'Execution diagnostics', exact: true });
  await expect(toggle).toBeVisible();
  expect(debug.counts()).toEqual({ created: 0, renewed: 0, closed: 0, historyReads: 0 });
  await toggle.focus();
  await page.keyboard.press('Enter');
  const panel = page.getByRole('complementary', { name: 'Execution diagnostics' });
  await expect(panel.getByRole('tab', { name: 'Steps', exact: true })).toHaveAttribute(
    'aria-selected',
    'true'
  );
  await expect(panel.getByText('synthetic-model', { exact: true })).toBeVisible();
  await expect.poll(debug.nativeReads).toBeGreaterThan(0);
  await panel.getByRole('tab', { name: 'Events', exact: true }).click();
  await expect(panel.getByText('search_calendar', { exact: true })).toHaveCount(2);
  await expect(panel.locator('time[datetime="2026-12-03T10:00:04Z"]')).toContainText('07:00:04');
  await expect(panel.locator('time[datetime="2026-12-03T10:00:04Z"]')).toContainText('GMT+9');
  await expect(panel.getByRole('status')).toContainText('Observ');
  await panel.getByRole('button', { name: 'Read recorded facts' }).click();
  await expect(panel.getByText(/0\.363456/)).toBeVisible();
  const event = panel.getByRole('button', { name: /memory_extraction/ });
  await event.click();
  await expect(panel.getByText('<img src=x onerror=alert(1)>', { exact: true })).toBeVisible();
  expect(await panel.locator('img').count()).toBe(0);
  await panel.locator('summary').filter({ hasText: 'Filter events' }).click();
  const search = panel.getByRole('searchbox', { name: 'Filter events' });
  await panel.getByRole('combobox', { name: 'Execution' }).selectOption('execution-001');
  await search.fill('calendar');
  debug.chatStreams[0].send(
    diagnosticFrame(diagnosticEvent(8, { run_id: 'execution-002', phase: 'new-run' }))
  );
  // The explicitly selected old execution stays readable during new work.
  await expect(panel.getByRole('combobox', { name: 'Execution' })).toHaveValue('execution-001');
  await expect(search).toBeFocused();
  await expect(panel.getByRole('button', { name: /search_calendar/ })).toHaveCount(2);
  await search.fill('');
  await panel.getByRole('button', { name: /memory_extraction/ }).click();
  const downloaded = page.waitForEvent('download');
  await panel.getByRole('button', { name: 'Export technical snapshot' }).click();
  const download = await downloaded;
  const stream = await download.createReadStream();
  if (!stream) throw new Error('Expected the diagnostic download');
  let exported = '';
  for await (const chunk of stream) exported += chunk.toString();
  expect(exported).not.toContain('PRIVATE');
  expect(exported).not.toContain('<img');
  expect(JSON.parse(exported)).toMatchObject({ run_id: 'execution-001', partial: true });
  expect(debug.counts().historyReads).toBe(1);
  await panel.locator('summary').filter({ hasText: 'Filter events' }).click();
  await panel.getByRole('tab', { name: 'Steps', exact: true }).click();
  await panel
    .getByRole('tabpanel')
    .first()
    .evaluate(element => {
      element.scrollTop = 0;
    });
  await page.screenshot({ path: testInfo.outputPath('debug-desktop-light.png') });
  const scan = await scanPage(page, testInfo, 'debug-observation');
  expect(scan.blocking, scan.summary).toEqual([]);
  await page.getByRole('button', { name: 'Switch to dark mode', exact: true }).click();
  await expect(page.locator('html')).toHaveClass(/dark/);
  await page.screenshot({ path: testInfo.outputPath('debug-desktop-dark.png') });
  const dark = await scanPage(page, testInfo, 'debug-observation-dark');
  expect(dark.blocking, dark.summary).toEqual([]);
  await page.getByRole('button', { name: 'Switch to OLED black', exact: true }).click();
  await expect.poll(() => account.theme).toBe('oled');
  await page.screenshot({ path: testInfo.outputPath('debug-desktop-oled.png') });
  const oled = await scanPage(page, testInfo, 'debug-observation-oled');
  expect(oled.blocking, oled.summary).toEqual([]);
  await panel.getByRole('tab', { name: 'JEV calls', exact: true }).click();
  expect(debug.counts().closed).toBe(0);
  await expect.poll(() => debug.counts().created).toBe(2);
  debug.chatStreams[0].send(
    diagnosticFrame(
      diagnosticEvent(9, { phase: 'arrived_while_jev_selected', status: 'completed' })
    )
  );
  await panel.getByRole('tab', { name: 'Execution', exact: true }).click();
  await expect(panel.getByRole('button', { name: /Arrived while jev selected/ })).toBeVisible();
  expect(debug.counts().created).toBe(2);
  await panel.getByRole('button', { name: 'Close', exact: true }).click();
  await expect.poll(() => debug.counts().closed).toBe(2);
  await expect(toggle).toBeFocused();
  const after = debug.counts();
  await page.waitForTimeout(5500);
  expect(debug.counts()).toEqual(after);
  expect(errors).toEqual([]);
  expect(externalRequests).toEqual([]);
  // Chromium's own proxy probe remains denied; no application request gets this exemption.
  expect(
    apiNetworkGuard.blockedRequests.filter(value => value !== 'CONNECT www.google.com:443')
  ).toEqual([]);
});

test('hidden document stops diagnostic reads and writes while the chat keeps working', async ({
  page,
  authenticate,
  mockApi,
  apiNetworkGuard,
}) => {
  await page.addInitScript(() => {
    const write = Storage.prototype.setItem;
    Storage.prototype.setItem = function (key, value) {
      if (key.startsWith('lia_debug_metrics_history')) {
        const root = document.documentElement;
        root.dataset.debugWrites = String(Number(root.dataset.debugWrites ?? 0) + 1);
      }
      return write.call(this, key, value);
    };
  });
  const account = await authenticate({ language: 'en', is_superuser: true });
  const discussion = discussionFixture(account.id);
  const debug = debugObservationFixture(page, apiNetworkGuard);
  await mockApi([...discussion.routes, idleNotificationStream, ...debug.routes]);
  await page.goto('/en/dashboard/chat');
  const toggle = page.getByRole('button', { name: 'Execution diagnostics', exact: true });
  await expect(toggle).toBeVisible();
  expect(debug.counts().created).toBe(0);
  expect(await page.locator('html').getAttribute('data-debug-writes')).toBeNull();
  await toggle.click();
  await expect
    .poll(async () => Number(await page.locator('html').getAttribute('data-debug-writes')))
    .toBeGreaterThan(0);
  // Drive the real visibility listener, controlling the browser API input in this hermetic case.
  await page.evaluate(() => {
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' });
    document.dispatchEvent(new Event('visibilitychange'));
  });
  await expect(page.getByRole('complementary', { name: 'Execution diagnostics' })).toHaveCount(0);
  await expect.poll(() => debug.counts().closed).toBe(2);
  await expect.poll(() => debug.chatStreams[0].closed()).toBe(1);
  const stopped = debug.counts();
  const writes = await page.locator('html').getAttribute('data-debug-writes');
  const nativeReads = debug.nativeReads();
  debug.chatStreams[0].send(diagnosticFrame(diagnosticEvent(10, { phase: 'late-private-event' })));
  const input = page.getByRole('textbox').last();
  await input.fill('Test with hidden diagnostics');
  await input.press('Enter');
  await expect.poll(() => discussion.turns.length).toBe(1);
  await expect(page.getByText('Réponse dans la bonne discussion', { exact: true })).toBeVisible();
  await page.waitForTimeout(5500);
  expect(debug.counts()).toEqual(stopped);
  expect(debug.nativeReads()).toBe(nativeReads);
  expect(await page.locator('html').getAttribute('data-debug-writes')).toBe(writes);
  await page.evaluate(() => {
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'visible' });
    document.dispatchEvent(new Event('visibilitychange'));
  });
  await expect.poll(() => debug.counts().created).toBe(4);
  await expect(page.getByText('late-private-event', { exact: true })).toHaveCount(0);
  await toggle.click();
  await expect.poll(() => debug.counts().closed).toBe(4);
});

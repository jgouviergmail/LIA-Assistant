/**
 * The suite's present (`fixtures/clock.ts`): every page reads E2E_NOW, flowing, and only its
 * `Date` moves — timers stay the browser's own (2026-12-15).
 *
 * Installing Playwright's clock on every page faked its timers and `requestAnimationFrame` too,
 * and the chat then paginated on its own (`chat-initial-scroll`): what this journey proves is the
 * date shifted with nothing else touched, the native behaviour of `Date` kept, and a second page
 * of the same context living at the same present.
 */
import { test, expect } from '../fixtures';
import { E2E_NOW, suiteNow } from '../fixtures/clock';

test('a page reads the suite present with its own timers, a second page shares it', async ({
  page,
  context,
}) => {
  await page.goto('/en/login');
  const read = await page.evaluate(() => ({
    now: Date.now(),
    iso: new Date().toISOString(),
    isDate: new Date() instanceof Date,
    sameUtc: Date.UTC(2026, 11, 16, 11),
    parsed: Date.parse('2026-12-16T11:00:00Z'),
    called: typeof Date(),
    built: new Date(0).toISOString(),
    playwrightClock: '__pwClock' in globalThis,
  }));
  expect(read.iso.slice(0, 10)).toBe('2026-12-16');
  expect(read.now).toBeGreaterThanOrEqual(E2E_NOW);
  expect(Math.abs(read.now - suiteNow())).toBeLessThan(5_000);
  expect(read.isDate).toBe(true);
  expect(read.sameUtc).toBe(E2E_NOW);
  expect(read.parsed).toBe(E2E_NOW);
  expect(read.called).toBe('string');
  expect(read.built).toBe('1970-01-01T00:00:00.000Z');
  // Nothing but `Date` moved: no fake clock stands behind the page's timers.
  expect(read.playwrightClock).toBe(false);

  const second = await context.newPage();
  await second.goto('/en/login');
  const elsewhere = await second.evaluate(() => Date.now());
  expect(Math.abs(elsewhere - suiteNow())).toBeLessThan(5_000);
  await second.close();
});

test("a journey that installs Playwright's clock keeps its own instant from document to document", async ({
  page,
}) => {
  // Playwright replays its clock on every new document from `Date.now()` minus its server's own
  // time: the shift steps aside under it, or each replay would jump by the offset.
  const own = Date.parse('2026-07-18T10:00:00Z');
  await page.clock.install({ time: own });
  await page.goto('/en/login');
  await page.goto('/en/login?again=1');
  const now = await page.evaluate(() => Date.now());
  expect(now - own).toBeGreaterThanOrEqual(0);
  expect(now - own).toBeLessThan(60_000);
});

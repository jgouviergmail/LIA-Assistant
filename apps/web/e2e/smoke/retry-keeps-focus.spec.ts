/**
 * A failed read's Retry keeps the keyboard (owner rule 2026-11-26: a refresh never loses the
 * focus; ADR-206 amendment).
 *
 * The read door keeps the failure said while its retry reads, so the Retry stays where it is,
 * says it is on its way and refuses a second press. Once the read lands, the failure leaves with
 * its Retry: Chrome blurs the focused button inside React's commit, and what replaced it takes the
 * keyboard — never the page, never the search field above. The search box's clear button gives
 * the keyboard back to its field. jsdom blurs nothing on removal: this journey is the browser's
 * proof.
 */
import { test, expect, waitForHydration, waitForMockGate } from '../fixtures';

const CUT = '2026-11-01T12:00:00Z';

function timeline(params: URLSearchParams) {
  return {
    events: [
      {
        kind: 'journal_entry',
        ref_id: 'first',
        text: 'A note kept',
        occurred_at: '2026-10-31T11:30:00Z',
        status: null,
      },
    ],
    totals: [{ kind: 'journal_entry', total: 26, truncated: false }],
    offset: 0,
    limit: 25,
    has_more: true,
    failed_kinds: [],
    window_days: 30,
    criteria: {
      q: params.get('q') ?? '',
      kinds: params.getAll('kinds'),
      sort: params.get('sort') ?? 'recent',
      as_of: params.get('as_of') ?? CUT,
    },
  };
}

test('a failed read’s Retry says it reads, then hands the keyboard to what it read', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await authenticate();
  let reads = 0;
  let failing = true;
  const held = Promise.withResolvers<void>();
  await mockApi([
    { url: '**/api/v1/config', json: { features: { activity_timeline_enabled: true } } },
    {
      url: '**/api/v1/activity/timeline*',
      handler: async (route, signal) => {
        reads += 1;
        if (failing) {
          await route.fulfill({ status: 503, json: { detail: 'temporarily_unavailable' } });
          return;
        }
        if (!(await waitForMockGate(held.promise, signal))) return;
        await route.fulfill({ json: timeline(new URL(route.request().url()).searchParams) });
      },
    },
  ]);
  await page.goto('/en/dashboard/activity');
  await waitForHydration(page, 'input[type="search"]');
  const retry = page.getByRole('button', { name: 'Retry', exact: true });
  await expect(retry).toBeVisible();

  failing = false;
  await retry.focus();
  const before = reads;
  await page.keyboard.press('Enter');
  // On its way: the failure stays said, the Retry keeps the keyboard and refuses another press.
  await expect(retry).toHaveAttribute('aria-busy', 'true');
  await expect(retry).toBeFocused();
  await expect.poll(() => reads).toBe(before + 1);
  await page.keyboard.press('Enter');
  // A refused press sends nothing: give it the time a read would take to reach the mock.
  await page.waitForTimeout(250);
  expect(reads).toBe(before + 1);

  held.resolve();
  await expect(page.getByText('A note kept', { exact: true })).toBeVisible();
  await expect(retry).toHaveCount(0);
  // What replaced the failure takes the keyboard: a control after the search box, never a field.
  const focused = await page.evaluate(() => {
    const active = document.activeElement;
    const search = document.querySelector('input[type="search"]');
    return {
      body: active === document.body,
      field: active instanceof HTMLInputElement || active instanceof HTMLTextAreaElement,
      afterSearch:
        !!active &&
        !!search &&
        (search.compareDocumentPosition(active) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0,
      name: active?.textContent?.trim() ?? '',
    };
  });
  expect(focused.body).toBe(false);
  expect(focused.field).toBe(false);
  expect(focused.afterSearch).toBe(true);
});

test('the search box’s clear button gives the keyboard back to its field', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await authenticate();
  await mockApi([
    { url: '**/api/v1/config', json: { features: { activity_timeline_enabled: true } } },
    {
      url: '**/api/v1/activity/timeline*',
      handler: async route => {
        await route.fulfill({ json: timeline(new URL(route.request().url()).searchParams) });
      },
    },
  ]);
  await page.goto('/en/dashboard/activity');
  await waitForHydration(page, 'input[type="search"]');
  const search = page.getByRole('searchbox');
  await search.fill('note');

  const clear = page.getByRole('button', { name: 'Clear the search', exact: true });
  await clear.focus();
  await page.keyboard.press('Enter');

  await expect(search).toHaveValue('');
  await expect(clear).toHaveCount(0);
  await expect(search).toBeFocused();
});

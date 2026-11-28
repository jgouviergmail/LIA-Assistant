/** Personal health is a native page; only explicit confirmation erases data. */
import { test, expect } from '../fixtures';
import { awaitStyledPage, expectNoOverflow } from './overflow-report';
import { scanPage } from '../a11y/scan';
import type { HealthMetricsAggregateResponse } from '../../src/hooks/useHealthMetrics';

const aggregate: HealthMetricsAggregateResponse = {
  period: 'day',
  from_ts: '2026-11-01T00:00:00Z',
  to_ts: '2026-11-02T00:00:00Z',
  averages: { heart_rate_avg: 72, steps_per_day_avg: 1240 },
  points: [
    {
      bucket: '2026-11-01T00:00:00Z',
      heart_rate_avg: 72,
      heart_rate_min: 60,
      heart_rate_max: 110,
      steps_total: 1240,
      has_data: true,
    },
  ],
};

for (const width of [390, 1440]) {
  test(`health readings and confirmed management at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    const browserErrors: string[] = [];
    page.on('pageerror', error => browserErrors.push(error.message));
    await page.setViewportSize({ width, height: 1000 });
    await authenticate({ language: 'en' });
    let deletes = 0;
    let tokenReads = 0;
    await mockApi([
      {
        url: '**/api/v1/health-metrics/aggregate*',
        handler: route =>
          route.fulfill({
            json: deletes
              ? {
                  ...aggregate,
                  points: [],
                  averages: { heart_rate_avg: null, steps_per_day_avg: null },
                }
              : aggregate,
          }),
      },
      {
        url: '**/api/v1/health-metrics/tokens',
        handler: async route => {
          tokenReads++;
          await route.fulfill({ json: { tokens: [] } });
        },
      },
      {
        url: '**/api/v1/health-metrics/all',
        method: 'DELETE',
        handler: async route => {
          deletes++;
          await route.fulfill({ json: { scope: 'all', kind: null, affected_rows: 2 } });
        },
      },
    ]);
    await page.goto('/en/dashboard/health');
    await awaitStyledPage(page, 'health page');
    await expect(page.getByRole('heading', { level: 1, name: 'Health data' })).toBeVisible();
    await expect(page.getByText('60 bpm', { exact: true })).toBeVisible();
    await expectNoOverflow(page, `health page @${width}`);
    const { blocking, summary } = await scanPage(page, testInfo, `health page @${width}`);
    expect(blocking, summary).toEqual([]);
    await page.screenshot({ path: testInfo.outputPath('health-page.png'), fullPage: true });
    await page.getByText('Data management', { exact: true }).click();
    await page.getByRole('button', { name: 'Delete', exact: true }).click();
    const confirmation = page.getByRole('alertdialog');
    await expect(confirmation).toBeVisible();
    expect(deletes).toBe(0);
    await confirmation.getByRole('button', { name: 'Confirm', exact: true }).click();
    await expect(page.getByText('60 bpm', { exact: true })).toHaveCount(0);
    expect(deletes).toBe(1);
    expect(tokenReads).toBe(0);
    expect(browserErrors).toEqual([]);
  });
}

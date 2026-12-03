/**
 * What News cost its reader today, at the foot of the page: folded it says the day's total,
 * unfolded it sets what News does on its own apart from what was asked, and each automatic
 * function stands beside the switch that stops it — the settings' own choice, written at once.
 */
import AxeBuilder from '@axe-core/playwright';
import { test, expect } from '../fixtures';
import { newsRoutes } from '../fixtures/news';
import { feedItems, feedPage, feedPicture, feedSources } from '../fixtures/news-feed';
import { keepShot } from '../fixtures/evidence';
import type { UsageToday } from '../../src/types/usage';

const DAY: UsageToday = {
  day_start: '2026-12-02T00:00:00Z',
  resets_at: '2026-12-03T00:00:00Z',
  lines: [
    {
      feature: 'digest',
      trigger: 'automatic',
      calls: 3,
      input_tokens: 24100,
      output_tokens: 1480,
      cost_eur: '0.0042',
    },
    {
      feature: 'translate_metadata',
      trigger: 'automatic',
      calls: 12,
      input_tokens: 15000,
      output_tokens: 2600,
      cost_eur: '0.0021',
    },
    {
      feature: 'categories',
      trigger: 'automatic',
      calls: 149,
      input_tokens: 425000,
      output_tokens: 35000,
      cost_eur: '0.0165',
    },
    {
      feature: 'explain',
      trigger: 'asked',
      calls: 2,
      input_tokens: 14200,
      output_tokens: 4100,
      cost_eur: '0.0058',
    },
    {
      feature: 'fact_check',
      trigger: 'asked',
      calls: 1,
      input_tokens: 6900,
      output_tokens: 1300,
      cost_eur: '0.001',
    },
  ],
  calls: 167,
  input_tokens: 485200,
  output_tokens: 44480,
  cost_eur: '0.0296',
  allowance_eur: '5',
};

for (const width of [390, 1280]) {
  test(`News says what its AI cost today and switches what runs alone at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await authenticate({ language: 'en', timezone: 'Europe/Paris' });
    const writes: { expected_version: number; patch: Record<string, unknown> }[] = [];
    await mockApi(newsRoutes(true, writes, true, true));
    let reads = 0;
    await mockApi([
      { url: '**/api/v1/news/sources', json: feedSources },
      { url: '**/api/v1/news/query', json: feedPage },
      {
        url: '**/api/v1/news/articles/*/image?*',
        handler: async route => {
          const index = feedItems.findIndex(item => route.request().url().includes(item.id));
          await route.fulfill({ contentType: 'image/svg+xml', body: feedPicture(index) });
        },
      },
      {
        url: '**/api/v1/news/usage/today',
        handler: async route => {
          reads += 1;
          await route.fulfill({ json: DAY });
        },
      },
    ]);
    await page.goto('/en/dashboard/news');
    await expect(page.getByRole('article').first()).toBeVisible();

    // Folded: one discreet line, the day's total and its calls.
    const block = page.locator('details').filter({ hasText: 'AI use today' });
    await expect(block.locator('summary')).toContainText('€0.030');
    await expect(block.locator('summary')).toContainText('167 calls');
    await expect(block.getByText('What LIA does on its own')).toBeHidden();
    await expect.poll(() => reads).toBe(1);

    // Unfolded, the day is read again, and says its total against the day's allowance.
    await block.locator('summary').click();
    await expect.poll(() => reads).toBe(2);
    await expect(block.getByText('€0.030 of €5.00 today')).toBeVisible();
    await expect(block.getByText(/starts again at 01:00/)).toBeVisible();

    // What News does on its own, each function with its figures and its switch.
    const alone = block.getByRole('region', { name: 'What LIA does on its own' });
    await expect(alone.getByRole('listitem')).toHaveText([
      /^The essentials of your feed3 calls · .+ tokens read, .+ written · €0\.004$/,
      /^Translating titles and leads12 calls/,
      /^Filing under categories149 calls · .+ tokens read, .+ written · €0\.017$/,
      // Unused today, still here: what is switched off must be reachable to switch on.
      /^Recognising your topicsNot used today$/,
      /^Gathering articles on one eventNot used today$/,
    ]);
    // Translations have no switch: the allowance bounds them, and the block says so.
    await expect(alone.getByRole('listitem').nth(1).getByRole('switch')).toHaveCount(0);
    await expect(
      block.getByText(/has no switch: your daily News allowance bounds it/)
    ).toBeVisible();

    // What was asked for runs only when asked: no switch there.
    const asked = block.getByRole('region', { name: 'What you asked for' });
    await expect(asked.getByRole('listitem')).toHaveText([
      /^Explain2 calls/,
      /^Check the facts: the verdicts1 call · /,
    ]);
    await expect(asked.getByRole('switch')).toHaveCount(0);

    // A switch is the settings' own choice: pressed here, written at once, the field alone.
    const essentials = alone.getByRole('switch', {
      name: 'Let LIA do it on its own: The essentials of your feed',
    });
    // It shows the settings' choice: the essentials are off for this account (what they cost
    // today was spent before), the categories on.
    await expect(essentials).not.toBeChecked();
    await expect(
      alone.getByRole('switch', { name: 'Let LIA do it on its own: Filing under categories' })
    ).toBeChecked();
    await essentials.focus();
    await page.keyboard.press('Space');
    await expect.poll(() => writes.at(-1)?.patch).toEqual({ digest_enabled: true });
    await expect(essentials).toBeChecked();
    await expect(essentials).toBeFocused();

    await expect(
      block.getByRole('link', { name: 'Open the AI settings of this section' })
    ).toHaveAttribute('href', /section=news/);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)
    ).toBe(true);
    expect((await new AxeBuilder({ page }).include('details').analyze()).violations).toEqual([]);
    await block.scrollIntoViewIfNeeded();
    await keepShot(block, `news-usage-today-${width}.png`);
  });
}

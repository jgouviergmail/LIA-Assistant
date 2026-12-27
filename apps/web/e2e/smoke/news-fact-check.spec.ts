/**
 * Checking the facts of an article, through the real interface: one press lists the claims,
 * the verdicts follow of themselves, and what the server decided is said apart from what
 * the model wrote.
 */
import AxeBuilder from '@axe-core/playwright';
import { test, expect } from '../fixtures';
import { newsRoutes } from '../fixtures/news';
import { readingArticle, readingRevision, readingView } from '../fixtures/news-reading';
import { assistLimits } from '../fixtures/news-assists';
import {
  FACT_CHECK_JOB,
  FACT_CLAIMS_JOB,
  FACT_FIRST,
  factCheckView,
  factClaimsView,
} from '../fixtures/news-fact-check';
import { keepShot } from '../fixtures/evidence';
import type { NewsAssistCommand } from '../../src/types/news';

for (const width of [320, 1280]) {
  test(`one press checks the facts of an article and says what the server decided at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await authenticate({ language: 'en', timezone: 'Europe/Paris' });
    await mockApi(newsRoutes(true, [], true));
    const sent: NewsAssistCommand[] = [];
    await mockApi([
      { url: '**/api/v1/news/limits', json: assistLimits },
      {
        url: `**/api/v1/news/articles/${readingArticle}?*`,
        json: { ...readingView, is_read: true },
      },
      { url: '**/api/v1/news/assists/history', json: { total: 0, items: [] } },
      { url: `**/api/v1/news/assists/${FACT_CLAIMS_JOB}`, json: factClaimsView },
      { url: `**/api/v1/news/assists/${FACT_CHECK_JOB}`, json: factCheckView },
      {
        url: '**/api/v1/news/assists',
        handler: async route => {
          const command: NewsAssistCommand = route.request().postDataJSON();
          sent.push(command);
          await route.fulfill({
            status: 202,
            json: command.action === 'fact_check' ? factCheckView : factClaimsView,
          });
        },
      },
    ]);
    await page.goto(`/en/dashboard/news/${readingArticle}?revision=${readingRevision}`);
    const panel = page.getByRole('region', { name: 'LIA and this article' });
    // What the act costs is said before a press: two requests.
    await expect(panel.getByText(/two requests, each counted in your usage/)).toBeVisible();
    expect(sent).toHaveLength(0);

    await panel.getByRole('button', { name: 'Check the facts', exact: true }).click();
    const first = panel.getByRole('listitem', { name: 'Claim 1' });
    const second = panel.getByRole('listitem', { name: 'Claim 2' });
    await expect(first).toBeVisible();
    // One gesture, two acts: the second names the first, and nothing else was pressed.
    expect(sent.map(command => command.action)).toEqual(['claims', 'fact_check']);
    expect(sent[1]).toMatchObject({ claims_job_id: FACT_CLAIMS_JOB, refs: [readingView.ref] });

    // The owner's format: claim, verdict, evidence with value, date and source, confidence.
    await expect(first.getByText(FACT_FIRST, { exact: true })).toBeVisible();
    await expect(first.getByText('Confirmed', { exact: true })).toBeVisible();
    await expect(first.getByText('2.1%', { exact: true })).toBeVisible();
    await expect(first.getByText('November 2026', { exact: true })).toBeVisible();
    await expect(first.getByText('Primary source', { exact: true })).toBeVisible();
    await expect(first.getByText('Read on the page', { exact: true })).toBeVisible();
    const source = first.getByRole('link', { name: 'Open the page of Insee (new tab)' });
    await expect(source).toHaveAttribute('href', 'https://www.insee.fr/en/statistiques/1');
    await expect(source).toHaveAttribute('target', '_blank');
    await expect(first.getByText(/^High/)).toBeVisible();
    // A source chosen that returned nothing is a named blind spot.
    await expect(first.getByText('Eurostat: no result', { exact: true })).toBeVisible();

    // What the server decided is said apart from what the model wrote.
    await expect(second.getByText('Unverifiable as it stands', { exact: true })).toBeVisible();
    await expect(
      second.getByText(/The model had written “Mostly confirmed”: no passage it quoted was found/)
    ).toBeVisible();
    await expect(second.getByText(/The model rated it “Medium”/)).toBeVisible();
    await expect(second.getByText('No evidence kept.', { exact: true })).toBeVisible();
    await expect(second.getByText('Reuters: the search failed', { exact: true })).toBeVisible();
    await expect(panel.getByText('4 searches in your reference sources')).toBeVisible();

    // The owner's method (2026-12-05): the check opens on its summary, a verdict short of
    // « confirmed » gives the accurate information, and what the article states without
    // showing it stands apart, by kind, with its words and why.
    await expect(
      panel.getByRole('list', { name: 'The check at a glance' }).getByRole('listitem')
    ).toHaveText([
      '1 verified fact',
      '1 to correct',
      '1 unverifiable',
      '1 passage to read with care',
    ]);
    const third = panel.getByRole('listitem', { name: 'Claim 3' });
    await expect(third.getByText('The accurate information', { exact: true })).toBeVisible();
    await expect(
      third.getByText(/1\.2 million households reduced their heating in 2026/)
    ).toBeVisible();
    await expect(first.getByText('The accurate information', { exact: true })).toHaveCount(0);
    const flagged = panel.getByRole('region', {
      name: 'What the article states without showing it',
    });
    const opinions = flagged.getByRole('group', { name: 'Opinions and judgements' });
    await expect(opinions.getByText('a welcome and long-awaited decision')).toBeVisible();
    await expect(
      opinions.getByText('The minister’s appreciation, reported as such.')
    ).toBeVisible();
    await expect(panel.getByText(/0\.002/)).toBeVisible();

    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)
    ).toBe(true);
    const axe = await new AxeBuilder({ page }).include('[aria-labelledby]').analyze();
    expect(axe.violations).toEqual([]);
    await keepShot(panel, `news-fact-check-${width}.png`);
  });
}

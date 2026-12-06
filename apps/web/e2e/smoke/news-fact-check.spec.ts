/**
 * Checking the facts of an article, through the real interface: one press lists the claims,
 * the verdicts follow of themselves, and what the server decided is said apart from what
 * the model wrote.
 */
import AxeBuilder from '@axe-core/playwright';
import { test, expect } from '../fixtures';
import { newsRoutes } from '../fixtures/news';
import { readingArticle, readingRevision, readingView } from '../fixtures/news-reading';
import { assistLimits, assistView } from '../fixtures/news-assists';
import { keepShot } from '../fixtures/evidence';
import type { NewsAssistCommand, NewsAssistView, NewsFactClaim } from '../../src/types/news';

const CLAIMS_JOB = 'c1a1b0de-0000-4000-8000-000000000001';
const CHECK_JOB = 'c1a1b0de-0000-4000-8000-000000000002';
const FIRST = 'In November 2026, consumer prices rose by 2.1% over one year in France.';
const SECOND = 'The minister announced a second measurement campaign for the spring of 2027.';
const PASSAGE = 'In November 2026, consumer prices rise by 2.1% over one year.';
const THIRD = 'Thousands of households have already cut their heating this winter.';
const HOUSEHOLDS = 'In 2026, 1.2 million households reduced their heating.';
const claims: NewsFactClaim[] = [
  {
    id: 1,
    statement: FIRST,
    kind: 'figure',
    block: 'b1',
    quote: 'prices rose by 2.1% over one year',
    domains: ['statistics'],
    sources: ['insee', 'eurostat'],
    queries: ['inflation November 2026'],
  },
  {
    id: 2,
    statement: SECOND,
    kind: 'event',
    block: 'b2',
    quote: 'a second measurement campaign',
    domains: ['news'],
    sources: ['ap', 'reuters'],
    queries: ['second measurement campaign 2027'],
  },
  {
    id: 3,
    statement: THIRD,
    kind: 'figure',
    block: 'b1',
    quote: 'thousands of households',
    domains: ['statistics'],
    sources: ['insee', 'eurostat'],
    queries: ['households heating 2026'],
  },
];
const base = { ...assistView, answer: null, sources: [] };
const listed: NewsAssistView = {
  ...base,
  action: 'claims',
  job: { ...assistView.job, job_id: CLAIMS_JOB },
  claims: {
    language: 'en',
    claims,
    checked_max: 5,
    listed: 8,
    unchecked: 1,
    withdrawn: 1,
    capped: false,
  },
};
const checked: NewsAssistView = {
  ...base,
  action: 'fact_check',
  job: { ...assistView.job, job_id: CHECK_JOB },
  fact: {
    claims_job: CLAIMS_JOB,
    claims,
    research: {
      status: 'used',
      provider: 'searxng',
      searched_at: '2026-12-02T10:00:05Z',
      searches: 4,
      documents: [
        {
          id: 2,
          claim: 1,
          source: 'insee',
          url: 'https://www.insee.fr/en/statistiques/1',
          title: 'Consumer price index, November 2026',
          read: 'page',
          blocks: [{ id: 'p1', kind: 'paragraph', text: PASSAGE }],
        },
        {
          id: 3,
          claim: 3,
          source: 'insee',
          url: 'https://www.insee.fr/en/statistiques/2',
          title: 'Household energy, 2026',
          read: 'page',
          blocks: [{ id: 'p1', kind: 'paragraph', text: HOUSEHOLDS }],
        },
      ],
      gaps: [
        { claim: 1, source: 'eurostat', reason: 'no_result' },
        { claim: 2, source: 'ap', reason: 'no_result' },
        { claim: 2, source: 'reuters', reason: 'search_failed' },
      ],
    },
    // What the claims act flagged beside its claims (owner's method, 2026-12-05).
    signals: [
      {
        kind: 'opinion',
        block: 'b2',
        quote: 'a welcome and long-awaited decision',
        why: 'The minister’s appreciation, reported as such.',
      },
    ],
  },
  fact_check: {
    language: 'en',
    verdicts: [
      {
        claim: 1,
        verdict: 'confirmed',
        stated: 'confirmed',
        lowered: null,
        evidence: [
          {
            document: 2,
            block: 'p1',
            quote: PASSAGE,
            fact: 'Consumer prices rose by 2.1% over one year.',
            value: '2.1%',
            date: 'November 2026',
          },
        ],
        withdrawn: 0,
        context: 'National index, all households.',
        confidence: 'high',
        confidence_stated: 'high',
        confidence_reason: 'One primary source, published the same month.',
        unverified: null,
      },
      {
        claim: 2,
        verdict: 'unverifiable',
        stated: 'mostly_confirmed',
        lowered: 'no_evidence',
        evidence: [],
        withdrawn: 1,
        context: null,
        confidence: 'low',
        confidence_stated: 'medium',
        confidence_reason: 'No source returned a passage.',
        unverified: 'No dispatch mentions the announcement.',
      },
      {
        claim: 3,
        verdict: 'mostly_false',
        stated: 'mostly_false',
        lowered: null,
        evidence: [
          {
            document: 3,
            block: 'p1',
            quote: HOUSEHOLDS,
            fact: '1.2 million households reduced their heating.',
            value: '1.2 million',
            date: '2026',
          },
        ],
        withdrawn: 0,
        context: null,
        confidence: 'medium',
        confidence_stated: 'medium',
        confidence_reason: 'One primary source.',
        unverified: null,
        correction: 'According to Insee, 1.2 million households reduced their heating in 2026.',
      },
    ],
  },
  fact_sources: [
    { key: 'ap', name: 'Associated Press (AP News)', nature: 'agency', site: 'apnews.com' },
    { key: 'reuters', name: 'Reuters', nature: 'agency', site: 'reuters.com' },
    { key: 'insee', name: 'Insee', nature: 'primary', site: 'insee.fr' },
    { key: 'eurostat', name: 'Eurostat', nature: 'primary', site: 'ec.europa.eu/eurostat' },
  ],
};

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
      { url: `**/api/v1/news/assists/${CLAIMS_JOB}`, json: listed },
      { url: `**/api/v1/news/assists/${CHECK_JOB}`, json: checked },
      {
        url: '**/api/v1/news/assists',
        handler: async route => {
          const command: NewsAssistCommand = route.request().postDataJSON();
          sent.push(command);
          await route.fulfill({
            status: 202,
            json: command.action === 'fact_check' ? checked : listed,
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
    expect(sent[1]).toMatchObject({ claims_job_id: CLAIMS_JOB, refs: [readingView.ref] });

    // The owner's format: claim, verdict, evidence with value, date and source, confidence.
    await expect(first.getByText(FIRST, { exact: true })).toBeVisible();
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

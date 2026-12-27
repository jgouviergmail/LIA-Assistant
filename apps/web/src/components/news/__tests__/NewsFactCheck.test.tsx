import { webcrypto } from 'node:crypto';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { emulateChromeBlur } from '@/__tests__/chrome-focus';
import { renderWithProviders } from '@/__tests__/test-utils';
import { assistPhase } from '@/lib/news/assist';
import { factGapsOf, factSourceOf } from '@/lib/news/fact-check';
import { NewsArticleAssist } from '../NewsArticleAssist';
import { NewsFactClaims, NewsFactVerdicts } from '../NewsFactCheck';
import { article } from './fixtures';
import type {
  NewsAssistHistory,
  NewsAssistView,
  NewsEvidenceArticle,
  NewsFactClaim,
  NewsFactSignal,
  NewsFactVerdict,
  NewsJob,
} from '@/types/news';

const account = vi.hoisted(() => ({ id: '36a7804c-265d-4920-bb93-fde1a9e36b99' }));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: account }) }));
vi.mock('@/lib/logger', () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));
beforeEach(() => {
  vi.stubGlobal('crypto', webcrypto);
  sessionStorage.clear();
});
afterEach(() => {
  vi.unstubAllGlobals();
  sessionStorage.clear();
});

const CLAIMS_JOB = 'aa144d0f-38a3-4f90-99b7-b94b8f5b1d75';
const CHECK_JOB = 'bb144d0f-38a3-4f90-99b7-b94b8f5b1d75';
const STATEMENT = 'En novembre 2026, les prix ont augmenté de 2,1 % sur un an en France.';
const ARTICLE_WORDS = 'Les prix ont augmenté de 2,1 % sur un an';
const PASSAGE = 'les prix à la consommation augmentent de 2,1 % sur un an';

const jobOf = (id: string): NewsJob => ({
  job_id: id,
  replaces_job_id: null,
  state: 'succeeded',
  call_ids: ['call'],
  reserved_eur: '0',
  usage: {
    reported_eur: '0.002',
    billed_eur: '0.002',
    input_tokens: 100,
    output_tokens: 30,
    cache_read_tokens: 0,
    cache_write_tokens: 0,
    final: true,
  },
});
const base = {
  language: 'fr',
  stale: false,
  covered_articles: 1,
  total_articles: 1,
  created_at: '2026-12-02T10:00:00Z',
  sources: [],
  answer: null,
};
const claim: NewsFactClaim = {
  id: 1,
  statement: STATEMENT,
  kind: 'figure',
  block: 'b1',
  quote: ARTICLE_WORDS,
  domains: ['statistics'],
  sources: ['owid', 'eurostat'],
  queries: ['inflation novembre 2026'],
};
const listed: NewsAssistView = {
  ...base,
  job: jobOf(CLAIMS_JOB),
  action: 'claims',
  claims: {
    language: 'fr',
    claims: [claim],
    checked_max: 5,
    listed: 9,
    unchecked: 2,
    withdrawn: 1,
    capped: false,
  },
};
const settled: NewsFactVerdict = {
  claim: 1,
  verdict: 'mostly_confirmed',
  stated: 'confirmed',
  lowered: 'single_source',
  evidence: [
    {
      document: 2,
      block: 'p1',
      quote: PASSAGE,
      fact: 'Hausse de 2,1 %',
      value: '2,1 %',
      date: null,
    },
  ],
  withdrawn: 1,
  context: 'Indice national.',
  confidence: 'medium',
  confidence_stated: 'high',
  confidence_reason: 'Une seule source.',
  unverified: null,
};
const checked: NewsAssistView = {
  ...base,
  job: jobOf(CHECK_JOB),
  action: 'fact_check',
  fact: {
    claims_job: CLAIMS_JOB,
    claims: [claim],
    research: {
      status: 'used',
      provider: 'searxng',
      searched_at: '2026-12-02T10:00:05Z',
      searches: 2,
      documents: [
        {
          id: 2,
          claim: 1,
          source: 'owid',
          url: 'https://ourworldindata.org/inflation',
          title: 'Inflation',
          read: 'excerpt',
          blocks: [{ id: 'p1', kind: 'paragraph', text: PASSAGE }],
        },
      ],
      gaps: [{ claim: 1, source: 'eurostat', reason: 'no_result' }],
    },
  },
  fact_check: { language: 'fr', verdicts: [settled] },
  fact_sources: [
    { key: 'owid', name: 'Our World in Data', nature: 'secondary', site: 'ourworldindata.org' },
    { key: 'eurostat', name: 'Eurostat', nature: 'primary', site: 'ec.europa.eu/eurostat' },
  ],
};
const NO_HISTORY: NewsAssistHistory = { items: [], total: 0 };

/** The API as a check meets it: an act is asked by a POST, then read by its identity. */
function wire(history: NewsAssistHistory = NO_HISTORY, refuseCheck = false) {
  const fetch = vi.fn<typeof globalThis.fetch>().mockImplementation(async (url, options) => {
    const path = String(url);
    if (path.endsWith('/assists/history')) return Response.json(history);
    if (path.endsWith('/assists')) {
      const asked = JSON.parse(String(options?.body)) as { action: string };
      if (asked.action === 'fact_check' && refuseCheck) {
        return Response.json({ detail: { error_code: 'NEWS_BUDGET_LIMIT' } }, { status: 429 });
      }
      return Response.json(asked.action === 'fact_check' ? checked : listed, { status: 202 });
    }
    if (path.includes(`/assists/${CHECK_JOB}`)) return Response.json(checked);
    if (path.includes('/assists/')) return Response.json(listed);
    throw new Error(`Unexpected request ${path} ${options?.method}`);
  });
  vi.stubGlobal('fetch', fetch);
  return fetch;
}
const acts = (fetch: ReturnType<typeof wire>) =>
  fetch.mock.calls
    .filter(([url]) => String(url).endsWith('/assists'))
    .map(([, options]) => JSON.parse(String(options?.body)) as Record<string, unknown>);

function mount() {
  return renderWithProviders(
    <NewsArticleAssist reference={article.ref} lng="fr" ready allowed questionLimit={1600} />
  );
}

describe('checking the facts of an article', () => {
  it('lists the claims, then asks their verdicts of itself, once, naming the first act', async () => {
    const fetch = wire();
    const user = userEvent.setup();
    mount();
    await user.click(screen.getByRole('button', { name: 'news.ai.actions.fact_check' }));
    // The verdicts arrive without a second press: the check is one gesture.
    const verdict = await screen.findByRole('listitem', { name: 'news.fact.claim_number' });
    await waitFor(() => expect(acts(fetch)).toHaveLength(2));
    const [first, second] = acts(fetch);
    expect(first).toMatchObject({ action: 'claims', scope: 'body' });
    expect(first).not.toHaveProperty('claims_job_id');
    expect(second).toMatchObject({ action: 'fact_check', claims_job_id: CLAIMS_JOB });

    // The owner's format: the claim, its verdict, the evidence, the context, the confidence.
    expect(within(verdict).getByText(STATEMENT)).toBeInTheDocument();
    expect(within(verdict).getByText('news.fact.verdicts.mostly_confirmed')).toBeInTheDocument();
    // What the server decided is said apart from what the model wrote.
    expect(within(verdict).getByText('news.fact.lowered.single_source')).toBeInTheDocument();
    expect(within(verdict).getByText('news.fact.confidence_capped')).toBeInTheDocument();
    expect(within(verdict).getByText('news.fact.withdrawn_evidence')).toBeInTheDocument();
    // The source is named and qualified by the server, and opens outside LIA.
    const link = within(verdict).getByRole('link', { name: 'news.fact.open_source' });
    expect(link).toHaveAttribute('href', 'https://ourworldindata.org/inflation');
    expect(link).toHaveAttribute('rel', 'noopener noreferrer');
    expect(within(verdict).getByText('news.fact.nature.secondary')).toBeInTheDocument();
    expect(within(verdict).getByText('news.fact.read.excerpt')).toBeInTheDocument();
    // An evidence with no date the page carries says so.
    expect(within(verdict).getByText('news.fact.undated')).toBeInTheDocument();
    expect(within(verdict).getByText(PASSAGE)).toBeInTheDocument();
    // A chosen source that gave nothing is a named blind spot.
    expect(within(verdict).getByText('news.fact.gaps.no_result')).toBeInTheDocument();
    expect(screen.getByText('news.fact.research.used')).toBeInTheDocument();
  });

  it('shows claims read again with the press that checks them, and asks nothing by itself', async () => {
    const history: NewsAssistHistory = {
      items: [
        {
          job_id: CLAIMS_JOB,
          action: 'claims',
          question: null,
          scope: 'body',
          state: 'succeeded',
          created_at: '2026-12-02T09:00:00Z',
        },
      ],
      total: 1,
    };
    const fetch = wire(history);
    const user = userEvent.setup();
    mount();
    await user.click(await screen.findByRole('button', { name: /news\.ai\.actions\.claims/ }));
    expect(await screen.findByText(STATEMENT)).toBeInTheDocument();
    // What a check will not verify is counted, never silent.
    expect(screen.getByText('news.fact.unchecked')).toBeInTheDocument();
    expect(screen.getByText('news.fact.withdrawn_claims')).toBeInTheDocument();
    expect(acts(fetch)).toHaveLength(0);
    await user.click(screen.getByRole('button', { name: 'news.fact.verify' }));
    await screen.findByRole('listitem', { name: 'news.fact.claim_number' });
    expect(acts(fetch)).toEqual([
      expect.objectContaining({ action: 'fact_check', claims_job_id: CLAIMS_JOB }),
    ]);
  });

  it('hands the keyboard on when the verify press gives way to the research', async () => {
    const restore = emulateChromeBlur();
    try {
      wire({
        items: [
          {
            job_id: CLAIMS_JOB,
            action: 'claims',
            question: null,
            scope: 'body',
            state: 'succeeded',
            created_at: '2026-12-02T09:00:00Z',
          },
        ],
        total: 1,
      });
      const user = userEvent.setup();
      mount();
      await user.click(await screen.findByRole('button', { name: /news\.ai\.actions\.claims/ }));
      const verify = await screen.findByRole('button', { name: 'news.fact.verify' });
      verify.focus();
      await user.keyboard('{Enter}');
      await screen.findByRole('listitem', { name: 'news.fact.claim_number' });
      await waitFor(() => expect(document.activeElement).not.toBe(document.body));
    } finally {
      restore();
    }
  });

  it('keeps the claims and the press when the verdicts cannot be asked', async () => {
    const fetch = wire(NO_HISTORY, true);
    const user = userEvent.setup();
    mount();
    await user.click(screen.getByRole('button', { name: 'news.ai.actions.fact_check' }));
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    expect(screen.getByText(STATEMENT)).toBeInTheDocument();
    // The refusal is said and the check is not asked again by itself.
    expect(await screen.findByRole('button', { name: 'news.fact.verify' })).toBeInTheDocument();
    expect(acts(fetch).filter(act => act.action === 'fact_check')).toHaveLength(1);
  });
});

describe('a figure the translation of the article could not vouch for', () => {
  const SIGN = 'news.article.figures_to_check';
  /** The article a check reads, with a figure to check in its block `b1`. */
  const read: NewsEvidenceArticle = {
    id: 1,
    ref: article.ref,
    title: 'Les prix de novembre',
    source_label: 'Public Science',
    published_at: null,
    scope: 'full',
    blocks: [],
    marks: [{ kind: 'figures', block_id: 'b1', original: '1200人' }],
  };
  const flagged = (block: string, quote: string): NewsFactSignal => ({
    kind: 'imprecision',
    block,
    quote,
    why: 'Aucune période n’est donnée.',
  });
  const signals = [flagged('b1', 'des hausses de 2,1 %'), flagged('b2', 'une forte hausse')];
  const beside = (words: string) =>
    within(screen.getByText(words).closest('li')!).queryByText(SIGN) !== null;

  it('is said beside the article’s words that hold it, in the claims and in what is flagged', () => {
    const other: NewsFactClaim = { ...claim, id: 2, block: 'b2', quote: 'Les loyers sont stables' };
    renderWithProviders(
      <NewsFactClaims
        value={{
          ...listed,
          sources: [read],
          claims: { ...listed.claims!, claims: [claim, other], signals },
        }}
        lng="fr"
      />
    );
    expect(beside(ARTICLE_WORDS)).toBe(true);
    expect(beside('Les loyers sont stables')).toBe(false);
    expect(beside('des hausses de 2,1 %')).toBe(true);
    expect(beside('une forte hausse')).toBe(false);
  });

  it('is said again beside the verdict of that claim, and never of a reference source', () => {
    renderWithProviders(
      <NewsFactVerdicts
        value={{ ...checked, sources: [read], fact: { ...checked.fact!, signals } }}
        lng="fr"
      />
    );
    const verdict = screen.getByRole('listitem', { name: 'news.fact.claim_number' });
    // One sign: the article's words. The passage below it is the reference source's own.
    expect(within(verdict).getAllByText(SIGN)).toHaveLength(1);
    expect(within(verdict).getByText(SIGN).closest('p')).toHaveTextContent(ARTICLE_WORDS);
    expect(beside('des hausses de 2,1 %')).toBe(true);
    expect(beside('une forte hausse')).toBe(false);
  });

  it('is not said of an article whose figures were all found', () => {
    renderWithProviders(
      <NewsFactVerdicts value={{ ...checked, sources: [{ ...read, marks: undefined }] }} lng="fr" />
    );
    expect(screen.getByText(ARTICLE_WORDS)).toBeInTheDocument();
    expect(screen.queryByText(SIGN)).not.toBeInTheDocument();
  });
});

describe('reading a fact-check', () => {
  it('reads a written act of either kind as ready, and a source by what the server named', () => {
    expect(assistPhase(listed)).toBe('ready');
    expect(assistPhase(checked)).toBe('ready');
    expect(assistPhase({ ...checked, fact_check: null })).toBe('failed');
    expect(factSourceOf(checked, 'eurostat')?.nature).toBe('primary');
    expect(factSourceOf(checked, 'unknown')).toBeNull();
    expect(factGapsOf(checked, 1)).toEqual([{ claim: 1, source: 'eurostat', reason: 'no_result' }]);
    expect(factGapsOf(checked, 2)).toEqual([]);
  });
});

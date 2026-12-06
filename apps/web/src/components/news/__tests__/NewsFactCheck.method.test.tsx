/**
 * « Check the facts » on the owner's method (2026-12-05): the check opens on its summary, a
 * verdict short of « confirmed » gives the exact information its passages state, and what the
 * article says that is no checked fact is shown by kind, with the article's words and why —
 * after the claims, and again beside the verdicts.
 */

import { describe, expect, it, vi } from 'vitest';
import { renderWithProviders, screen, within } from '@/__tests__/test-utils';

// The cost line under an answer reads the account: a signed-in reader, as on the page.
const account = vi.hoisted(() => ({ id: '36a7804c-265d-4920-bb93-fde1a9e36b99' }));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: account }) }));
/** `t` that shows its interpolation, so the counts can be read (`ReminderFiringActions`). */
const { i18nStub } = vi.hoisted(() => ({
  i18nStub: {
    t: (key: string, options?: Record<string, unknown>) =>
      options && Object.keys(options).length > 0
        ? `${key}(${Object.values(options).join(',')})`
        : key,
    i18n: { language: 'fr', changeLanguage: vi.fn(), getResourceBundle: () => ({}) },
  },
}));
vi.mock('react-i18next', () => ({ useTranslation: () => i18nStub }));
import { NewsFactClaims, NewsFactVerdicts } from '../NewsFactCheck';
import type {
  NewsAssistView,
  NewsFactClaim,
  NewsFactInputs,
  NewsFactSignal,
  NewsFactVerdict,
  NewsJob,
} from '@/types/news';

const job = (id: string): NewsJob => ({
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
  created_at: '2026-12-05T10:00:00Z',
  sources: [],
  answer: null,
};
const claim = (id: number): NewsFactClaim => ({
  id,
  statement: `Affirmation ${id}.`,
  kind: 'figure',
  block: 'b1',
  quote: `Les mots ${id}`,
  domains: ['statistics'],
  sources: ['insee', 'eurostat'],
  queries: ['inflation'],
});
const verdict = (id: number, value: NewsFactVerdict['verdict'], correction: string | null) => ({
  claim: id,
  verdict: value,
  stated: value,
  lowered: null,
  evidence: [],
  withdrawn: 0,
  context: null,
  confidence: 'medium' as const,
  confidence_stated: 'medium' as const,
  confidence_reason: null,
  unverified: null,
  correction,
});
const SIGNALS: NewsFactSignal[] = [
  {
    kind: 'influence',
    block: 'b2',
    quote: 'Une catastrophe annoncée',
    why: 'Un appel à la peur plutôt qu’un fait.',
  },
  {
    kind: 'opinion',
    block: 'b2',
    quote: 'Le ministre juge ce résultat encourageant',
    why: 'L’appréciation du ministre.',
  },
];

const listed = (signals: NewsFactSignal[], withdrawn = 0, cut = 0): NewsAssistView => ({
  ...base,
  job: job('claims'),
  action: 'claims',
  claims: {
    language: 'fr',
    claims: [claim(1)],
    checked_max: 5,
    listed: 1,
    unchecked: 0,
    withdrawn: 0,
    capped: false,
    signals,
    signals_withdrawn: withdrawn,
    signals_cut: cut,
  },
});

const FACT: NewsFactInputs = {
  claims_job: 'claims',
  claims: [claim(1), claim(2), claim(3)],
  research: {
    status: 'used',
    provider: 'searxng',
    searched_at: '2026-12-05T10:00:05Z',
    searches: 3,
    documents: [],
    gaps: [],
  },
  signals: SIGNALS,
};
const checked: NewsAssistView = {
  ...base,
  job: job('check'),
  action: 'fact_check',
  fact: FACT,
  fact_check: {
    language: 'fr',
    verdicts: [
      verdict(1, 'confirmed', null),
      verdict(2, 'false', 'Selon l’Insee, la hausse est de 2,1 %, non de 3 %.'),
      verdict(3, 'unverifiable', null),
    ],
  },
  fact_sources: [],
};

describe('the claims act', () => {
  it('shows what the article says that is no checked fact, by kind, in the owner’s order', () => {
    renderWithProviders(<NewsFactClaims value={listed(SIGNALS, 1)} lng="fr" />);

    const flagged = screen.getByRole('region', { name: 'news.fact.signals.title' });
    // Opinions before attempts to sway: the owner's order, whatever order they were found in.
    expect(
      within(flagged)
        .getAllByRole('group')
        .map(group => group.getAttribute('aria-label'))
    ).toEqual(['news.fact.signals.kinds.opinion', 'news.fact.signals.kinds.influence']);
    const sway = within(flagged).getByRole('group', { name: 'news.fact.signals.kinds.influence' });
    expect(within(sway).getByText('Une catastrophe annoncée')).toBeVisible();
    expect(within(sway).getByText('Un appel à la peur plutôt qu’un fait.')).toBeVisible();
    // What the server set aside is counted.
    expect(within(flagged).getByText('news.fact.signals.withdrawn(1)')).toBeVisible();
    expect(within(flagged).queryByText(/news\.fact\.signals\.cut/)).toBeNull();
  });

  it('says how many it left out beyond the bound, beside the ones it shows', () => {
    renderWithProviders(<NewsFactClaims value={listed(SIGNALS, 0, 2)} lng="fr" />);

    const flagged = screen.getByRole('region', { name: 'news.fact.signals.title' });
    expect(within(flagged).getByText(`news.fact.signals.cut(2,${SIGNALS.length})`)).toBeVisible();
  });

  it('says nothing of signals for an article with none', () => {
    renderWithProviders(<NewsFactClaims value={listed([])} lng="fr" />);
    expect(screen.queryByRole('region', { name: 'news.fact.signals.title' })).toBeNull();
  });
});

describe('the verdicts act', () => {
  it('opens on its summary: verified, to correct, unverifiable, flagged', () => {
    renderWithProviders(<NewsFactVerdicts value={checked} lng="fr" />);

    const summary = screen.getByRole('list', { name: 'news.fact.summary.label' });
    expect(
      within(summary)
        .getAllByRole('listitem')
        .map(item => item.textContent)
    ).toEqual([
      'news.fact.summary.verified(1)',
      'news.fact.summary.to_correct(1)',
      'news.fact.summary.unverifiable(1)',
      `news.fact.summary.signals(${SIGNALS.length})`,
    ]);
  });

  it('counts every passage flagged, the ones left out beyond the bound included', () => {
    renderWithProviders(
      <NewsFactVerdicts value={{ ...checked, fact: { ...FACT, signals_cut: 2 } }} lng="fr" />
    );

    const summary = screen.getByRole('list', { name: 'news.fact.summary.label' });
    expect(
      within(summary).getByText(`news.fact.summary.signals(${SIGNALS.length + 2})`)
    ).toBeVisible();
    const flagged = screen.getByRole('region', { name: 'news.fact.signals.title' });
    expect(within(flagged).getByText(`news.fact.signals.cut(2,${SIGNALS.length})`)).toBeVisible();
  });

  it('gives the exact information beside a verdict short of « confirmed », and only there', () => {
    renderWithProviders(<NewsFactVerdicts value={checked} lng="fr" />);

    expect(screen.getAllByText('news.fact.correction')).toHaveLength(1);
    expect(screen.getByText('Selon l’Insee, la hausse est de 2,1 %, non de 3 %.')).toBeVisible();
    // The signals of the first act stand beside the verdicts.
    expect(screen.getByRole('region', { name: 'news.fact.signals.title' })).toBeVisible();
  });
});

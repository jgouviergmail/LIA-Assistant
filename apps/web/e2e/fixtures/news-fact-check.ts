/**
 * The two acts of a check of the facts, as the server gives them back: the claims it lists in
 * an article, then their verdicts, the evidence kept and what it could not read.
 */
import type { NewsAssistView, NewsEvidenceArticle, NewsFactClaim } from '../../src/types/news';
import { assistView } from './news-assists';

export const FACT_CLAIMS_JOB = 'c1a1b0de-0000-4000-8000-000000000001';
export const FACT_CHECK_JOB = 'c1a1b0de-0000-4000-8000-000000000002';
export const FACT_FIRST = 'In November 2026, consumer prices rose by 2.1% over one year in France.';
const SECOND = 'The minister announced a second measurement campaign for the spring of 2027.';
const PASSAGE = 'In November 2026, consumer prices rise by 2.1% over one year.';
const THIRD = 'Thousands of households have already cut their heating this winter.';
const HOUSEHOLDS = 'In 2026, 1.2 million households reduced their heating.';
const claims: NewsFactClaim[] = [
  {
    id: 1,
    statement: FACT_FIRST,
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
/**
 * The article the two acts read, as the server gives it back with the claims and with the
 * verdicts (`ai/reading.py`): the claims quote its two blocks word for word.
 */
const article: NewsEvidenceArticle = {
  ...assistView.sources[0],
  blocks: [
    {
      id: 'b1',
      kind: 'paragraph',
      text: 'In France, prices rose by 2.1% over one year in November, and thousands of households have already cut their heating.',
    },
    {
      id: 'b2',
      kind: 'paragraph',
      text: 'The minister announced a second measurement campaign for the spring: a welcome and long-awaited decision, according to the ministry.',
    },
  ],
};
const base = { ...assistView, answer: null, sources: [article] };
export const factClaimsView: NewsAssistView = {
  ...base,
  action: 'claims',
  job: { ...assistView.job, job_id: FACT_CLAIMS_JOB },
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
export const factCheckView: NewsAssistView = {
  ...base,
  action: 'fact_check',
  job: { ...assistView.job, job_id: FACT_CHECK_JOB },
  fact: {
    claims_job: FACT_CLAIMS_JOB,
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

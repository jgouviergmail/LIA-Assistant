/** Literal cited answer; independent from both the runtime prompt and model validator. */
import type { NewsAssistView, NewsLimits } from '../../src/types/news';
import { newsLimits } from './news';
import { readingView, readingTitle, readingText } from './news-reading';

export const assistLimits: NewsLimits = {
  ...newsLimits,
  comparison_articles: 2,
  question_characters: 1600,
  point_articles: 100,
  assist_evidence_bytes: 262144,
  assist_day_hours: 24,
  assist_web_sources: 9,
  assist_web_searches: 3,
};
/** The two passages of the article the answers quote, word for word. */
export const ASSIST_QUOTES = [
  'The researchers observed the same coastline for twelve years.',
  'they do not establish a global trend',
] as const;
// A quotation is literal: the fixture refuses to drift from the article it quotes.
for (const passage of ASSIST_QUOTES) {
  if (!readingText.includes(passage)) throw new Error(`Not in the article: ${passage}`);
}
export const assistView: NewsAssistView = {
  job: {
    job_id: 'cf7c3799-bf14-4252-84d0-76e315f2c99e',
    state: 'succeeded',
    replaces_job_id: null,
    call_ids: ['call'],
    reserved_eur: '0',
    usage: {
      reported_eur: '0.002',
      billed_eur: '0.002',
      input_tokens: 100,
      output_tokens: 40,
      cache_read_tokens: 0,
      cache_write_tokens: 0,
      final: true,
    },
  },
  action: 'summarize',
  language: 'en',
  stale: false,
  covered_articles: 1,
  total_articles: 1,
  created_at: '2026-12-01T10:00:00Z',
  sources: [
    {
      id: 1,
      ref: readingView.ref,
      title: readingTitle,
      source_label: 'Public Science',
      published_at: readingView.published_at,
      scope: 'full',
      blocks: [{ id: 'ocean', kind: 'paragraph', text: readingText }],
    },
  ],
  answer: {
    language: 'en',
    absent: false,
    groups: [],
    matches: [],
    points: [
      {
        kind: 'reported',
        text: 'One coastline was observed for twelve years.',
        quotes: [{ article: 1, block: 'ocean', quote: ASSIST_QUOTES[0] }],
      },
      {
        kind: 'reported',
        text: 'These local observations do not establish a global trend.',
        quotes: [{ article: 1, block: 'ocean', quote: ASSIST_QUOTES[1] }],
      },
    ],
  },
};

/** The public page an explanation's context quotes, and one the search read without using. */
export const explainPage = {
  id: 2,
  url: 'https://coastal-institute.example/long-series',
  site: 'coastal-institute.example',
  title: 'Why long coastal series are rare',
  angle: 'background' as const,
  blocks: [
    {
      id: 'web_excerpt',
      kind: 'paragraph' as const,
      text: 'Fewer than one coastline in twenty has been measured continuously for more than a decade.',
    },
  ],
};

/**
 * An explanation: the subject's context (a public page, then what the model knows itself),
 * what the article says, and where it may lead (what the text supports, then the scenarios
 * the model foresees).
 */
export const explainView: NewsAssistView = {
  ...assistView,
  job: { ...assistView.job, job_id: 'bb7c3799-bf14-4252-84d0-76e315f2c99e' },
  action: 'explain',
  web: {
    status: 'used',
    provider: 'searxng',
    query: readingTitle,
    queries: [
      readingTitle,
      `${readingTitle} background explained`,
      `${readingTitle} analysis outlook scenarios`,
    ],
    searched_at: '2026-12-01T10:00:00Z',
    sources: [
      explainPage,
      {
        id: 3,
        url: 'https://ocean-atlas.example/methods',
        site: 'ocean-atlas.example',
        title: 'How shoreline change is measured',
        angle: 'coverage',
        blocks: [
          {
            id: 'web_excerpt',
            kind: 'paragraph',
            text: 'Surveys combine satellite images with ground markers.',
          },
        ],
      },
    ],
  },
  answer: {
    language: 'en',
    absent: false,
    groups: [],
    matches: [],
    // The owner's method (2026-12-05): the context by dimension, the information said plainly
    // then decoded, the model's reading between the lines, a broadened outlook. The model's
    // own views are written out of their reading order: the page orders them.
    insights: [
      {
        kind: 'expert_view',
        text: 'A long local series is worth more than many short ones: it is the standard others will be measured against.',
      },
      {
        kind: 'knowledge',
        text: 'A shoreline moves with tides, storms and sediment supply, so a single survey says little: only a long series separates a trend from a season.',
        dimension: 'environmental',
      },
      {
        kind: 'between_lines',
        text: 'By insisting on one place, the team answers in advance those who would read a global trend into it.',
      },
      {
        kind: 'to_watch',
        text: 'Whether the regional coastal survey renews its funding next year.',
      },
      {
        kind: 'scenario',
        text: 'If neighbouring coasts publish comparable series, a regional pattern could be tested within a few years.',
      },
      {
        kind: 'impact',
        text: 'Coastal planners may wait for longer series before redrawing their maps.',
      },
      {
        kind: 'scenario',
        text: 'If funding stops, the series ends and the question of a wider trend stays open.',
      },
    ],
    points: [
      {
        kind: 'reported',
        text: 'The team measured one coastline for twelve years.',
        quotes: [{ article: 1, block: 'ocean', quote: ASSIST_QUOTES[0] }],
      },
      {
        kind: 'explanation',
        text: 'The results describe that place only: they are not evidence of a worldwide change.',
        quotes: [{ article: 1, block: 'ocean', quote: ASSIST_QUOTES[1] }],
      },
      {
        kind: 'decoding',
        text: 'Twelve years of a single place is a baseline, not a verdict: its value is in what others can compare with it.',
        quotes: [{ article: 1, block: 'ocean', quote: ASSIST_QUOTES[1] }],
      },
      {
        kind: 'context',
        text: 'According to coastal-institute.example, series this long are rare: fewer than one coastline in twenty has one.',
        quotes: [{ article: 2, block: 'web_excerpt', quote: explainPage.blocks[0].text }],
        dimension: 'scientific',
      },
      {
        kind: 'outlook',
        text: 'Other teams may now compare their own coastlines with this series.',
        quotes: [{ article: 1, block: 'ocean', quote: ASSIST_QUOTES[0] }],
      },
    ],
  },
};

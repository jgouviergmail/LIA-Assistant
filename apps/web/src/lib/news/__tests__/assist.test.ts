import { describe, expect, it } from 'vitest';
import {
  assistPhase,
  assistRetryable,
  assistUsage,
  pointsByKind,
  quotedArticles,
} from '@/lib/news/assist';
import type { NewsAssistView, NewsEvidenceArticle, NewsJob } from '@/types/news';

function job(own: Partial<NewsJob> = {}): NewsJob {
  return {
    job_id: 'job',
    replaces_job_id: null,
    state: 'succeeded',
    call_ids: [],
    reserved_eur: '0',
    usage: {
      reported_eur: '0.0012',
      billed_eur: '0.0012',
      input_tokens: 1500,
      output_tokens: 300,
      cache_read_tokens: 500,
      cache_write_tokens: 0,
      final: true,
    },
    ...own,
  };
}

function view(own: Partial<NewsAssistView> = {}): NewsAssistView {
  return {
    job: job(),
    action: 'digest',
    language: 'fr',
    answer: { language: 'fr', absent: false, points: [], groups: [], matches: [] },
    stale: false,
    covered_articles: 2,
    total_articles: 2,
    sources: [],
    created_at: '2026-12-01T10:00:00Z',
    ...own,
  };
}

const source = (id: number): NewsEvidenceArticle => ({
  id,
  ref: { article_id: `a${id}`, revision_id: `r${id}` },
  title: `Title ${id}`,
  source_label: `Source ${id}`,
  published_at: null,
  scope: 'preview',
  blocks: [],
});

describe('where an answer stands', () => {
  it('shows a written answer, and withholds one its articles left', () => {
    expect(assistPhase(view())).toBe('ready');
    expect(assistPhase(view({ stale: true }))).toBe('stale');
  });
  it('tells writing from an ended act and from an unknown outcome', () => {
    const pending = (state: NewsJob['state']) =>
      assistPhase(view({ answer: null, job: job({ state }) }));
    expect(pending('queued')).toBe('working');
    expect(pending('running')).toBe('working');
    expect(pending('failed')).toBe('failed');
    expect(pending('cancelled')).toBe('failed');
    expect(pending('uncertain')).toBe('uncertain');
  });
  it('never says « no longer shown » of an answer that was never written', () => {
    const changed = (state: NewsJob['state']) =>
      assistPhase(view({ answer: null, stale: true, job: job({ state }) }));
    // Withheld is said of a written act alone.
    expect(changed('succeeded')).toBe('stale');
    expect(changed('uncertain')).toBe('uncertain');
    expect(changed('failed')).toBe('failed');
    expect(changed('running')).toBe('working');
  });
  it('offers a new attempt of an ended act only once its cost is settled', () => {
    const open = { ...job().usage, final: false };
    expect(assistRetryable(view({ answer: null, job: job({ state: 'failed' }) }))).toBe(true);
    expect(assistRetryable(view({ answer: null, job: job({ state: 'cancelled' }) }))).toBe(true);
    expect(
      assistRetryable(view({ answer: null, job: job({ state: 'failed', usage: open }) }))
    ).toBe(false);
    // An unknown outcome is replaced, never retried; a written act is neither.
    expect(assistRetryable(view({ answer: null, job: job({ state: 'uncertain' }) }))).toBe(false);
    expect(assistRetryable(view({ answer: null, stale: true }))).toBe(false);
  });
});

describe('what an act cost', () => {
  it('shows cache reads apart from the input that includes them', () => {
    expect(assistUsage(job())).toEqual({
      tokens_in: 1000,
      tokens_out: 300,
      tokens_cache: 500,
      cost_eur: 0.0012,
      model_name: null,
    });
  });
  it('says nothing until every call is settled', () => {
    const open = job();
    open.usage.final = false;
    expect(assistUsage(open)).toBeNull();
  });
});

describe('the articles a point rests on', () => {
  it('names each cited article once, in citation order, and skips one it was not given', () => {
    const quotes = [
      { article: 2, block: 'b', quote: 'x' },
      { article: 1, block: 'b', quote: 'y' },
      { article: 2, block: 'c', quote: 'z' },
      { article: 9, block: 'b', quote: 'w' },
    ];
    expect(quotedArticles(quotes, [source(1), source(2)]).map(item => item.id)).toEqual([2, 1]);
  });
});

describe('a comparison’s findings', () => {
  it('reads agreements first, then differences, omissions and plain reports; empty kinds are not drawn', () => {
    const point = (kind: 'reported' | 'agreement' | 'difference' | 'omission', text: string) => ({
      kind,
      text,
      quotes: [],
    });
    const sorted = pointsByKind([
      point('reported', 'r'),
      point('difference', 'd1'),
      point('agreement', 'a'),
      point('difference', 'd2'),
    ]);
    expect(sorted.map(group => group.kind)).toEqual(['agreement', 'difference', 'reported']);
    expect(sorted[1].points.map(item => item.text)).toEqual(['d1', 'd2']);
  });
});

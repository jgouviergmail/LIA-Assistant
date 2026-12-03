import { describe, expect, it } from 'vitest';
import type { NewsJob, NewsPreparation } from '@/types/news';
import { newsJobPresentation } from '../job-presentation';

const job: NewsJob = {
  job_id: 'job',
  replaces_job_id: null,
  call_ids: [],
  reserved_eur: '0',
  state: 'succeeded',
  usage: {
    reported_eur: '0.01',
    billed_eur: '0.01',
    input_tokens: 100,
    output_tokens: 100,
    cache_read_tokens: 0,
    cache_write_tokens: 0,
    final: true,
  },
};
describe('the generation and publication are distinct results', () => {
  it.each<{ state: NewsPreparation['state']; label: string; retry: boolean }>([
    { state: 'waiting', label: 'news.translation.pending', retry: false },
    { state: 'refused', label: 'news.translation.unavailable', retry: true },
    { state: 'stale', label: 'news.translation.unavailable', retry: false },
  ])('does not call an absent $state publication ready', ({ state, label, retry }) => {
    expect(newsJobPresentation(job, state)).toEqual({ label, retryable: retry });
  });
  it('refuses a replay while any usage remains unresolved, even after a parsed-output refusal', () => {
    expect(
      newsJobPresentation({ ...job, usage: { ...job.usage, final: false } }, 'refused').retryable
    ).toBe(false);
    expect(newsJobPresentation({ ...job, state: 'uncertain' }, 'refused').retryable).toBe(false);
  });
});

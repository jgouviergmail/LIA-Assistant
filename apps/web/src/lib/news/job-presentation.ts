import type { NewsJob, NewsPreparation } from '@/types/news';

/** A completed generation is not a published translation; only the view can say it is ready. */
export function newsJobPresentation(
  job: NewsJob | null | undefined,
  publication: NewsPreparation['state']
) {
  if (!job) return { label: null, retryable: false };
  if (job.state === 'succeeded')
    return {
      label:
        publication === 'refused' || publication === 'stale'
          ? 'news.translation.unavailable'
          : 'news.translation.pending',
      retryable: publication === 'refused' && job.usage.final,
    };
  return {
    label: `news.jobs.${job.state}`,
    retryable: ['failed', 'cancelled'].includes(job.state) && job.usage.final,
  };
}

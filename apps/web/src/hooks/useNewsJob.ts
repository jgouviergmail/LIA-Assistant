'use client';

import { useApplicationAccountQuery } from '@/hooks/useApplicationAccountQuery';
import { useNewsPolling } from '@/hooks/useNewsPolling';
import type { NewsJob } from '@/types/news';

/** Observing an admitted act never sends another generation. A fresh check only resets reads. */
export function useNewsJob(id: string, awaitingPublication = false) {
  const query = useApplicationAccountQuery<NewsJob>(
    `/news/jobs/${encodeURIComponent(id)}`,
    'NewsJob'
  );
  const { data, error, refetch } = query;
  const active =
    data?.state === 'queued' ||
    data?.state === 'running' ||
    (data?.state === 'succeeded' && awaitingPublication);
  const observation = useNewsPolling(`${query.ownerId}:${id}`, active, data, error, refetch);
  return { ...query, ...observation };
}

'use client';

import { useApplicationAccountQuery } from '@/hooks/useApplicationAccountQuery';
import { useApplicationResourceSync } from '@/hooks/useApplicationResourceSync';
import type { NewsLimits, NewsPreferences, NewsSource, NewsTopic } from '@/types/news';

/** One owned passive query, refreshed by committed News hints; never advances collection. */
function useNewsQuery<T>(endpoint: string, enabled: boolean) {
  const query = useApplicationAccountQuery<T>(endpoint, 'News', enabled);
  useApplicationResourceSync(enabled ? query.ownerId : undefined, 'news', query.refetch);
  return query;
}
export function useNewsPreferences(enabled = true) {
  return useNewsQuery<NewsPreferences>('/news/preferences', enabled);
}
export function useNewsSources(enabled = true) {
  return useNewsQuery<NewsSource[]>('/news/sources', enabled);
}
export function useNewsTopics(enabled = true) {
  return useNewsQuery<NewsTopic[]>('/news/topics', enabled);
}
export function useNewsLimits(enabled = true) {
  // Limits change with deployment, not with every article reading hint.
  return useApplicationAccountQuery<NewsLimits>('/news/limits', 'NewsLimits', enabled);
}

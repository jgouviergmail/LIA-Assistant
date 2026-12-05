import { useEffect } from 'react';
import { observationRefused } from '@/components/debug/access';
import { useApiQuery, type UseApiQueryResult } from './useApiQuery';
import type { JevTracePage } from '@/types/jev';

/** Owned by the visible panel, independently of its selected view. */
export function useJevDebug(
  enabled = true,
  onRefused?: () => void
): UseApiQueryResult<JevTracePage> {
  const query: UseApiQueryResult<JevTracePage> = useApiQuery<JevTracePage>('/debug/jev', {
    componentName: 'JevDebug',
    enabled,
    onError: error => {
      if (observationRefused(error)) {
        query.setData(undefined);
        onRefused?.();
      }
    },
  });
  const { loading, refreshing, refetch } = query;
  // A poll waits for any read in flight, its own previous re-read included.
  const reading = loading || refreshing;
  useEffect(() => {
    if (!enabled) return;
    const timer = window.setInterval(() => {
      if (!reading && document.visibilityState === 'visible') void refetch();
    }, 5000);
    return () => window.clearInterval(timer);
  }, [enabled, reading, refetch]);
  return query;
}

import { useEffect } from 'react';
import { observationRefused } from '@/components/debug/access';
import { useApiQuery, type UseApiQueryResult } from './useApiQuery';
import type { ConversationSelection } from '@/types/conversation';
import type { JevTracePage } from '@/types/jev';

/**
 * The JEV calls of the discussion the panel shows: its turns and what they launch after the
 * answer. Owned by the visible panel, independently of its selected view.
 */
export function useJevDebug(
  scope: ConversationSelection,
  enabled = true,
  onRefused?: () => void
): UseApiQueryResult<JevTracePage> {
  const query: UseApiQueryResult<JevTracePage> = useApiQuery<JevTracePage>('/debug/jev', {
    componentName: 'JevDebug',
    enabled,
    params: {
      conversation_id: scope.conversation_id,
      conversation_revision: scope.conversation_revision,
    },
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

'use client';

import { useApiQuery } from '@/hooks/useApiQuery';
import type { ConversationCatalogueConfig, ConversationCataloguePage } from '@/types/conversation';

/**
 * The side discussions a routine may run in, read when its form opens.
 *
 * One page of the published maximum (`page_max_limit`), newest first — the
 * catalogue's own order. An account holding more is told so (`truncated`): a
 * discussion beyond the page is still named by typing its name, which the
 * server binds to the one discussion bearing it (ADR-185: a cut is stated).
 *
 * @param rules - The instance's catalogue rules (`/config`); nothing is read before them.
 * @param open - Whether the form is open: a closed form reads nothing.
 */
export function useDiscussionChoices(
  rules: ConversationCatalogueConfig | undefined,
  open: boolean
) {
  const { data, loading, error } = useApiQuery<ConversationCataloguePage>('/conversations', {
    componentName: 'RoutineDiscussionChoices',
    enabled: open && rules !== undefined,
    params: { limit: rules?.page_max_limit ?? 0, offset: 0 },
  });
  const discussions = data?.items.filter(row => row.kind === 'secondary');
  return {
    discussions,
    loading,
    unavailable: Boolean(error),
    truncated: data !== undefined && data.total_count > data.items.length,
  };
}

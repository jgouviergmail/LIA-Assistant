/**
 * The knowledge spaces the composer's « + » opens before their documents:
 * every space of the account — paused ones included, their documents are
 * attachable too (ADR-295) — each with the number of its indexed documents.
 * Read only while the dialog shows them.
 */

'use client';

import { useApiQuery } from '@/hooks/useApiQuery';
import type { RAGSpace, RAGSpaceListResponse } from '@/types/rag-spaces';

export interface AttachableSpacesState {
  spaces: RAGSpace[];
  /** First read under way: nothing to show yet. */
  loading: boolean;
  /** The read failed and nothing was ever received. */
  error: boolean;
}

/**
 * Read the account's spaces while `enabled`.
 *
 * @param enabled - Whether the dialog shows the spaces right now.
 */
export function useAttachableSpaces(enabled: boolean): AttachableSpacesState {
  const { data, error } = useApiQuery<RAGSpaceListResponse>('/rag-spaces', {
    componentName: 'useAttachableSpaces',
    enabled,
  });
  return {
    spaces: data?.spaces ?? [],
    // A first read is one with nothing received yet, from the moment it is
    // enabled — its request leaves a microtask later, and « no space yet » must
    // not flash in meanwhile. A re-read keeps what is on screen.
    loading: enabled && data === undefined && error === null,
    error: error !== null && data === undefined,
  };
}

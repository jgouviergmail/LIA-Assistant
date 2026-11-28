'use client';

/**
 * The operator's view of lost originals (ADR-395 §7): a survey read on demand
 * — it walks every personal document, so it never runs on mount — and the
 * restoration that brings back what a source or a record can.
 */

import { useCallback } from 'react';

import { useApiMutation } from '@/hooks/useApiMutation';
import { useApiQuery } from '@/hooks/useApiQuery';
import type { LostOriginalsRestoration, LostOriginalsSurvey } from '@/types/rag-spaces';

export const LOST_ORIGINALS_ENDPOINT = '/rag-spaces/admin/originals';
export const LOST_ORIGINALS_RESTORE_ENDPOINT = '/rag-spaces/admin/originals/restore';

export interface UseLostOriginalsResult {
  /** The last survey; `undefined` until one was read. */
  survey: LostOriginalsSurvey | undefined;
  checking: boolean;
  checkError: Error | null;
  /** Read the survey (again). */
  check: () => Promise<void>;
  /** Start the restoration; rejects with the API's refusal. */
  restore: () => Promise<LostOriginalsRestoration | undefined>;
  restoring: boolean;
}

export function useLostOriginals(): UseLostOriginalsResult {
  const query = useApiQuery<LostOriginalsSurvey>(LOST_ORIGINALS_ENDPOINT, {
    componentName: 'useLostOriginals.survey',
    autoFetch: false,
  });
  const { mutate, loading: restoring } = useApiMutation<void, LostOriginalsRestoration>({
    method: 'POST',
    componentName: 'useLostOriginals.restore',
  });
  const restore = useCallback(() => mutate(LOST_ORIGINALS_RESTORE_ENDPOINT), [mutate]);
  return {
    survey: query.data,
    // Any check in flight, a re-check over a shown survey included.
    checking: query.loading || query.refreshing,
    checkError: query.error,
    check: query.refetch,
    restore,
    restoring,
  };
}

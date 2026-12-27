'use client';

/**
 * useResidentNotebook — what an account is told of the model that lives in it
 * (spec 2026-12-22).
 *
 * Two readings, both of the signed-in account alone. The first says whether a model lives
 * there: the settings offer the notebook's page on its word, so a doubt — an answer on its
 * way, a read that failed — offers nothing. The second is the notebook itself, which only
 * the model writes: nothing here changes it.
 */

import { useApiQuery } from '@/hooks/useApiQuery';
import { ApiError } from '@/lib/api-client';
import {
  notebookPageSchema,
  residentSelfSchema,
  type NotebookPage,
  type ResidentSelf,
} from '@/types/residents';

const COMPONENT = 'useResidentNotebook';
const SELF_PATH = '/residents/me';

/**
 * Whether a model lives in the signed-in account.
 *
 * @param mounted - The deployment has such accounts; where it has none, nothing is asked.
 */
export function useLivedIn(mounted: boolean): boolean {
  const { data } = useApiQuery<ResidentSelf>(SELF_PATH, {
    componentName: COMPONENT,
    decode: residentSelfSchema,
    enabled: mounted,
  });
  return mounted && (data?.lived_in ?? false);
}

export interface UseResidentNotebookReturn {
  /** The notebook as the model left it; undefined until a read lands. */
  notebook: NotebookPage | undefined;
  /** No model lives in the account any more: there is nothing to read, nor to retry. */
  absent: boolean;
  /** The last read failed: the notebook on screen, if any, stays. */
  failed: boolean;
  refreshing: boolean;
  refetch: () => Promise<void>;
}

export function useResidentNotebook(): UseResidentNotebookReturn {
  const { data, error, refreshing, refetch } = useApiQuery<NotebookPage>(`${SELF_PATH}/notebook`, {
    componentName: COMPONENT,
    decode: notebookPageSchema,
  });
  // The answer of a route that is not there: a person's account, or one given back to a person.
  const absent = error instanceof ApiError && error.status === 404;
  return { notebook: data, absent, failed: error !== null && !absent, refreshing, refetch };
}

'use client';

/**
 * The sign-ins the person kept, per site (ADR-403): listed, and forgotten one by one.
 *
 * A RECORD: read whenever the browser is mounted, whatever the takeover switch says. A
 * forgotten site leaves the list at once and comes back only if the server refused.
 */

import { useCallback, useState } from 'react';
import { useApiMutation } from '@/hooks/useApiMutation';
import { useApiQuery } from '@/hooks/useApiQuery';
import type { KeptSignIn, KeptSignInList } from '@/lib/browser-takeover';

const PATH = '/browser/site-sessions';

export interface UseKeptSignInsReturn {
  signIns: KeptSignIn[];
  loading: boolean;
  refreshing: boolean;
  loadError: boolean;
  refetch: () => void;
  /** Forget one site's sign-in; whether the server did. */
  forget: (id: string) => Promise<boolean>;
}

export function useKeptSignIns(enabled = true): UseKeptSignInsReturn {
  const query = useApiQuery<KeptSignInList>(PATH, { componentName: 'useKeptSignIns', enabled });
  const [forgotten, setForgotten] = useState<ReadonlySet<string>>(new Set());
  const { mutate: remove } = useApiMutation<undefined, undefined>({
    method: 'DELETE',
    componentName: 'useKeptSignIns',
  });

  const forget = useCallback(
    async (id: string): Promise<boolean> => {
      setForgotten(previous => new Set([...previous, id]));
      try {
        await remove(`${PATH}/${encodeURIComponent(id)}`);
        return true;
      } catch {
        setForgotten(previous => {
          const next = new Set(previous);
          next.delete(id);
          return next;
        });
        return false;
      }
    },
    [remove]
  );

  return {
    signIns: (query.data?.items ?? []).filter(item => !forgotten.has(item.id)),
    loading: query.loading,
    refreshing: query.refreshing,
    loadError: Boolean(query.error),
    refetch: query.refetch,
    forget,
  };
}

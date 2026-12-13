'use client';

/**
 * The person's grants in the settings (ADR-418): read, grant what was typed, revoke.
 *
 * `GET /act-authorizations` is the account's (`useApplicationAccountQuery`); a grant
 * (`POST`) or a revocation (`DELETE /{id}`) is followed by a re-read in place: what is shown
 * stays until the answer lands. An act answers how it went and never rejects; a second act
 * while one is on its way changes nothing.
 */
import { useCallback, useRef, useState } from 'react';

import { useApiMutation } from '@/hooks/useApiMutation';
import { useApplicationAccountQuery } from '@/hooks/useApplicationAccountQuery';
import type {
  ActAuthorization,
  ActAuthorizationAct,
  ActAuthorizationGrant,
  ActAuthorizationPage,
} from '@/types/act-authorizations';

const GRANTS = '/act-authorizations';
const COMPONENT = 'ActAuthorizationsSettings';
const DONE: ActAuthorizationAct = { done: true };

export interface ActAuthorizationsState {
  page: ActAuthorizationPage | undefined;
  /** A first read with nothing to show is on its way. */
  loading: boolean;
  /** A re-read of grants already shown is on its way: what is shown stays. */
  refreshing: boolean;
  error: Error | null;
  /** A grant or a revocation is on its way. */
  acting: boolean;
  grant: (grant: ActAuthorizationGrant) => Promise<ActAuthorizationAct>;
  revoke: (grantId: string) => Promise<ActAuthorizationAct>;
  /** Reads the grants again after a failed read. */
  retry: () => Promise<boolean>;
}

export function useActAuthorizations(mounted = true): ActAuthorizationsState {
  const [acting, setActing] = useState(false);
  // What a second click reads: state would still say « free » until the next render.
  const actingNow = useRef(false);
  const query = useApplicationAccountQuery<ActAuthorizationPage>(GRANTS, COMPONENT, mounted);
  const { data: page, refetch } = query;
  const { mutate: post } = useApiMutation<ActAuthorizationGrant, ActAuthorization>({
    method: 'POST',
    componentName: COMPONENT,
    retainResponse: false,
  });
  const { mutate: remove } = useApiMutation<void, void>({
    method: 'DELETE',
    componentName: COMPONENT,
    retainResponse: false,
  });

  const act = useCallback(
    async (send: () => Promise<unknown>): Promise<ActAuthorizationAct> => {
      if (actingNow.current) return DONE;
      actingNow.current = true;
      setActing(true);
      try {
        await send();
      } catch (error) {
        return { done: false, error };
      } finally {
        actingNow.current = false;
        setActing(false);
      }
      // A re-read that fails keeps what is shown; the query says the failure (`error`).
      await refetch().catch(() => undefined);
      return DONE;
    },
    [refetch]
  );
  const grant = useCallback(
    (typed: ActAuthorizationGrant) => act(() => post(GRANTS, typed)),
    [act, post]
  );
  const revoke = useCallback(
    (grantId: string) => act(() => remove(`${GRANTS}/${encodeURIComponent(grantId)}`)),
    [act, remove]
  );

  return {
    page,
    loading: query.loading,
    refreshing: page !== undefined && query.refreshing,
    error: query.error,
    acting,
    grant,
    revoke,
    retry: query.refetchVerified,
  };
}

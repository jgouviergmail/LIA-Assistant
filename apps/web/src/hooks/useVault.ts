'use client';

/**
 * The person's vault in the settings (ADR-419): read, keep what was typed, replace, delete.
 *
 * `GET /vault/logins` is the account's (`useApplicationAccountQuery`); keeping (`POST`),
 * replacing (`PATCH /{id}`) or deleting (`DELETE /{id}`) is followed by a re-read in place:
 * what is shown stays until the answer lands. An act answers how it went and never rejects;
 * a second act while one is on its way changes nothing. A typed password lives in the form
 * that sends it and nowhere else: no answer carries one back.
 */
import { useCallback, useRef, useState } from 'react';

import { useApiMutation } from '@/hooks/useApiMutation';
import { useApplicationAccountQuery } from '@/hooks/useApplicationAccountQuery';
import type {
  VaultAct,
  VaultLogin,
  VaultLoginKeep,
  VaultLoginReplace,
  VaultPage,
} from '@/types/vault';

const LOGINS = '/vault/logins';
const COMPONENT = 'VaultSettings';
const DONE: VaultAct = { done: true };

export interface VaultState {
  page: VaultPage | undefined;
  /** A first read with nothing to show is on its way. */
  loading: boolean;
  /** A re-read of logins already shown is on its way: what is shown stays. */
  refreshing: boolean;
  error: Error | null;
  /** A keep, a replacement or a deletion is on its way. */
  acting: boolean;
  keep: (login: VaultLoginKeep) => Promise<VaultAct>;
  replace: (loginId: string, change: VaultLoginReplace) => Promise<VaultAct>;
  remove: (loginId: string) => Promise<VaultAct>;
  /** Reads the logins again after a failed read. */
  retry: () => Promise<boolean>;
}

function loginPath(loginId: string): string {
  return `${LOGINS}/${encodeURIComponent(loginId)}`;
}

export function useVault(mounted = true): VaultState {
  const [acting, setActing] = useState(false);
  // What a second click reads: state would still say « free » until the next render.
  const actingNow = useRef(false);
  const query = useApplicationAccountQuery<VaultPage>(LOGINS, COMPONENT, mounted);
  const { data: page, refetch } = query;
  const { mutate: post } = useApiMutation<VaultLoginKeep, VaultLogin>({
    method: 'POST',
    componentName: COMPONENT,
    retainResponse: false,
  });
  const { mutate: patch } = useApiMutation<VaultLoginReplace, VaultLogin>({
    method: 'PATCH',
    componentName: COMPONENT,
    retainResponse: false,
  });
  const { mutate: del } = useApiMutation<void, void>({
    method: 'DELETE',
    componentName: COMPONENT,
    retainResponse: false,
  });

  const act = useCallback(
    async (send: () => Promise<unknown>): Promise<VaultAct> => {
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
  const keep = useCallback((login: VaultLoginKeep) => act(() => post(LOGINS, login)), [act, post]);
  const replace = useCallback(
    (loginId: string, change: VaultLoginReplace) => act(() => patch(loginPath(loginId), change)),
    [act, patch]
  );
  const remove = useCallback((loginId: string) => act(() => del(loginPath(loginId))), [act, del]);

  return {
    page,
    loading: query.loading,
    refreshing: page !== undefined && query.refreshing,
    error: query.error,
    acting,
    keep,
    replace,
    remove,
    retry: query.refetchVerified,
  };
}

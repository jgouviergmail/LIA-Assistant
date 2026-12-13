'use client';

import { useCallback, useRef, useState, type SetStateAction } from 'react';
import { useAuth } from '@/hooks/useAuth';
import { useApiQuery, type UseApiQueryOptions } from '@/hooks/useApiQuery';
import { useApplicationAccountLifetime } from '@/hooks/useApplicationAccountLifetime';

/** Account data stays hidden across owner changes until the current request returns. */
export function useApplicationAccountQuery<T>(
  endpoint: string,
  componentName: string,
  enabled = true,
  onData?: (data: T) => void,
  options: Pick<
    UseApiQueryOptions<T>,
    'params' | 'read' | 'decode' | 'deps' | 'autoFetch' | 'refreshOn'
  > = {}
) {
  const { user } = useAuth();
  const ownerId = user?.id;
  const { lifetime, isCurrent } = useApplicationAccountLifetime(ownerId);
  const [accepted, setAccepted] = useState<typeof lifetime | null>(null);
  const [failed, setFailed] = useState<typeof lifetime | null>(null);
  const received = useRef<typeof lifetime | null>(null);
  const onSuccess = useCallback(
    (data: T) => {
      if (!isCurrent()) return;
      received.current = lifetime;
      setAccepted(lifetime);
      onData?.(data);
    },
    [lifetime, isCurrent, onData]
  );
  const onError = useCallback(() => {
    if (isCurrent()) setFailed(lifetime);
  }, [isCurrent, lifetime]);
  const query = useApiQuery<T>(endpoint, {
    componentName,
    enabled: enabled && !!ownerId,
    autoFetch: options.autoFetch,
    params: options.params,
    read: options.read,
    decode: options.decode,
    deps: [ownerId, ...(options.deps ?? [])],
    refreshOn: options.refreshOn,
    onSuccess,
    onError,
  });
  const {
    refetchVerified,
    refetchOutcome,
    setData: setQueryData,
    acceptData: acceptQueryData,
  } = query;
  const { acceptUpdate: acceptQueryUpdate } = query;
  const acceptUpdate = useCallback(
    (update: (current: T | undefined) => T | undefined) => {
      if (!isCurrent()) return false;
      const owned = received.current === lifetime;
      if (!acceptQueryUpdate(current => update(owned ? current : undefined))) return false;
      received.current = lifetime;
      setAccepted(lifetime);
      return true;
    },
    [isCurrent, lifetime, acceptQueryUpdate]
  );
  const acceptData = useCallback(
    (data: T | undefined) => {
      const applied = isCurrent() && acceptQueryData(data);
      if (applied && data === undefined) {
        received.current = lifetime;
        setAccepted(lifetime);
      }
      return applied;
    },
    [isCurrent, acceptQueryData, lifetime]
  );
  const setData = useCallback(
    (action: SetStateAction<T | undefined>) => {
      if (!isCurrent()) return;
      // React evaluates functional updates in order. Clear the previous account
      // before delegating its updater; no generic function cast or copy is needed.
      if (received.current !== lifetime) setQueryData(undefined);
      setQueryData(action);
      received.current = lifetime;
      setAccepted(lifetime);
    },
    [isCurrent, lifetime, setQueryData]
  );
  const refetch = useCallback(async () => {
    if (!isCurrent()) return;
    if (ownerId && (await refetchOutcome()) === 'failed' && isCurrent()) {
      throw new Error('Application state refresh failed');
    }
  }, [ownerId, refetchOutcome, isCurrent]);
  const refetchCurrentVerified = useCallback(async () => {
    return isCurrent() && !!ownerId && (await refetchVerified());
  }, [ownerId, refetchVerified, isCurrent]);
  const error = failed === lifetime ? query.error : null;
  // A re-read is a refresh only while THIS account's answer or failure is
  // shown; an answer of another lifetime stays hidden, so its read is a load.
  const shown = accepted === lifetime || error !== null;
  return {
    ownerId,
    lifetime,
    isCurrent,
    loading: query.loading || (query.refreshing && !shown),
    refreshing: query.refreshing && shown,
    error,
    refetch,
    setData,
    acceptData,
    acceptUpdate,
    refetchVerified: refetchCurrentVerified,
    data: accepted === lifetime ? query.data : undefined,
  };
}

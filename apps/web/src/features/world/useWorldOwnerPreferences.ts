'use client';

import { useEffect, useRef } from 'react';
import { useApiQuery } from '@/hooks/useApiQuery';
import { useApiMutation } from '@/hooks/useApiMutation';
import { useApplicationAccountLifetime } from '@/hooks/useApplicationAccountLifetime';
import { tryReadAnswer } from '@/lib/server-answer';
import type { z } from '@/lib/zod';

/**
 * Native query/mutation boundary shared by account-owned World preferences. Both the read and
 * the save's answer go through the door: a preference the world cannot read is said.
 */
export function useWorldOwnerPreferences<T extends { owner_id: string }, W>(
  ownerId: string,
  enabled: boolean,
  resource: 'home' | 'avatar' | 'experience',
  schema: z.ZodType<T>
) {
  const { isCurrent } = useApplicationAccountLifetime(ownerId);
  const pending = useRef<AbortController | null>(null);
  const endpoint = '/world/' + resource;
  const query = useApiQuery<T>(endpoint, {
    enabled,
    deps: [ownerId],
    componentName: 'WorldPreferences',
    decode: schema,
  });
  const { refetch, acceptData } = query;
  const { mutate, loading } = useApiMutation<W, unknown>({
    method: 'PUT',
    componentName: 'WorldPreferences',
    retainResponse: false,
  });
  const read = query.data;
  const value = enabled && isCurrent() && read && read.owner_id === ownerId ? read : null;
  useEffect(
    () => () => {
      pending.current?.abort();
      pending.current = null;
    },
    [ownerId, resource, enabled]
  );
  useEffect(() => {
    if (!enabled) return;
    // A return to the tab fires both `visibilitychange` and `focus`: read once per return.
    let away = document.hidden || !document.hasFocus();
    const leave = () => {
      away = true;
    };
    const back = () => {
      if (!away || document.hidden || !isCurrent()) return;
      away = false;
      void refetch();
    };
    const visibility = () => (document.hidden ? leave() : back());
    window.addEventListener('blur', leave);
    window.addEventListener('focus', back);
    document.addEventListener('visibilitychange', visibility);
    return () => {
      window.removeEventListener('blur', leave);
      window.removeEventListener('focus', back);
      document.removeEventListener('visibilitychange', visibility);
    };
  }, [enabled, isCurrent, refetch]);
  async function save(payload: W): Promise<T | null> {
    if (!enabled || !isCurrent() || pending.current) return null;
    const controller = new AbortController();
    pending.current = controller;
    try {
      const response = await mutate(endpoint, payload, { signal: controller.signal });
      if (!isCurrent() || controller.signal.aborted) return null;
      const saved = tryReadAnswer(schema, response, { method: 'PUT', endpoint });
      if (!saved || saved.owner_id !== ownerId)
        throw new Error('world_' + resource + '_unavailable');
      return acceptData(saved) ? saved : null;
    } finally {
      if (pending.current === controller) pending.current = null;
    }
  }
  return {
    value,
    loading: query.loading,
    /** A re-read while the value, or its failure, stays on screen (a Retry on its way). */
    refreshing: query.refreshing,
    failed: enabled && (!!query.error || (query.data !== undefined && !value)),
    saving: loading,
    save,
    refresh: refetch,
    reload: query.refetchVerified,
  };
}

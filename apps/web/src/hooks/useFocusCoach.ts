'use client';

import { useEffect, useRef, useState } from 'react';
import apiClient, { ApiError } from '@/lib/api-client';
import { generateUUID } from '@/lib/utils';
import { useApiMutation } from './useApiMutation';
import { useApplicationAccountLifetime } from './useApplicationAccountLifetime';
import type { CoachRequest, FocusAttempt, FocusInterval } from '@/types/focus';

/** The paid request has its own lifetime; stopping a timer never waits for it. */
export function useFocusCoach(
  ownerId: string,
  waitSeconds: number | undefined,
  refresh: () => Promise<void>
) {
  const { isCurrent } = useApplicationAccountLifetime(ownerId);
  const mutation = useApiMutation<CoachRequest, FocusAttempt>({
    method: 'POST',
    componentName: 'FocusCoach',
    retainResponse: false,
    config: { cache: 'no-store' },
  });
  const [status, setStatus] = useState<'idle' | 'busy' | 'uncertain' | 'refused'>('idle');
  const pending = useRef<string | null>(null);
  const active = useRef<AbortController | null>(null);
  useEffect(
    () => () => {
      active.current?.abort();
      pending.current = null;
    },
    []
  );
  const run = async (request: (signal: AbortSignal) => Promise<unknown>) => {
    if (!isCurrent() || active.current) return false;
    const controller = new AbortController();
    active.current = controller;
    setStatus('busy');
    try {
      await request(controller.signal);
      if (!isCurrent()) return false;
      pending.current = null;
      setStatus('idle');
      await refresh();
      return true;
    } catch (error) {
      if (isCurrent()) {
        const refused = error instanceof ApiError && error.status >= 400 && error.status < 500;
        if (refused) pending.current = null;
        setStatus(refused ? 'refused' : 'uncertain');
        await refresh();
      }
      return false;
    } finally {
      active.current = null;
    }
  };
  return {
    coachStatus: status,
    ask: (
      interval: FocusInterval,
      fields: Omit<CoachRequest, 'command_id' | 'revision' | 'wait_seconds'>
    ) => {
      if (waitSeconds === undefined || active.current || pending.current)
        return Promise.resolve(false);
      const command_id = generateUUID();
      pending.current = command_id;
      const body = {
        ...fields,
        command_id,
        revision: interval.revision,
        wait_seconds: waitSeconds,
      };
      return run(signal =>
        mutation.mutate(`/focus/intervals/${interval.id}/attempts`, body, {
          cache: 'no-store',
          signal,
          timeout: waitSeconds * 1000,
        })
      );
    },
    recoverCoach: () => {
      const command = pending.current;
      return command
        ? run(signal =>
            apiClient.get<FocusAttempt>(`/focus/attempt-requests/${command}`, {
              cache: 'no-store',
              signal,
            })
          )
        : Promise.resolve(false);
    },
  };
}

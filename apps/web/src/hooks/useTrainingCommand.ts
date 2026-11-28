'use client';

import { useEffect, useRef, useState } from 'react';
import { ApiError } from '@/lib/api-client';
import { useApplicationAccountLifetime } from './useApplicationAccountLifetime';
import type { TrainingReceipt } from '@/types/training';

type Command<R> = (signal: AbortSignal) => Promise<R | undefined>;
/** A command waiting to run; once it answers, what its acknowledgement does. */
type Pending = (signal: AbortSignal) => Promise<(() => void) | undefined>;

/** One free command keeps its identity across an explicit retry; nothing is persisted in the browser. */
export function useTrainingCommand(ownerId: string, refresh: () => Promise<void>) {
  const { isCurrent } = useApplicationAccountLifetime(ownerId);
  const [status, setStatus] = useState<'idle' | 'busy' | 'uncertain' | 'refused'>('idle');
  const [error, setError] = useState<Error | null>(null);
  const pending = useRef<Pending | null>(null);
  const active = useRef<AbortController | null>(null);
  useEffect(
    () => () => {
      active.current?.abort();
      pending.current = null;
    },
    []
  );
  const perform = async (): Promise<boolean> => {
    const command = pending.current;
    if (!command || active.current || !isCurrent()) return false;
    const controller = new AbortController();
    active.current = controller;
    setStatus('busy');
    setError(null);
    try {
      const acknowledge = await command(controller.signal);
      if (!isCurrent()) return false;
      if (!acknowledge) throw new Error('training_command_unacknowledged');
      pending.current = null;
      acknowledge();
      setStatus('idle');
      await refresh();
      return true;
    } catch (failure) {
      if (!isCurrent()) return false;
      const definite = failure instanceof ApiError && failure.status >= 400 && failure.status < 500;
      if (definite) pending.current = null;
      setStatus(definite ? 'refused' : 'uncertain');
      setError(failure instanceof Error ? failure : null);
      await refresh();
      return false;
    } finally {
      active.current = null;
    }
  };
  return {
    status,
    error,
    run: <R = TrainingReceipt>(execute: Command<R>, acknowledge?: (result: R) => void) => {
      if (pending.current || active.current || !isCurrent()) return Promise.resolve(false);
      pending.current = async signal => {
        const result = await execute(signal);
        return result === undefined ? undefined : () => acknowledge?.(result);
      };
      return perform();
    },
    retry: perform,
  };
}

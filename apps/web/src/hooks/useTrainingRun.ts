'use client';

import { useEffect, useRef, useState } from 'react';
import apiClient, { ApiError } from '@/lib/api-client';
import { trainingRefusalCode } from '@/lib/training-refusal';
import { generateUUID } from '@/lib/utils';
import { useApiMutation } from './useApiMutation';
import { useApplicationAccountLifetime } from './useApplicationAccountLifetime';
import type { LanguageHelpRequest } from '@/types/language';
import type {
  TrainingAttempt,
  TrainingOffer,
  TrainingReceipt,
  TrainingRun,
  TrainingRunRequest,
  TrainingPurpose,
} from '@/types/training';

/** Paid requests are never retried: uncertainty is resolved by reading the original command. */
export function useTrainingRun(ownerId: string, refresh: () => Promise<void>) {
  const { isCurrent } = useApplicationAccountLifetime(ownerId);
  const mutation = useApiMutation<TrainingRunRequest, TrainingReceipt>({
    method: 'POST',
    componentName: 'TrainingRun',
    retainResponse: false,
    config: { cache: 'no-store' },
  });
  const [status, setStatus] = useState<'idle' | 'busy' | 'uncertain' | 'refused'>('idle');
  const [result, setResult] = useState<TrainingRun | null>(null);
  // The code a refused request named, so its own sentence is said and not the general one.
  const [refusal, setRefusal] = useState<string | null>(null);
  const observed = useRef<TrainingRun | null>(null);
  const pending = useRef<string | null>(null);
  const acknowledged = useRef(false);
  const active = useRef<AbortController | null>(null);
  useEffect(
    () => () => {
      active.current?.abort();
      pending.current = null;
    },
    []
  );
  const observe = async (command: string, signal: AbortSignal) => {
    if (!isCurrent() || signal.aborted) return false;
    const receipt = await apiClient.get<TrainingRun>(`/training/commands/${command}/run`, {
      cache: 'no-store',
      signal,
    });
    if (!isCurrent()) return false;
    setResult(receipt);
    observed.current = receipt;
    const settled = receipt.phase === 'closed';
    if (settled) pending.current = null;
    setStatus(settled ? 'idle' : 'uncertain');
    return true;
  };
  const perform = async (
    operation: (signal: AbortSignal) => Promise<boolean>,
    reading: boolean
  ) => {
    if (!isCurrent() || active.current) return false;
    const controller = new AbortController();
    active.current = controller;
    setStatus('busy');
    setRefusal(null);
    try {
      return await operation(controller.signal);
    } catch (error) {
      if (!isCurrent()) return false;
      const refused =
        !reading &&
        !acknowledged.current &&
        error instanceof ApiError &&
        error.status >= 400 &&
        error.status < 500;
      if (refused) pending.current = null;
      setStatus(refused ? 'refused' : 'uncertain');
      setRefusal(refused ? (trainingRefusalCode(error) ?? null) : null);
      return false;
    } finally {
      active.current = null;
      if (isCurrent()) await refresh();
    }
  };
  const ask = (
    attempt: TrainingAttempt,
    purpose: TrainingPurpose,
    offer: TrainingOffer,
    text: string | null = null,
    opening = false,
    help: LanguageHelpRequest | null = null
  ) => {
    if (!offer.available || active.current || pending.current || !isCurrent())
      return Promise.resolve(false);
    const command = generateUUID();
    pending.current = command;
    acknowledged.current = false;
    observed.current = null;
    setResult(null);
    return perform(async signal => {
      await mutation.mutate(
        `/training/attempts/${attempt.id}/runs`,
        {
          command_id: command,
          revision: attempt.revision,
          purpose,
          text,
          opening,
          // Only a request for help carries one: every other request stays as it was.
          ...(help ? { help } : {}),
          wait_seconds: offer.wait_seconds,
        },
        { cache: 'no-store', signal, timeout: offer.wait_seconds * 1000 }
      );
      acknowledged.current = true;
      return observe(command, signal);
    }, false);
  };
  return {
    status,
    result,
    refusal,
    ask,
    askSettled: async (...args: Parameters<typeof ask>) =>
      (await ask(...args)) ? observed.current : null,
    recover: () => {
      const command = pending.current;
      return command ? perform(signal => observe(command, signal), true) : Promise.resolve(false);
    },
    abort: () => active.current?.abort(),
  };
}

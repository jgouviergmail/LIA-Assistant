'use client';

import { useEffect, useRef, useState } from 'react';
import apiClient from '@/lib/api-client';
import { useApplicationAccountLifetime } from './useApplicationAccountLifetime';
import type { useTrainingRun } from './useTrainingRun';
import type { TrainingAttempt, TrainingResearchPurpose, TrainingWorkspace } from '@/types/training';

type Run = ReturnType<typeof useTrainingRun>;

/** A known lookup can be reused only for the same dialogue and exact next draft. */
function hasMatchingResearch(
  current: TrainingAttempt,
  purpose: TrainingResearchPurpose,
  draft: string | null
): boolean {
  const previous = [...current.research].reverse().find(item => item.purpose === purpose);
  // Admission independently checks the server's input digest; this never grants authority.
  return (
    !!previous &&
    previous.status !== 'unavailable' &&
    previous.draft === draft &&
    previous.evidence_count === current.evidence.length
  );
}

/** Only the initiating click chains known acknowledgments; recovery merely reads. */
export function useTheatreSequence(
  ownerId: string,
  workspace: Pick<TrainingWorkspace, 'actor' | 'research'> | null | undefined,
  run: Run,
  startControl: (attempt: TrainingAttempt) => Promise<boolean>
) {
  const { isCurrent } = useApplicationAccountLifetime(ownerId);
  const [sequenceBusy, setBusy] = useState(false);
  const [sequenceError, setError] = useState(false);
  const active = useRef<AbortController | null>(null);
  useEffect(() => () => active.current?.abort(), []);
  const read = (attempt: TrainingAttempt, signal: AbortSignal) =>
    apiClient.get<TrainingAttempt>(`/training/attempts/${attempt.id}`, {
      cache: 'no-store',
      signal,
    });

  const research = async (
    current: TrainingAttempt,
    purpose: TrainingResearchPurpose,
    draft: string | null,
    signal: AbortSignal
  ): Promise<TrainingAttempt | null> => {
    if (!current.preparation[purpose]) return current;
    if (hasMatchingResearch(current, purpose, draft)) return current;
    const offer = workspace?.research;
    if (!offer?.available || !isCurrent() || signal.aborted) return null;
    const result = await run.askSettled(current, purpose, offer, draft);
    if (!result || result.phase !== 'closed' || result.outcome !== 'answered' || result.revoked)
      return null;
    if (!isCurrent() || signal.aborted) return null;
    return read(current, signal);
  };

  const actor = async (
    current: TrainingAttempt,
    draft: string | null,
    opening: boolean,
    signal: AbortSignal
  ) => {
    const prepared = await research(current, 'research_during', draft, signal);
    if (
      !prepared ||
      prepared.phase !== 'practising' ||
      !workspace?.actor.available ||
      !isCurrent() ||
      signal.aborted
    )
      return false;
    return run.ask(prepared, 'actor', workspace.actor, draft, opening);
  };

  const sequence = async (operation: (signal: AbortSignal) => Promise<boolean>) => {
    if (active.current || !isCurrent()) return false;
    const controller = new AbortController();
    active.current = controller;
    setBusy(true);
    setError(false);
    try {
      return await operation(controller.signal);
    } catch {
      if (isCurrent()) setError(true);
      return false;
    } finally {
      active.current = null;
      if (isCurrent()) setBusy(false);
    }
  };

  return {
    sequenceBusy,
    sequenceError,
    start: (current: TrainingAttempt) =>
      sequence(async signal => {
        let prepared = await research(await read(current, signal), 'research_before', null, signal);
        if (!prepared || prepared.phase !== 'preparing' || !isCurrent() || signal.aborted)
          return false;
        if (!(await startControl(prepared)) || !isCurrent() || signal.aborted) return false;
        prepared = await read(prepared, signal);
        if (
          prepared.modality === 'written' &&
          prepared.preparation.opener === 'actor' &&
          !prepared.evidence.length &&
          !prepared.opening_claimed
        )
          return actor(prepared, null, true, signal);
        return true;
      }),
    send: (current: TrainingAttempt, text: string) =>
      sequence(async signal => actor(await read(current, signal), text, false, signal)),
    opening: (current: TrainingAttempt) =>
      sequence(async signal => actor(await read(current, signal), null, true, signal)),
  };
}

'use client';

import { useCallback, useEffect } from 'react';
import { useApiQuery } from './useApiQuery';
import { useApiMutation } from './useApiMutation';
import { useTrainingCommand } from './useTrainingCommand';
import { generateUUID } from '@/lib/utils';
import { ApiError } from '@/lib/api-client';
import type { TheatreController } from './useTheatre';
import type {
  TrainingReceipt,
  TrainingRevision,
  TrainingSavedOutcome,
  TrainingSaveSelection,
  TrainingSelectedWords,
} from '@/types/training';

type SelectionTarget = { kind: 'attempt' | 'saved'; id: string };
const PRIVATE = { cache: 'no-store' as const };

/** Independent retained words use the same owner lifetime and replay policy as free commands. */
export function useTrainingOutcomes(theatre: TheatreController, target: SelectionTarget | null) {
  const endpoint =
    target?.kind === 'attempt'
      ? `/training/attempts/${target.id}/saved-outcome`
      : `/training/saved-outcomes/${target?.id ?? ''}`;
  const query = useApiQuery<TrainingSavedOutcome | null>(endpoint, {
    componentName: 'TrainingSavedOutcome',
    config: PRIVATE,
    enabled: target !== null,
  });
  const { refetch } = query;
  const { refresh: refreshTheatre } = theatre;
  const refresh = useCallback(async () => {
    await Promise.all([refreshTheatre(), refetch()]);
  }, [refreshTheatre, refetch]);
  const commands = useTrainingCommand(theatre.ownerId, refresh);
  const put = useApiMutation<
    TrainingSaveSelection | (TrainingSelectedWords & TrainingRevision),
    TrainingReceipt
  >({
    method: 'PUT',
    componentName: 'TrainingSaveOutcome',
    config: PRIVATE,
    retainResponse: false,
  });
  const erase = useApiMutation<TrainingRevision, TrainingReceipt>({
    method: 'DELETE',
    componentName: 'TrainingEraseOutcome',
    config: PRIVATE,
    retainResponse: false,
  });
  const tick = theatre.workspace.data?.server_now;
  useEffect(() => {
    if (tick) void refetch();
  }, [tick, refetch]);
  const withdrawn =
    query.error instanceof ApiError && [401, 403, 404, 410].includes(query.error.status);
  const saved =
    !withdrawn &&
    query.data &&
    (target?.kind === 'attempt'
      ? query.data.origin_attempt_ref === target.id
      : query.data.id === target?.id)
      ? query.data
      : null;
  return {
    query,
    saved,
    commands,
    save: (
      request: Omit<TrainingSaveSelection, 'command_id'>,
      acknowledge?: (receipt: TrainingReceipt) => void
    ) => {
      const body = { ...request, command_id: generateUUID() };
      return commands.run(signal => put.mutate(endpoint, body, { signal }), acknowledge);
    },
    edit: (
      current: TrainingSavedOutcome,
      words: TrainingSelectedWords,
      acknowledge?: (receipt: TrainingReceipt) => void
    ) => {
      const body = { ...words, command_id: generateUUID(), revision: current.revision };
      return commands.run(
        signal => put.mutate(`/training/saved-outcomes/${current.id}`, body, { signal }),
        acknowledge
      );
    },
    remove: (identity: string, revision: number) => {
      const body = { command_id: generateUUID(), revision };
      return commands.run(signal =>
        erase.mutate(`/training/saved-outcomes/${identity}`, body, { signal })
      );
    },
  };
}

export type TrainingOutcomesController = ReturnType<typeof useTrainingOutcomes>;

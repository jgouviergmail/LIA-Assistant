'use client';

import { useCallback, useEffect, useState } from 'react';
import { stillReadable } from '@/lib/retention';
import { generateUUID } from '@/lib/utils';
import apiClient, { ApiError } from '@/lib/api-client';
import { useApiQuery } from './useApiQuery';
import { useApiMutation } from './useApiMutation';
import { useTrainingCommand } from './useTrainingCommand';
import { useTrainingRun } from './useTrainingRun';
import { useTheatreSequence } from './useTheatreSequence';
import type {
  PracticeLanguage,
  TheatrePreparationSeed,
  TrainingAction,
  TrainingAttempt,
  TrainingBulkErase,
  TrainingCheckpoint,
  TrainingControl,
  TrainingCreate,
  TrainingEdit,
  TrainingEraseItem,
  TrainingGrant,
  TrainingFeature,
  TrainingReceipt,
  TrainingRevision,
  TrainingWorkspace,
  TrainingSourcePreview,
  TrainingNotesRequest,
} from '@/types/training';
import type { BulkErasure } from '@/types/private-bulk';

const PRIVATE = { cache: 'no-store' as const };
const selectedSource = (source: TrainingSourcePreview | null) =>
  source ? { ticket_id: source.ticket_id, digest: source.digest } : null;

/** Shared by the native route and the World entrance; reads preserve local edits and never resume work. */
export function useTheatre(ownerId: string) {
  return useTrainingWorkspace(ownerId, 'theatre');
}

/**
 * A training workspace. The Language Quarter names the practised language whose history is
 * listed: each language is its own world, and changing it starts its history at the top.
 */
export function useTrainingWorkspace(
  ownerId: string,
  feature: TrainingFeature,
  language: PracticeLanguage | null = null
) {
  const [offset, setOffset] = useState(0);
  const [listed, setListed] = useState(language);
  if (listed !== language) {
    setListed(language);
    setOffset(0);
  }
  const [selected, select] = useState<string | null>(null);
  const [workspaceTrusted, setWorkspaceTrusted] = useState(false);
  const [attemptTrusted, setAttemptTrusted] = useState(false);
  const [clock, setClock] = useState({ server: 0, at: 0 });
  const [elapsed, setElapsed] = useState(0);
  const workspace = useApiQuery<TrainingWorkspace>(`/training/${feature}`, {
    componentName: 'Theatre',
    config: PRIVATE,
    params: language ? { offset, language } : { offset },
    onSuccess: data => {
      setWorkspaceTrusted(true);
      setClock({ server: Date.parse(data.server_now), at: performance.now() });
      setElapsed(0);
    },
    onError: () => setWorkspaceTrusted(false),
  });
  const attempt = useApiQuery<TrainingAttempt>(`/training/attempts/${selected ?? ''}`, {
    componentName: 'TheatreAttempt',
    config: PRIVATE,
    enabled: selected !== null,
    onSuccess: () => setAttemptTrusted(true),
    onError: error => {
      // Transient read failures keep the edited view mounted; an authority refusal withdraws it.
      if (!(error instanceof ApiError)) return;
      if ([401, 403, 404, 410].includes(error.status)) setAttemptTrusted(false);
      if ([404, 410].includes(error.status))
        select(current => (current === selected ? null : current));
    },
  });
  const now = clock.server + elapsed;
  const record = attempt.data;
  if (record && record.id === selected && !stillReadable(record.expires_at, now)) select(null);
  const { refetch: refreshWorkspace } = workspace;
  const { refetch: refreshAttempt } = attempt;
  const refresh = useCallback(async () => {
    await Promise.all([refreshWorkspace(), refreshAttempt()]);
  }, [refreshWorkspace, refreshAttempt]);
  const commands = useTrainingCommand(ownerId, refresh);
  const run = useTrainingRun(ownerId, refresh);
  const grant = useApiMutation<never, TrainingGrant>({
    method: 'POST',
    componentName: 'TrainingGrant',
    retainResponse: false,
    config: PRIVATE,
  });
  const post = useApiMutation<
    TrainingCreate | TrainingControl | TrainingCheckpoint,
    TrainingReceipt
  >({ method: 'POST', componentName: 'TrainingCommand', retainResponse: false, config: PRIVATE });
  const patch = useApiMutation<TrainingEdit | TrainingNotesRequest, TrainingReceipt>({
    method: 'PATCH',
    componentName: 'TrainingEdit',
    retainResponse: false,
    config: PRIVATE,
  });
  const erase = useApiMutation<TrainingRevision, TrainingReceipt>({
    method: 'DELETE',
    componentName: 'TrainingErase',
    retainResponse: false,
    config: PRIVATE,
  });
  const eraseMany = useApiMutation<TrainingBulkErase, BulkErasure>({
    method: 'POST',
    componentName: 'TrainingBulkErase',
    retainResponse: false,
    config: PRIVATE,
  });
  const period = workspace.data?.bounds.poll_seconds;
  useEffect(() => {
    const timer = window.setInterval(() => setElapsed(performance.now() - clock.at), 1000);
    return () => window.clearInterval(timer);
  }, [clock.at]);
  useEffect(() => {
    if (!period) return;
    const reread = () => {
      if (!document.hidden) void refresh();
    };
    const timer = window.setInterval(reread, period * 1000);
    document.addEventListener('visibilitychange', reread);
    window.addEventListener('online', reread);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', reread);
      window.removeEventListener('online', reread);
    };
  }, [period, refresh]);
  const prepare = (seed: TheatrePreparationSeed) => {
    let identity: TrainingGrant | undefined;
    const command_id = generateUUID();
    return commands.run(
      async signal => {
        identity ??= await grant.mutate(`/training/${feature}/grants`, undefined, { signal });
        if (!identity || signal.aborted) return undefined;
        return post.mutate(
          `/training/${feature}/attempts`,
          {
            ...seed,
            source: selectedSource(seed.source),
            command_id,
            resource_id: identity.resource_id,
            grant: identity.grant,
          },
          { signal }
        );
      },
      receipt => select(receipt.resource_id)
    );
  };
  /** Replace a preparation before the start; its modality too, when the seed names one. */
  const edit = (current: TrainingAttempt, seed: TheatrePreparationSeed) => {
    const request: TrainingEdit = {
      command_id: generateUUID(),
      revision: current.revision,
      preparation: seed.preparation,
      source: selectedSource(seed.source),
      ...(seed.modality ? { modality: seed.modality } : {}),
    };
    return commands.run(signal =>
      patch.mutate(`/training/attempts/${current.id}/preparation`, request, { signal })
    );
  };
  const control = (
    current: TrainingAttempt,
    action: TrainingAction,
    acknowledge?: (receipt: TrainingReceipt) => void
  ) => {
    const command_id = generateUUID();
    let request: TrainingControl | undefined = ['pause', 'stop'].includes(action)
      ? undefined
      : { command_id, revision: current.revision, action };
    return commands.run(async signal => {
      if (!request) {
        const latest = await apiClient.get<TrainingAttempt>(`/training/attempts/${current.id}`, {
          ...PRIVATE,
          signal,
        });
        request = { command_id, revision: latest.revision, action };
      }
      if (signal.aborted) return undefined;
      return post.mutate(`/training/attempts/${current.id}/controls`, request, { signal });
    }, acknowledge);
  };
  const sequence = useTheatreSequence(ownerId, workspace.data, run, current =>
    control(current, 'start')
  );
  const checkpoint = (
    current: TrainingAttempt,
    watermark: number,
    acknowledge: (seed: TheatrePreparationSeed) => void
  ) => {
    const request = { command_id: generateUUID(), revision: current.revision, watermark };
    const stopId = generateUUID();
    return commands.run(
      async signal => {
        const receipt = await post.mutate(`/training/attempts/${current.id}/checkpoints`, request, {
          signal,
        });
        if (!receipt || signal.aborted) return undefined;
        if (current.phase === 'paused')
          await post.mutate(
            `/training/attempts/${current.id}/controls`,
            {
              command_id: stopId,
              revision: receipt.revision,
              action: 'stop',
            },
            { signal }
          );
        return receipt;
      },
      receipt => {
        if (receipt.checkpoint_id)
          acknowledge({
            preparation: current.preparation,
            source: current.source,
            checkpoint_id: receipt.checkpoint_id,
          });
      }
    );
  };
  const remove = (current: Pick<TrainingAttempt, 'id' | 'revision'>) => {
    const request = { command_id: generateUUID(), revision: current.revision };
    return commands.run(
      signal => erase.mutate(`/training/attempts/${current.id}`, request, { signal }),
      () => select(selected => (selected === current.id ? null : selected))
    );
  };
  /** Read the selected original at the user's gesture, fenced by this account's command. */
  const copyPreparation = (id: string, receive: (attempt: TrainingAttempt) => void) =>
    commands.run(async signal => {
      const source = await apiClient.get<TrainingAttempt>('/training/attempts/' + id, {
        ...PRIVATE,
        signal,
      });
      if (source.id !== id || source.feature !== feature) return undefined;
      return source;
    }, receive);
  /** The entries selected on one history page, every one answered (ADR-259). */
  const removeMany = (items: TrainingEraseItem[], acknowledge: (report: BulkErasure) => void) => {
    const request: TrainingBulkErase = { command_id: generateUUID(), items };
    return commands.run(
      signal => eraseMany.mutate('/training/bulk-delete', request, { signal }),
      report => {
        const gone = new Set(report.deleted);
        select(current => (current !== null && gone.has(current) ? null : current));
        acknowledge(report);
      }
    );
  };
  const writeNotes = (
    current: TrainingAttempt,
    notes: string,
    acknowledge: (receipt: TrainingReceipt) => void
  ) => {
    const request = { command_id: generateUUID(), revision: current.revision, notes };
    return commands.run(
      signal => patch.mutate(`/training/attempts/${current.id}/notes`, request, { signal }),
      acknowledge
    );
  };
  return {
    ownerId,
    feature,
    workspace,
    attempt,
    selected,
    select,
    offset,
    setOffset,
    refresh,
    commands,
    run,
    workspaceTrusted,
    attemptTrusted,
    canWrite: workspaceTrusted && attemptTrusted && !attempt.error,
    now,
    prepare,
    edit,
    control,
    ...sequence,
    checkpoint,
    remove,
    removeMany,
    copyPreparation,
    writeNotes,
  };
}

export type TheatreController = ReturnType<typeof useTheatre>;

/** Only the workspace and a selected session can require a retry; an erased selection cannot. */
export function trainingReads(
  controller: Pick<TheatreController, 'workspace' | 'attempt' | 'selected'>
): Pick<TheatreController['workspace'], 'error' | 'refetch'>[] {
  return controller.selected ? [controller.workspace, controller.attempt] : [controller.workspace];
}

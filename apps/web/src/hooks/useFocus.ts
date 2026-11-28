'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { useApiQuery } from '@/hooks/useApiQuery';
import { useApiMutation } from '@/hooks/useApiMutation';
import { useApplicationAccountLifetime } from '@/hooks/useApplicationAccountLifetime';
import { useFocusCoach } from '@/hooks/useFocusCoach';
import { ApiError } from '@/lib/api-client';
import { generateUUID } from '@/lib/utils';
import { focusInstant } from '@/lib/focus/clock';
import { focusRefusalCode } from '@/lib/focus/refusal';
import type { BulkErasure } from '@/types/private-bulk';
import type {
  FocusBulkErase,
  FocusCommand,
  FocusContent,
  FocusCreate,
  FocusEraseItem,
  FocusGrant,
  FocusInterval,
  FocusReceipt,
  FocusResumeSource,
  FocusRhythm,
  FocusShared,
  FocusWorkspace,
  RhythmCommand,
  RhythmCreate,
} from '@/types/focus';

const PRIVATE = { cache: 'no-store' as const };
type Write = FocusCommand | FocusCreate | RhythmCreate | RhythmCommand;

/** The host keys this hook by account lifetime; no browser persistence or automatic write retry. */
export function useFocus(ownerId: string) {
  const { isCurrent } = useApplicationAccountLifetime(ownerId);
  const [historyOffset, setHistoryOffset] = useState(0);
  const [anchor, setAnchor] = useState({ server: 0, monotonic: 0 });
  const [monotonic, setMonotonic] = useState(0);
  const owned = useApiQuery<FocusWorkspace>('/focus', {
    componentName: 'Focus',
    config: PRIVATE,
    params: { offset: historyOffset },
    onSuccess: data => {
      const now = performance.now();
      setAnchor({ server: Date.parse(data.server_now), monotonic: now });
      setMonotonic(now);
    },
  });
  const shared = useApiQuery<FocusShared>('/focus/shared', {
    componentName: 'FocusShared',
    config: PRIVATE,
  });
  const grant = useApiMutation<never, FocusGrant>({
    method: 'POST',
    componentName: 'FocusGrant',
    retainResponse: false,
    config: PRIVATE,
  });
  const write = useApiMutation<Write, FocusReceipt>({
    method: 'POST',
    componentName: 'FocusCommand',
    retainResponse: false,
    config: PRIVATE,
  });
  const erase = useApiMutation<never, void>({
    method: 'DELETE',
    componentName: 'FocusErase',
    retainResponse: false,
    config: PRIVATE,
  });
  const eraseMany = useApiMutation<FocusBulkErase, BulkErasure>({
    method: 'POST',
    componentName: 'FocusBulkErase',
    retainResponse: false,
    config: PRIVATE,
  });
  const update = useApiMutation<{ revision: number; content: FocusContent }, void>({
    method: 'PATCH',
    componentName: 'FocusSaved',
    retainResponse: false,
    config: PRIVATE,
  });
  const [status, setStatus] = useState<'idle' | 'busy' | 'uncertain' | 'refused'>('idle');
  const pending = useRef<(() => Promise<unknown>) | null>(null);
  const busy = useRef(false);
  const refusal = useRef<string | null>(null);
  const abort = useRef<AbortController | null>(null);
  const { refetch: refetchOwned, acceptData: acceptOwned } = owned;
  const { refetch: refetchShared, acceptData: acceptShared } = shared;
  const identityRefused =
    owned.error instanceof ApiError && [401, 403].includes(owned.error.status);
  const refresh = useCallback(async () => {
    await Promise.all([refetchOwned(), refetchShared()]);
  }, [refetchOwned, refetchShared]);
  const coaching = useFocusCoach(ownerId, owned.data?.bounds.coach_wait_seconds, refresh);
  useEffect(() => {
    if (identityRefused) {
      acceptOwned(undefined);
      acceptShared(undefined);
      pending.current = null;
      abort.current?.abort();
    }
  }, [identityRefused, acceptOwned, acceptShared]);
  useEffect(() => {
    const clock = window.setInterval(() => {
      if (!document.hidden) setMonotonic(performance.now());
    }, 1000);
    const poll = window.setInterval(
      () => {
        if (!document.hidden) void refresh();
      },
      (owned.data?.bounds.poll_seconds ?? 15) * 1000
    );
    const resume = () => {
      if (!document.hidden) void refresh();
    };
    document.addEventListener('visibilitychange', resume);
    window.addEventListener('online', resume);
    return () => {
      window.clearInterval(clock);
      window.clearInterval(poll);
      document.removeEventListener('visibilitychange', resume);
      window.removeEventListener('online', resume);
    };
  }, [refresh, owned.data?.bounds.poll_seconds]);
  useEffect(
    () => () => {
      abort.current?.abort();
      pending.current = null;
    },
    []
  );
  /**
   * One write at a time. A refusal is said once: by the page's own notice, or,
   * when the caller owns it (`refusalOwned`), by the caller alone, which reads
   * its code and says why where the act was asked.
   */
  const run = async (operation: () => Promise<unknown>, refusalOwned = false): Promise<boolean> => {
    if (busy.current || !isCurrent()) return false;
    busy.current = true;
    pending.current = operation;
    refusal.current = null;
    setStatus('busy');
    try {
      await operation();
      if (!isCurrent()) return false;
      pending.current = null;
      setStatus('idle');
      await refresh();
      return true;
    } catch (error) {
      if (isCurrent()) {
        const definite = error instanceof ApiError && error.status >= 400 && error.status < 500;
        if (definite) pending.current = null;
        // Written before the awaited refresh: the caller reads it once `run` settles.
        refusal.current = definite ? focusRefusalCode(error) : null;
        setStatus(definite ? (refusalOwned ? 'idle' : 'refused') : 'uncertain');
        await refresh();
      }
      return false;
    } finally {
      busy.current = false;
    }
  };
  const requestConfig = () => {
    abort.current?.abort();
    abort.current = new AbortController();
    return { ...PRIVATE, signal: abort.current.signal };
  };
  const prepare = (
    duration: number,
    content: FocusContent,
    ticketId: string | null,
    resumeFrom?: FocusResumeSource
  ) => {
    const command_id = generateUUID();
    let identity: FocusGrant | undefined;
    return run(async () => {
      identity ??= await grant.mutate('/focus/grants', undefined, requestConfig());
      if (!identity || !isCurrent()) return;
      await write.mutate(
        '/focus/intervals',
        {
          command_id,
          resource_id: identity.resource_id,
          grant: identity.grant,
          duration_seconds: duration,
          resume_from: resumeFrom,
          content,
          ticket_id: ticketId,
        },
        requestConfig()
      );
    });
  };
  const command = (
    interval: FocusInterval,
    action: FocusCommand['action'],
    content?: FocusContent,
    coach_attempt_id?: string,
    options: Pick<FocusCommand, 'duration_seconds' | 'delete_saved'> = {}
  ) => {
    const body: FocusCommand = {
      command_id: generateUUID(),
      revision: interval.revision,
      action,
      content,
      coach_attempt_id,
      ...options,
    };
    return run(() =>
      write.mutate(`/focus/intervals/${interval.id}/commands`, body, requestConfig())
    );
  };
  const createRhythm = (interval: FocusInterval, consent: boolean) => {
    const command_id = generateUUID();
    let identity: FocusGrant | undefined;
    return run(async () => {
      identity ??= await grant.mutate('/focus/shared/grants', undefined, requestConfig());
      if (!identity || !isCurrent()) return;
      await write.mutate(
        '/focus/shared',
        {
          command_id,
          resource_id: identity.resource_id,
          grant: identity.grant,
          interval_id: interval.id,
          interval_revision: interval.revision,
          future_admissions: consent,
        },
        requestConfig()
      );
    });
  };
  const rhythmCommand = (
    rhythm: FocusRhythm,
    fields: Omit<RhythmCommand, 'command_id' | 'revision'>,
    refusalOwned = false
  ) => {
    const body = { ...fields, command_id: generateUUID(), revision: rhythm.revision };
    return run(
      () => write.mutate(`/focus/shared/${rhythm.id}/commands`, body, requestConfig()),
      refusalOwned
    );
  };
  return {
    data: identityRefused ? undefined : owned.data,
    shared: identityRefused ? undefined : shared.data,
    loading: owned.loading,
    /** A re-read of the shown rhythm (a poll, a return, a write's re-read). */
    refreshing: owned.refreshing,
    readError: owned.error ?? shared.error,
    status,
    now: focusInstant(anchor, monotonic),
    refresh,
    historyOffset,
    setHistoryOffset,
    prepare,
    command,
    createRhythm,
    rhythmCommand,
    /**
     * The code of the last write's refusal, for the caller that awaited it: the
     * row of an invitation says why the server refused it. `null` after a
     * success, a lost answer, or a refusal that names no code.
     */
    lastRefusal: () => refusal.current,
    ...coaching,
    retry: () => (pending.current ? run(pending.current) : Promise.resolve(false)),
    removeOutcome: (id: string, deleteInterval = false) =>
      run(() =>
        erase.mutate(
          `/focus/outcomes/${id}?delete_interval=${deleteInterval}`,
          undefined,
          requestConfig()
        )
      ),
    /**
     * The entries selected on one history page, every one answered (ADR-259).
     * `null` when the batch did not run or its answer was lost: the page's own
     * notice says so, and an explicit retry replays the same batch.
     */
    eraseEntries: async (items: FocusEraseItem[]): Promise<BulkErasure | null> => {
      const request: FocusBulkErase = { command_id: generateUUID(), items };
      let report: BulkErasure | undefined;
      const done = await run(async () => {
        report = await eraseMany.mutate('/focus/bulk-delete', request, requestConfig());
      });
      return done ? (report ?? null) : null;
    },
    cancelAttempt: (id: string) =>
      run(() => erase.mutate(`/focus/attempts/${id}`, undefined, requestConfig())),
    updateOutcome: (id: string, revision: number, content: FocusContent) =>
      run(() => update.mutate(`/focus/outcomes/${id}`, { revision, content }, requestConfig())),
  };
}
export type FocusController = ReturnType<typeof useFocus>;

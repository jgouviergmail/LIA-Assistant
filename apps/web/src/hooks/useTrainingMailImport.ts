'use client';

import { useEffect, useState } from 'react';
import { ApiError } from '@/lib/api-client';
import { useApiQuery } from './useApiQuery';
import { useAuth } from './useAuth';
import type {
  TrainingMailComposition,
  TrainingMailHandoff,
  TrainingMailImportAuthority,
  TrainingMailImportStatus,
} from '@/types/training';

/** The imported body keeps its source lifetime until a native draft write is acknowledged. */
export function useTrainingMailImport(
  source: TrainingMailComposition
): TrainingMailImportAuthority {
  const { user } = useAuth();
  const owned = user?.id === source.owner_id && !!user.is_active;
  const [withdrawn, withdraw] = useState(false);
  const [clock, setClock] = useState(() => ({
    remaining: Date.parse(source.expires_at) - Date.parse(source.server_now),
    at: performance.now(),
  }));
  const query = useApiQuery<TrainingMailHandoff>(`/training/mail-handoffs/${source.id}`, {
    componentName: 'TrainingMailImport',
    enabled: owned,
    config: { cache: 'no-store' },
    onSuccess: data => {
      setClock({
        remaining: Date.parse(data.expires_at) - Date.parse(data.server_now),
        at: performance.now(),
      });
      if (data.state !== 'ready') withdraw(true);
    },
    onError: error => {
      if (error instanceof ApiError && [401, 403, 404, 409, 410].includes(error.status))
        withdraw(true);
    },
  });
  const { refetch } = query;
  useEffect(() => {
    const timer = window.setTimeout(
      () => withdraw(true),
      Math.max(0, clock.remaining - (performance.now() - clock.at))
    );
    return () => window.clearTimeout(timer);
  }, [clock]);
  useEffect(() => {
    if (!owned || withdrawn) return;
    const reread = () => {
      if (!document.hidden) void refetch();
    };
    const timer = window.setInterval(reread, source.poll_seconds * 1000);
    window.addEventListener('online', reread);
    document.addEventListener('visibilitychange', reread);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener('online', reread);
      document.removeEventListener('visibilitychange', reread);
    };
  }, [owned, withdrawn, refetch, source.poll_seconds]);
  const status = importStatus(owned, withdrawn, query.data?.state, !!query.error);
  return { status, canSave: status === 'ready', withdrawn: withdrawn || !owned, refresh: refetch };
}

function importStatus(
  owned: boolean,
  withdrawn: boolean,
  state: TrainingMailHandoff['state'] | undefined,
  failed: boolean
): TrainingMailImportStatus {
  if (!owned) return 'withdrawn';
  if (state === 'saved') return 'saved';
  if (state === 'unknown' || state === 'running') return 'unknown';
  if (withdrawn) return 'withdrawn';
  if (failed) return 'unavailable';
  return state === 'ready' ? 'ready' : 'checking';
}

'use client';

import { useCallback, useEffect, useState, useSyncExternalStore } from 'react';
import { NEWS_JOB_POLL_LIMIT, NEWS_JOB_POLL_MS } from '@/lib/constants';

const subscribeVisibility = (changed: () => void) => {
  document.addEventListener('visibilitychange', changed);
  return () => document.removeEventListener('visibilitychange', changed);
};
const visibleSnapshot = () => document.visibilityState !== 'hidden';
const serverVisible = () => true;

/** Bounded observation pauses off-screen and resumes without issuing another act. */
export function useNewsPolling(
  identity: string,
  active: boolean,
  data: unknown,
  error: unknown,
  refetch: () => Promise<void>
) {
  const [counter, setCounter] = useState({ identity, count: 0 });
  const visible = useSyncExternalStore(subscribeVisibility, visibleSnapshot, serverVisible);
  const attempts = counter.identity === identity ? counter.count : 0;
  const paused = active && attempts >= NEWS_JOB_POLL_LIMIT;
  useEffect(() => {
    if (!active || paused || error || !visible) return;
    const timer = setTimeout(() => {
      if (document.visibilityState === 'hidden') return;
      setCounter({ identity, count: attempts + 1 });
      void refetch().catch(() => {
        /* The owned read publishes the typed error. */
      });
    }, NEWS_JOB_POLL_MS);
    return () => clearTimeout(timer);
  }, [identity, active, paused, error, visible, data, refetch, attempts]);
  const check = useCallback(async () => {
    setCounter({ identity, count: 0 });
    await refetch();
  }, [identity, refetch]);
  return { paused, check };
}

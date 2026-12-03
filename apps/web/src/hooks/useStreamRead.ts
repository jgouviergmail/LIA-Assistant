'use client';

/** One browser read lifetime: source expiry never shares a clock with visible waiting. */
import { useCallback, useEffect, useRef, useState } from 'react';
import { useApiQuery } from '@/hooks/useApiQuery';
import type { QueryParamValue } from '@/lib/api-client';
import { FreshnessClock, PollLifetime, nextPollDelay } from '@/lib/media/stream-clock';

interface Timing {
  freshUntil: string | null;
  waiting: boolean;
  maximum?: number;
  retry: number | null;
}
interface Stamp<T> {
  identity: string;
  value: T;
  clock: FreshnessClock;
  fresh: boolean;
}
interface Options<T> {
  componentName: string;
  params?: Record<string, QueryParamValue>;
  language: string;
  enabled: boolean;
  visible: boolean;
  timing: (data: T) => Timing;
}

interface PollOptions {
  identity: string;
  enabled: boolean;
  visible: boolean;
  timing: Timing | null;
  busy: boolean;
  revalidate: () => Promise<void>;
  invalidate: () => void;
  retained?: PollLifetime;
}

export function useBoundedPolling({
  identity,
  enabled,
  visible,
  timing,
  busy,
  revalidate,
  invalidate,
  retained: shared,
}: PollOptions) {
  const [exhausted, setExhausted] = useState<string | null>(null);
  const [local] = useState(() => new PollLifetime());
  const waiting = timing?.waiting ?? false;
  const maximum = timing?.maximum;
  const retry = timing?.retry ?? 0;
  useEffect(() => {
    const now = performance.now();
    const active = () => enabled && visible && document.visibilityState === 'visible';
    const state = (shared ?? local).begin(identity, now, active());
    state.budget.visibility(active(), now);
    if (maximum !== undefined) state.budget.limit(maximum);
    let timer: ReturnType<typeof setTimeout> | undefined;
    let deadlineTimer: ReturnType<typeof setTimeout> | undefined;

    const plan = () => {
      clearTimeout(timer);
      clearTimeout(deadlineTimer);
      if (!active() || !waiting) return;
      const remaining = state.budget.remaining(performance.now());
      if (!Number.isFinite(remaining)) return;
      deadlineTimer = setTimeout(() => {
        clearTimeout(timer);
        setExhausted(identity);
      }, remaining);
      if (busy) return;
      const delay = nextPollDelay(retry, state.attempt, Math.random());
      if (delay >= remaining) return;
      timer = setTimeout(() => {
        if (state.budget.remaining(performance.now()) <= 0) {
          setExhausted(identity);
          return;
        }
        state.attempt += 1;
        void revalidate();
      }, delay);
    };
    const wake = () => {
      state.budget.visibility(active(), performance.now());
      if (active()) {
        invalidate();
        if (!busy && (!waiting || state.budget.remaining(performance.now()) > 0)) void revalidate();
      }
      plan();
    };
    plan();
    document.addEventListener('visibilitychange', wake);
    window.addEventListener('focus', wake);
    window.addEventListener('pageshow', wake);
    window.addEventListener('online', wake);
    return () => {
      clearTimeout(timer);
      clearTimeout(deadlineTimer);
      state.budget.visibility(false, performance.now());
      document.removeEventListener('visibilitychange', wake);
      window.removeEventListener('focus', wake);
      window.removeEventListener('pageshow', wake);
      window.removeEventListener('online', wake);
    };
  }, [
    identity,
    enabled,
    visible,
    waiting,
    maximum,
    retry,
    busy,
    revalidate,
    invalidate,
    shared,
    local,
  ]);
  return exhausted === identity;
}

export function useStreamRead<T extends { server_now: string }>(
  endpoint: string,
  options: Options<T>
) {
  const identity = JSON.stringify([endpoint, options.params, options.language]);
  const [stamp, setStamp] = useState<Stamp<T> | null>(null);
  const [gesture, setGesture] = useState(0);
  const start = useRef<{ identity: string; at: number } | null>(null);
  const inFlight = useRef<{ identity: string; promise: Promise<void> } | null>(null);
  const enabled = options.enabled && options.visible;
  const read = useApiQuery<T>(endpoint, {
    componentName: options.componentName,
    params: options.params,
    deps: [options.language],
    enabled,
    onSuccess: value => {
      const anchored = start.current;
      if (anchored?.identity !== identity) return;
      const clock = new FreshnessClock(
        value.server_now,
        options.timing(value).freshUntil,
        anchored.at
      );
      setStamp({ identity, value, clock, fresh: clock.fresh(performance.now()) });
    },
  });
  // useApiQuery starts its first transport in a microtask, after this effect records its anchor.
  useEffect(() => {
    start.current = { identity, at: performance.now() };
    return () => {
      start.current = null;
    };
  }, [identity, enabled]);
  const reread = read.refetch;
  const refetch = useCallback(async () => {
    if (start.current?.identity !== identity) return;
    if (inFlight.current?.identity === identity) return inFlight.current.promise;
    start.current.at = performance.now();
    const operation = { identity, promise: reread() };
    inFlight.current = operation;
    try {
      await operation.promise;
    } finally {
      if (inFlight.current === operation) inFlight.current = null;
    }
  }, [identity, reread]);
  const invalidate = useCallback(() => {
    setStamp(current => (current?.identity === identity ? { ...current, fresh: false } : current));
  }, [identity]);
  useEffect(() => {
    if (!stamp?.fresh) return;
    const timer = setTimeout(() => {
      setStamp(current => (current === stamp ? { ...current, fresh: false } : current));
    }, stamp.clock.remaining(performance.now()));
    return () => clearTimeout(timer);
  }, [stamp]);
  const current = stamp?.identity === identity ? stamp : null;
  const pollingExhausted = useBoundedPolling({
    identity: `${identity}:${gesture}`,
    enabled: options.enabled,
    visible: options.visible,
    timing: current
      ? {
          ...options.timing(current.value),
          waiting: !read.error && options.timing(current.value).waiting,
        }
      : null,
    busy: read.loading || read.refreshing,
    revalidate: refetch,
    invalidate,
  });
  return {
    ...read,
    data: current?.value,
    fresh: Boolean(current?.fresh && !read.loading && !read.refreshing),
    refetch,
    pollingExhausted,
    beginGesture: () => setGesture(value => value + 1),
  };
}

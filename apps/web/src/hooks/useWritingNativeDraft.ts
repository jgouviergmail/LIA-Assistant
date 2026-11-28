'use client';

import { useCallback, useMemo, useRef, useState } from 'react';

export interface NativeWritingCapture {
  epoch: number;
  generation: number;
  blob: Blob;
}

/** Keep native Undo alive across saves and never acknowledge edits made during export. */
export function useWritingNativeDraft(enabled: boolean) {
  const current = useRef({ epoch: 0, generation: 0 });
  const exporter = useRef<(() => Promise<Blob>) | null>(null);
  const operation = useRef<Promise<void> | null>(null);
  const [epoch, setEpoch] = useState(0);
  const [generation, setGeneration] = useState(0);
  const [acknowledged, setAcknowledged] = useState(0);
  const [ready, setReady] = useState(false);
  const [pending, setPending] = useState(false);
  const bind = useCallback(
    (read: () => Promise<Blob>) => {
      if (current.current.epoch !== epoch) return () => {};
      exporter.current = read;
      setReady(true);
      return () => {
        if (exporter.current !== read) return;
        exporter.current = null;
        setReady(false);
      };
    },
    [epoch]
  );
  const changed = useCallback(() => {
    if (current.current.epoch !== epoch) return;
    current.current.generation++;
    setGeneration(current.current.generation);
  }, [epoch]);
  const perform = useCallback(
    async (work: () => Promise<void>): Promise<void> => {
      if (current.current.epoch !== epoch || operation.current)
        throw new Error('writing_native_busy');
      const task = Promise.resolve().then(() => {
        if (current.current.epoch !== epoch) throw new Error('writing_native_stale');
        return work();
      });
      operation.current = task;
      setPending(true);
      try {
        await task;
      } finally {
        if (operation.current === task) {
          operation.current = null;
          if (current.current.epoch === epoch) setPending(false);
        }
      }
    },
    [epoch]
  );
  const capture = useCallback(async (): Promise<NativeWritingCapture> => {
    const started = current.current.epoch;
    if (operation.current) await operation.current;
    if (current.current.epoch !== started) throw new Error('writing_native_stale');
    const read = exporter.current;
    if (!read) throw new Error('writing_native_not_ready');
    const stamp = { ...current.current };
    return { ...stamp, blob: await read() };
  }, []);
  const acknowledge = useCallback((stamp: NativeWritingCapture) => {
    if (stamp.epoch === current.current.epoch)
      setAcknowledged(value => Math.max(value, stamp.generation));
  }, []);
  const reset = useCallback(() => {
    current.current = { epoch: current.current.epoch + 1, generation: 0 };
    exporter.current = null;
    operation.current = null;
    setEpoch(current.current.epoch);
    setGeneration(0);
    setAcknowledged(0);
    setReady(false);
    setPending(false);
  }, []);
  return useMemo(
    () => ({
      enabled,
      epoch,
      ready,
      pending,
      dirty: enabled && (generation !== acknowledged || pending),
      bind,
      changed,
      perform,
      capture,
      acknowledge,
      reset,
    }),
    [
      enabled,
      epoch,
      ready,
      pending,
      generation,
      acknowledged,
      bind,
      changed,
      perform,
      capture,
      acknowledge,
      reset,
    ]
  );
}

export type NativeWritingDraft = ReturnType<typeof useWritingNativeDraft>;

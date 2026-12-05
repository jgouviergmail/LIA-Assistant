'use client';

import { useCallback, useMemo, useRef, useState } from 'react';

export interface NativeWritingCapture {
  epoch: number;
  generation: number;
  blob: Blob;
}

/**
 * Keep native Undo alive across saves and never acknowledge edits made during export.
 *
 * Every change of the native document counts a generation, but only the change that makes the
 * draft unsaved re-renders the workspace: a keystroke re-rendering it whole cost the editor its
 * fluidity (measured 2026-12-04, one render of the whole workspace per keystroke). What needs
 * to hear every change (the autosave's idle delay) listens through `onChange`.
 */
export function useWritingNativeDraft(enabled: boolean) {
  const current = useRef({ epoch: 0, generation: 0 });
  const acknowledged = useRef(0);
  const exporter = useRef<(() => Promise<Blob>) | null>(null);
  const operation = useRef<Promise<void> | null>(null);
  const listeners = useRef(new Set<() => void>());
  const [epoch, setEpoch] = useState(0);
  // A generation no save acknowledged: set by the first change of a run, kept by the next. The
  // ref answers first: setting the state to the value it holds would still render once.
  const [unsaved, setUnsaved] = useState(false);
  const unsavedNow = useRef(false);
  const mark = useCallback((value: boolean) => {
    if (unsavedNow.current === value) return;
    unsavedNow.current = value;
    setUnsaved(value);
  }, []);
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
    for (const listener of listeners.current) listener();
    mark(true);
  }, [epoch, mark]);
  /** Hear every change of the document, without a render: returns the way to stop. */
  const onChange = useCallback((listener: () => void) => {
    listeners.current.add(listener);
    return () => {
      listeners.current.delete(listener);
    };
  }, []);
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
  const acknowledge = useCallback(
    (stamp: NativeWritingCapture) => {
      if (stamp.epoch !== current.current.epoch) return;
      acknowledged.current = Math.max(acknowledged.current, stamp.generation);
      // Typing that went on during the save keeps the draft unsaved.
      mark(acknowledged.current !== current.current.generation);
    },
    [mark]
  );
  const reset = useCallback(() => {
    current.current = { epoch: current.current.epoch + 1, generation: 0 };
    acknowledged.current = 0;
    exporter.current = null;
    operation.current = null;
    setEpoch(current.current.epoch);
    mark(false);
    setReady(false);
    setPending(false);
  }, [mark]);
  return useMemo(
    () => ({
      enabled,
      epoch,
      ready,
      pending,
      dirty: enabled && (unsaved || pending),
      bind,
      changed,
      onChange,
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
      unsaved,
      bind,
      changed,
      onChange,
      perform,
      capture,
      acknowledge,
      reset,
    ]
  );
}

export type NativeWritingDraft = ReturnType<typeof useWritingNativeDraft>;

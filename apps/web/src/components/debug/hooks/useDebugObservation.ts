'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import type { ObservationScope } from '../contract';
import { acceptEvent, emptyObservation } from '../state';
import { startObservation, type ObservationSession } from '../transport';
import { readArchive, writeArchive } from '../archive';
import { readLegacy, type LegacySummary } from '../legacy';

/** Mounted only by a visible scope; stop invalidates callbacks before aborting the network. */
export function useDebugObservation(ownerId: string, scope: ObservationScope) {
  const [state, setState] = useState(() => emptyObservation(scope));
  const [storageAvailable, setStorageAvailable] = useState(true);
  const [status, setStatus] = useState<'connecting' | 'observing' | 'unavailable'>('connecting');
  const [attempt, setAttempt] = useState(0);
  const [legacy, setLegacy] = useState<LegacySummary[]>([]);
  const active = useRef<ObservationSession | null>(null);
  const archiveDirty = useRef(false);
  const { conversation_id, conversation_revision } = scope;
  useEffect(() => {
    const viewer = startObservation({ conversation_id, conversation_revision }, notice => {
      if (notice.type === 'status') {
        setStatus(notice.status);
        if (notice.revoked) {
          archiveDirty.current = false;
          setState(emptyObservation({ conversation_id, conversation_revision }));
          setLegacy([]);
        }
        if (notice.status === 'observing') {
          const archive = readArchive(ownerId, { conversation_id, conversation_revision });
          setState(previous => (previous.events.length || previous.dropped ? previous : archive));
          setLegacy(readLegacy(ownerId, { conversation_id, conversation_revision }));
        }
      } else if (notice.type === 'event') {
        archiveDirty.current = true;
        setState(previous => acceptEvent(previous, notice.event));
      } else if (notice.type === 'gap') {
        archiveDirty.current = true;
        setState(previous => ({ ...previous, dropped: previous.dropped + notice.count }));
      }
    });
    active.current = viewer;
    return () => {
      active.current = null;
      viewer.stop();
    };
  }, [ownerId, conversation_id, conversation_revision, attempt]);
  useEffect(() => {
    if (!archiveDirty.current || status !== 'observing' || document.visibilityState !== 'visible')
      return;
    archiveDirty.current = false;
    const available = writeArchive(ownerId, state);
    if (available === storageAvailable) return;
    let mounted = true;
    queueMicrotask(() => {
      if (mounted) setStorageAvailable(available);
    });
    return () => {
      mounted = false;
    };
  }, [ownerId, state, status, storageAvailable]);
  const retry = () => {
    setStatus('connecting');
    setAttempt(value => value + 1);
  };
  const readRun = useCallback((runId: string, signal: AbortSignal) => {
    if (!active.current) return Promise.reject(new Error('Inactive observation'));
    return active.current.readRun(runId, signal);
  }, []);
  return { state, status, retry, storageAvailable, readRun, legacy };
}

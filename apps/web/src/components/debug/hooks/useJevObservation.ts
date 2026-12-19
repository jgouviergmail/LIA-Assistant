'use client';

import { useEffect, useRef, useState } from 'react';
import type { ObservationScope } from '../contract';
import { startObservation, type ObservationSession } from '../transport';
import { useJevDebug } from '@/hooks/useJevDebug';
import { acceptLiveJev, emptyLiveJev } from '../jev-live';

/**
 * Capture and reads belong to the visible panel; tabs only choose a presentation. Both follow
 * the discussion shown: its JEV calls, never another discussion's or a background job's.
 */
export function useJevObservation(scope: ObservationScope) {
  const [status, setStatus] = useState<'connecting' | 'observing' | 'unavailable' | 'refused'>(
    'connecting'
  );
  const [attempt, setAttempt] = useState(0);
  const [live, setLive] = useState(emptyLiveJev);
  const active = useRef<ObservationSession | null>(null);
  const { conversation_id, conversation_revision } = scope;
  const query = useJevDebug(
    { conversation_id, conversation_revision },
    status === 'observing',
    () => {
      active.current?.stop();
      setLive(emptyLiveJev);
      setStatus('refused');
    }
  );
  const { setData } = query;
  useEffect(() => {
    const viewer = startObservation(
      { kind: 'jev', conversation_id, conversation_revision },
      notice => {
        if (notice.type === 'status') {
          setStatus(notice.revoked ? 'refused' : notice.status);
          if (notice.revoked) {
            setLive(emptyLiveJev);
            setData(undefined);
          }
        } else if (notice.type === 'jev') {
          setLive(previous => acceptLiveJev(previous, notice.call, notice.bytes));
        } else if (notice.type === 'gap') {
          setLive(previous => ({ ...previous, dropped: previous.dropped + notice.count }));
        }
      }
    );
    active.current = viewer;
    return () => {
      active.current = null;
      viewer.stop();
    };
  }, [attempt, setData, conversation_id, conversation_revision]);
  const retry = () => {
    setStatus('connecting');
    setAttempt(value => value + 1);
  };
  return { status, retry, query, live };
}

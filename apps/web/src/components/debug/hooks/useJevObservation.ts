'use client';

import { useEffect, useRef, useState } from 'react';
import { startObservation, type ObservationSession } from '../transport';
import { useJevDebug } from '@/hooks/useJevDebug';
import { acceptLiveJev, emptyLiveJev } from '../jev-live';

/** Capture and reads belong to the visible panel; tabs only choose a presentation. */
export function useJevObservation() {
  const [status, setStatus] = useState<'connecting' | 'observing' | 'unavailable' | 'refused'>(
    'connecting'
  );
  const [attempt, setAttempt] = useState(0);
  const [live, setLive] = useState(emptyLiveJev);
  const active = useRef<ObservationSession | null>(null);
  const query = useJevDebug(status === 'observing', () => {
    active.current?.stop();
    setLive(emptyLiveJev);
    setStatus('refused');
  });
  const { setData } = query;
  useEffect(() => {
    const viewer = startObservation({ kind: 'jev' }, notice => {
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
    });
    active.current = viewer;
    return () => {
      active.current = null;
      viewer.stop();
    };
  }, [attempt, setData]);
  const retry = () => {
    setStatus('connecting');
    setAttempt(value => value + 1);
  };
  return { status, retry, query, live };
}

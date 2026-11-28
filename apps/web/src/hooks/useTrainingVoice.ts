'use client';

import { useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { TrainingVoiceSession, type TrainingVoiceState } from '@/lib/live/training-session';
import type { TrainingAttempt } from '@/types/training';
import { useLiveStore } from '@/stores/liveStore';
import { isCapturingPhase, useMeetingRecorderStore } from '@/stores/meetingRecorderStore';
import { useLiveSession } from './useLiveSession';
import { useApplicationAccountLifetime } from './useApplicationAccountLifetime';
import { trainingDeparture } from '@/lib/live/training-departure';
import { liveStartFailureKey } from '@/lib/theatre-live-offer';
import {
  observeTrainingUsage,
  retainPersonalUsage,
  type TrainingPersonalUsage,
} from '@/lib/live/training-usage';
import type { TrainingLiveStart } from '@/lib/live/types';

const noChat = () => null;

/** One native controller owns private capture; mount/account/source departure closes it. */
export function useTrainingVoice(ownerId: string, allowed: boolean, refresh: () => Promise<void>) {
  const native = useLiveSession(noChat, ownerId);
  const { isCurrent } = useApplicationAccountLifetime(ownerId);
  const [state, setState] = useState<TrainingVoiceState | 'idle'>('idle');
  const [usage, setUsage] = useState<Record<string, TrainingPersonalUsage[]>>({});
  const [connection, setConnection] = useState<TrainingLiveStart | null>(null);
  const [failedStart, setFailedStart] = useState<{ attemptId: string; key: string } | null>(null);
  const status = useLiveStore(value => value.status);
  const muted = useLiveStore(value => value.muted);
  const recording = useMeetingRecorderStore(value => isCapturingPhase(value.phase));
  const binding = useRef<TrainingVoiceSession | null>(null);
  const owns = useRef(false);
  const end = native.end;
  useEffect(() => {
    const interval = connection?.usage_report_seconds;
    if (state !== 'active' || !interval) return;
    const report = () => {
      const current = useLiveStore.getState();
      if (current.sessionId === connection.session_id)
        void binding.current?.reportUsage(observeTrainingUsage(current, null));
    };
    const timer = window.setInterval(report, interval * 1000);
    window.addEventListener('pagehide', report);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener('pagehide', report);
    };
  }, [state, connection]);
  const retainedOwner = useSyncExternalStore(
    trainingDeparture.subscribe,
    trainingDeparture.owner,
    () => null
  );
  useEffect(
    () => () => {
      void trainingDeparture.close(ownerId);
    },
    [ownerId]
  );
  useEffect(() => {
    if (!allowed && owns.current) void end('superseded');
  }, [allowed, end]);

  const start = async (attempt: TrainingAttempt) => {
    if (
      !allowed ||
      !isCurrent() ||
      owns.current ||
      trainingDeparture.owner() !== null ||
      isCapturingPhase(useMeetingRecorderStore.getState().phase)
    )
      return;
    if (!['idle', 'ended'].includes(useLiveStore.getState().status)) return;
    owns.current = true;
    setFailedStart(null);
    let releaseOwner = () => {};
    const session = new TrainingVoiceSession({
      attemptId: attempt.id,
      revision: attempt.revision,
      isCurrent,
      onSettled: () => releaseOwner(),
      onUsage: result =>
        setUsage(previous => ({
          ...previous,
          [attempt.id]: retainPersonalUsage(previous[attempt.id] ?? [], result),
        })),
      onState: next => {
        setState(next);
        setConnection(next === 'closed' || next === 'refused' ? null : session.opened);
        if (next === 'closed' || next === 'refused') {
          owns.current = false;
          void refresh();
        }
      },
      onAcknowledged: () => {
        void refresh();
      },
      onEvidenceFailure: () => {
        void end('error');
      },
    });
    releaseOwner = trainingDeparture.retain(ownerId, async () => {
      await native.end('ended');
      await session.recover();
      return session.settled;
    });
    binding.current = session;
    await native.startTraining(session);
    // A start that failed says why: the state line alone only says « closed ».
    const failure = liveStartFailureKey(useLiveStore.getState());
    if (failure !== null && isCurrent()) setFailedStart({ attemptId: attempt.id, key: failure });
    if (useLiveStore.getState().status === 'ended') await session.recover();
  };
  return {
    state,
    usage,
    connection,
    start,
    /** Why this rehearsal's last voice start failed, as a translation key; null when it did not. */
    startFailureOf: (attemptId: string) =>
      failedStart?.attemptId === attemptId ? failedStart.key : null,
    muted,
    held: ['opening', 'active', 'closing', 'uncertain'].includes(state),
    canStart: allowed && !recording && retainedOwner === null && ['idle', 'ended'].includes(status),
    stop: () => native.end('ended'),
    pause: () => native.standby(),
    retryClose: async () => {
      await native.end('ended');
      if (useLiveStore.getState().status === 'ended') await binding.current?.recover();
    },
    toggleMute: native.toggleMute,
  };
}

export type TrainingVoiceController = ReturnType<typeof useTrainingVoice>;

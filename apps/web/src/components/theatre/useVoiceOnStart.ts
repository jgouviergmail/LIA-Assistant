'use client';

import { useEffect, useRef } from 'react';
import { liveRefusalKey } from '@/lib/theatre-live-offer';
import type { TrainingAction, TrainingAttempt, TrainingWorkspace } from '@/types/training';

/** What the hook reads of the rehearsal's controller: the offer and the two lifecycle acts. */
interface RehearsalActs {
  workspace: { data?: Pick<TrainingWorkspace, 'live' | 'unfinished_live'> | null };
  start: (attempt: TrainingAttempt) => Promise<boolean>;
  control: (attempt: TrainingAttempt, action: TrainingAction) => Promise<boolean>;
}

/** What it reads of the voice: whether a connection can open, and the act opening it. */
interface VoiceStart {
  canStart: boolean;
  start: (attempt: TrainingAttempt) => Promise<void>;
}

/**
 * How long a start or a resume still connects the microphone by itself. It
 * covers a start that first runs its research and a voice briefly held by a
 * connection still closing; past it the gesture is old, and a microphone opening
 * unasked minutes later would be a surprise: the panel's own control remains.
 */
export const VOICE_ASK_WINDOW_MS = 120_000;

/**
 * One gesture starts a voice rehearsal (owner rule 2026-11-18): the person asks
 * to start or to resume, and the microphone connects by itself once that act is
 * acknowledged. Nothing connects without that gesture: a rehearsal found already
 * running, or one whose connection was closed, waits for the person's next act,
 * and the panel keeps its own connection control for those.
 *
 * @returns The act to run for a lifecycle control of the rehearsal.
 */
export function useVoiceOnStart(
  theatre: RehearsalActs,
  attempt: TrainingAttempt,
  voice: VoiceStart
): (action: TrainingAction) => void {
  // The person's ask, as the instant it lapses: connect as soon as the rehearsal
  // runs, never long after the gesture. Zero means nothing is asked.
  const askedUntil = useRef(0);
  const offered = liveRefusalKey(theatre.workspace.data ?? undefined) === null;
  useEffect(() => {
    if (askedUntil.current === 0 || attempt.phase !== 'practising') return;
    if (Date.now() > askedUntil.current) {
      askedUntil.current = 0;
      return;
    }
    if (!offered || !voice.canStart) return;
    askedUntil.current = 0;
    void voice.start(attempt);
  }, [attempt, offered, voice]);
  return action => {
    const starting = action === 'start' || action === 'resume';
    askedUntil.current =
      starting && attempt.modality === 'live' ? Date.now() + VOICE_ASK_WINDOW_MS : 0;
    const done = action === 'start' ? theatre.start(attempt) : theatre.control(attempt, action);
    // An act that was refused leaves nothing waiting to connect later.
    void done.then(acknowledged => {
      if (!acknowledged) askedUntil.current = 0;
    });
  };
}

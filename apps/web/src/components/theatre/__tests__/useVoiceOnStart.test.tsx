import { act, renderHook } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { EMPTY_TRAINING_PREPARATION } from '@/lib/training-preparation';
import type { TrainingAction, TrainingAttempt, TrainingWorkspace } from '@/types/training';
import { VOICE_ASK_WINDOW_MS, useVoiceOnStart } from '../useVoiceOnStart';

function attemptOf(overrides: Partial<TrainingAttempt> = {}): TrainingAttempt {
  return {
    id: 'rehearsal',
    usage: {
      recorded_runs: 0,
      pending_runs: 0,
      unavailable_runs: 0,
      prompt_tokens: 0,
      completion_tokens: 0,
      cached_tokens: 0,
      cost_eur: '0',
    },
    feature: 'theatre',
    opening_claimed: false,
    modality: 'live',
    live_generation: 0,
    exercise_id: 'exercise',
    parent_attempt_id: null,
    inherited_evidence_count: 0,
    revision: 1,
    policy_version: 'v1',
    phase: 'preparing',
    created_at: '2026-11-18T12:00:00Z',
    expires_at: '2026-11-19T12:00:00Z',
    started_at: null,
    preparation: { ...EMPTY_TRAINING_PREPARATION, title: 'Refuse', goal: 'Say no' },
    source: null,
    notes: '',
    evidence: [],
    feedback: [],
    research: [],
    ...overrides,
  };
}

function offer(available: boolean): Pick<TrainingWorkspace, 'live' | 'unfinished_live'> {
  return {
    live: {
      available,
      provider: 'fishaudio',
      model: 'agent',
      transport: 'webrtc',
      reason: available ? null : 'training_live_connector_missing',
      payer: 'personal_connector',
    },
    unfinished_live: null,
  };
}

/** A rehearsal whose lifecycle acts answer what the test decides, and a voice that records. */
function stage(options: { acknowledged?: boolean; available?: boolean; canStart?: boolean } = {}) {
  const { acknowledged = true, available = true, canStart = true } = options;
  const connect = vi.fn(async (_attempt: TrainingAttempt) => {});
  const start = vi.fn(async (_attempt: TrainingAttempt) => acknowledged);
  const control = vi.fn(async (_attempt: TrainingAttempt, _action: TrainingAction) => acknowledged);
  const theatre = { workspace: { data: offer(available) }, start, control };
  const hook = renderHook(
    ({ attempt, ready }: { attempt: TrainingAttempt; ready: boolean }) =>
      useVoiceOnStart(theatre, attempt, { canStart: ready, start: connect }),
    { initialProps: { attempt: attemptOf(), ready: canStart } }
  );
  return { hook, connect, start, control };
}

describe('one gesture starts a voice rehearsal', () => {
  it('connects the microphone once the start is acknowledged, with the running rehearsal', async () => {
    const { hook, connect, start } = stage();

    await act(async () => hook.result.current('start'));
    expect(start).toHaveBeenCalledOnce();
    // Nothing connects while the rehearsal is not running yet.
    expect(connect).not.toHaveBeenCalled();

    const running = attemptOf({ phase: 'practising', revision: 2 });
    hook.rerender({ attempt: running, ready: true });
    expect(connect).toHaveBeenCalledExactlyOnceWith(running);

    // One ask, one connection: a later refresh of the same rehearsal connects nothing.
    hook.rerender({ attempt: attemptOf({ phase: 'practising', revision: 3 }), ready: true });
    expect(connect).toHaveBeenCalledOnce();
  });

  it('connects on a resume too, through the lifecycle control', async () => {
    const paused = attemptOf({ phase: 'paused', revision: 4 });
    const { hook, connect, control } = stage();
    hook.rerender({ attempt: paused, ready: true });

    await act(async () => hook.result.current('resume'));
    expect(control).toHaveBeenCalledExactlyOnceWith(paused, 'resume');
    hook.rerender({ attempt: attemptOf({ phase: 'practising', revision: 5 }), ready: true });
    expect(connect).toHaveBeenCalledOnce();
  });

  it('waits for the voice to be free before connecting', async () => {
    const { hook, connect } = stage({ canStart: false });
    await act(async () => hook.result.current('start'));
    const running = attemptOf({ phase: 'practising', revision: 2 });
    hook.rerender({ attempt: running, ready: false });
    expect(connect).not.toHaveBeenCalled();

    hook.rerender({ attempt: running, ready: true });
    expect(connect).toHaveBeenCalledExactlyOnceWith(running);
  });

  it('lets an old gesture lapse: a voice freed long after opens no microphone by itself', async () => {
    vi.useFakeTimers();
    try {
      const { hook, connect } = stage({ canStart: false });
      await act(async () => hook.result.current('start'));
      const running = attemptOf({ phase: 'practising', revision: 2 });
      hook.rerender({ attempt: running, ready: false });

      vi.advanceTimersByTime(VOICE_ASK_WINDOW_MS + 1);
      hook.rerender({ attempt: running, ready: true });
      expect(connect).not.toHaveBeenCalled();
      // The lapse is final: a later refresh of the rehearsal connects nothing either.
      hook.rerender({ attempt: attemptOf({ phase: 'practising', revision: 3 }), ready: true });
      expect(connect).not.toHaveBeenCalled();
    } finally {
      vi.useRealTimers();
    }
  });

  it('connects nothing for a rehearsal found already running: no gesture asked for it', () => {
    const { hook, connect } = stage();
    hook.rerender({ attempt: attemptOf({ phase: 'practising', revision: 2 }), ready: true });
    expect(connect).not.toHaveBeenCalled();
  });

  it('leaves nothing waiting after a start that was refused', async () => {
    const { hook, connect } = stage({ acknowledged: false });
    await act(async () => hook.result.current('start'));
    // The rehearsal starts later by another way: the refused gesture connects nothing.
    hook.rerender({ attempt: attemptOf({ phase: 'practising', revision: 2 }), ready: true });
    expect(connect).not.toHaveBeenCalled();
  });

  it('never connects a written rehearsal, nor a voice that is not offered', async () => {
    const written = stage();
    written.hook.rerender({ attempt: attemptOf({ modality: 'written' }), ready: true });
    await act(async () => written.hook.result.current('start'));
    written.hook.rerender({
      attempt: attemptOf({ modality: 'written', phase: 'practising', revision: 2 }),
      ready: true,
    });
    expect(written.connect).not.toHaveBeenCalled();

    const refused = stage({ available: false });
    await act(async () => refused.hook.result.current('start'));
    refused.hook.rerender({
      attempt: attemptOf({ phase: 'practising', revision: 2 }),
      ready: true,
    });
    expect(refused.connect).not.toHaveBeenCalled();
  });

  it('runs a pause or a stop as the plain lifecycle control, asking for no connection', async () => {
    const running = attemptOf({ phase: 'practising', revision: 2 });
    const { hook, connect, control } = stage();
    hook.rerender({ attempt: running, ready: true });

    await act(async () => hook.result.current('pause'));
    expect(control).toHaveBeenCalledExactlyOnceWith(running, 'pause');
    hook.rerender({ attempt: attemptOf({ phase: 'practising', revision: 3 }), ready: true });
    expect(connect).not.toHaveBeenCalled();
  });
});

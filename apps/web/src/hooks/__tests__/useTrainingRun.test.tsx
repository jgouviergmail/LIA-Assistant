/** Real native HTTP hooks: paid recovery reads, owner changes cancel and late results stay inert. */
import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { useTrainingRun } from '../useTrainingRun';
import type { TrainingAttempt, TrainingOffer, TrainingRun } from '@/types/training';

vi.mock('@/lib/logger', () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));
const attempt: TrainingAttempt = {
  id: 'attempt',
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
  modality: 'written',
  live_generation: 0,
  exercise_id: 'exercise',
  parent_attempt_id: null,
  inherited_evidence_count: 0,
  revision: 2,
  policy_version: 'v1',
  phase: 'practising',
  created_at: '2026-11-17T10:00:00Z',
  expires_at: '2026-11-18T10:00:00Z',
  started_at: '2026-11-17T10:01:00Z',
  preparation: {
    title: 'A rehearsal',
    goal: 'Decline work',
    context: '',
    scenario: 'boundary',
    situation: '',
    opener: 'person',
    documents: [],
    research_before: false,
    research_during: false,
    exchange_language: null,
    resistance: 'balanced',
  },
  source: null,
  notes: '',
  evidence: [],
  feedback: [],
  research: [],
};
const offer: TrainingOffer = { available: true, wait_seconds: 80, payer: 'instance', reason: null };
const closed: TrainingRun = {
  id: 'run',
  attempt_id: attempt.id,
  phase: 'closed',
  outcome: 'answered',
  failure_code: null,
  revoked: false,
  usage_state: 'available',
  cost_eur: '0.001',
  decision_available: true,
};
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('Training paid request ownership', () => {
  it('recovers an uncertain submission with GET and blocks another paid POST meanwhile', async () => {
    const methods: string[] = [];
    let command = '';
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockImplementation(async (input, init) => {
        methods.push(init?.method ?? 'GET');
        if (init?.method === 'POST') {
          const body: { command_id: string; wait_seconds: number } = JSON.parse(String(init.body));
          command = body.command_id;
          expect(body.wait_seconds).toBe(offer.wait_seconds);
          throw new TypeError('Lost reply');
        }
        expect(String(input)).toContain(`/training/commands/${command}/run`);
        return Response.json(closed);
      })
    );
    const hook = renderHook(() => useTrainingRun('owner', async () => {}));
    await act(async () => {
      expect(await hook.result.current.ask(attempt, 'actor', offer, 'No.')).toBe(false);
    });
    expect(hook.result.current.status).toBe('uncertain');
    await act(async () => {
      expect(await hook.result.current.ask(attempt, 'actor', offer, 'No.')).toBe(false);
    });
    expect(methods).toEqual(['POST']);
    await act(async () => {
      expect(await hook.result.current.recover()).toBe(true);
    });
    expect(methods).toEqual(['POST', 'GET']);
    expect(hook.result.current.result).toEqual(closed);
    hook.unmount();
  });

  it('keeps the code a refused request names, and forgets it at the next request', async () => {
    const answers = [
      // `domains/training/errors.refuse` answers `detail: { error_code }`.
      Response.json({ detail: { error_code: 'training_revision_conflict' } }, { status: 409 }),
      Response.json({ detail: 'Conflict' }, { status: 409 }),
    ];
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockImplementation(async () => answers.shift() ?? Response.error())
    );
    const hook = renderHook(() => useTrainingRun('owner', async () => {}));
    await act(async () => {
      expect(await hook.result.current.ask(attempt, 'actor', offer, 'No.')).toBe(false);
    });
    expect(hook.result.current.status).toBe('refused');
    expect(hook.result.current.refusal).toBe('training_revision_conflict');

    // A refusal that names no code leaves none behind: the earlier one is not said again.
    await act(async () => {
      expect(await hook.result.current.ask(attempt, 'actor', offer, 'No.')).toBe(false);
    });
    expect(hook.result.current.status).toBe('refused');
    expect(hook.result.current.refusal).toBeNull();
    hook.unmount();
  });

  it('keeps an acknowledged request uncertain if its status cannot yet be read', async () => {
    const methods: string[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockImplementation(async (_input, init) => {
        methods.push(init?.method ?? 'GET');
        return init?.method === 'POST'
          ? Response.json({ execution_id: closed.id })
          : Response.json({ detail: 'Unavailable' }, { status: 404 });
      })
    );
    const hook = renderHook(() => useTrainingRun('owner', async () => {}));
    await act(async () => {
      await hook.result.current.ask(attempt, 'actor', offer, 'No.');
    });
    expect(hook.result.current.status).toBe('uncertain');
    await act(async () => {
      expect(await hook.result.current.ask(attempt, 'actor', offer, 'No.')).toBe(false);
    });
    expect(methods).toEqual(['POST', 'GET']);
    hook.unmount();
  });

  it('aborts on unmount and never follows a late response with a request under the next account', async () => {
    const response = Promise.withResolvers<Response>();
    let signal: AbortSignal | null | undefined;
    const fetcher = vi.fn<typeof fetch>().mockImplementation((_input, init) => {
      signal = init?.signal;
      return response.promise;
    });
    vi.stubGlobal('fetch', fetcher);
    const refresh = vi.fn(async () => {});
    const hook = renderHook(() => useTrainingRun('owner', refresh));
    let pending: Promise<boolean> | undefined;
    act(() => {
      pending = hook.result.current.ask(attempt, 'actor', offer, 'No.');
    });
    await waitFor(() => expect(hook.result.current.status).toBe('busy'));
    hook.unmount();
    expect(signal?.aborted).toBe(true);
    response.resolve(Response.json({ execution_id: 'run' }));
    expect(await pending).toBe(false);
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(refresh).not.toHaveBeenCalled();
  });
});

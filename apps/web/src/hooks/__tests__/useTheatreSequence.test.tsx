/** Actual HTTP hooks: only an acknowledged research step can advance the initiating click. */
import { act, renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import apiClient from '@/lib/api-client';
import { useTheatreSequence } from '../useTheatreSequence';
import { useTrainingCommand } from '../useTrainingCommand';
import { useTrainingRun } from '../useTrainingRun';
import type {
  TrainingAttempt,
  TrainingReceipt,
  TrainingRun,
  TrainingRunRequest,
  TrainingWorkspace,
} from '@/types/training';

vi.mock('@/lib/logger', () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));

function attempt(overrides: Partial<TrainingAttempt> = {}): TrainingAttempt {
  return {
    id: 'practice',
    revision: 1,
    phase: 'preparing',
    feature: 'theatre',
    modality: 'written',
    live_generation: 0,
    exercise_id: 'exercise',
    parent_attempt_id: null,
    inherited_evidence_count: 0,
    opening_claimed: false,
    policy_version: 'v1',
    created_at: '2026-11-17T10:00:00Z',
    expires_at: '2026-11-18T10:00:00Z',
    started_at: null,
    preparation: {
      title: 'Negotiate scope',
      goal: 'Agree a date',
      context: '',
      scenario: 'boundary',
      situation: '',
      resistance: 'balanced',
      opener: 'actor',
      documents: [],
      research_before: true,
      research_during: true,
      exchange_language: null,
    },
    source: null,
    notes: '',
    evidence: [],
    feedback: [],
    research: [],
    usage: {
      recorded_runs: 0,
      pending_runs: 0,
      unavailable_runs: 0,
      prompt_tokens: 0,
      completion_tokens: 0,
      cached_tokens: 0,
      cost_eur: '0',
    },
    ...overrides,
  };
}
const workspace: Pick<TrainingWorkspace, 'actor' | 'research'> = {
  actor: { available: true, wait_seconds: 80, payer: 'instance', reason: null },
  research: {
    available: true,
    wait_seconds: 63,
    payer: 'instance',
    reason: null,
    provider: 'searxng',
    during_live_available: false,
  },
};

function server(
  initial: TrainingAttempt,
  options: { lostResearch?: boolean; failedResearch?: boolean } = {}
) {
  let current = structuredClone(initial);
  const acts: string[] = [];
  const runs = new Map<string, TrainingRun>();
  const fetcher = vi.fn<typeof fetch>().mockImplementation(async (input, init) => {
    const url = String(input);
    if (url.includes('/commands/')) {
      const command = url.split('/commands/')[1].split('/')[0];
      return Response.json(runs.get(command));
    }
    if (init?.method !== 'POST') return Response.json(current);
    if (url.endsWith('/controls')) {
      acts.push('start');
      current = { ...current, revision: current.revision + 1, phase: 'practising' };
      return Response.json({
        command_id: 'start',
        revision: current.revision,
        resource_id: current.id,
      });
    }
    const body: TrainingRunRequest = JSON.parse(String(init.body));
    expect(body.revision).toBe(current.revision);
    acts.push(body.purpose);
    current = { ...current, revision: current.revision + 2 };
    const closed: TrainingRun = {
      id: body.command_id,
      attempt_id: current.id,
      phase: 'closed',
      outcome: options.failedResearch ? 'failed' : 'answered',
      revoked: false,
      failure_code: options.failedResearch ? 'training_research_unavailable' : null,
      usage_state: 'available',
      cost_eur: '0.001',
      decision_available: true,
    };
    runs.set(body.command_id, closed);
    if (body.purpose === 'research_before' || body.purpose === 'research_during') {
      current.research = [
        ...current.research,
        {
          execution_id: body.command_id,
          purpose: body.purpose,
          created_at: initial.created_at,
          input_digest: 'server-digest',
          draft: body.text,
          evidence_count: current.evidence.length,
          status: options.failedResearch ? 'unavailable' : 'used',
          query: 'project planning practices',
          provider: 'searxng',
          sources: [
            { title: 'Planning', url: 'https://example.org', excerpt: 'Planning guidance' },
          ],
        },
      ];
      if (options.lostResearch) throw new TypeError('Lost acknowledgement');
    }
    return Response.json({
      command_id: body.command_id,
      resource_id: current.id,
      revision: current.revision,
      execution_id: body.command_id,
    });
  });
  vi.stubGlobal('fetch', fetcher);
  return { acts, fetcher, current: () => current };
}

function useHarness(owner = 'owner') {
  const refresh = async () => {};
  const run = useTrainingRun(owner, refresh);
  const commands = useTrainingCommand(owner, refresh);
  const flow = useTheatreSequence(owner, workspace, run, current =>
    commands.run(signal =>
      apiClient.post<TrainingReceipt>(
        `/training/attempts/${current.id}/controls`,
        { revision: current.revision, action: 'start', command_id: 'start' },
        { signal }
      )
    )
  );
  return { ...flow, run };
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('Theatre explicit sequences', () => {
  it('researches before starting, refreshes each revision and researches an actor opening', async () => {
    const initial = attempt();
    const wire = server(initial);
    const hook = renderHook(() => useHarness());
    await act(async () => {
      expect(await hook.result.current.start(initial)).toBe(true);
    });
    expect(wire.acts).toEqual(['research_before', 'start', 'research_during', 'actor']);
    hook.unmount();
  });

  it('keeps a reply unsubmitted when its research fails', async () => {
    const initial = attempt({ phase: 'practising' });
    const wire = server(initial, { failedResearch: true });
    const hook = renderHook(() => useHarness());
    await act(async () => {
      expect(await hook.result.current.send(initial, 'My exact draft')).toBe(false);
    });
    expect(wire.acts).toEqual(['research_during']);
    expect(hook.result.current.run.result?.failure_code).toBe('training_research_unavailable');
    hook.unmount();
  });

  it('recovers by reading, then reuses known research only on a new explicit send', async () => {
    const initial = attempt({ phase: 'practising' });
    const wire = server(initial, { lostResearch: true });
    const hook = renderHook(() => useHarness());
    await act(async () => {
      expect(await hook.result.current.send(initial, 'My exact draft')).toBe(false);
    });
    expect(wire.acts).toEqual(['research_during']);
    await act(async () => {
      expect(await hook.result.current.run.recover()).toBe(true);
    });
    expect(wire.acts).toEqual(['research_during']);
    await act(async () => {
      expect(await hook.result.current.send(initial, 'My exact draft')).toBe(true);
    });
    expect(wire.acts).toEqual(['research_during', 'actor']);
    expect(wire.current().research[0].draft).toBe('My exact draft');
    hook.unmount();
  });

  it('does not reuse research when the person changes the draft', async () => {
    const initial = attempt({ phase: 'practising' });
    const wire = server(initial, { lostResearch: true });
    const hook = renderHook(() => useHarness());
    await act(async () => {
      await hook.result.current.send(initial, 'First draft');
    });
    await act(async () => {
      await hook.result.current.run.recover();
    });
    await act(async () => {
      expect(await hook.result.current.send(initial, 'Changed draft')).toBe(false);
    });
    expect(wire.acts).toEqual(['research_during', 'research_during']);
    hook.unmount();
  });

  it('blocks duplicate clicks synchronously and stops a sequence on unmount', async () => {
    const reading = Promise.withResolvers<Response>();
    const fetcher = vi.fn<typeof fetch>().mockReturnValue(reading.promise);
    vi.stubGlobal('fetch', fetcher);
    const hook = renderHook(() => useHarness());
    let sending: Promise<boolean> | undefined;
    act(() => {
      sending = hook.result.current.send(attempt(), 'Draft');
    });
    await act(async () => {
      expect(await hook.result.current.send(attempt(), 'Draft')).toBe(false);
    });
    hook.unmount();
    reading.resolve(Response.json(attempt({ phase: 'practising' })));
    expect(await sending).toBe(false);
    expect(fetcher).toHaveBeenCalledTimes(1);
  });
});

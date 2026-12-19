import { describe, expect, it } from 'vitest';
import type { JevCallTrace } from '@/types/jev';
import type { ObservationEvent } from '../contract';
import { jevTurns } from '../jev-turns';

function call(id: number, runId: string, startedAt: string, costEur: number | null): JevCallTrace {
  return {
    id: `00000000-0000-4000-8000-${String(id).padStart(12, '0')}`,
    run_id: runId,
    caller: 'jev_execution_mode',
    usage: 'execution_mode',
    started_at: startedAt,
    requested_model: 'jev',
    reported_model: 'jev',
    duration_ms: 5,
    context: { text: 'synthetic', original_characters: 9, omitted_characters: 0 },
    response: null,
    outcome: 'success',
    status_code: null,
    action: 'selected',
    action_target: null,
    input_tokens: 10,
    output_tokens: 2,
    cost_eur: costEur,
  };
}

function event(id: number, runId: string, observedAt: string, phase = 'started'): ObservationEvent {
  return {
    schema_version: 1,
    event_id: `00000000-0000-4000-9000-${String(id).padStart(12, '0')}`,
    producer_id: '00000000-0000-4000-a000-000000000001',
    sequence: id,
    conversation_id: '00000000-0000-4000-8000-000000000002',
    conversation_revision: 1,
    run_id: runId,
    stream_id: `stream-${runId}`,
    observed_at: observedAt,
    kind: 'invocation',
    phase,
    operation_id: null,
    parent_id: null,
    status: 'running',
    elapsed_ms: null,
    availability: 'observed',
    data: {},
  };
}

describe('the JEV view groups its calls by chat turn, as the execution view does', () => {
  it('lists each turn once, newest first, its calls kept in their order', () => {
    const calls = [
      call(3, 'run-b', '2026-12-16T10:05:02Z', 0.0001),
      call(2, 'run-a', '2026-12-16T10:00:03Z', 0.0002),
      call(1, 'run-a', '2026-12-16T10:00:01Z', 0.0003),
    ];
    const turns = jevTurns(calls, [], []);
    expect(turns.map(turn => turn.runId)).toEqual(['run-b', 'run-a']);
    expect(turns[1].calls.map(entry => entry.id)).toEqual([calls[1].id, calls[2].id]);
    // Dated by its first call when the execution view never saw the turn.
    expect(turns[1].startedAt).toBe('2026-12-16T10:00:01Z');
  });

  it('dates a turn as the execution view does when the panel saw it start', () => {
    const turns = jevTurns(
      [call(1, 'run-a', '2026-12-16T10:00:04Z', 0.0001)],
      [],
      [
        event(1, 'run-a', '2026-12-16T09:59:58Z'),
        event(2, 'run-a', '2026-12-16T10:00:09Z', 'closed'),
      ]
    );
    expect(turns[0].startedAt).toBe('2026-12-16T09:59:58Z');
  });

  it('states a cost only when every call of the turn has a known one', () => {
    const known = jevTurns(
      [
        call(1, 'run-a', '2026-12-16T10:00:01Z', 0.25),
        call(2, 'run-a', '2026-12-16T10:00:02Z', 0.5),
      ],
      [],
      []
    );
    expect(known[0].costEur).toBeCloseTo(0.75);
    // A call still running has no known cost yet: a partial sum would read as the whole.
    const partial = jevTurns(
      [
        call(1, 'run-a', '2026-12-16T10:00:01Z', 0.25),
        call(2, 'run-a', '2026-12-16T10:00:02Z', null),
      ],
      [],
      []
    );
    expect(partial[0].costEur).toBeNull();
  });

  it('files a cache read under its turn, a turn of cache reads alone included', () => {
    const cached = [event(7, 'run-a', '2026-12-16T10:00:02Z', 'jev_classification_cache')];
    const reads = [event(8, 'run-c', '2026-12-16T10:09:00Z', 'jev_classification_cache')];
    const turns = jevTurns(
      [call(1, 'run-a', '2026-12-16T10:00:01Z', 0.1)],
      [...cached, ...reads],
      []
    );
    expect(turns.map(turn => turn.runId)).toEqual(['run-c', 'run-a']);
    expect(turns[1].cached).toEqual(cached);
    expect(turns[0]).toEqual(
      expect.objectContaining({
        calls: [],
        cached: reads,
        costEur: null,
        startedAt: reads[0].observed_at,
      })
    );
  });

  it('has no turn when there is nothing to show', () => {
    expect(jevTurns([], [], [event(1, 'run-a', '2026-12-16T10:00:00Z')])).toEqual([]);
  });
});

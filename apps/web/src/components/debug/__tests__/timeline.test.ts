import { describe, expect, it } from 'vitest';
import type { ObservationEvent } from '../contract';
import { runSummaries, runTimeline } from '../timeline';

const event = (sequence: number, patch: Partial<ObservationEvent> = {}): ObservationEvent => ({
  schema_version: 1,
  event_id: `00000000-0000-4000-8000-${String(sequence).padStart(12, '0')}`,
  producer_id: '00000000-0000-4000-8000-000000000001',
  sequence,
  conversation_id: '00000000-0000-4000-8000-000000000002',
  conversation_revision: 1,
  run_id: 'run',
  stream_id: 'stream',
  observed_at: '2026-12-03T10:00:00Z',
  kind: 'node',
  phase: 'router',
  operation_id: null,
  parent_id: null,
  status: 'unknown',
  elapsed_ms: null,
  availability: 'observed',
  data: {},
  ...patch,
});

describe('honest chronological projection', () => {
  it('distinguishes 100 ms of elapsed invocation from 200 ms of parallel model work', () => {
    const result = runTimeline(
      [
        event(1, { kind: 'invocation', phase: 'started', status: 'running' }),
        event(2, { kind: 'llm', elapsed_ms: 100 }),
        event(3, { kind: 'llm', elapsed_ms: 100 }),
        event(4, { kind: 'invocation', phase: 'closed', elapsed_ms: 100 }),
      ],
      'run'
    );
    expect(result.segments[0].elapsedMs).toBe(100);
    expect(result.modelWorkMs).toBe(200);
  });
  it('never invents a whole interval from a late attachment or an incomplete call', () => {
    const result = runTimeline(
      [
        event(2, { kind: 'llm' }),
        event(3, { kind: 'invocation', phase: 'closed', elapsed_ms: 100 }),
      ],
      'run'
    );
    expect(result.segments[0].elapsedMs).toBeNull();
    expect(result.modelWorkMs).toBeNull();
    expect(result.unmeasuredCalls).toBe(1);
  });
  it('sums the measured model calls and counts an unmeasured one apart, never as zero', () => {
    const result = runTimeline(
      [
        event(1, { kind: 'llm', operation_id: 'measured', elapsed_ms: 100 }),
        event(2, { kind: 'llm', operation_id: 'accounted-only' }),
        event(3, { kind: 'llm', operation_id: 'second', elapsed_ms: 50 }),
      ],
      'run'
    );
    expect(result.modelWorkMs).toBe(150);
    expect(result.unmeasuredCalls).toBe(1);
  });
  it('summarises each execution for the selector, newest first', () => {
    const summaries = runSummaries([
      event(1, { run_id: 'older', kind: 'invocation', phase: 'started', status: 'running' }),
      event(2, {
        run_id: 'older',
        kind: 'llm',
        operation_id: 'call',
        data: { settled: false, cost_eur: '0.002' },
      }),
      event(3, { run_id: 'older', kind: 'invocation', phase: 'closed', status: 'completed' }),
      event(4, { run_id: 'newer', observed_at: '2026-12-03T10:05:00Z' }),
    ]);
    expect(summaries.map(run => run.runId)).toEqual(['newer', 'older']);
    expect(summaries[1]).toEqual({
      runId: 'older',
      startedAt: '2026-12-03T10:00:00Z',
      events: 3,
      costEur: 0.002,
      status: 'completed',
    });
    // No bill observed is no cost, never zero.
    expect(summaries[0].costEur).toBeNull();
  });
  it('keeps waiting, clean closure and cancelled resumption as distinct invocation facts', () => {
    const entries = [
      event(1, { kind: 'snapshot', phase: 'hitl_interrupt_metadata', status: 'waiting' }),
      event(2, { kind: 'invocation', phase: 'closed' }),
      event(3, { stream_id: 'resume', kind: 'invocation', phase: 'started' }),
      event(4, { stream_id: 'resume', kind: 'invocation', phase: 'closed', status: 'cancelled' }),
      event(5, { run_id: 'other' }),
      event(6, { kind: 'extraction', phase: 'memory_extraction' }),
    ];
    const result = runTimeline(entries, 'run');
    expect(result.segments.map(segment => segment.status)).toEqual(['waiting', 'cancelled']);
    expect(result.segments[0].events.map(row => row.sequence)).toEqual([1, 2, 6]);
    expect(result.segments[1].events.map(row => row.sequence)).toEqual([3, 4]);
  });
  it('does not merge attempts or replace an earlier failure with a later success', () => {
    const result = runTimeline(
      [
        event(1, { kind: 'tool', operation_id: 'a', status: 'error' }),
        event(2, { kind: 'tool', operation_id: 'b', status: 'success' }),
      ],
      'run'
    );
    expect(result.segments[0].events.map(row => row.operation_id)).toEqual(['a', 'b']);
    expect(result.segments[0].events.map(row => row.status)).toEqual(['error', 'success']);
  });
  it('settles matching starts, keeps unfinished work honest, and closes the invocation', () => {
    const result = runTimeline(
      [
        event(1, { kind: 'invocation', phase: 'started', status: 'running' }),
        event(2, { kind: 'tool', phase: 'alias', operation_id: 'a', status: 'running' }),
        event(3, { kind: 'tool', phase: 'alias', operation_id: 'b', status: 'running' }),
        event(4, { kind: 'tool', phase: 'alias', operation_id: 'a', status: 'error' }),
        event(5, { kind: 'summary', phase: 'done' }),
        event(6, { kind: 'invocation', phase: 'closed', data: { transport_status: 'completed' } }),
      ],
      'run'
    );
    expect(result.segments[0].status).toBe('completed');
    expect([...result.segments[0].outcomes.values()]).toEqual([
      'completed',
      'error',
      'incomplete',
      'error',
      'completed',
      'completed',
    ]);
    expect(result.events[1].status).toBe('running'); // Raw evidence is never rewritten.
  });
  it('distinguishes an explicitly unused source, an empty read, and a missing result', () => {
    const result = runTimeline(
      [
        event(1, { kind: 'snapshot', phase: 'source', data: { enabled: false } }),
        event(2, { kind: 'snapshot', phase: 'source', data: { availability: 'empty' } }),
        event(3, { kind: 'snapshot', phase: 'source', data: {} }),
        event(4, { kind: 'snapshot', phase: 'source', data: { availability: 'unavailable' } }),
      ],
      'run'
    );
    expect([...result.segments[0].outcomes.values()]).toEqual([
      'not_used',
      'empty',
      'unknown',
      'unavailable',
    ]);
  });
});

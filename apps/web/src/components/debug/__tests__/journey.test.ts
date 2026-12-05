import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { ObservationEventSchema, type ObservationEvent } from '../contract';
import { runTimeline } from '../timeline';
import { buildJourney, factSections } from '../journey';
import { archived } from '../archive';

const seed = ObservationEventSchema.parse(
  JSON.parse(readFileSync(resolve('../api/tests/fixtures/debug_observation.json'), 'utf8'))[0]
);
function fact(sequence: number, patch: Partial<ObservationEvent>): ObservationEvent {
  return {
    ...seed,
    event_id: `00000000-0000-4000-8000-${String(sequence).padStart(12, '0')}`,
    sequence,
    operation_id: null,
    ...patch,
  };
}

describe('human execution journey', () => {
  it('attributes parentless calls by exact graph task across repeated nodes and archives', () => {
    const task = (n: number) => `00000000-0000-c000-2000-${String(n).padStart(12, '0')}`;
    const node = (n: number, taskId: number, stream = seed.stream_id) =>
      fact(n, {
        kind: 'node',
        phase: 'same',
        stream_id: stream,
        operation_id: `node-${n}`,
        parent_id: null,
        data: { graph_task_id: task(taskId) },
      });
    const call = (n: number, taskId: number, provider: string) =>
      fact(n, {
        kind: 'llm',
        phase: 'same',
        operation_id: null,
        parent_id: null,
        data: {
          graph_task_id: task(taskId),
          provider,
          requested_model: 'alias',
          settled: false,
          tokens_in: n,
        },
      });
    const rows = [
      node(1, 1),
      node(2, 2),
      node(3, 3),
      node(4, 3),
      node(5, 1, 'another-stream'),
      call(6, 2, 'second'),
      call(7, 1, 'first'),
      call(8, 3, 'ambiguous'),
      call(9, 4, 'unseen'),
    ];
    for (const trace of [rows, rows.map(archived)]) {
      const { steps, billing } = buildJourney(runTimeline(trace, seed.run_id));
      const nodes = steps.filter(step => step.events[0].kind === 'node');
      expect(nodes.map(step => step.models.map(model => model.provider))).toEqual([
        ['first'],
        ['second'],
        [],
        [],
        [],
      ]);
      expect(nodes.map(step => step.metrics.inputTokens)).toEqual([7, 6, null, null, null]);
      expect(billing.inputTokens).toBe(30);
    }
  });
  it('keeps distinct model identities on their own node through a late start and reopening', () => {
    const root = fact(1, { kind: 'node', operation_id: 'n' });
    const tool = fact(2, { kind: 'tool', operation_id: 't', parent_id: 'n' });
    const model = (
      seq: number,
      id: string,
      parent: string | null,
      data: ObservationEvent['data']
    ) => fact(seq, { kind: 'llm', operation_id: id, parent_id: parent, data, status: 'unknown' });
    const alias = { provider: 'p1', requested_model: 'alias' };
    const rows = [
      root,
      tool,
      model(3, 'a', null, { settled: false, model_name: 'revision' }),
      model(4, 'a', 't', alias),
      model(5, 'b', 'n', { ...alias, model_name: 'revision' }),
      model(6, 'c', 'n', { provider: 'p2', requested_model: 'alias' }),
      model(7, 'orphan', 'missing', { provider: 'other', model_name: 'unrelated' }),
    ];
    for (const trace of [rows, rows.map(archived)]) {
      const result = buildJourney(runTimeline(trace, seed.run_id));
      expect(result.steps[0].models).toEqual([
        { provider: 'p1', requested: 'alias', reported: 'revision' },
        { provider: 'p2', requested: 'alias', reported: null },
      ]);
      expect(result.billing.calls).toBe(1);
    }
  });
  it('attributes captured child bills to their actual ancestors without adding them twice to totals', () => {
    const rows = [
      fact(1, { kind: 'node', operation_id: 'node', elapsed_ms: 300, data: {} }),
      fact(2, { kind: 'tool', operation_id: 'tool', parent_id: 'node', elapsed_ms: 200, data: {} }),
      fact(3, {
        kind: 'llm',
        operation_id: 'model',
        parent_id: 'tool',
        elapsed_ms: 100,
        data: { settled: false, tokens_in: 100, tokens_cache: 60, cost_eur: '0.002' },
      }),
      fact(4, {
        kind: 'llm',
        operation_id: 'other',
        parent_id: 'missing',
        elapsed_ms: 50,
        data: { settled: false, tokens_in: 20, cost_eur: '0.001' },
      }),
    ];
    const result = buildJourney(runTimeline(rows, seed.run_id));
    expect(result.steps[0].metrics).toMatchObject({
      durationMs: 300,
      inputTokens: 100,
      cacheReadTokens: 60,
      costEur: 0.002,
    });
    expect(result.steps[1].metrics.inputTokens).toBe(100);
    expect(result.steps[0].includesChildren).toBe(true);
    expect(result.billing.inputTokens).toBe(120);
    expect(result.billing.costEur).toBe(0.003);
  });
  it('keeps an ambiguously linked call on its own row and its bill in the run total', () => {
    const nodes = ['one', 'two'].map((id, i) => fact(i + 1, { kind: 'node', operation_id: id }));
    const common = { kind: 'llm' as const, operation_id: 'call' };
    const start = fact(3, {
      ...common,
      parent_id: 'one',
      status: 'running',
      data: { requested_model: 'alias', provider: 'p' },
    });
    const bill = fact(4, {
      ...common,
      parent_id: 'two',
      status: 'success',
      data: { settled: false, tokens_in: 4, model_name: 'alias' },
    });
    const journey = buildJourney(runTimeline([...nodes, start, bill], seed.run_id));
    expect(journey.steps.slice(0, 2).map(step => step.models)).toEqual([[], []]);
    expect(journey.steps[2].models).toEqual([
      { provider: 'p', requested: 'alias', reported: null },
    ]);
    expect(journey.billing.inputTokens).toBe(4);
  });
  it('joins real starts, outputs and accounting by operation across parallel calls', () => {
    const rows = [
      fact(1, {
        kind: 'llm',
        operation_id: 'a',
        status: 'running',
        data: { inputs: 'question A' },
      }),
      fact(2, {
        kind: 'llm',
        operation_id: 'b',
        status: 'running',
        data: { inputs: 'question B' },
      }),
      fact(3, {
        kind: 'llm',
        operation_id: 'b',
        status: 'success',
        elapsed_ms: 20,
        data: { outputs: 'answer B' },
      }),
      fact(4, {
        kind: 'llm',
        operation_id: 'a',
        status: 'success',
        elapsed_ms: 100,
        data: { outputs: 'answer A' },
      }),
      fact(5, {
        kind: 'llm',
        operation_id: 'a',
        status: 'success',
        elapsed_ms: 110,
        data: {
          settled: false,
          tokens_in: 100,
          tokens_out: 20,
          tokens_cache: 60,
          tokens_cache_write: 10,
          cost_eur: '0.002',
        },
      }),
      fact(6, { kind: 'node', data: { delivery_only: true, step_type: 'node' } }),
    ];
    const result = buildJourney(runTimeline(rows, seed.run_id));
    expect(result.steps).toHaveLength(2);
    expect(result.steps[0].events).toHaveLength(3);
    expect(result.steps[0].durationMs).toBe(100);
    expect(result.steps[0].metrics).toMatchObject({
      inputTokens: 100,
      outputTokens: 20,
      cacheReadTokens: 60,
      cacheWriteTokens: 10,
      costEur: 0.002,
    });
    expect(result.steps[0].sections.map(section => section.kind)).toEqual(['inputs', 'outputs']);
    expect(result.billing.calls).toBe(1);
    expect(result.billing.cacheReadTokens).toBe(60);
    expect(result.billing.cacheWriteTokens).toBe(10);
    expect(runTimeline(rows, seed.run_id).modelWorkMs).toBe(120);
  });
  it('retains hostile field names as ordinary data without changing any prototype', () => {
    const data: ObservationEvent['data'] = {
      ['__proto__']: { polluted: true },
      constructor: 'kept',
    };
    const section = factSections(data)[0];
    expect(Object.keys(section.facts)).toEqual(['__proto__', 'constructor']);
    expect(Object.getPrototypeOf(section.facts)).toBe(Object.prototype);
    expect(Object.hasOwn(Object.prototype, 'polluted')).toBe(false);
  });
  it('does not compare an invocation wall clock with individual operations or overflow totals', () => {
    const result = buildJourney(
      runTimeline(
        [
          fact(1, { kind: 'invocation', phase: 'closed', elapsed_ms: 10000 }),
          fact(2, {
            kind: 'llm',
            elapsed_ms: 100,
            data: { settled: false, tokens_in: Number.MAX_SAFE_INTEGER },
          }),
          fact(3, { kind: 'llm', data: { settled: false, tokens_in: 1 } }),
        ],
        seed.run_id
      )
    );
    expect(result.longestMs).toBe(100);
    expect(result.steps[0].durationShare).toBeNull();
    expect(result.billing.inputTokens).toBeNull();
  });
  it('counts observed bills once, never adds cache to input tokens, and names incomplete pricing', () => {
    const rows = [
      fact(1, {
        kind: 'llm',
        elapsed_ms: 100,
        data: {
          settled: false,
          cost_eur: '0.002',
          tokens_in: 100,
          tokens_out: 20,
          tokens_cache: 80,
        },
      }),
      fact(2, {
        kind: 'llm',
        elapsed_ms: 20,
        data: { settled: false, cost_eur: '0E-6', tokens_in: 40, tokens_out: 10 },
      }),
      fact(3, { kind: 'llm', elapsed_ms: null, data: { settled: false, cost_eur: 'unpriced' } }),
      fact(4, {
        kind: 'node',
        data: { cost_eur: '50', estimated_cost_usd: 100, delivery_interval_ms: 500 },
      }),
    ];
    const result = buildJourney(runTimeline(rows, seed.run_id));
    expect(result.billing).toEqual({
      costEur: 0.002,
      priced: 2,
      calls: 3,
      inputTokens: 140,
      outputTokens: 30,
      cacheReadTokens: 80,
      cacheWriteTokens: null,
      unbilled: 0,
    });
    expect(result.longestMs).toBe(100);
    expect(result.steps[3].durationMs).toBeNull();
    expect(result.steps[0].durationShare).toBe(1);
    expect(result.steps[1].durationShare).toBe(0.2);
  });
  it('keeps absent spend and duration absent, including an observation opened mid-run', () => {
    const result = buildJourney(runTimeline([fact(1, { data: {} })], seed.run_id));
    expect(result.billing.costEur).toBeNull();
    expect(result.billing.inputTokens).toBeNull();
    expect(result.longestMs).toBeNull();
    expect(result.steps[0].durationShare).toBeNull();
  });
  it('keeps every field when two facts of one operation each bring part of a container', () => {
    const [step] = buildJourney(
      runTimeline(
        [
          fact(1, {
            kind: 'tool',
            operation_id: 'tool-1',
            status: 'running',
            data: { inputs: { query: 'tomorrow' } },
          }),
          fact(2, {
            kind: 'tool',
            operation_id: 'tool-1',
            status: 'success',
            data: { outputs: { events: 3 }, inputs: { calendar: 'work' } },
          }),
          fact(3, {
            kind: 'tool',
            operation_id: 'tool-1',
            status: 'success',
            data: { outputs: { source: 'google' } },
          }),
        ],
        seed.run_id
      )
    ).steps;
    // One container per kind, merged field by field: no later fact erases an earlier one.
    expect(step.data.inputs).toEqual({ query: 'tomorrow', calendar: 'work' });
    expect(step.data.outputs).toEqual({ events: 3, source: 'google' });
  });

  it('combines only the adjacent completed node snapshot and its display metadata', () => {
    const result = buildJourney(
      runTimeline(
        [
          fact(1, {
            status: 'completed',
            data: { facts: { query_intelligence: { route_to: 'react' } } },
          }),
          fact(2, {
            status: 'completed',
            data: { step_type: 'node', i18n_key: 'router_decision' },
          }),
          fact(3, { kind: 'llm', phase: 'router', data: {} }),
          fact(4, { status: 'completed', data: { facts: {} } }),
        ],
        seed.run_id
      )
    );
    expect(result.steps).toHaveLength(3);
    expect(result.steps[0].events).toHaveLength(2);
    expect(result.steps[0].translationKey).toBe('execution.steps.router_decision');
    expect(result.steps[2].events).toHaveLength(1);
  });
  it('preserves structured inputs, choices and outputs as inert facts with an honest remainder', () => {
    const sections = factSections({
      parameters: { query: '<img src=x onerror=alert(1)>' },
      facts: { query_intelligence: { route_to: 'react' }, completed_steps: { a: true } },
      custom_fact: [1, null, false],
    });
    expect(sections.map(section => section.kind)).toEqual([
      'inputs',
      'choices',
      'outputs',
      'facts',
    ]);
    expect(sections[0].facts.parameters).toEqual({ query: '<img src=x onerror=alert(1)>' });
    expect(sections[3].facts.custom_fact).toEqual([1, null, false]);
  });
});

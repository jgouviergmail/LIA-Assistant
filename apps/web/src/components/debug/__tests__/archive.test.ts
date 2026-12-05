import { afterEach, describe, expect, it, vi } from 'vitest';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { ObservationEventSchema, type ObservationEvent } from '../contract';
import { acceptEvent, emptyObservation } from '../state';
import { readArchive, writeArchive } from '../archive';
import { runTimeline } from '../timeline';
import { buildJourney } from '../journey';

const first = ObservationEventSchema.parse(
  JSON.parse(readFileSync(resolve('../api/tests/fixtures/debug_observation.json'), 'utf8'))[0]
);
afterEach(() => {
  vi.restoreAllMocks();
  sessionStorage.clear();
});

describe('visible, scoped diagnostic archive', () => {
  it('reopens interrupted steps without asserting ongoing work, and preserves known source verdicts', () => {
    const start = { ...first, kind: 'invocation' as const, phase: 'started', operation_id: null };
    const sources: ObservationEvent['data'][] = [
      { enabled: false },
      { availability: 'empty' },
      { availability: 'unavailable' },
      {},
    ];
    const captured: ObservationEvent[] = [
      start,
      { ...first, event_id: '00000000-0000-4000-8000-000000000002', sequence: 2 },
      ...sources.map((data, i) => ({
        ...first,
        kind: 'snapshot' as const,
        status: 'unknown' as const,
        sequence: i + 3,
        operation_id: null,
        event_id: `00000000-0000-4000-8000-${String(i + 3).padStart(12, '0')}`,
        data,
      })),
    ];
    const state = captured.reduce(acceptEvent, emptyObservation(first));
    expect(writeArchive('owner', state)).toBe(true);
    const restored = readArchive('owner', first);
    const timeline = runTimeline(restored.events, first.run_id);
    expect(timeline.segments[0].status).toBe('incomplete');
    expect(buildJourney(timeline).steps.map(step => step.status)).toEqual([
      'incomplete',
      'incomplete',
      'not_used',
      'empty',
      'unavailable',
      'unknown',
    ]);
    const finished = acceptEvent(restored, {
      ...first,
      sequence: 7,
      event_id: '00000000-0000-4000-8000-000000000007',
      status: 'success',
    });
    expect(
      runTimeline(finished.events, first.run_id).segments[0].outcomes.get(captured[1].event_id)
    ).toBe('success');
  });
  it('round trips the actual accounting cache fields and decimal text without repricing', () => {
    const data = {
      settled: false,
      billing_record: true,
      delivery_only: true,
      tokens_in: 1000,
      tokens_out: 20,
      tokens_cache: 200,
      tokens_cache_write: 300,
      tokens_cache_write_extended: 100,
      cost_eur: '0E-6',
      requested_model: 'configured-alias',
      model_name: 'reported-model',
      failure_kind: 'provider_error',
    };
    const state = acceptEvent(emptyObservation(first), { ...first, data });
    expect(writeArchive('owner', state)).toBe(true);
    expect(readArchive('owner', first).events[0].data).toEqual({ ...data, archived: true });
  });

  it.each(['', ' ', '0x10', '-1', 'Infinity', '1e9999', 'PRIVATE'])(
    'drops invalid amount %j',
    cost_eur => {
      const state = acceptEvent(emptyObservation(first), { ...first, data: { cost_eur } });
      expect(writeArchive('owner', state)).toBe(true);
      expect(readArchive('owner', first).events[0].data).toEqual({ archived: true });
    }
  );

  it('keeps bounded facts but never prompts, scripts, payloads or credentials', () => {
    const state = acceptEvent(emptyObservation(first), {
      ...first,
      data: {
        input_tokens: 7,
        prompt: 'PRIVATE',
        code: 'PRIVATE',
        api_key: 'PRIVATE',
        result: { private: 'PRIVATE' },
      },
    });
    expect(writeArchive('owner', state)).toBe(true);
    const raw = sessionStorage.getItem(sessionStorage.key(0)!);
    expect(raw).not.toContain('PRIVATE');
    const restored = readArchive('owner', first);
    expect(restored.events[0].data.input_tokens).toBe(7);
    expect(restored.events[0].availability).toBe('partial');
    expect(readArchive('another', first).events).toEqual([]);
    expect(readArchive('owner', { ...first, conversation_revision: 2 }).events).toEqual([]);
  });
  it('retains the newest runs in arrival order', () => {
    let state = emptyObservation(first);
    for (let i = 1; i <= 25; i++)
      state = acceptEvent(state, {
        ...first,
        sequence: i,
        event_id: `00000000-0000-4000-8000-${String(i).padStart(12, '0')}`,
        run_id: `run-${i}`,
      });
    writeArchive('owner', { ...state, dropped: 2 });
    const reopened = readArchive('owner', first);
    expect(reopened.dropped).toBe(2);
    expect(reopened.evicted).toBe(5);
    expect(reopened.events.map(event => event.run_id)).toEqual(
      Array.from({ length: 20 }, (_, i) => `run-${i + 6}`)
    );
  });
  it('contains corrupted storage and denied quota without affecting the chat', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockReturnValue('{broken');
    expect(readArchive('owner', first).events).toEqual([]);
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('Full', 'QuotaExceededError');
    });
    expect(writeArchive('owner', emptyObservation(first))).toBe(false);
  });
});

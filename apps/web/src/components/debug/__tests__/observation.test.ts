import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { ObservationEventSchema } from '../contract';
import { acceptEvent, emptyObservation, OBSERVATION_MAX_BYTES } from '../state';

const corpus: unknown[] = JSON.parse(
  readFileSync(resolve('../api/tests/fixtures/debug_observation.json'), 'utf8')
);
const events = () => corpus.map(value => ObservationEventSchema.parse(value));

describe('shared observation contract', () => {
  it('round trips the same corpus as Pydantic, including decimal strings and unknowns', () => {
    expect(events()).toEqual(corpus);
  });
  it.each([
    ['schema_version', 2],
    ['conversation_revision', -1],
    ['sequence', 0],
    ['conversation_id', 'wrong'],
    ['observed_at', '2026-12-03T10:00:00'],
    ['kind', 'invented'],
    ['elapsed_ms', -1],
    ['sequence', true],
  ])('refuses malformed %s', (field, value) => {
    expect(ObservationEventSchema.safeParse({ ...events()[0], [field]: value }).success).toBe(
      false
    );
  });
});

describe('observation reconciliation', () => {
  it('bounds producer identities and never repeats an oversized event', () => {
    const [first] = events();
    const large = { ...first, data: { text: 'x'.repeat(OBSERVATION_MAX_BYTES) } };
    const dropped = acceptEvent(emptyObservation(first), large);
    expect(dropped.events).toHaveLength(0);
    expect(dropped.dropped).toBe(1);
    expect(acceptEvent(dropped, large)).toBe(dropped);
    const full = Array.from({ length: 65 }, (_, i) => ({
      ...first,
      producer_id: `00000000-0000-4000-8000-${String(i).padStart(12, '0')}`,
      event_id: `00000000-0000-4000-8000-${String(i).padStart(12, '0')}`,
    })).reduce(acceptEvent, emptyObservation(first));
    expect(Object.keys(full.watermarks)).toHaveLength(64);
    expect(full.events).toHaveLength(65);
  });
  it('updates the named run and invocation, even after a newer run starts', () => {
    const [first, second, late] = events();
    const state = [first, second, late].reduce(acceptEvent, emptyObservation(first));
    expect(state.events.map(event => event.event_id)).toEqual([
      first.event_id,
      second.event_id,
      late.event_id,
    ]);
    expect(state.events.filter(event => event.run_id === first.run_id)).toHaveLength(2);
    expect(acceptEvent(state, first)).toBe(state);
  });
  it('refuses another discussion or revision and never mutates its inputs', () => {
    const [first] = events();
    const state = Object.freeze(emptyObservation(first));
    expect(
      acceptEvent(state, { ...first, conversation_revision: first.conversation_revision + 1 })
    ).toBe(state);
    expect(
      acceptEvent(state, { ...first, conversation_id: '00000000-0000-4000-8000-000000000099' })
    ).toBe(state);
    expect(state.events).toEqual([]);
  });
  it('retains the newest events within both byte and count bounds and states its cut', () => {
    const [first] = events();
    const state = Array.from({ length: 1200 }, (_, i) => ({
      ...first,
      event_id: `00000000-0000-4000-8000-${String(i).padStart(12, '0')}`,
      sequence: i + 1,
      // Forty kilobytes each: 1 200 of them exceed the in-memory byte bound.
      data: { description: 'é'.repeat(20_000) },
    })).reduce(acceptEvent, emptyObservation(first));
    expect(state.events.length).toBeLessThanOrEqual(1000);
    expect(state.bytes).toBeLessThanOrEqual(OBSERVATION_MAX_BYTES);
    expect(state.bytes).toBeGreaterThan(OBSERVATION_MAX_BYTES - 64 * 1024);
    expect(state.evicted + state.events.length).toBe(1200);
    expect(state.dropped).toBe(0);
    expect(state.events.at(-1)?.sequence).toBe(1200);
    expect(acceptEvent(state, first)).toBe(state);
  });
  it('bounds distinct runs and refuses replay from an evicted run', () => {
    const [first] = events();
    const state = Array.from({ length: 25 }, (_, i) => ({
      ...first,
      event_id: `00000000-0000-4000-8000-${String(i).padStart(12, '0')}`,
      run_id: `run-${i}`,
      sequence: i + 1,
    })).reduce(acceptEvent, emptyObservation(first));
    expect(new Set(state.events.map(event => event.run_id)).size).toBe(20);
    expect(state.evicted).toBe(5);
    expect(state.dropped).toBe(0);
    expect(acceptEvent(state, first)).toBe(state);
  });

  it('follows all 72 turns, rejects retired replay and accepts fresh work from the first producer', () => {
    const [first] = events();
    const turns = Array.from({ length: 72 }, (_, i) => {
      const id = `00000000-0000-4000-8000-${String(i).padStart(12, '0')}`;
      return {
        ...first,
        producer_id: id,
        event_id: id,
        run_id: `turn-${i + 1}`,
        observed_at: new Date(Date.UTC(2026, 11, 4, 12, 0, i)).toISOString(),
        sequence: 1,
      };
    });
    const state = turns.reduce(acceptEvent, emptyObservation(first));
    expect(state.events.at(-1)?.run_id).toBe('turn-72');
    expect(state.events).toHaveLength(20);
    expect(Object.keys(state.watermarks)).toHaveLength(64);
    expect(acceptEvent(state, turns[0]).events).toEqual(state.events);
    const late = {
      ...turns[0],
      event_id: first.event_id,
      sequence: 2,
      observed_at: '2026-12-04T12:02:00Z',
    };
    expect(acceptEvent(state, late).events.at(-1)).toEqual(late);
  });
});

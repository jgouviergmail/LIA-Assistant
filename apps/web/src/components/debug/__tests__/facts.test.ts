import { describe, expect, it } from 'vitest';
import {
  captureNotes,
  humanizeKey,
  isIdentifier,
  isInstant,
  markerOf,
  messagesOf,
  numberFormatOf,
} from '../facts';
import { formatCost, formatCount, formatDuration, formatShare, formatUsd } from '../format';

describe('the server markers read as one vocabulary', () => {
  it('reads each loss and each summary the copy wrote, and nothing else', () => {
    expect(markerOf({ __cut__: { head: 'Bon', tail: 'jour', omitted: 12 } })).toEqual({
      kind: 'cut',
      head: 'Bon',
      tail: 'jour',
      omitted: 12,
    });
    expect(markerOf({ __omitted__: 4 })).toEqual({ kind: 'omitted', count: 4 });
    expect(markerOf({ __redacted__: 'script' })).toEqual({ kind: 'redacted', reason: 'script' });
    expect(markerOf({ __opaque__: 'cycle' })).toEqual({ kind: 'opaque', reason: 'cycle' });
    expect(markerOf({ __summary__: { kind: 'items', count: 9 } })).toEqual({
      kind: 'summary',
      of: 'items',
      count: 9,
      type: null,
    });
    // An ordinary record, or a malformed marker, is no marker.
    expect(markerOf({ __cut__: { head: 'x' } })).toBeNull();
    expect(markerOf({ __omitted__: -1 })).toBeNull();
    expect(markerOf({ __omitted__: 4, other: 1 })).toBeNull();
    expect(markerOf({ title: 'Consultation' })).toBeNull();
    expect(markerOf('text')).toBeNull();
    expect(markerOf(null)).toBeNull();
  });

  it('counts every loss of a step for one notice, including a mapping’s left-out fields', () => {
    expect(
      captureNotes([
        {
          inputs: [
            { role: 'system', content: { __cut__: { head: 'a', tail: 'b', omitted: 300 } } },
            { __omitted__: 2 },
          ],
        },
        { outputs: { token: { __redacted__: 'credential' }, client: { __opaque__: 'Client' } } },
        { facts: { first: 1, __omitted__: 5 } },
        { summary: { __summary__: { kind: 'object', type: 'QueryIntelligence' } } },
      ])
    ).toEqual({ cutTexts: 1, cutCharacters: 300, omitted: 7, redacted: 1, opaque: 1 });
  });
});

describe('a model conversation is recognised whatever its batch shape', () => {
  it('flattens one batch per list and keeps the left-out count apart', () => {
    const question = { role: 'human', content: 'Quand ?' };
    expect(messagesOf([[{ role: 'system', content: 'S' }, question, { __omitted__: 3 }]])).toEqual({
      messages: [{ role: 'system', content: 'S' }, question],
      omitted: 3,
    });
    expect(messagesOf([question])).toEqual({ messages: [question], omitted: 0 });
  });

  it('refuses anything that is not a list of messages', () => {
    expect(messagesOf([])).toBeNull();
    expect(messagesOf([{ role: 'human' }])).toBeNull();
    expect(messagesOf([{ title: 'x' }])).toBeNull();
    expect(messagesOf('text')).toBeNull();
    expect(messagesOf([{ __omitted__: 2 }])).toBeNull();
  });
});

describe('a field reads by its name and its value', () => {
  it('chooses the unit from the field name', () => {
    expect(numberFormatOf('latency_ms')).toBe('duration_ms');
    expect(numberFormatOf('compute_seconds')).toBe('duration_s');
    expect(numberFormatOf('cost_eur')).toBe('cost_eur');
    expect(numberFormatOf('billed_cost_eur')).toBe('cost_eur');
    expect(numberFormatOf('estimated_cost_usd')).toBe('cost_usd');
    expect(numberFormatOf('tokens_in')).toBeNull();
  });

  it('recognises an aware instant and a technical token, never prose', () => {
    expect(isInstant('2026-12-04T21:00:00+00:00')).toBe(true);
    expect(isInstant('2026-12-04T21:00:00.123Z')).toBe(true);
    expect(isInstant('2026-12-04')).toBe(false);
    expect(isInstant('2026-13-45T99:00:00Z')).toBe(false);
    expect(isIdentifier('search_events_tool')).toBe(true);
    expect(isIdentifier('00000000-0000-4000-8000-000000000001')).toBe(true);
    expect(isIdentifier('gpt-x.1')).toBe(true);
    expect(isIdentifier('Bonjour')).toBe(false);
    expect(isIdentifier('Quels sont mes rendez-vous ?')).toBe(false);
  });

  it('makes an unknown field name readable in sentence case', () => {
    expect(humanizeKey('tool_selection_result')).toBe('Tool selection result');
    expect(humanizeKey('__private__')).toBe('Private');
    expect(humanizeKey('x')).toBe('X');
  });
});

describe('figures are written in the app’s language', () => {
  it.each([
    ['en', 4.2, '4.2 ms'],
    ['en', 380.4, '380 ms'],
    ['en', 1250, '1.25 s'],
    ['en', 125_000, '2 min 05 s'],
    // Seconds round into the next minute, never « 1 min 60 s ».
    ['en', 119_600, '2 min 00 s'],
    ['fr', 1250, '1,25 s'],
    ['fr', 4.2, '4,2 ms'],
  ])('a duration in %s', (lng, value, text) => {
    expect(formatDuration(value, lng)).toBe(text);
  });

  it('keeps a sub-micro charge distinct from zero and groups counts', () => {
    expect(formatCost(0.002, 'fr')).toBe('0,002000 €');
    expect(formatCost(0.00000000001, 'en')).not.toBe(formatCost(0, 'en'));
    expect(formatCount(95007, 'fr')).toBe('95 007');
    expect(formatShare(0.9347, 'fr')).toBe('93,47 %');
  });

  it('writes a dollar estimate as the reader writes that currency', () => {
    expect(formatUsd(0.05, 'en')).toBe('$0.05');
    expect(formatUsd(0.05, 'fr')).toBe('0,05 $US');
    expect(formatUsd(0.000123, 'en')).toBe('$0.000123');
  });
});

/**
 * Reading what the diagnostic copy wrote: its loss markers, its model messages and how
 * a field's value reads. Pure functions: the server says every loss where it happened
 * (``core/debug_projection.py``), and this module is the one place the panel reads them.
 */
import type { ObservationEvent } from './contract';

export type FactValue = ObservationEvent['data'][string];
export type FactRecord = Record<string, FactValue>;

/** The server's markers, word for word (``core/debug_projection.py``). */
export const CUT = '__cut__';
export const OMITTED = '__omitted__';
export const REDACTED = '__redacted__';
export const OPAQUE = '__opaque__';
export const SUMMARY = '__summary__';

export type Marker =
  | { kind: 'cut'; head: string; tail: string; omitted: number }
  | { kind: 'omitted'; count: number }
  | { kind: 'redacted'; reason: string }
  | { kind: 'opaque'; reason: string }
  | {
      kind: 'summary';
      of: 'text' | 'items' | 'object';
      count: number | null;
      type: string | null;
    };

export function isFactRecord(value: FactValue | undefined): value is FactRecord {
  return (
    value !== undefined && value !== null && typeof value === 'object' && !Array.isArray(value)
  );
}

function count(value: FactValue | undefined): number | null {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 ? value : null;
}

function cutOf(inner: FactValue): Marker | null {
  if (!isFactRecord(inner)) return null;
  const { head, tail, omitted } = inner;
  const missing = count(omitted);
  return typeof head === 'string' && typeof tail === 'string' && missing !== null
    ? { kind: 'cut', head, tail, omitted: missing }
    : null;
}

function summaryOf(inner: FactValue): Marker | null {
  if (!isFactRecord(inner)) return null;
  const of = inner.kind;
  if (of !== 'text' && of !== 'items' && of !== 'object') return null;
  return {
    kind: 'summary',
    of,
    count: count(inner.count),
    type: typeof inner.type === 'string' ? inner.type : null,
  };
}

/** The marker a value IS (a one-key object with a reserved key), or null. */
export function markerOf(value: FactValue | undefined): Marker | null {
  if (!isFactRecord(value)) return null;
  const keys = Object.keys(value);
  if (keys.length !== 1) return null;
  const inner = value[keys[0]];
  switch (keys[0]) {
    case CUT:
      return cutOf(inner);
    case OMITTED: {
      const left = count(inner);
      return left === null ? null : { kind: 'omitted', count: left };
    }
    case REDACTED:
      return typeof inner === 'string' ? { kind: 'redacted', reason: inner } : null;
    case OPAQUE:
      return typeof inner === 'string' ? { kind: 'opaque', reason: inner } : null;
    case SUMMARY:
      return summaryOf(inner);
    default:
      return null;
  }
}

export type MessageFact = FactRecord & { role: string };

/** A model message as the server adapted it: a role and its content (``debug_values.py``). */
export function isMessage(value: FactValue | undefined): value is MessageFact {
  return isFactRecord(value) && typeof value.role === 'string' && 'content' in value;
}

/**
 * A model conversation: a list of messages (a model's input arrives as one list per
 * batch), with the count the copy left out. Null when the list is anything else.
 */
export function messagesOf(
  value: FactValue | undefined
): { messages: MessageFact[]; omitted: number } | null {
  if (!Array.isArray(value) || value.length === 0) return null;
  const rows = value.every(Array.isArray) ? value.flat(1) : value;
  const messages: MessageFact[] = [];
  let omitted = 0;
  for (const item of rows) {
    const marker = markerOf(item);
    if (marker?.kind === 'omitted') omitted += marker.count;
    else if (isMessage(item)) messages.push(item);
    else return null;
  }
  return messages.length ? { messages, omitted } : null;
}

export interface CaptureNotes {
  cutTexts: number;
  cutCharacters: number;
  omitted: number;
  redacted: number;
  opaque: number;
}

function tally(marker: Marker, notes: CaptureNotes): void {
  if (marker.kind === 'cut') {
    notes.cutTexts += 1;
    notes.cutCharacters += marker.omitted;
  } else if (marker.kind === 'omitted') notes.omitted += marker.count;
  else if (marker.kind === 'redacted') notes.redacted += 1;
  else if (marker.kind === 'opaque') notes.opaque += 1;
}

function addNotes(value: FactValue, notes: CaptureNotes, depth: number): void {
  if (depth > 64 || value === null || typeof value !== 'object') return;
  const marker = markerOf(value);
  if (marker) {
    tally(marker, notes);
    return;
  }
  if (Array.isArray(value)) {
    for (const item of value) addNotes(item, notes, depth + 1);
    return;
  }
  for (const [key, item] of Object.entries(value)) {
    if (key === OMITTED && typeof item === 'number') notes.omitted += item;
    else addNotes(item, notes, depth + 1);
  }
}

/** What the copy of a step left out, counted from its markers, for one honest notice. */
export function captureNotes(values: readonly FactValue[]): CaptureNotes {
  const notes: CaptureNotes = { cutTexts: 0, cutCharacters: 0, omitted: 0, redacted: 0, opaque: 0 };
  for (const value of values) addNotes(value, notes, 0);
  return notes;
}

export type NumberFormat = 'duration_ms' | 'duration_s' | 'cost_eur' | 'cost_usd';

/** How a numeric field reads, from its name: a duration, a euro or dollar amount, or a count. */
export function numberFormatOf(key: string): NumberFormat | null {
  if (key.endsWith('_ms')) return 'duration_ms';
  if (key.endsWith('_seconds')) return 'duration_s';
  if (key === 'cost_eur' || key.endsWith('_cost_eur')) return 'cost_eur';
  if (key.endsWith('_usd')) return 'cost_usd';
  return null;
}

const INSTANT = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})$/;
const IDENTIFIER = /^[\w.:/@+-]{1,96}$/;

/** An aware instant written by the server (ISO 8601 with its offset). */
export function isInstant(value: string): boolean {
  return INSTANT.test(value) && !Number.isNaN(Date.parse(value));
}

/** A technical token (a node, a tool, a model, an id): read in a monospaced face. */
export function isIdentifier(value: string): boolean {
  return IDENTIFIER.test(value) && /[_.:/@-]|\d/.test(value);
}

/**
 * A step's title when its phase has no translation: « search_events_tool » → « Search
 * events tool ». The card shows the phase itself beside it; a FIELD nobody labelled keeps
 * its key instead (``FieldName``), since it has no such companion.
 */
export function humanizeKey(key: string): string {
  const words = key
    .replace(/^_+|_+$/g, '')
    .replaceAll('_', ' ')
    .trim();
  return words ? words[0].toUpperCase() + words.slice(1) : key;
}

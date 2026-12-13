/**
 * The one way a page reads what its server answered.
 *
 * A request can succeed and its answer still be unreadable here: a closed list
 * the server grew, a field it added to a strict shape, a page older than the
 * server it talks to. The server then holds a 2xx and nothing else, so the
 * refusal is said twice, where it happens: to the caller, as a typed failure
 * (never a half-read value), and to the server, through the telemetry door.
 *
 * One refusal is not the server's to hear: a page that runs another build than
 * its server serves refuses what a reload reads. The freshness door tells them
 * apart, and such a page tells the person instead (`PageFreshnessWatch`).
 */
import type { z } from '@/lib/zod';
import { checkPageFreshness, remindStalePage } from '@/lib/page-freshness';
import { trackAnswerRefusal, type AnswerMethod } from '@/lib/product-telemetry';

/** The request an answer belongs to, as the API client names it. */
export interface AnswerOrigin {
  method: AnswerMethod;
  endpoint: string;
  /**
   * The reader of a nested part, when several readers share one answer (a card's
   * metadata in a message, one value of a command's outcome): a token the page declares.
   */
  part?: string;
}

/** What one read gave: the answer as its schema shaped it, or the validator's first code. */
export type AnswerRead<T> = { read: true; data: T } | { read: false; code: string };

/** A request succeeded and this page could not read its answer. */
export class AnswerRefused extends Error {
  override readonly name = 'AnswerRefused';

  constructor(
    readonly method: AnswerMethod,
    readonly endpoint: string,
    /** The validator's code for the first issue: a fact about the schema, never a value. */
    readonly code: string
  ) {
    super(`The answer to ${method} ${endpoint.split('?')[0]} was refused (${code})`);
  }
}

/**
 * How old a verdict « same build » a refusal accepts: one a minute old may
 * predate the very deployment that explains the refusal.
 */
const REFUSAL_VERDICT_MAX_AGE_MS = 5_000;

/**
 * The requests a stale page already reminded the person about. A read polled every few
 * seconds would otherwise bring back, at each refusal, a notice the person closed.
 */
const remindedFor = new Set<string>();

/**
 * Say a refusal to the server, or to the person when the page is stale and explains it.
 *
 * Exported for a reader that parses while a component draws and says the refusal
 * after (`useAnswerPart`); every other reader goes through `readAnswer`/`tryReadAnswer`.
 *
 * @param origin - The request the refused answer belongs to.
 * @param code - The validator's code for the first issue.
 */
export function reportRefusedAnswer(origin: AnswerOrigin, code: string): void {
  void checkPageFreshness(REFUSAL_VERDICT_MAX_AGE_MS).then(stale => {
    if (!stale) {
      const reader = origin.part === undefined ? [] : [origin.part];
      trackAnswerRefusal(origin.method, origin.endpoint, code, ...reader);
      return;
    }
    // A read polled with a moving query (`?after=`) is still the same screen.
    const request = `${origin.method} ${origin.endpoint.split('?')[0]}`;
    if (remindedFor.has(request)) return;
    remindedFor.add(request);
    remindStalePage();
  });
}

/**
 * Read an answer through its schema.
 *
 * @param schema - What the page accepts.
 * @param value - What the server sent.
 * @param origin - The request it answers.
 * @returns The answer as the schema shaped it.
 * @throws AnswerRefused when the schema does not accept it. The refusal is also
 *   reported to the server, once the page is known not to be a stale one.
 */
export function readAnswer<T>(schema: z.ZodType<T>, value: unknown, origin: AnswerOrigin): T {
  const read = peekAnswer(schema, value);
  if (read.read) return read.data;
  reportRefusedAnswer(origin, read.code);
  throw new AnswerRefused(origin.method, origin.endpoint, read.code);
}

/**
 * Read an answer a caller can do without: the refusal is said like any other, and the
 * caller gets null instead of an exception.
 *
 * @param schema - What the page accepts.
 * @param value - What the server sent.
 * @param origin - The request it answers, and the part read when it is nested.
 * @returns The answer as the schema shaped it, or null when the schema refuses it.
 */
export function tryReadAnswer<T>(
  schema: z.ZodType<T>,
  value: unknown,
  origin: AnswerOrigin
): T | null {
  const read = peekAnswer(schema, value);
  if (read.read) return read.data;
  reportRefusedAnswer(origin, read.code);
  return null;
}

/**
 * Read a part an answer may not carry (a card's metadata, a frame's optional field):
 * absent is nothing and says nothing; present and refused is said like any refusal.
 *
 * @param schema - What the page accepts.
 * @param value - The part as the answer carries it, `undefined` or `null` when absent.
 * @param origin - The request the answer belongs to, and the part's reader.
 * @returns The part as the schema shaped it, or null when absent or refused.
 */
export function tryReadPart<T>(
  schema: z.ZodType<T>,
  value: unknown,
  origin: AnswerOrigin
): T | null {
  return value === undefined || value === null ? null : tryReadAnswer(schema, value, origin);
}

/**
 * A part an answer carries as JSON text (an attribute of a card's HTML), handed to the door.
 *
 * Absent text is absent. Text past the reader's bound, or that is no JSON, is handed on as
 * it is: the schema refuses it and the refusal is said, never dropped here.
 *
 * @param text - The attribute's value.
 * @param maxChars - The longest text the reader accepts.
 * @returns The parsed value, the text itself when it cannot be read, or undefined.
 */
export function jsonText(text: unknown, maxChars: number): unknown {
  if (typeof text !== 'string') return undefined;
  if (text.length > maxChars) return text;
  try {
    return JSON.parse(text) as unknown;
  } catch {
    return text;
  }
}

/** The items of a list read one by one, and the code of the first one refused. */
export interface ItemsRead<T> {
  items: T[];
  refused: string | null;
}

/**
 * Read a list item by item and say nothing (`useAnswerItems` says it): an item the schema
 * refuses is left out and its code kept, the others read; a value that is no list is refused.
 *
 * @param item - What the page accepts of one item.
 * @param value - The list as the answer carries it; absent is an empty list, no refusal.
 * @returns The items read, in order, and the first refusal's code, if any.
 */
export function peekItems<T>(item: z.ZodType<T>, value: unknown): ItemsRead<T> {
  if (value === undefined || value === null) return { items: [], refused: null };
  if (!Array.isArray(value)) return { items: [], refused: 'invalid_type' };
  const items: T[] = [];
  let refused: string | null = null;
  for (const entry of value) {
    const read = peekAnswer(item, entry);
    if (read.read) items.push(read.data);
    else refused ??= read.code;
  }
  return { items, refused };
}

/**
 * Read an answer through its schema and say nothing: for a reader that reports the
 * refusal itself, out of the render that parsed it (`useAnswerPart`).
 *
 * @param schema - What the page accepts.
 * @param value - What the server sent.
 * @returns The answer as the schema shaped it, or the validator's code for its first issue.
 */
export function peekAnswer<T>(schema: z.ZodType<T>, value: unknown): AnswerRead<T> {
  const parsed = schema.safeParse(value);
  return parsed.success
    ? { read: true, data: parsed.data }
    : { read: false, code: parsed.error.issues[0]?.code ?? 'custom' };
}

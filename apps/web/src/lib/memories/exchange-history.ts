import apiClient from '@/lib/api-client';
import { readAnswer } from '@/lib/server-answer';
import { z } from '@/lib/zod';

/**
 * The exchange history as the memory screen reads it (`/exchange-history/settings`,
 * ADR-416).
 *
 * The weak memory: what was said in the person's discussions, by them and by LIA,
 * kept beyond a reset or a deletion and erased by its age alone. The API owns every
 * figure read here — the switch, the count of days and its bounds, the exact number
 * of exchanges kept.
 */
export const exchangeHistorySchema = z.object({
  /** Whether what is said in the person's discussions is kept. */
  enabled: z.boolean(),
  /** Days the history keeps what was said, counted from when it was said. */
  retention_days: z.number().int(),
  retention_days_min: z.number().int(),
  retention_days_max: z.number().int(),
  /** The length the list's search is held to: fewer characters list everything. */
  search_min_chars: z.number().int(),
  search_max_chars: z.number().int(),
  /** The exact number of exchanges the history holds. */
  total: z.number().int(),
});

export type ExchangeHistory = z.infer<typeof exchangeHistorySchema>;

/** What the person may change: the switch, the count of days, or both. */
export interface ExchangeHistoryChange {
  enabled?: boolean;
  retention_days?: number;
}

/**
 * One exchange as the memory screen lists it (`GET /exchange-history`): who said it,
 * when, and the words — the whole of them, or a piece when they are long. The cut is
 * the API's to say, on each side; the whole is read by `GET /exchange-history/{id}`.
 */
export const exchangeItemSchema = z.object({
  id: z.string(),
  /** Who said it: the person, or LIA. */
  author: z.enum(['person', 'lia']),
  written_at: z.string(),
  words: z.string(),
  cut_before: z.boolean(),
  cut_after: z.boolean(),
  /** A routine's instruction replayed by the scheduler, not words typed then. */
  automated: z.boolean(),
});

export type ExchangeItem = z.infer<typeof exchangeItemSchema>;

/** A page of the list, newest first, and where the next one resumes. */
export const exchangeListSchema = z.object({
  items: z.array(exchangeItemSchema),
  has_more: z.boolean(),
  next_cursor: z.string().nullable(),
});

export type ExchangeList = z.infer<typeof exchangeListSchema>;

/** Whether the list carries only a piece of an exchange's words. */
export function isCut(exchange: ExchangeItem): boolean {
  return exchange.cut_before || exchange.cut_after;
}

/** The route of the history, and the one an exchange is read whole by (named by its shape). */
const HISTORY = '/exchange-history';
const ONE = `${HISTORY}/{exchange_id}`;

/**
 * One exchange of the person's history with all its words, for a text a list cut — the
 * history's own list and the search over every memory alike.
 *
 * @param id - The exchange.
 * @returns Every word of it.
 */
export async function readWholeExchange(id: string): Promise<ExchangeItem> {
  return readAnswer(exchangeItemSchema, await apiClient.get<unknown>(`${HISTORY}/${id}`), {
    method: 'GET',
    endpoint: ONE,
  });
}

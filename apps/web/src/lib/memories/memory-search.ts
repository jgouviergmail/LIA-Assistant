/**
 * The search over every memory, as the memory screen reads it (owner request 2026-12-12).
 *
 * One search answers, for each part — the rules and directives, the facts that last, the
 * facts that pass, what was said, LIA's journal — a page of its matches, the newest first,
 * beside the EXACT count of them all (ADR-185); a part is paged further on its own route.
 * The words are read by the server as every search over the person's records reads them
 * (every word, in any order, case- and accent-insensitive, wildcards literal), and marked
 * on screen the same way, each word where it stands.
 */
import { MEMORY_CATEGORIES } from '@/hooks/useMemories';
import { exchangeItemSchema } from '@/lib/memories/exchange-history';
import { z } from '@/lib/zod';

/** A date the server may leave null, read as the absent key the rows already expect. */
const optionalInstant = z
  .string()
  .nullish()
  .transform(value => value ?? undefined)
  .optional();

/** One memory as the search finds it: the row the memory screen lists. */
export const searchedMemorySchema = z.object({
  id: z.string(),
  content: z.string(),
  category: z.enum(MEMORY_CATEGORIES),
  emotional_weight: z.number(),
  trigger_topic: z.string(),
  usage_nuance: z.string(),
  importance: z.number(),
  created_at: optionalInstant,
  updated_at: optionalInstant,
  pinned: z.boolean().optional(),
  usage_count: z.number().int().optional(),
  last_accessed_at: optionalInstant,
  fades_at: z.string().nullish(),
});

/** One entry of LIA's journal as the search finds it: what its row shows. */
export const searchedJournalEntrySchema = z.object({
  id: z.string(),
  title: z.string(),
  content: z.string(),
  theme: z.string(),
  mood: z.string(),
  level: z.string(),
  status: z.string(),
  created_at: z.string(),
});

export type SearchedJournalEntry = z.infer<typeof searchedJournalEntrySchema>;

/** A part found: a page of its matches and the exact count of them all. */
function found<T extends z.ZodTypeAny>(item: T) {
  return z.object({ items: z.array(item), total: z.number().int().nonnegative() });
}

export const foundMemoriesSchema = found(searchedMemorySchema);
export const foundExchangesSchema = found(exchangeItemSchema);
export const foundJournalSchema = found(searchedJournalEntrySchema);

export const memorySearchSchema = z.object({
  query: z.string(),
  directives: foundMemoriesSchema,
  lasting: foundMemoriesSchema,
  passing: foundMemoriesSchema,
  exchanges: foundExchangesSchema,
  journal: foundJournalSchema,
});

export type MemorySearch = z.infer<typeof memorySearchSchema>;

/** The parts of the search, in the screen's order: the strongest memory first. */
export const SEARCH_PARTS = ['directives', 'lasting', 'passing', 'exchanges', 'journal'] as const;

export type SearchPart = (typeof SEARCH_PARTS)[number];

import type { Language } from '@/i18n/settings';
import { formatDate } from '@/lib/format';
import { z } from '@/lib/zod';

/**
 * The lifetimes of the memory screen (`/memories/settings`, `/memories/forgotten`).
 *
 * A memory has two lifetimes: pinned it lasts, unpinned it is a passing fact that
 * fades once nothing recalled it for the person's own count of days. The API owns
 * every figure read here — the count and its bounds, how the directives are read,
 * the exact total of faded facts — and this module is how the screen reads them.
 */

export const memoryLifetimesSchema = z.object({
  /** Days without a recall after which the person's passing facts fade. */
  passing_retention_days: z.number().int(),
  passing_retention_days_min: z.number().int(),
  passing_retention_days_max: z.number().int(),
  /** Days a faded fact stays restorable before it is deleted for good. */
  forgotten_retention_days: z.number().int(),
  directives: z.object({
    count: z.number().int(),
    total_chars: z.number().int(),
    max_chars: z.number().int(),
    /** False when the directives are too long to be all read at every turn. */
    read_whole: z.boolean(),
  }),
});

export const forgottenMemorySchema = z.object({
  id: z.string().min(1),
  content: z.string(),
  // The vocabulary is the API's: a category this bundle does not know is shown by its name.
  category: z.string(),
  forgotten_at: z.string(),
  restorable_until: z.string(),
});

export const forgottenMemoriesSchema = z.object({
  items: z.array(forgottenMemorySchema),
  /** The exact number of faded facts still restorable, whatever the page shows. */
  total: z.number().int(),
});

export type MemoryLifetimes = z.infer<typeof memoryLifetimesSchema>;
export type ForgottenMemory = z.infer<typeof forgottenMemorySchema>;
export type ForgottenMemories = z.infer<typeof forgottenMemoriesSchema>;

/**
 * An instant the API sent, written in the app's language.
 *
 * @returns the formatted instant; a value that is no date is shown as it came,
 * never thrown on (one unreadable date must not take a whole list down).
 */
export function writtenInstant(
  value: string,
  lng: Language,
  options: Intl.DateTimeFormatOptions
): string {
  const instant = new Date(value);
  return Number.isNaN(instant.getTime()) ? value : formatDate(instant, lng, options);
}

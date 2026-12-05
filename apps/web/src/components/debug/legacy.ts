/** Legacy aggregates have no execution identity: never merge them into the event stream. */
import { z } from '@/lib/zod';
import { DEBUG_METRICS_HISTORY_KEY } from '@/lib/constants';
import { conversationScopeKey } from '@/lib/conversation-selection';
import type { ObservationScope } from './contract';
import { STORED_MAX_BYTES } from './state';

const Count = z.number().int().nonnegative().safe().optional();
const Entry = z.object({
  timestamp: z.iso.datetime({ offset: true }),
  metrics: z.object({
    llm_summary: z.object({
      total_calls: Count,
      total_tokens_in: Count,
      total_tokens_out: Count,
      total_cost_eur: z.number().finite().nonnegative().optional(),
    }),
  }),
});
export interface LegacySummary {
  timestamp: string;
  calls: number | null;
  tokensIn: number | null;
  tokensOut: number | null;
  costEur: number | null;
}

/** Called only after server attachment. Global, unscoped old history is deliberately unreadable. */
export function readLegacy(owner: string, scope: ObservationScope): LegacySummary[] {
  try {
    const raw = sessionStorage.getItem(
      `${DEBUG_METRICS_HISTORY_KEY}.${conversationScopeKey(owner, scope)}`
    );
    if (
      !raw ||
      raw.length > STORED_MAX_BYTES ||
      new TextEncoder().encode(raw).byteLength > STORED_MAX_BYTES
    )
      return [];
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.slice(-50).flatMap(item => {
      const entry = Entry.safeParse(item);
      if (!entry.success) return [];
      const summary = entry.data.metrics.llm_summary;
      return [
        {
          timestamp: entry.data.timestamp,
          calls: summary.total_calls ?? null,
          tokensIn: summary.total_tokens_in ?? null,
          tokensOut: summary.total_tokens_out ?? null,
          costEur: summary.total_cost_eur ?? null,
        },
      ];
    });
  } catch {
    return [];
  }
}

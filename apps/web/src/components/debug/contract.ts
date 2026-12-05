/** Versioned facts, shared with core/debug_observation.py through a round-trip corpus. */
import { z } from '@/lib/zod';

export const ObservationEventSchema = z.strictObject({
  schema_version: z.literal(1),
  event_id: z.uuid(),
  producer_id: z.uuid(),
  sequence: z.number().int().min(1),
  conversation_id: z.uuid(),
  conversation_revision: z.number().int().min(0),
  run_id: z.string().min(1).max(128),
  stream_id: z.string().min(1).max(128),
  observed_at: z.iso.datetime({ offset: true }),
  kind: z.enum(['invocation', 'node', 'tool', 'llm', 'extraction', 'snapshot', 'summary', 'gap']),
  phase: z.string().min(1).max(128),
  operation_id: z.string().max(128).nullable(),
  parent_id: z.string().max(128).nullable(),
  status: z.enum([
    'running',
    'waiting',
    'completed',
    'not_used',
    'success',
    'error',
    'cancelled',
    'unknown',
  ]),
  elapsed_ms: z.number().nonnegative().nullable(),
  availability: z.enum(['observed', 'partial', 'unavailable']),
  data: z.record(z.string(), z.json()),
});

export type ObservationEvent = z.infer<typeof ObservationEventSchema>;
export type ObservationScope = Pick<ObservationEvent, 'conversation_id' | 'conversation_revision'>;

export function graphTaskId(data: ObservationEvent['data']): string | null {
  // LangGraph hashes the task into 128 bits without setting an RFC UUID version or variant.
  const id = data.graph_task_id;
  return typeof id === 'string' && /^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/.test(id)
    ? id
    : null;
}

export function isClassificationCacheReceipt(event: ObservationEvent): boolean {
  return event.kind === 'snapshot' && event.phase === 'jev_classification_cache';
}

/** Private native calls live in the visible viewer's memory only. */
import { z } from '@/lib/zod';
import type { JevCallTrace } from '@/types/jev';
import { OBSERVATION_MAX_BYTES, OBSERVATION_MAX_EVENTS } from './state';

const count = z.number().int().nonnegative();
const context = z.object({
  text: z.string(),
  original_characters: count,
  omitted_characters: count,
  source_limited: z.boolean().optional(),
});
const choice = z.object({
  choice: z.string(),
  choice_label: z.string(),
  confidence: z.number(),
  probabilities: z.array(z.object({ key: z.string(), label: z.string(), probability: z.number() })),
  omitted_candidates: count,
});
export const JevLiveCall = z.object({
  id: z.uuid(),
  run_id: z.string(),
  caller: z.string(),
  usage: z.string(),
  started_at: z.iso.datetime({ offset: true }),
  requested_model: z.string(),
  reported_model: z.string().nullable(),
  duration_ms: z.number().nonnegative(),
  question_count: count.nullish(),
  context,
  observed_result: context.nullish(),
  observed_result_origin: z.enum(['extraction_proposal', 'classification']).nullish(),
  response: choice.nullable(),
  responses: z.record(z.string(), choice).optional(),
  omitted_responses: count.optional(),
  outcome: z.string(),
  invalid_response_reason: z
    .enum([
      'envelope_schema',
      'answer_set',
      'answer_schema',
      'option_set',
      'unknown_choice',
      'probability_sum',
      'winning_choice',
      'ambiguous_choice',
    ])
    .nullish(),
  status_code: count.nullable(),
  action: z.enum([
    'pending',
    'selected',
    'preview',
    'observed',
    'fallback',
    'aborted',
    'cancelled',
  ]),
  decision_labels: z.record(z.string(), z.string()).optional(),
  action_target: z.string().nullable(),
  input_tokens: count.nullable(),
  output_tokens: count.nullable(),
  cost_eur: z.number().nonnegative().nullable(),
}) satisfies z.ZodType<JevCallTrace>;

export interface LiveJevCalls {
  entries: ReadonlyMap<string, { call: JevCallTrace; bytes: number }>;
  bytes: number;
  dropped: number;
  evicted: number;
}
export const emptyLiveJev: LiveJevCalls = { entries: new Map(), bytes: 0, dropped: 0, evicted: 0 };

/** Consumer settlement wins over a delayed pending write or history response. */
function stage(call: JevCallTrace): number {
  if (call.action !== 'pending') return 2;
  return call.outcome === 'pending' ? 0 : 1;
}

export function acceptLiveJev(
  state: LiveJevCalls,
  call: JevCallTrace,
  bytes: number
): LiveJevCalls {
  const previous = state.entries.get(call.id);
  if (previous && stage(previous.call) > stage(call)) return state;
  const entries = new Map(state.entries);
  entries.set(call.id, { call, bytes });
  let size = state.bytes + bytes - (previous?.bytes ?? 0);
  let evicted = state.evicted;
  for (const [id, entry] of entries) {
    if (size <= OBSERVATION_MAX_BYTES && entries.size <= OBSERVATION_MAX_EVENTS) break;
    entries.delete(id);
    size -= entry.bytes;
    evicted++;
  }
  return { ...state, entries, bytes: size, evicted };
}

export function visibleJevCalls(
  history: readonly JevCallTrace[],
  live: LiveJevCalls
): JevCallTrace[] {
  const calls = new Map(history.map(call => [call.id, call]));
  for (const { call } of live.entries.values()) {
    const previous = calls.get(call.id);
    if (!previous || stage(call) >= stage(previous)) calls.set(call.id, call);
  }
  return [...calls.values()].sort(
    (a, b) => Date.parse(b.started_at) - Date.parse(a.started_at) || b.id.localeCompare(a.id)
  );
}

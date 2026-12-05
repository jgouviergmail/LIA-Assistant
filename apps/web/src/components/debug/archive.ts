/** Optional, scoped session history. Only bounded technical facts survive the visible owner. */
import { z } from '@/lib/zod';
import { DEBUG_METRICS_HISTORY_KEY } from '@/lib/constants';
import { conversationScopeKey } from '@/lib/conversation-selection';
import {
  graphTaskId,
  isClassificationCacheReceipt,
  ObservationEventSchema,
  type ObservationEvent,
  type ObservationScope,
} from './contract';
import { billedAmount } from './amount';
import { observedStatus } from './outcomes';
import {
  acceptEvent,
  emptyObservation,
  STORED_MAX_BYTES,
  OBSERVATION_MAX_EVENTS,
  type ObservationState,
} from './state';

const Envelope = z.object({
  schema_version: z.literal(1),
  events: z.array(z.unknown()).max(OBSERVATION_MAX_EVENTS),
  dropped: z.number().int().nonnegative().default(0),
  evicted: z.number().int().nonnegative().default(0),
});
const COUNT_FIELDS = new Set([
  'tokens_in',
  'tokens_out',
  'tokens_cache',
  'tokens_cache_write',
  'tokens_cache_write_extended',
  'cache_write_extended_tokens',
  'effective_budget',
  'productive_iterations',
  'item_count',
  'entries_count',
  'input_tokens',
  'output_tokens',
  'cached_tokens',
  'cache_write_tokens',
  'reasoning_tokens',
  'duration_ms',
  'iteration',
  'max_iterations',
]);
const LABEL_FIELDS = new Set([
  'model_name',
  'requested_model',
  'failure_kind',
  'node_name',
  'llm_type',
  'engine',
  'requested_mode',
  'executed_mode',
  'provider',
  'model',
  'error_code',
]);
const MONEY_FIELDS = new Set(['billed_cost_eur', 'cost_eur']);

function archiveKey(owner: string, scope: ObservationScope): string {
  return `${DEBUG_METRICS_HISTORY_KEY}.v1.${conversationScopeKey(owner, scope)}`;
}

function technicalFields(facts: ObservationEvent['data']): ObservationEvent['data'] {
  const data: ObservationEvent['data'] = { archived: true };
  const task = graphTaskId(facts);
  if (task) data.graph_task_id = task;
  for (const [key, value] of Object.entries(facts)) {
    if (['settled', 'billing_record', 'delivery_only'].includes(key) && typeof value === 'boolean')
      data[key] = value;
    if (COUNT_FIELDS.has(key) && typeof value === 'number' && Number.isFinite(value))
      data[key] = value;
    if (LABEL_FIELDS.has(key) && typeof value === 'string') data[key] = value.slice(0, 128);
    if (MONEY_FIELDS.has(key) && typeof value === 'string' && billedAmount(value) !== null)
      data[key] = value;
  }
  return data;
}

export function archived(event: ObservationEvent): ObservationEvent {
  const data = technicalFields(event.data);
  if (isClassificationCacheReceipt(event)) {
    // Early v1 archives kept the dedicated cache phase but discarded its source.
    const legacy = event.data.archived === true && event.data.source === undefined;
    data.source = legacy || event.data.source === 'cache' ? 'cache' : 'unknown';
  }
  if (event.kind === 'snapshot' && event.status === 'unknown')
    data.source_status = observedStatus(event);
  if (
    event.kind === 'invocation' &&
    event.phase === 'closed' &&
    event.data.transport_status === 'completed'
  )
    data.transport_status = 'completed';
  return { ...event, availability: 'partial', data };
}

export function readArchive(owner: string, scope: ObservationScope): ObservationState {
  let state = emptyObservation(scope);
  try {
    const raw = sessionStorage.getItem(archiveKey(owner, scope));
    if (
      !raw ||
      raw.length > STORED_MAX_BYTES ||
      new TextEncoder().encode(raw).byteLength > STORED_MAX_BYTES
    )
      return state;
    const envelope = Envelope.parse(JSON.parse(raw));
    state = { ...state, dropped: envelope.dropped, evicted: envelope.evicted };
    for (const item of envelope.events) {
      const event = ObservationEventSchema.safeParse(item);
      if (event.success) state = acceptEvent(state, archived(event.data));
      else state = { ...state, dropped: state.dropped + 1 };
    }
  } catch {
    /* Corrupt/denied local history never prevents a fresh observation. */
  }
  return state;
}

// React batches arrivals. Reuse each immutable event's scrubbed wire text across commits.
const fragments = new WeakMap<ObservationEvent, { json: string; bytes: number }>();
const encoder = new TextEncoder();
const prefix = '{"schema_version":1,"events":[';
function suffix(dropped: number, evicted: number): string {
  return `],"dropped":${dropped},"evicted":${evicted}}`;
}

export function writeArchive(owner: string, state: ObservationState): boolean {
  try {
    const newest: string[] = [];
    let bytes = prefix.length + suffix(state.dropped, state.evicted + state.events.length).length;
    for (let i = state.events.length - 1; i >= 0; i--) {
      const event = state.events[i];
      let part = fragments.get(event);
      if (!part) {
        const json = JSON.stringify(archived(event));
        part = { json, bytes: encoder.encode(json).byteLength };
        fragments.set(event, part);
      }
      bytes += part.bytes + Number(newest.length > 0);
      if (bytes > STORED_MAX_BYTES) break;
      newest.push(part.json);
    }
    sessionStorage.setItem(
      archiveKey(owner, state.scope),
      prefix +
        newest.reverse().join(',') +
        suffix(state.dropped, state.evicted + state.events.length - newest.length)
    );
    return true;
  } catch {
    return false;
  }
}

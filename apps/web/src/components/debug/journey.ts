/** Human-readable projections of captured facts; no request, repricing, or inferred causality. */
import type { ObservationEvent } from './contract';
import { isFactRecord, type FactRecord, type FactValue } from './facts';
import {
  attributedMeasurements,
  billingTotals,
  measurements,
  metricKeys,
  type Measurements,
  type ObservedModel,
} from './measurements';
import { operationGroups } from './operations';
import type { runTimeline } from './timeline';
import { observedStatus, type DisplayStatus } from './outcomes';

export type FactGroup = 'inputs' | 'choices' | 'outputs' | 'model' | 'facts' | 'technical';
export const factGroups: readonly FactGroup[] = [
  'inputs',
  'choices',
  'outputs',
  'model',
  'facts',
  'technical',
];
export interface FactSection {
  kind: FactGroup;
  facts: FactRecord;
}
export interface JourneyStep {
  events: ObservationEvent[];
  status: DisplayStatus;
  translationKey: string | null;
  durationMs: number | null;
  durationShare: number | null;
  costEur: number | null;
  metrics: Measurements;
  models: ObservedModel[];
  includesChildren: boolean;
  data: ObservationEvent['data'];
  sections: FactSection[];
}

const INPUTS = new Set([
  'parameters',
  'input',
  'inputs',
  'context',
  'prompt_context',
  'memories',
  'entries',
  'question',
  'user_query',
  'initial_query',
]);
const CHOICES = new Set([
  'query_intelligence',
  'routing_history',
  'route_to',
  'execution_plan',
  'validation_result',
  'semantic_validation',
  'planning_result',
  'tool_selection_result',
  'reason',
  'skipped_reason',
  'exit_reason',
  'enabled',
  'requested_mode',
  'executed_mode',
]);
const OUTPUTS = new Set([
  'outputs',
  'result',
  'results',
  'outcome',
  'agent_results',
  'completed_steps',
  'error_code',
  'error_type',
  'response',
  'extracted_memories',
  'operations',
  'react_agent_result',
]);
/** Who answered and with which settings: the configured slot, the provider, the sampling. */
const MODEL = new Set([
  'provider',
  'requested_model',
  'model_name',
  'model',
  'llm_type',
  'call_type',
  'temperature',
  'top_p',
  'max_output_tokens',
  'reasoning_level',
  'reasoning_budget_tokens',
  'failure_kind',
]);
/** Coordinates a reader needs only to correlate with logs and ledgers. */
const TECHNICAL = new Set([
  'graph_task_id',
  'params_digest',
  'sequence',
  'started_offset_ms',
  'billing_started_at',
  'delivery_interval_ms',
  'node_name',
  'duration_ms',
  'usd_to_eur_rate',
]);
/** Shown as the step's own measures, status and title, or archive bookkeeping: never twice. */
const CHROME = new Set([
  'settled',
  'cost_eur',
  'tokens_in',
  'tokens_out',
  'tokens_cache',
  'tokens_cache_write',
  'billing_record',
  'delivery_only',
  'step_type',
  'step_name',
  'i18n_key',
  'emoji',
  'status',
  'step_key',
  'archived',
  'source_status',
]);
const CONTAINERS = new Set(['facts', 'inputs', 'outputs']);

function factGroup(key: string): FactGroup {
  if (INPUTS.has(key)) return 'inputs';
  if (CHOICES.has(key)) return 'choices';
  if (OUTPUTS.has(key)) return 'outputs';
  if (MODEL.has(key)) return 'model';
  return TECHNICAL.has(key) ? 'technical' : 'facts';
}

function groupOf(container: string, name: string): FactGroup {
  if (container === 'inputs') return 'inputs';
  if (container === 'outputs' && !CHOICES.has(name)) return 'outputs';
  return factGroup(name);
}

export function factSections(data: ObservationEvent['data']): FactSection[] {
  const grouped = new Map<FactGroup, Map<string, FactValue>>(
    factGroups.map(kind => [kind, new Map()])
  );
  for (const [key, value] of Object.entries(data)) {
    if (CHROME.has(key)) continue;
    // A model's input or output is one list of messages: it stays one fact.
    const fields =
      CONTAINERS.has(key) && isFactRecord(value) ? Object.entries(value) : [[key, value] as const];
    for (const [name, fact] of fields) grouped.get(groupOf(key, name))?.set(name, fact);
  }
  return factGroups
    .map(kind => ({ kind, facts: Object.fromEntries(grouped.get(kind) ?? []) }))
    .filter(section => Object.keys(section.facts).length > 0);
}

/**
 * A step's facts from its events in arrival order: a later value wins, and a container
 * (inputs, outputs, facts) is merged field by field, so no fact erases another's fields.
 */
function mergedData(events: readonly ObservationEvent[]): ObservationEvent['data'] {
  // A Map, then own properties: a field named « __proto__ » stays data, never a prototype.
  const data = new Map<string, FactValue>();
  for (const event of events)
    for (const [key, value] of Object.entries(event.data)) {
      const prior = data.get(key);
      data.set(
        key,
        CONTAINERS.has(key) && isFactRecord(prior) && isFactRecord(value)
          ? { ...prior, ...value }
          : value
      );
    }
  return Object.fromEntries(data);
}

function canJoin(previous: ObservationEvent | undefined, event: ObservationEvent): boolean {
  return (
    previous !== undefined &&
    previous.kind === 'node' &&
    event.kind === 'node' &&
    previous.phase === event.phase &&
    previous.stream_id === event.stream_id &&
    previous.producer_id === event.producer_id &&
    previous.operation_id === null &&
    event.operation_id === null &&
    isFactRecord(previous.data.facts) &&
    event.data.step_type === 'node'
  );
}

function consecutiveFacts(operations: readonly ObservationEvent[][]): ObservationEvent[][] {
  const groups: ObservationEvent[][] = [];
  for (const events of operations) {
    const event = events[0];
    const previous = groups.at(-1);
    if (events.length === 1 && previous?.length === 1 && canJoin(previous[0], event))
      previous.push(event);
    else groups.push(events);
  }
  return groups;
}

export function buildJourney(timeline: ReturnType<typeof runTimeline>) {
  const groups = operationGroups(
    timeline.events.filter(event => event.data.delivery_only !== true)
  );
  // Keep the historical adjacent node-display pair readable; current operations use IDs.
  const grouped = consecutiveFacts(groups);
  const durations = grouped
    .filter(events => events[0].kind !== 'invocation')
    .map(events => measurements(events).durationMs)
    .filter(value => value !== null);
  const longestMs = durations.length ? Math.max(...durations) : null;
  const outcomes = new Map(timeline.segments.flatMap(segment => [...segment.outcomes]));
  const attributed = attributedMeasurements(grouped);
  const steps: JourneyStep[] = grouped.map((events, index) => {
    const first = events[0];
    const last = events.findLast(event => event.status !== 'unknown') ?? events.at(-1) ?? first;
    const data = mergedData(events);
    const translationKey =
      typeof data.i18n_key === 'string' ? `execution.steps.${data.i18n_key}` : null;
    const { metrics, models, includesChildren } = attributed[index];
    return {
      events,
      data,
      metrics,
      models,
      includesChildren,
      status: outcomes.get(last.event_id) ?? observedStatus(last),
      translationKey,
      durationMs: metrics.durationMs,
      durationShare:
        first.kind !== 'invocation' &&
        metrics.durationMs !== null &&
        longestMs !== null &&
        longestMs > 0
          ? metrics.durationMs / longestMs
          : null,
      costEur: metrics.costEur,
      sections: factSections(data),
    };
  });
  const maxima = Object.fromEntries(
    metricKeys.map(metric => [metric, Math.max(0, ...steps.map(step => step.metrics[metric] ?? 0))])
  );
  maxima.durationMs = longestMs ?? 0;
  return { steps, billing: billingTotals(groups), longestMs, maxima };
}

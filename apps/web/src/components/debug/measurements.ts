/** Accounting supplies spend; input excludes cache reads but includes cache writes. */
import { graphTaskId, type ObservationEvent } from './contract';
import { billedAmount } from './amount';
import { operationDuration } from './operations';

export const metricKeys = [
  'durationMs',
  'inputTokens',
  'outputTokens',
  'cacheReadTokens',
  'cacheWriteTokens',
  'costEur',
] as const;
export type MetricKey = (typeof metricKeys)[number];
export type Measurements = Record<MetricKey, number | null>;
export interface ObservedModel {
  provider: string | null;
  requested: string | null;
  reported: string | null;
}
type TokenField = 'tokens_in' | 'tokens_out' | 'tokens_cache' | 'tokens_cache_write';

export function isBill(event: ObservationEvent): boolean {
  return (
    event.data.settled === false && (event.data.billing_record === true || event.kind === 'llm')
  );
}

function count(value: unknown): number | null {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 ? value : null;
}

export function measurements(events: readonly ObservationEvent[]): Measurements {
  const bill = events.findLast(isBill);
  return {
    durationMs: operationDuration(events),
    inputTokens: count(bill?.data.tokens_in),
    outputTokens: count(bill?.data.tokens_out),
    cacheReadTokens: count(bill?.data.tokens_cache),
    cacheWriteTokens: count(bill?.data.tokens_cache_write),
    costEur: billedAmount(bill?.data.cost_eur),
  };
}

export function billingTotals(groups: readonly ObservationEvent[][]) {
  const calls = groups.map(events => events.findLast(isBill)).filter(event => event !== undefined);
  const prices = calls
    .map(event => billedAmount(event.data.cost_eur))
    .filter(value => value !== null);
  const cost = prices.reduce((sum, value) => sum + value, 0);
  const tokens = (field: TokenField) => {
    const values = calls.map(event => count(event.data[field])).filter(value => value !== null);
    const sum = values.reduce((total, value) => total + value, 0);
    return values.length && Number.isSafeInteger(sum) ? sum : null;
  };
  return {
    costEur: prices.length && Number.isFinite(cost) ? cost : null,
    priced: prices.length,
    calls: calls.length,
    inputTokens: tokens('tokens_in'),
    outputTokens: tokens('tokens_out'),
    cacheReadTokens: tokens('tokens_cache'),
    cacheWriteTokens: tokens('tokens_cache_write'),
    unbilled: groups.filter(events => events[0].kind === 'llm' && !events.some(isBill)).length,
  };
}

function modelOf(events: readonly ObservationEvent[]): ObservedModel | null {
  if (events[0].kind !== 'llm') return null;
  const label = (field: string) => {
    for (let i = events.length - 1; i >= 0; i--) {
      const raw = events[i].data[field];
      if (typeof raw === 'string' && raw.trim() && raw.trim() !== 'unknown') return raw.trim();
    }
    return null;
  };
  const requested = label('requested_model');
  const reported = label('model_name') ?? label('model');
  return {
    provider: label('provider'),
    requested,
    reported: reported === requested ? null : reported,
  };
}

/** Undefined means no evidence; null means the receipts conflict. */
function coordinateOf(
  events: readonly ObservationEvent[],
  read: (event: ObservationEvent) => string | null
) {
  let coordinate: string | undefined;
  for (const event of events) {
    const value = read(event);
    if (value === null) continue;
    if (coordinate !== undefined && coordinate !== value) return null;
    coordinate = value;
  }
  return coordinate;
}

function operationParents(groups: readonly ObservationEvent[][]) {
  const key = (stream: string, id: string) => JSON.stringify([stream, id]);
  const register = (index: Map<string, number | null>, id: string, position: number) =>
    index.set(id, index.has(id) ? null : position);
  const operations = new Map<string, number | null>();
  const tasks = new Map<string, number | null>();
  const graphTasks = groups.map(events => coordinateOf(events, e => graphTaskId(e.data)));
  groups.forEach((events, index) => {
    const first = events[0];
    if (first.operation_id !== null)
      register(operations, key(first.stream_id, first.operation_id), index);
    const task = graphTasks[index];
    if (first.kind === 'node' && task) register(tasks, key(first.stream_id, task), index);
  });
  return groups.map((events, index) => {
    const { stream_id, kind } = events[0];
    const parent = coordinateOf(events, e => e.parent_id);
    if (parent === null) return null;
    const explicit = parent === undefined ? undefined : operations.get(key(stream_id, parent));
    if (explicit !== undefined) return explicit;
    const task = graphTasks[index];
    return kind !== 'node' && task ? tasks.get(key(stream_id, task)) : null;
  });
}

/** Follow actual runnable ancestry or an exact LangGraph task, independent of the billing label. */
export function attributedMeasurements(groups: readonly ObservationEvent[][]) {
  const parents = operationParents(groups);
  const bills = groups.map((): ObservationEvent[][] => []);
  const models = groups.map(() => new Map<string, ObservedModel>());
  const includesChildren = groups.map(() => false);
  groups.forEach((events, index) => {
    const bill = events.some(isBill);
    const model = modelOf(events);
    if (!bill && !model) return;
    const modelKey = JSON.stringify(model);
    const seen = new Set<number>();
    let target: number | null | undefined = index;
    while (target != null && !seen.has(target)) {
      seen.add(target);
      if (model) models[target].set(modelKey, model);
      if (bill) {
        bills[target].push(events);
        if (target !== index) includesChildren[target] = true;
      }
      target = parents[target];
    }
  });
  return groups.map((events, index) => {
    const totals = billingTotals(bills[index]);
    return {
      includesChildren: includesChildren[index],
      models: [...models[index].values()],
      metrics: {
        durationMs: operationDuration(events),
        inputTokens: totals.inputTokens,
        outputTokens: totals.outputTokens,
        cacheReadTokens: totals.cacheReadTokens,
        cacheWriteTokens: totals.cacheWriteTokens,
        costEur: totals.costEur,
      },
    };
  });
}

/** Arrival order is evidence. A display never manufactures a causal clock across workers. */
import type { ObservationEvent } from './contract';
import { billingTotals } from './measurements';
import { eventOutcomes, type DisplayStatus } from './outcomes';
import { operationDuration, operationGroups } from './operations';

export interface InvocationTimeline {
  streamId: string;
  events: ObservationEvent[];
  status: DisplayStatus;
  outcomes: ReadonlyMap<string, DisplayStatus>;
  elapsedMs: number | null;
}

function invocation(streamId: string, events: ObservationEvent[]): InvocationTimeline {
  const start = events.find(event => event.kind === 'invocation' && event.phase === 'started');
  const end = events.findLast(event => event.kind === 'invocation' && event.phase === 'closed');
  const outcomes = eventOutcomes(events);
  const waiting = events.some(event => outcomes.get(event.event_id) === 'waiting');
  const status =
    end?.status === 'cancelled' || end?.status === 'error'
      ? end.status
      : waiting
        ? 'waiting'
        : end
          ? (outcomes.get(end.event_id) ?? 'unknown')
          : start
            ? start.data.archived === true
              ? 'incomplete'
              : 'running'
            : 'unknown';
  return {
    streamId,
    events,
    status,
    outcomes,
    elapsedMs: start && end && start.producer_id === end.producer_id ? end.elapsed_ms : null,
  };
}

function segmentsOf(selected: readonly ObservationEvent[]): InvocationTimeline[] {
  const grouped = new Map<string, ObservationEvent[]>();
  for (const event of selected) {
    const segment = grouped.get(event.stream_id);
    if (segment) segment.push(event);
    else grouped.set(event.stream_id, [event]);
  }
  return [...grouped].map(([streamId, rows]) => invocation(streamId, rows));
}

export function runTimeline(events: readonly ObservationEvent[], runId: string) {
  const selected = events.filter(event => event.run_id === runId);
  const durations = operationGroups(selected.filter(event => event.kind === 'llm')).map(
    operationDuration
  );
  const measured = durations.filter(value => value !== null);
  return {
    runId,
    events: selected,
    segments: segmentsOf(selected),
    // Observed model work only: the measured calls, summed; a call without a measured
    // duration is counted apart, never as zero, and never blanks the others. This is
    // neither elapsed time (calls overlap) nor the persisted billing total.
    modelWorkMs: measured.length ? measured.reduce((sum, value) => sum + value, 0) : null,
    unmeasuredCalls: durations.length - measured.length,
  };
}

export interface RunSummary {
  runId: string;
  startedAt: string;
  events: number;
  costEur: number | null;
  status: DisplayStatus;
}

/** One line per execution for the selector, newest first: when, how much, how it ended. */
export function runSummaries(events: readonly ObservationEvent[]): RunSummary[] {
  const runs = new Map<string, ObservationEvent[]>();
  for (const event of events) {
    const run = runs.get(event.run_id);
    if (run) run.push(event);
    else runs.set(event.run_id, [event]);
  }
  return [...runs]
    .map(([runId, rows]) => ({
      runId,
      startedAt: rows[0].observed_at,
      events: rows.length,
      costEur: billingTotals(operationGroups(rows)).costEur,
      status: segmentsOf(rows).at(-1)?.status ?? 'unknown',
    }))
    .reverse();
}

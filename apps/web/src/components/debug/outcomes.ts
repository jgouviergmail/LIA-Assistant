/** Presentation lifecycle is distinct from the immutable, recorded business verdict. */
import type { ObservationEvent } from './contract';

export type DisplayStatus =
  | ObservationEvent['status']
  | 'incomplete'
  | 'empty'
  | 'unavailable'
  | 'observed';

const sourceStatuses = ['observed', 'not_used', 'unavailable', 'empty', 'unknown'] as const;

function archivedSourceStatus(data: ObservationEvent['data']): DisplayStatus | undefined {
  const stored = sourceStatuses.find(value => value === data.source_status);
  if (stored) return stored;
  // Older archives may contain just the marker, or actual technical evidence.
  return Object.keys(data).every(key => key === 'archived' || key === 'source_status')
    ? 'unknown'
    : undefined;
}

function sourceAvailability(data: ObservationEvent['data']): DisplayStatus | undefined {
  if (
    data.enabled === false ||
    data.availability === 'disabled' ||
    data.availability === 'not_requested'
  )
    return 'not_used';
  if (data.availability === 'empty' || data.availability === 'unavailable')
    return data.availability;
  return undefined;
}

export function observedStatus(event: ObservationEvent): DisplayStatus {
  if (event.status !== 'unknown') return event.status;
  if (event.kind === 'summary' && event.phase === 'done') return 'completed';
  if (event.kind === 'invocation' && event.phase === 'closed')
    return event.data.transport_status === 'completed' ? 'completed' : 'unknown';
  if (event.kind === 'snapshot' && event.data.archived === true) {
    const stored = archivedSourceStatus(event.data);
    if (stored) return stored;
  }
  return (
    sourceAvailability(event.data) ??
    (event.kind === 'snapshot' && Object.keys(event.data).length > 0 ? 'observed' : 'unknown')
  );
}

/** Pair only explicit operation IDs within one invocation; never match calls by tool name. */
export function eventOutcomes(
  events: readonly ObservationEvent[]
): ReadonlyMap<string, DisplayStatus> {
  const end = events.findLast(event => event.kind === 'invocation' && event.phase === 'closed');
  const terminal = new Map<string, DisplayStatus>();
  const resolved = new Map<string, DisplayStatus>();
  for (const event of [...events].reverse()) {
    const identity = event.operation_id ? `${event.kind}:${event.operation_id}` : null;
    let status = observedStatus(event);
    if (status === 'running') {
      if (identity) {
        status = terminal.get(identity) ?? status;
        terminal.delete(identity); // A second start is a second attempt, even under a reused ID.
      }
      if (end && event.kind === 'invocation' && event.phase === 'started')
        status = observedStatus(end);
      else if ((end || event.data.archived === true) && status === 'running') status = 'incomplete';
    } else if (
      identity &&
      ['success', 'error', 'cancelled', 'completed', 'not_used'].includes(status)
    ) {
      terminal.set(identity, status);
    }
    resolved.set(event.event_id, status);
  }
  return new Map(events.map(event => [event.event_id, resolved.get(event.event_id) ?? 'unknown']));
}

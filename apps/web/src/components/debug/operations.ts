/** Operation identity, not event adjacency, joins an input, a result and its bill. */
import type { ObservationEvent } from './contract';

const terminal = new Set(['success', 'error', 'cancelled', 'completed', 'not_used', 'waiting']);

export function operationGroups(events: readonly ObservationEvent[]): ObservationEvent[][] {
  const groups: ObservationEvent[][] = [];
  const latest = new Map<string, ObservationEvent[]>();
  for (const event of events) {
    const identity = event.operation_id
      ? JSON.stringify([event.stream_id, event.kind, event.operation_id])
      : null;
    const previous = identity ? latest.get(identity) : undefined;
    const restarted =
      event.status === 'running' && previous?.some(item => terminal.has(item.status));
    if (previous && !restarted) previous.push(event);
    else {
      const group = [event];
      groups.push(group);
      if (identity) latest.set(identity, group);
    }
  }
  return groups;
}

export function operationDuration(events: readonly ObservationEvent[]): number | null {
  const measured = events.findLast(
    event => event.elapsed_ms !== null && event.data.settled !== false
  );
  return (
    measured?.elapsed_ms ?? events.findLast(event => event.elapsed_ms !== null)?.elapsed_ms ?? null
  );
}

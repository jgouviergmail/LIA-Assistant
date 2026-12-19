/**
 * The JEV view's chat turns, as the execution view groups its own: a native call belongs to
 * the turn (its run) whose work made it — the turn itself, or what it launched after its
 * answer. A turn is dated alike in both views: by the first event the execution view
 * observed of it, else by the earliest of its calls and cache reads.
 */
import type { JevCallTrace } from '@/types/jev';
import type { ObservationEvent } from './contract';
import { runSummaries } from './timeline';

export interface JevTurn {
  runId: string;
  /** When the turn started, as this panel can date it. */
  startedAt: string;
  /** The turn's native calls, in the order they were given (newest first on screen). */
  calls: JevCallTrace[];
  /** The classifications the turn read from the cache, in arrival order. */
  cached: ObservationEvent[];
  /** What the turn's calls cost; null unless every one of them has a known cost. */
  costEur: number | null;
}

function earliest(instants: readonly string[]): string {
  return instants.reduce((first, value) => (Date.parse(value) < Date.parse(first) ? value : first));
}

/** Every turn with a native call or a cache read, newest first. */
export function jevTurns(
  calls: readonly JevCallTrace[],
  cached: readonly ObservationEvent[],
  events: readonly ObservationEvent[]
): JevTurn[] {
  const observed = new Map(runSummaries(events).map(run => [run.runId, run.startedAt]));
  const turns = new Map<string, Pick<JevTurn, 'calls' | 'cached'>>();
  const turnOf = (runId: string) => {
    const known = turns.get(runId);
    if (known) return known;
    const created = { calls: [], cached: [] };
    turns.set(runId, created);
    return created;
  };
  for (const call of calls) turnOf(call.run_id).calls.push(call);
  for (const read of cached) turnOf(read.run_id).cached.push(read);
  return [...turns]
    .map(([runId, turn]) => ({
      runId,
      startedAt:
        observed.get(runId) ??
        earliest([
          ...turn.calls.map(call => call.started_at),
          ...turn.cached.map(read => read.observed_at),
        ]),
      ...turn,
      costEur:
        turn.calls.length > 0 && turn.calls.every(call => call.cost_eur !== null)
          ? turn.calls.reduce((sum, call) => sum + (call.cost_eur ?? 0), 0)
          : null,
    }))
    .sort(
      (a, b) => Date.parse(b.startedAt) - Date.parse(a.startedAt) || b.runId.localeCompare(a.runId)
    );
}

/** Bounded observation memory. Arrival order is deliberately not a cross-worker clock. */
import type { ObservationEvent, ObservationScope } from './contract';

export const OBSERVATION_MAX_EVENTS = 1000;
/**
 * The live facts the visible panel holds in memory. A fact can weigh up to the server's
 * 256 KiB (a model's whole input), so a few turns fill a megabyte: the in-memory bound is
 * sized on recent turns, while what is STORED keeps its own, smaller bound below.
 */
export const OBSERVATION_MAX_BYTES = 32 * 1024 * 1024;
/** What survives the panel or leaves it: the session archive, an export, a recorded read. */
export const STORED_MAX_BYTES = 1024 * 1024;
export const OBSERVATION_MAX_RUNS = 20;
export const OBSERVATION_MAX_PRODUCERS = 64;

interface Watermark {
  sequence: number;
  stamp: string;
}
type Watermarks = Readonly<Record<string, Watermark>>;

export interface ObservationState {
  scope: ObservationScope;
  events: readonly ObservationEvent[];
  sizes: readonly number[];
  bytes: number;
  dropped: number;
  evicted: number;
  watermarks: Watermarks;
}

export function emptyObservation(scope: ObservationScope): ObservationState {
  return {
    scope: {
      conversation_id: scope.conversation_id,
      conversation_revision: scope.conversation_revision,
    },
    events: [],
    sizes: [],
    bytes: 0,
    dropped: 0,
    evicted: 0,
    watermarks: {},
  };
}

/** Retire by capture time only when the bounded replay window is full. */
function advanceWatermarks(current: Watermarks, event: ObservationEvent): Watermarks | null {
  const previous = current[event.producer_id]?.stamp ?? '';
  const fraction = event.observed_at.match(/\.(\d+)/)?.[1] ?? '';
  const stamp =
    new Date(event.observed_at).toISOString().slice(0, 19) +
    fraction.padEnd(6, '0').slice(0, 6) +
    event.event_id;
  const next = { ...current };
  if (!previous && Object.keys(current).length >= OBSERVATION_MAX_PRODUCERS) {
    const oldest = Object.entries(current).reduce((a, b) => (a[1].stamp < b[1].stamp ? a : b));
    if (stamp <= oldest[1].stamp) return null;
    delete next[oldest[0]];
  }
  next[event.producer_id] = {
    sequence: event.sequence,
    stamp: stamp > previous ? stamp : previous,
  };
  return next;
}

/** Validate before this door. Never attribute a late update to the newest run. */
export function acceptEvent(state: ObservationState, event: ObservationEvent): ObservationState {
  if (
    event.conversation_id !== state.scope.conversation_id ||
    event.conversation_revision !== state.scope.conversation_revision ||
    event.sequence <= (state.watermarks[event.producer_id]?.sequence ?? 0) ||
    state.events.some(previous => previous.event_id === event.event_id)
  )
    return state;

  const watermarks = advanceWatermarks(state.watermarks, event);
  if (!watermarks) return { ...state, dropped: state.dropped + 1 };

  const size = new TextEncoder().encode(JSON.stringify(event)).byteLength;
  if (size > OBSERVATION_MAX_BYTES) return { ...state, watermarks, dropped: state.dropped + 1 };
  const events = [...state.events, event];
  const sizes = [...state.sizes, size];
  let bytes = state.bytes + size;
  let evicted = state.evicted;
  while (events.length > OBSERVATION_MAX_EVENTS || bytes > OBSERVATION_MAX_BYTES) {
    events.shift();
    bytes -= sizes.shift() ?? 0;
    evicted++;
  }
  const runs = [...new Set(events.map(entry => entry.run_id))];
  const expiredRuns = new Set(runs.slice(0, -OBSERVATION_MAX_RUNS));
  if (expiredRuns.size === 0) return { ...state, watermarks, events, sizes, bytes, evicted };
  const kept: ObservationEvent[] = [];
  const keptSizes: number[] = [];
  events.forEach((entry, index) => {
    if (expiredRuns.has(entry.run_id)) {
      bytes -= sizes[index];
      evicted++;
    } else {
      kept.push(entry);
      keptSizes.push(sizes[index]);
    }
  });
  return { ...state, watermarks, events: kept, sizes: keptSizes, bytes, evicted };
}

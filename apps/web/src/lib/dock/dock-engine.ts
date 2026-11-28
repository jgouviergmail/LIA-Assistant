/**
 * The engine of a row's wave: what to draw frame after frame, and when to stop.
 *
 * It owns no DOM and no clock of its own: a surface measures and paints, a clock
 * hands out frames, both injected, so the whole behaviour is replayed frame by
 * frame in `__tests__/dock-engine.test.ts`.
 *
 * Three rules shape it:
 *  - it SMOOTHS ITS INPUTS, never each icon: one aimed position and one
 *    engagement, from which every icon is derived each frame, so the row is a
 *    coherent wave at every instant and an approach can never overshoot;
 *  - the title names the pointed icon at once, the wave catches up;
 *  - it asks for a frame only while something still moves.
 */

import {
  DOCK_TUNING,
  dockItemFrame,
  dockWarp,
  easeToward,
  nearestIndex,
  type DockItemFrame,
} from './dock-wave';

/** Where the row stands: its icons' resting middles and its own left edge. */
export interface DockGeometry {
  /** Resting middles of the icons, in ascending order, in the pointer's coordinates. */
  centres: readonly number[];
  /** The row's left edge, in the same coordinates: the title is placed from it. */
  origin: number;
}

/** One frame of the row. */
export interface DockFrame {
  /** How each icon is drawn, in row order. */
  items: readonly DockItemFrame[];
  /** How present the title is, from 0 (withdrawn) to 1. */
  engagement: number;
  /** Where the title's middle stands, from the row's left edge. */
  labelX: number;
}

/** What the engine draws on. */
export interface DockSurface {
  /** Reads the row as it stands now. */
  measure(): DockGeometry;
  /** Draws a frame. */
  paint(frame: DockFrame): void;
  /** The icon the title names changed; null withdraws the title. */
  onActiveChange(index: number | null): void;
}

/** Where the engine gets its frames. */
export interface DockClock {
  request(callback: (time: number) => void): number;
  cancel(handle: number): void;
}

/** The wave's controls. */
export interface DockEngine {
  /** The pointer stands at this position over the row. */
  pointAt(position: number): void;
  /** The pointer left the row. */
  pointerGone(): void;
  /** The keyboard reached this icon. */
  focusOn(index: number): void;
  /** The keyboard left the row. */
  focusGone(): void;
  /** A menu of the row is open: no wave and no title until it closes. */
  setSuspended(suspended: boolean): void;
  /** The reader asked for less motion: the title alone, in place. */
  setStill(still: boolean): void;
  /** The row moved or changed: read it again. */
  remeasure(): void;
  /** Stops for good. */
  dispose(): void;
}

/** The frame length assumed for the first frame of a run. */
const NOMINAL_FRAME_MS = 1000 / 60;
/** A late frame (a hidden tab, a busy thread) counts for no more than this. */
const LONGEST_FRAME_MS = 50;
/** Below this engagement the wave is not yet seen: it may be placed, not slid. */
const UNSEEN = 0.01;

/** Lands on the target once close enough, so that a run can end. */
function closeIn(value: number, target: number, tolerance: number): number {
  return Math.abs(target - value) < tolerance ? target : value;
}

/**
 * Builds the engine of a row's wave.
 *
 * Args:
 *   surface: Measures the row, paints a frame, hears which icon the title names.
 *   clock: Hands out animation frames.
 *   tuning: The wave's tuning.
 *
 * Returns:
 *   The wave's controls. Nothing is measured, drawn or scheduled until one is used.
 */
export function createDockEngine(
  surface: DockSurface,
  clock: DockClock,
  tuning: typeof DOCK_TUNING = DOCK_TUNING
): DockEngine {
  let geometry: DockGeometry = { centres: [], origin: 0 };
  let pointer: number | null = null;
  let focus: number | null = null;
  let lead: 'pointer' | 'focus' = 'pointer';
  let suspended = false;
  let still = false;
  let disposed = false;

  let engagement = 0;
  let position = 0;
  let labelX = 0;
  let labelGoal = 0;
  let active: number | null = null;
  let handle: number | null = null;
  let previous: number | null = null;

  /** The position the wave aims at, or null when the row is to rest. */
  const aim = (): number | null => {
    if (suspended || geometry.centres.length === 0) return null;
    const focused = focus === null ? null : (geometry.centres[focus] ?? null);
    return lead === 'pointer' ? (pointer ?? focused) : (focused ?? pointer);
  };

  const name = (index: number | null): void => {
    if (index === active) return;
    active = index;
    surface.onActiveChange(index);
  };

  /** Where the title stands for a pointed icon: under the icon where it is drawn. */
  const labelUnder = (index: number, target: number): number => {
    const centre = geometry.centres[index];
    const step = still ? 0 : tuning.spread * dockWarp(centre - target, tuning.reach);
    return centre + step - geometry.origin;
  };

  const rise = (target: number, elapsed: number): void => {
    const pointed = nearestIndex(geometry.centres, target);
    if (pointed === null) return;
    name(pointed);
    labelGoal = labelUnder(pointed, target);
    if (still || engagement < UNSEEN) {
      position = target;
      labelX = labelGoal;
    } else {
      position = closeIn(easeToward(position, target, elapsed, tuning.followMs), target, 0.01);
      labelX = closeIn(easeToward(labelX, labelGoal, elapsed, tuning.labelMs), labelGoal, 0.05);
    }
    engagement = still ? 1 : closeIn(easeToward(engagement, 1, elapsed, tuning.engageMs), 1, 0.001);
  };

  const settle = (elapsed: number): void => {
    engagement = still
      ? 0
      : closeIn(easeToward(engagement, 0, elapsed, tuning.releaseMs), 0, 0.001);
  };

  const draw = (): void => {
    const lift = still ? 0 : engagement;
    surface.paint({
      items: geometry.centres.map(centre => dockItemFrame(centre - position, lift, tuning)),
      engagement,
      labelX,
    });
  };

  const isSettled = (target: number | null): boolean =>
    target === null
      ? engagement === 0
      : engagement === 1 && position === target && labelX === labelGoal;

  const step = (time: number): void => {
    handle = null;
    const elapsed =
      previous === null ? NOMINAL_FRAME_MS : Math.min(time - previous, LONGEST_FRAME_MS);
    previous = time;
    const target = aim();
    if (target === null) settle(elapsed);
    else rise(target, elapsed);
    draw();
    if (!isSettled(target)) {
      handle = clock.request(step);
      return;
    }
    previous = null;
    if (target === null) name(null);
  };

  /** Asks for a frame when something is left to draw. */
  const wake = (): void => {
    if (disposed || handle !== null) return;
    if (aim() === null && engagement === 0) return;
    handle = clock.request(step);
  };

  const measure = (): void => {
    geometry = surface.measure();
  };

  return {
    pointAt(next) {
      if (disposed) return;
      if (pointer === null) measure();
      pointer = next;
      lead = 'pointer';
      wake();
    },
    pointerGone() {
      pointer = null;
      wake();
    },
    focusOn(index) {
      if (disposed) return;
      if (focus === null) measure();
      focus = index;
      lead = 'focus';
      wake();
    },
    focusGone() {
      focus = null;
      wake();
    },
    setSuspended(next) {
      suspended = next;
      wake();
    },
    setStill(next) {
      still = next;
      wake();
    },
    remeasure() {
      // A row nothing points at is read by whoever arrives next.
      if (disposed || (pointer === null && focus === null)) return;
      measure();
      wake();
    },
    dispose() {
      disposed = true;
      if (handle !== null) clock.cancel(handle);
      handle = null;
    },
  };
}

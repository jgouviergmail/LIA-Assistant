/**
 * The engine of the header row's wave, driven by an injected clock: what it
 * draws frame after frame, and when it stops asking for frames.
 *
 * What must hold:
 *  - nothing runs while the row is left alone, and nothing runs once settled;
 *  - the title names the pointed icon AT ONCE, the wave catches up smoothly and
 *    never passes its target;
 *  - leaving brings every icon back to rest and withdraws the title;
 *  - the keyboard draws the same wave as the pointer, the last one used leads;
 *  - an open menu of the row and a reader who asked for less motion get no wave.
 */

import { describe, expect, it } from 'vitest';

import { createDockEngine, type DockFrame } from '../dock-engine';
import { DOCK_TUNING } from '../dock-wave';

const ORIGIN = 180;
const CENTRES = Array.from({ length: 13 }, (_, index) => 200 + index * 40);
const PEAK = 1 + DOCK_TUNING.glyphGain;
const FRAME = 1000 / 60;

/** A clock the test advances by hand, one frame at a time. */
function harness(geometry = { centres: CENTRES, origin: ORIGIN }) {
  let now = 0;
  let nextHandle = 1;
  const pending = new Map<number, (time: number) => void>();
  const frames: DockFrame[] = [];
  const named: (number | null)[] = [];
  let current = geometry;
  let measures = 0;

  const engine = createDockEngine(
    {
      measure: () => {
        measures += 1;
        return current;
      },
      paint: frame => frames.push(frame),
      onActiveChange: index => named.push(index),
    },
    {
      request: callback => {
        const handle = nextHandle;
        nextHandle += 1;
        pending.set(handle, callback);
        return handle;
      },
      cancel: handle => {
        pending.delete(handle);
      },
    }
  );

  /** Runs the frames due over a span of time, `step` apart. */
  const run = (milliseconds: number, step = FRAME): void => {
    for (let elapsed = 0; elapsed < milliseconds; elapsed += step) {
      now += step;
      const due = Array.from(pending.values());
      pending.clear();
      for (const callback of due) callback(now);
    }
  };

  return {
    engine,
    frames,
    named,
    run,
    last: (): DockFrame => {
      const frame = frames.at(-1);
      if (!frame) throw new Error('the engine drew nothing');
      return frame;
    },
    waiting: (): number => pending.size,
    measures: (): number => measures,
    setGeometry: (next: typeof geometry): void => {
      current = next;
    },
  };
}

/** The index of the largest glyph of a frame. */
function largest(frame: DockFrame): number {
  let index = 0;
  frame.items.forEach((item, at) => {
    if (item.glyphScale > frame.items[index].glyphScale) index = at;
  });
  return index;
}

function isAtRest(frame: DockFrame): boolean {
  return frame.items.every(
    item => item.glyphScale === 1 && item.tileScale === 1 && item.shift === 0 && item.drop === 0
  );
}

describe('createDockEngine', () => {
  it('asks for no frame and draws nothing while the row is left alone', () => {
    const { frames, waiting, run } = harness();
    run(500);

    expect(waiting()).toBe(0);
    expect(frames).toEqual([]);
  });

  it('raises the pointed icon to its large version, its neighbours less', () => {
    const { engine, run, last } = harness();
    engine.pointAt(CENTRES[4]);
    run(900);

    const { items, engagement } = last();
    expect(engagement).toBe(1);
    expect(items[4].glyphScale).toBeCloseTo(PEAK, 3);
    expect(items[3].glyphScale).toBeGreaterThan(1.4);
    expect(items[3].glyphScale).toBeLessThan(items[4].glyphScale);
    expect(items[5].glyphScale).toBeCloseTo(items[3].glyphScale, 3);
    expect(items[0].glyphScale).toBe(1);
    expect(items[12].glyphScale).toBe(1);
  });

  it('names the pointed icon and stands its title under it', () => {
    const { engine, run, last, named } = harness();
    engine.pointAt(CENTRES[4] + 6);
    run(900);

    expect(named).toEqual([4]);
    // Under the icon where it is DRAWN: the pointer stands 6 px to its right,
    // so the icon has stepped a little to the left of its resting middle.
    const drawn = CENTRES[4] + last().items[4].shift - ORIGIN;
    expect(last().labelX).toBeCloseTo(drawn, 1);
    expect(last().items[4].shift).toBeLessThan(0);
  });

  it('stops asking for frames once the wave has settled', () => {
    const { engine, run, waiting, frames } = harness();
    engine.pointAt(CENTRES[4]);
    run(900);
    const drawn = frames.length;

    expect(waiting()).toBe(0);
    run(500);
    expect(frames.length).toBe(drawn);
  });

  it('names the new icon at once when the pointer glides, the wave catching up', () => {
    const { engine, run, last, named } = harness();
    engine.pointAt(CENTRES[4]);
    run(900);

    engine.pointAt(CENTRES[7]);
    run(FRAME);
    expect(named).toEqual([4, 7]);
    // One frame later the wave is on its way, not there yet.
    expect(last().items[7].glyphScale).toBeLessThan(PEAK - 0.2);
    expect(last().items[4].glyphScale).toBeGreaterThan(1.2);

    run(900);
    expect(largest(last())).toBe(7);
    expect(last().items[7].glyphScale).toBeCloseTo(PEAK, 3);
    expect(last().items[4].glyphScale).toBe(1);
  });

  it('slides the title from one icon to the next without passing it', () => {
    const { engine, run, frames, last } = harness();
    engine.pointAt(CENTRES[4]);
    run(900);
    const from = last().labelX;
    const before = frames.length;

    engine.pointAt(CENTRES[7]);
    run(900);
    const travel = frames.slice(before).map(frame => frame.labelX);

    expect(travel.length).toBeGreaterThan(3);
    travel.reduce((previous, value) => {
      expect(value).toBeGreaterThanOrEqual(previous);
      return value;
    }, from);
    expect(travel[0]).toBeLessThan(CENTRES[6] - ORIGIN);
    expect(travel.at(-1)).toBeCloseTo(CENTRES[7] - ORIGIN, 1);
  });

  it('never draws an icon larger than its large version nor smaller than at rest', () => {
    const { engine, run, frames } = harness();
    engine.pointAt(CENTRES[2]);
    run(120);
    engine.pointAt(CENTRES[11]);
    run(60);
    engine.pointAt(CENTRES[5]);
    run(200);
    engine.pointerGone();
    run(40);
    engine.pointAt(CENTRES[8]);
    run(900);

    for (const frame of frames) {
      expect(frame.engagement).toBeGreaterThanOrEqual(0);
      expect(frame.engagement).toBeLessThanOrEqual(1);
      for (const item of frame.items) {
        expect(item.glyphScale).toBeGreaterThanOrEqual(1);
        expect(item.glyphScale).toBeLessThanOrEqual(PEAK + 1e-9);
      }
    }
  });

  it('brings every icon back to rest and withdraws the title when the pointer leaves', () => {
    const { engine, run, last, named, waiting } = harness();
    engine.pointAt(CENTRES[4]);
    run(900);

    engine.pointerGone();
    run(FRAME * 2);
    // Still settling: the title is on its way out, not gone in a blink.
    expect(last().engagement).toBeGreaterThan(0);
    expect(last().engagement).toBeLessThan(1);

    run(1500);
    expect(isAtRest(last())).toBe(true);
    expect(last().engagement).toBe(0);
    expect(named).toEqual([4, null]);
    expect(waiting()).toBe(0);
  });

  it('rises under the pointer where it comes back in, never from where it left', () => {
    const { engine, run, last } = harness();
    engine.pointAt(CENTRES[2]);
    run(900);
    engine.pointerGone();
    run(1500);

    engine.pointAt(CENTRES[10]);
    run(FRAME);

    expect(largest(last())).toBe(10);
    expect(last().items[2].glyphScale).toBe(1);
    expect(last().labelX).toBeCloseTo(CENTRES[10] - ORIGIN, 1);
  });

  it('reads the row again each time the pointer comes in, never on each move', () => {
    const { engine, run, measures } = harness();
    engine.pointAt(CENTRES[4]);
    engine.pointAt(CENTRES[5]);
    engine.pointAt(CENTRES[6]);
    run(900);
    expect(measures()).toBe(1);

    engine.pointerGone();
    run(1500);
    engine.pointAt(CENTRES[6]);
    expect(measures()).toBe(2);
  });

  it('draws the same wave on the icon the keyboard reaches', () => {
    const { engine, run, last, named } = harness();
    engine.focusOn(5);
    run(900);

    expect(largest(last())).toBe(5);
    expect(last().items[5].glyphScale).toBeCloseTo(PEAK, 3);
    expect(last().items[5].shift).toBe(0);
    expect(named).toEqual([5]);

    engine.focusGone();
    run(1500);
    expect(isAtRest(last())).toBe(true);
    expect(named).toEqual([5, null]);
  });

  it('follows the last one used, and gives the wave back to the other when it goes', () => {
    const { engine, run, last, named } = harness();
    engine.focusOn(2);
    run(900);
    engine.pointAt(CENTRES[9]);
    run(900);
    expect(largest(last())).toBe(9);

    engine.pointerGone();
    run(900);
    expect(largest(last())).toBe(2);
    expect(last().engagement).toBe(1);

    engine.focusOn(3);
    run(900);
    expect(largest(last())).toBe(3);
    expect(named).toEqual([2, 9, 2, 3]);
  });

  it('draws no wave and no title while a menu of the row is open, and resumes after', () => {
    const { engine, run, last, named } = harness();
    engine.pointAt(CENTRES[4]);
    run(900);

    engine.setSuspended(true);
    run(1500);
    expect(isAtRest(last())).toBe(true);
    expect(last().engagement).toBe(0);
    expect(named).toEqual([4, null]);

    engine.pointAt(CENTRES[5]);
    run(900);
    expect(isAtRest(last())).toBe(true);

    engine.setSuspended(false);
    run(900);
    expect(largest(last())).toBe(5);
    expect(named).toEqual([4, null, 5]);
  });

  it('shows the title alone, at once and in place, to a reader who asked for less motion', () => {
    const { engine, run, last, frames, named } = harness();
    engine.setStill(true);
    engine.pointAt(CENTRES[4]);
    run(FRAME);

    expect(isAtRest(last())).toBe(true);
    expect(last().engagement).toBe(1);
    expect(last().labelX).toBe(CENTRES[4] - ORIGIN);
    expect(named).toEqual([4]);

    engine.pointAt(CENTRES[7]);
    run(FRAME);
    expect(last().labelX).toBe(CENTRES[7] - ORIGIN);
    expect(frames.every(isAtRest)).toBe(true);

    engine.pointerGone();
    run(FRAME);
    expect(last().engagement).toBe(0);
    expect(named).toEqual([4, 7, null]);
  });

  it('comes to rest when less motion is asked for while the wave is up', () => {
    const { engine, run, last } = harness();
    engine.pointAt(CENTRES[4]);
    run(900);

    engine.setStill(true);
    run(FRAME);

    expect(isAtRest(last())).toBe(true);
    expect(last().engagement).toBe(1);
  });

  it('adopts the row as it stands after a resize', () => {
    const { engine, run, last, setGeometry } = harness();
    engine.pointAt(CENTRES[4]);
    run(900);

    const moved = CENTRES.map(centre => centre + 300);
    setGeometry({ centres: moved, origin: ORIGIN + 300 });
    engine.remeasure();
    engine.pointAt(moved[4]);
    run(900);

    expect(largest(last())).toBe(4);
    expect(last().labelX).toBeCloseTo(CENTRES[4] - ORIGIN, 1);
  });

  it('does not read a row nothing points at: the next arrival reads it anyway', () => {
    const { engine, run, measures, waiting } = harness();
    engine.remeasure();
    engine.remeasure();
    run(200);

    expect(measures()).toBe(0);
    expect(waiting()).toBe(0);
  });

  it('survives a frame that comes late: the wave lands, it does not jump past', () => {
    const { engine, run, last } = harness();
    engine.pointAt(CENTRES[4]);
    run(FRAME);
    run(4000, 4000);

    expect(last().engagement).toBeLessThanOrEqual(1);
    expect(last().items[4].glyphScale).toBeLessThanOrEqual(PEAK);
    run(900);
    expect(last().items[4].glyphScale).toBeCloseTo(PEAK, 3);
  });

  it('draws nothing in an empty row', () => {
    const { engine, run, frames, named, waiting } = harness({ centres: [], origin: 0 });
    engine.pointAt(50);
    run(900);

    expect(frames.every(frame => frame.items.length === 0)).toBe(true);
    expect(named).toEqual([]);
    expect(waiting()).toBe(0);
  });

  it('cancels its pending frame and draws nothing once disposed', () => {
    const { engine, run, frames, waiting } = harness();
    engine.pointAt(CENTRES[4]);
    expect(waiting()).toBe(1);

    engine.dispose();
    expect(waiting()).toBe(0);
    engine.pointAt(CENTRES[6]);
    run(900);
    expect(frames).toEqual([]);
  });
});

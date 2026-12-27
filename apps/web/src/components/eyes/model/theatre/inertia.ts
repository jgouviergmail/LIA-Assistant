/**
 * What is light arrives after what is heavy: an arm follows the shoulder that took it away, a
 * leaf bends behind the head, and a foot never slides on the floor, it takes small steps.
 */
import { DEGREES, unit as share, within } from '../scene/curves';
import { eased, elastic } from './elastic';
import { outwards, type Side } from './puppet';

export interface Motion {
  readonly x: number;
  readonly y: number;
  readonly lean: number;
  /** How far the trunk bends forward, and how far it has turned, in degrees. */
  readonly bow: number;
  readonly spin: number;
}
/** What the arms, the head and what hangs on it add to their own pose, in degrees. */
export interface Trail {
  readonly raise: Readonly<Record<Side, number>>;
  readonly bend: Readonly<Record<Side, number>>;
  /** Arms that hang swing the other way when the trunk bends, then catch up. */
  readonly forward: number;
  readonly tilt: number;
  readonly nod: number;
  /** How far what hangs is carried away, from -1 to 1 or so. */
  readonly wobble: number;
}

/** How hard a trunk must begin to bend, in degrees a second each second, and how fast it must
 * turn, in degrees a second, for what it carries to be left behind by all it can. */
const BENT = 2400,
  TURNED = 420;

export function createTrail() {
  const late = {
    x: elastic(90, 9),
    y: elastic(150, 11),
    lean: elastic(70, 8),
    top: elastic(120, 5.5),
    bow: elastic(130, 10),
    spin: elastic(110, 10),
  };
  let felt = { x: 0, y: 0, lean: 0, bow: 0, spin: 0, vx: 0, vy: 0, bowing: 0 };
  const trailOf = (free: number): Trail => {
    const x = late.x.value,
      y = late.y.value,
      lean = late.lean.value,
      bow = late.bow.value,
      spin = late.spin.value;
    // what turns throws its arms out a little, whichever way it turns
    const raise = (side: Side) =>
      ((outwards(side) * (x * 0.45 + lean * 0.5) + y * 0.55) * free) / DEGREES + spin * 9 * free;
    const bend = (side: Side) => ((outwards(side) * x * 0.3 + y * 0.35) * free) / DEGREES;
    return {
      raise: { l: raise('l'), r: raise('r') },
      bend: { l: bend('l'), r: bend('r') },
      forward: -bow * 15 * free,
      tilt: (-(x * 0.1 + lean * 0.16) * free) / DEGREES,
      // the head is the last to know the trunk has gone, and the last to know it has stopped
      nod: (within(y, 0.8) * 5 - bow * 5) * free,
      wobble: late.top.value,
    };
  };
  return {
    /** `free` is 0 for a body that holds everything still. */
    step(now: Motion, dt: number, free: number): Trail {
      if (dt <= 0) return trailOf(free);
      const vx = (now.x - felt.x) / dt,
        vy = (now.y - felt.y) / dt;
      const ax = (vx - felt.vx) / dt,
        ay = (vy - felt.vy) / dt,
        swung = (now.lean - felt.lean) / dt;
      late.x.to(within(ax / 60, 1.6), dt);
      late.y.to(within(ay / 60, 1.6), dt);
      late.lean.to(within(swung / 200, 1.2), dt);
      late.top.to(within(swung / 160 + ax / 70, 1.3), dt);
      // a trunk that begins to bend leaves the head and the arms behind; one that turns, whole
      // turns apart, throws them out
      const bowing = (now.bow - felt.bow) / dt,
        turned = now.spin - felt.spin,
        turning = Math.abs(turned) < 90 ? turned / dt : 0;
      late.bow.to(within((bowing - felt.bowing) / dt / BENT, 1.4), dt);
      late.spin.to(Math.min(Math.abs(turning) / TURNED, 1.3), dt);
      felt = { ...now, vx, vy, bowing };
      return trailOf(free);
    },
    /** It was never anywhere else. */
    reset(at: Motion = { x: 0, y: 0, lean: 0, bow: 0, spin: 0 }) {
      felt = { ...at, vx: 0, vy: 0, bowing: 0 };
      for (const one of Object.values(late)) one.set(0);
    },
  };
}

/** The most steps a second a body takes, however fast it goes or turns. They are counted by the
 * second, never by the picture: three turns a second made twenty-nine steps a second of it at
 * sixty pictures, one foot in a picture and the other in the next, and it trembled. */
export const QUICKEST = 9;
/** Nor more than this share of a step in one picture, however long the picture lasted. */
const IN_A_PICTURE = 0.5;

/** Nobody slides: what moves or turns on the floor does it one foot after the other. */
export function createStride() {
  let phase = 0,
    much = 0;
  let was = { x: 0, z: 0, spin: 0 };
  return {
    /** Answers how far it is into a step: -1 on one foot, 1 on the other, 0 standing. */
    step(now: { x: number; z: number; spin: number }, dt: number, planted: boolean): number {
      const turned = Math.abs(now.spin - was.spin),
        gone = Math.hypot(now.x - was.x, now.z - was.z);
      was = { ...now };
      if (dt <= 0) return Math.sin(phase) * much;
      // a whole turn, or a leap, is not walked
      const pace = (turned < 60 ? turned / 34 : 0) + (gone < 0.5 ? gone / 0.16 : 0);
      const hurry = pace / dt;
      much = eased(much, planted ? share(hurry / 3.2) : 0, hurry > 0.4 ? 22 : 9, dt);
      phase += Math.min(pace, QUICKEST * dt, IN_A_PICTURE) * Math.PI;
      return Math.sin(phase) * much;
    },
    reset() {
      phase = much = 0;
      was = { x: 0, z: 0, spin: 0 };
    },
  };
}

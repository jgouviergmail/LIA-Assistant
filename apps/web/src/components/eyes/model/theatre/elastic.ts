/** What follows late, and never snaps: a spring read at any step, and a value that eases. */
import { mix } from '../scene/curves';

/** The longest step an integration is given at once, in seconds. */
export const STEP = 0.004;
/** Past this a page has slept: nothing is carried through it, it is simply where it is asked. */
export const ASLEEP = 1;

export interface Elastic {
  readonly value: number;
  readonly speed: number;
  set(value: number, speed?: number): void;
  to(goal: number, dt: number): number;
}

export function elastic(stiffness: number, damping: number): Elastic {
  let x = 0,
    v = 0;
  return {
    get value() {
      return x;
    },
    get speed() {
      return v;
    },
    set(value, speed = 0) {
      x = value;
      v = speed;
    },
    to(goal, dt) {
      if (dt >= ASLEEP) {
        x = goal;
        v = 0;
        return x;
      }
      const count = Math.max(1, Math.ceil(dt / STEP));
      const h = dt / count;
      for (let i = 0; i < count; i += 1) {
        v += (stiffness * (goal - x) - damping * v) * h;
        x += v * h;
      }
      return x;
    },
  };
}

/** A value on its way to another: `pace` is how many times a second the gap is divided by e. */
export const eased = (from: number, to: number, pace: number, dt: number) =>
  mix(from, to, 1 - Math.exp(-dt * pace));

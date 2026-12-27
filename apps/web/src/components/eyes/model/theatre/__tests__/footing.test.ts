/**
 * Where a body stands (`puppet.ts`, `inertia.ts`): on the foot that carries it while it is on
 * the floor, between its two feet once it has left it; and when it goes or turns on the floor,
 * one foot after the other, never faster than feet can step.
 */
import { describe, expect, it } from 'vitest';
import { bodyOf } from '../../__tests__/published';
import { createStride, QUICKEST } from '../inertia';
import { onSide, STANDING, type Ask, type Side } from '../puppet';
import { seen, type Vector } from '../space';

const FRAME = 1 / 60;
const BOULON = bodyOf({ character: 'boulon3d', variant: 'male' });
const apart = (a: Vector, b: Vector) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
const most = (values: readonly number[]) => Math.max(...values.map(Math.abs));

describe('a body in the air', () => {
  const { anatomy, puppet } = BOULON;
  /** Its legs spread, bent a little forward: the middle of a leap. */
  const leaping = (spin: number, high: number): Ask => ({
    ...STANDING,
    at: [0, 0, high],
    bow: 4,
    spin,
    legs: { l: { pitch: 0, out: 32, lift: 0 }, r: { pitch: 0, out: 32, lift: 0 } },
  });
  const middleOf = (ask: Ask) => seen(puppet(ask).torso, [0, 0, anatomy.middle]);
  /** The furthest its middle goes from one pose to the next. */
  const lurch = (poses: readonly Ask[]) =>
    most(poses.slice(1).map((ask, i) => apart(middleOf(ask), middleOf(poses[i]))));
  const round = (high: number) => Array.from({ length: 61 }, (_, i) => leaping(i * 6, high));

  it('turns all the way round between its two feet, carried by neither', () => {
    // carried by the higher of two soles that touch nothing, Boulon went a fifth of its height
    // aside in three pictures of its victory leap, when the other sole came higher (measured
    // 2026-12-22: 0.45 units)
    expect(lurch(round(0.6))).toBeLessThan(0.02);
  });

  it('leaves the floor, and comes back to it, without a start', () => {
    const rising = Array.from({ length: 41 }, (_, i) => leaping(40, i * 0.01));
    // each pose is a hundredth of a unit higher than the one before
    expect(lurch(rising)).toBeLessThan(0.03);
  });
});

describe('a body on the floor', () => {
  const { anatomy, puppet } = BOULON;
  const soleOf = (ask: Ask, side: Side): Vector => {
    const { legs } = anatomy.build,
      foot = puppet(ask).feet[side];
    if (!legs || !foot) throw new Error('Boulon stands on two feet');
    return seen(foot, onSide(legs.foot, side));
  };

  it('still stands on the foot it leans over, the other leaving the floor with it', () => {
    for (const lean of [8, -8]) {
      const ask: Ask = { ...STANDING, lean };
      const heights = [soleOf(ask, 'l')[2], soleOf(ask, 'r')[2]];
      expect(Math.min(...heights)).toBeCloseTo(0, 3);
      expect(Math.max(...heights)).toBeGreaterThan(0.01);
    }
  });
});

describe('a body that goes on the floor', () => {
  /** How it steps while it turns on the spot at that pace, in degrees a second. */
  const turning = (pace: number, frame: number, seconds = 2) => {
    const stride = createStride();
    const shown: number[] = [];
    for (let i = 1; i * frame <= seconds + 1e-9; i += 1)
      shown.push(stride.step({ x: 0, z: 0, spin: pace * i * frame }, frame, true));
    return shown;
  };
  /** How many times it went from one foot to the other. */
  const steps = (shown: readonly number[]) =>
    shown.filter((step, i) => i > 0 && step * shown[i - 1] < 0).length;

  it('takes its steps by the second, never by the picture', () => {
    // three turns a second, as a spring wound too far: it stepped fifteen times a second at
    // thirty pictures, twenty-nine at sixty, and trembled from one picture to the next
    const seconds = 2;
    const counts = [1 / 30, FRAME, 1 / 120].map(frame => steps(turning(1000, frame, seconds)));
    for (const count of counts) expect(Math.abs(count - QUICKEST * seconds)).toBeLessThanOrEqual(1);
  });

  it('is never on one foot in a picture and on the other in the next', () => {
    const shown = turning(1000, FRAME);
    expect(most(shown)).toBeGreaterThan(0.9);
    expect(most(shown.slice(1).map((step, i) => step - shown[i]))).toBeLessThan(0.5);
  });

  it('walks as it did when it has the time to', () => {
    // a third of a turn a second: three steps and a half a second, well under what feet can do
    const count = steps(turning(120, FRAME));
    expect(count).toBeGreaterThanOrEqual(6);
    expect(count).toBeLessThanOrEqual(8);
    expect(count).toBeLessThan(QUICKEST);
  });

  it('takes no step for a whole turn made at once, nor in the air', () => {
    const stride = createStride();
    stride.step({ x: 0, z: 0, spin: 0 }, FRAME, true);
    expect(stride.step({ x: 0, z: 0, spin: 360 }, FRAME, true)).toBeCloseTo(0, 9);
    const flown = createStride();
    const shown = Array.from({ length: 60 }, (_, i) =>
      flown.step({ x: 0, z: 0, spin: 1000 * (i + 1) * FRAME }, FRAME, false)
    );
    expect(most(shown)).toBeCloseTo(0, 9);
  });
});

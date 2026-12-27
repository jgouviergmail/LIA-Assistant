/**
 * How a scene writes a movement: one short string a track, its keys in the order of time.
 *
 *   `0:0 0.4:12s 1.2:12 1.5:0`   at 0 s nothing, at 0.4 s twelve, held, then back
 *
 * The letter after a value says how that key is ARRIVED at (`EASES`); none is a plain ease in
 * and out. A string that cannot be read is an error the day it is written: every scene is read
 * by the tests.
 */
import { between, mix, smooth } from '../scene/curves';

const past = (x: number, by: number) => 1 + (by + 1) * (x - 1) ** 3 + by * (x - 1) ** 2;

export const EASES = {
  '': smooth,
  /** Quick first, then it settles. */
  o: (x: number) => 1 - (1 - x) ** 3,
  /** Slow first, then it goes. */
  i: (x: number) => x * x * x,
  /** What falls, and what is thrown up. */
  q: (x: number) => x * x,
  p: (x: number) => x * (2 - x),
  l: (x: number) => x,
  /** A little past its mark, then back on it. */
  b: (x: number) => past(x, 1.70158),
  /** At once, when the time comes. */
  h: (x: number) => (x >= 1 ? 1 : 0),
  /** Through its keys without stopping at each, as a hand does (see `through`). */
  c: (x: number) => x,
  /** Starts and ends gently, a little past its mark in between. */
  s: (x: number) => (x < 0.68 ? 1.07 * smooth(x / 0.68) : 1.07 - 0.07 * smooth((x - 0.68) / 0.32)),
} as const satisfies Record<string, (x: number) => number>;
type Ease = keyof typeof EASES;

export interface Key {
  readonly t: number;
  readonly v: number;
  readonly ease: Ease;
}
const KEY = /^(-?[\d.]+):(-?[\d.]+)([a-z]?)$/;
const isEase = (letter: string): letter is Ease => letter in EASES;

export function readTrack(written: string): readonly Key[] {
  const keys = written
    .trim()
    .split(/\s+/)
    .map(word => {
      const [, t, v, ease] = KEY.exec(word) ?? [];
      const key = { t: Number(t), v: Number(v), ease: ease ?? '?' };
      if (!Number.isFinite(key.t) || !Number.isFinite(key.v) || !isEase(key.ease))
        throw new Error(`a key nobody can read: ${word}`);
      return { t: key.t, v: key.v, ease: key.ease };
    });
  keys.forEach((key, i) => {
    if (i > 0 && key.t < keys[i - 1].t) throw new Error(`keys out of order: ${written}`);
  });
  return keys;
}

/** The speed at which a track goes through one of its keys; at a turn it rests. */
function slopeAt(keys: readonly Key[], i: number, gliding: boolean): number {
  const before = keys[i - 1],
    next = keys[i + 1];
  if (!gliding || !before || !next || next.ease !== 'c') return 0;
  if ((keys[i].v - before.v) * (next.v - keys[i].v) <= 0) return 0;
  return (next.v - before.v) / (next.t - before.t);
}
function through(keys: readonly Key[], i: number, t: number): number {
  const a = keys[i - 1],
    b = keys[i];
  const span = b.t - a.t,
    u = (t - a.t) / span;
  const u2 = u * u,
    u3 = u2 * u;
  return (
    (2 * u3 - 3 * u2 + 1) * a.v +
    (u3 - 2 * u2 + u) * span * slopeAt(keys, i - 1, a.ease === 'c') +
    (3 * u2 - 2 * u3) * b.v +
    (u3 - u2) * span * slopeAt(keys, i, true)
  );
}

export function valueAt(keys: readonly Key[], t: number): number {
  if (t <= keys[0].t) return keys[0].v;
  for (let i = 1; i < keys.length; i += 1) {
    const b = keys[i];
    if (t >= b.t) continue;
    if (b.ease === 'c') return through(keys, i, t);
    const a = keys[i - 1];
    return a.v + (b.v - a.v) * EASES[b.ease]((t - a.t) / (b.t - a.t));
  }
  return keys[keys.length - 1].v;
}

/** Where something thrown or hopping is between two instants, `high` above the straight line. */
export function arc(
  t: number,
  from: readonly [at: number, place: readonly [number, number, number]],
  to: readonly [at: number, place: readonly [number, number, number]],
  high: number
): [number, number, number] {
  const x = between(t, from[0], to[0]);
  return [
    mix(from[1][0], to[1][0], x),
    mix(from[1][1], to[1][1], x) + high * 4 * x * (1 - x),
    mix(from[1][2], to[1][2], x),
  ];
}

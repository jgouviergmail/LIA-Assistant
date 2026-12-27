/**
 * The ways a jointed toy moves, as little scores one puts together. It owns no knee and
 * nothing of it stretches: it hops, it rocks from one foot to the other, its legs give a little
 * before it jumps and when it lands.
 */
import { unit as share } from '../scene/curves';
import type { BodyNumber } from './numbers';

/** The numbers of a body, as tracks. */
export type Moves = Readonly<Partial<Record<BodyNumber, string>>>;

const n = (value: number) => String(Math.round(value * 1000) / 1000);

/** Several scores played together: the keys of each number, in the order of time. */
export function together(...scores: readonly Moves[]): Moves {
  const all = new Map<string, { at: number; order: number; word: string }[]>();
  let order = 0;
  for (const score of scores)
    for (const [name, track] of Object.entries(score))
      for (const word of track.trim().split(/\s+/)) {
        const keys = all.get(name) ?? [];
        keys.push({ at: parseFloat(word), order: (order += 1), word });
        all.set(name, keys);
      }
  return Object.fromEntries(
    [...all].map(([name, keys]) => [
      name,
      keys
        .sort((a, b) => a.at - b.at || a.order - b.order)
        .map(key => key.word)
        .join(' '),
    ])
  );
}

export interface HopOptions {
  /** From where to where, across the stage or towards the viewer. */
  readonly x?: readonly [from: number, to: number];
  readonly z?: readonly [from: number, to: number];
  /** How far the legs spread in the air. */
  readonly legs?: number;
  /** Nothing before it: it follows another hop. */
  readonly chained?: boolean;
}

/** One hop: the legs give, the body leaves the floor, the legs give again. */
export function hop(leaves: number, lands: number, high: number, o: HopOptions = {}): Moves {
  const middle = (leaves + lands) / 2,
    hard = Math.max(share(high / 0.45), 0.25);
  const gathers = o.chained
    ? { press: '', sink: '' }
    : {
        press: `${n(leaves - 0.2)}:0 ${n(leaves - 0.05)}:${n(0.45 + 0.55 * hard)} `,
        sink: `${n(leaves - 0.16)}:0 ${n(leaves)}:${n(0.9 * hard)} `,
      };
  const lands_ = {
    press: `${n(lands)}:0 ${n(lands + 0.06)}:${n(0.4 + 0.6 * hard)}o ${n(lands + 0.28)}:0`,
    sink: `${n(lands + 0.02)}:0 ${n(lands + 0.11)}:${n(hard)}o ${n(lands + 0.34)}:0`,
  };
  const open = `${n(leaves)}:0 ${n(middle)}:${n(o.legs ?? 0)} ${n(lands - 0.02)}:${n((o.legs ?? 0) * 0.25)} ${n(lands + 0.02)}:0`;
  return {
    y: `${n(leaves)}:0 ${n(middle)}:${n(high)}p ${n(lands)}:0q`,
    press: `${gathers.press}${n(leaves + 0.04)}:0o ${lands_.press}`,
    sink: `${gathers.sink}${n(leaves + 0.09)}:0o ${lands_.sink}`,
    ...(o.x && { x: `${n(leaves)}:${n(o.x[0])} ${n(lands)}:${n(o.x[1])}l` }),
    ...(o.z && { z: `${n(leaves)}:${n(o.z[0])} ${n(lands)}:${n(o.z[1])}l` }),
    ...(o.legs && { outL: open, outR: open }),
  };
}

/** A run of hops across the stage, each landing feeding the next. */
export function run(
  begins: number,
  stops: readonly number[],
  { each = 0.3, pause = 0.06, high = 0.16 } = {}
): Moves {
  return together(
    ...stops.slice(1).map((x, i) => {
      const leaves = begins + i * (each + pause);
      return hop(leaves, leaves + each, high, { x: [stops[i], x], chained: i > 0 });
    })
  );
}

/** Back and forth between two values, `each` seconds a side, from rest and back to rest. */
export function rocking(
  from: number,
  to: number,
  each: number,
  a: number,
  b: number,
  rest = 0
): string {
  const count = Math.max(Math.round((to - from) / each), 1);
  const keys = Array.from(
    { length: count - 1 },
    (_, i) => `${n(from + (i + 1) * each)}:${i % 2 ? b : a}`
  );
  return [`${n(from)}:${rest}`, ...keys, `${n(to)}:${rest}`].join(' ');
}

/** The same between two values, without ever resting on the way. */
export function beating(from: number, to: number, each: number, a: number, b: number): string {
  const count = Math.max(Math.round((to - from) / each), 1);
  return Array.from({ length: count + 1 }, (_, i) => `${n(from + i * each)}:${i % 2 ? b : a}`).join(
    ' '
  );
}

/** The same numbers on both sides. */
export const bothSides = <K extends 'raise' | 'bend' | 'forward' | 'wrist' | 'out' | 'pitch'>(
  name: K,
  track: string
): Moves => ({ [`${name}L`]: track, [`${name}R`]: track });

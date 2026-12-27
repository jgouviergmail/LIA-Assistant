/**
 * A scene is written in BIP's room: across, high, near. This brings each of its places to the
 * same place of another body: its eyes to its eyes, its belly to its belly, and what stands
 * before BIP's chest before that one's, whatever the shape of it.
 */
import { mix, smooth, unit as share } from '../scene/curves';
import { frontAt, type Anatomy, type Marks, type RingShape } from './anatomy';
import { BIP_FRONT } from './bip-front';
import type { Volume } from './volume';

/** A place of a scene: to the viewer's right, above the floor, towards the viewer. */
export type Place = readonly [across: number, high: number, near: number];

/** BIP's own marks, the ones every scene was written with. */
export const BIP_MARKS: Marks = {
  belly: 0.62,
  mouth: 1.016,
  eyes: 1.3395,
  brows: 1.605,
  top: 2.17,
};
export const BIP_HALF = 1.12;
const ladder = (m: Marks) => [0, m.belly, m.mouth, m.eyes, m.brows, m.top] as const;
const BIP_LADDER = ladder(BIP_MARKS);

/** How far BIP's front comes at one place of the picture: `null` beside him. */
export function bipFrontAt(across: number, high: number): number | null {
  const { step, rows } = BIP_FRONT;
  const gx = Math.abs(across) / step,
    gz = high / step;
  const i = Math.floor(gx),
    j = Math.floor(gz);
  let total = 0,
    weight = 0;
  for (const [di, wi] of [
    [0, 1 - (gx - i)],
    [1, gx - i],
  ])
    for (const [dj, wj] of [
      [0, 1 - (gz - j)],
      [1, gz - j],
    ]) {
      const value = rows[j + dj]?.[i + di] ?? null;
      if (value === null) continue;
      total += value * wi * wj;
      weight += wi * wj;
    }
  // beside him: what little is there belongs to the neighbouring squares
  return weight < 0.5 ? null : total / weight / 100;
}

/** Orbit's ring is in front of its belly: what would cross it stands on it instead. */
function onRing(ring: RingShape, [x, high, near]: Place): Place {
  const along = Math.min(Math.abs(x) / ring.radius, 1);
  const inwards = Math.sqrt(1 - along * along) * ring.radius;
  const its = { high: ring.middle[2] - inwards * ring.down, near: inwards * ring.near };
  const close =
    smooth((0.5 - Math.abs(near - its.near)) / 0.2) *
    smooth((0.5 - Math.abs(high - its.high)) / 0.2) *
    smooth((ring.radius * 0.88 - Math.abs(x)) / 0.1);
  if (close < 0.01) return [x, high, near];
  return [x, mix(high, Math.max(high, its.high + 0.26), close), mix(near, its.near + 0.02, close)];
}

export type Fit = (place: Place) => Place;

export function createFit(anatomy: Anatomy, trunk: readonly Volume[]): Fit {
  if (anatomy.name === 'bip') return place => place;
  const { marks, half, face, ring } = anatomy;
  const own = ladder(marks);
  const height = (high: number) => {
    if (high <= 0) return high;
    for (let i = 1; i < own.length; i += 1)
      if (high <= BIP_LADDER[i])
        return mix(
          own[i - 1],
          own[i],
          (high - BIP_LADDER[i - 1]) / (BIP_LADDER[i] - BIP_LADDER[i - 1])
        );
    return high - BIP_MARKS.top + marks.top;
  };
  const width = (x: number, high: number) => {
    const aside = Math.abs(x);
    if (aside > BIP_HALF) return Math.sign(x) * (half + aside - BIP_HALF);
    const onFace = smooth((0.75 - aside) / 0.35) * smooth((high - 0.85) / 0.15);
    return x * mix(half / BIP_HALF, face, onFace);
  };
  return ([x, high, near]) => {
    const across = width(x, high),
      up = height(high);
    if (near < 0.25) return [across, up, near];
    const was = bipFrontAt(x, high),
      is = frontAt(trunk, across, up);
    let shift = 0;
    if (is !== null) shift = was === null ? Math.max(is - 0.45, 0) : is - was;
    const placed: Place = [across, up, near + shift * share((near - 0.25) / 0.2)];
    return ring ? onRing(ring, placed) : placed;
  };
}

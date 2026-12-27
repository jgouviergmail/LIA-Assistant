/**
 * Points, turns and frames, for bodies made of rigid parts. A frame only turns and moves: no
 * part can be stretched by it, by construction.
 *
 * The room is the model's: X to the viewer's right, Y away from the viewer, Z up.
 */
import type { Matrix } from '../matrix';
import { DEGREES } from '../scene/curves';

export type Vector = readonly [number, number, number];
/** Three rows of three numbers. */
export type Turn = readonly [
  number,
  number,
  number,
  number,
  number,
  number,
  number,
  number,
  number,
];

export const NOWHERE: Vector = [0, 0, 0];
export const plus = (a: Vector, b: Vector): Vector => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
export const minus = (a: Vector, b: Vector): Vector => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
export const times = (a: Vector, k: number): Vector => [a[0] * k, a[1] * k, a[2] * k];
export const dot = (a: Vector, b: Vector) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
export const cross = (a: Vector, b: Vector): Vector => [
  a[1] * b[2] - a[2] * b[1],
  a[2] * b[0] - a[0] * b[2],
  a[0] * b[1] - a[1] * b[0],
];
export const length = (a: Vector) => Math.hypot(a[0], a[1], a[2]);
export const unit = (a: Vector): Vector => times(a, 1 / Math.max(length(a), 1e-9));
export const blend = (a: Vector, b: Vector, t: number): Vector => [
  a[0] + (b[0] - a[0]) * t,
  a[1] + (b[1] - a[1]) * t,
  a[2] + (b[2] - a[2]) * t,
];

export const UPRIGHT: Turn = [1, 0, 0, 0, 1, 0, 0, 0, 1];
export const turned = (m: Turn, v: Vector): Vector => [
  m[0] * v[0] + m[1] * v[1] + m[2] * v[2],
  m[3] * v[0] + m[4] * v[1] + m[5] * v[2],
  m[6] * v[0] + m[7] * v[1] + m[8] * v[2],
];
export const unturned = (m: Turn, v: Vector): Vector => [
  m[0] * v[0] + m[3] * v[1] + m[6] * v[2],
  m[1] * v[0] + m[4] * v[1] + m[7] * v[2],
  m[2] * v[0] + m[5] * v[1] + m[8] * v[2],
];
/** `a` after `b`. */
export const after = (a: Turn, b: Turn): Turn => [
  a[0] * b[0] + a[1] * b[3] + a[2] * b[6],
  a[0] * b[1] + a[1] * b[4] + a[2] * b[7],
  a[0] * b[2] + a[1] * b[5] + a[2] * b[8],
  a[3] * b[0] + a[4] * b[3] + a[5] * b[6],
  a[3] * b[1] + a[4] * b[4] + a[5] * b[7],
  a[3] * b[2] + a[4] * b[5] + a[5] * b[8],
  a[6] * b[0] + a[7] * b[3] + a[8] * b[6],
  a[6] * b[1] + a[7] * b[4] + a[8] * b[7],
  a[6] * b[2] + a[7] * b[5] + a[8] * b[8],
];

/** The top goes to the viewer's right, in degrees as everything a scene says. */
export function leaning(degrees: number): Turn {
  const c = Math.cos(degrees * DEGREES),
    s = Math.sin(degrees * DEGREES);
  return [c, 0, s, 0, 1, 0, -s, 0, c];
}
/** The top comes towards the viewer. */
export function bowing(degrees: number): Turn {
  const c = Math.cos(degrees * DEGREES),
    s = Math.sin(degrees * DEGREES);
  return [1, 0, 0, 0, c, -s, 0, s, c];
}
/** The front turns to the viewer's right. */
export function spinning(degrees: number): Turn {
  const c = Math.cos(degrees * DEGREES),
    s = Math.sin(degrees * DEGREES);
  return [c, -s, 0, s, c, 0, 0, 0, 1];
}
export function around(axis: Vector, degrees: number): Turn {
  const [x, y, z] = unit(axis),
    c = Math.cos(degrees * DEGREES),
    s = Math.sin(degrees * DEGREES),
    t = 1 - c;
  return [
    t * x * x + c,
    t * x * y - s * z,
    t * x * z + s * y,
    t * x * y + s * z,
    t * y * y + c,
    t * y * z - s * x,
    t * x * z - s * y,
    t * y * z + s * x,
    t * z * z + c,
  ];
}

/** The smallest turn that takes one direction to another. */
export function arcTo(from: Vector, to: Vector): Turn {
  const c = dot(from, to);
  if (c < -0.9995) return around(Math.abs(from[1]) < 0.9 ? cross(from, [0, 1, 0]) : [1, 0, 0], 180);
  const [x, y, z] = cross(from, to),
    k = 1 / (1 + c);
  return [
    x * x * k + c,
    x * y * k - z,
    x * z * k + y,
    x * y * k + z,
    y * y * k + c,
    y * z * k - x,
    x * z * k - y,
    y * z * k + x,
    z * z * k + c,
  ];
}

/** A turn half way between two, which are never opposite. */
export function halfway(a: Turn, b: Turn): Turn {
  const up = unit([a[2] + b[2], a[5] + b[5], a[8] + b[8]]);
  const across: Vector = [a[0] + b[0], a[3] + b[3], a[6] + b[6]];
  const x = unit(minus(across, times(up, dot(across, up))));
  const y = cross(up, x);
  return [x[0], y[0], up[0], x[1], y[1], up[1], x[2], y[2], up[2]];
}

/** The direction a share of the way from one to the other, along the shortest arc. */
export function towards(a: Vector, b: Vector, share: number): Vector {
  const angle = Math.acos(Math.min(Math.max(dot(a, b), -1), 1));
  if (angle < 1e-4) return b;
  if (angle > Math.PI - 1e-3) return unit(blend(a, b, share));
  const s = Math.sin(angle);
  return unit(
    plus(times(a, Math.sin((1 - share) * angle) / s), times(b, Math.sin(share * angle) / s))
  );
}

/** Where a rigid part is: a point `p` of the model at rest is seen at `turn · p + at`. */
export interface Frame {
  readonly turn: Turn;
  readonly at: Vector;
}
export const AT_REST: Frame = { turn: UPRIGHT, at: NOWHERE };
export const seen = (f: Frame, p: Vector): Vector => plus(turned(f.turn, p), f.at);
/** The same point, back in the frame of the part at rest. */
export const home = (f: Frame, p: Vector): Vector => unturned(f.turn, minus(p, f.at));
/** A part turned around one of its own points, which now stands at `where`. */
export const pinned = (turn: Turn, point: Vector, where: Vector): Frame => ({
  turn,
  at: minus(where, turned(turn, point)),
});
export const shifted = (f: Frame, by: Vector): Frame => ({ turn: f.turn, at: plus(f.at, by) });

const EVEN: Vector = [1, 1, 1];
/** Write a frame as the rows the graphics card reads, its three axes scaled when a body is soft. */
export function writeFrame(out: Matrix, f: Frame, scale: Vector = EVEN): Matrix {
  for (let row = 0; row < 3; row += 1) {
    for (let column = 0; column < 3; column += 1)
      out[row * 4 + column] = f.turn[row * 3 + column] * scale[column];
    out[row * 4 + 3] = f.at[row];
  }
  return out;
}
/** A point carried by those rows. */
export const carriedBy = (m: Readonly<Matrix>, p: Vector): Vector => [
  m[0] * p[0] + m[1] * p[1] + m[2] * p[2] + m[3],
  m[4] * p[0] + m[5] * p[1] + m[6] * p[2] + m[7],
  m[8] * p[0] + m[9] * p[1] + m[10] * p[2] + m[11],
];

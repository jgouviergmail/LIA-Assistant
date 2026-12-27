/**
 * The volumes of a body, measured once on its model: how far any point of the room is from its
 * head, its trunk or its feet. A limb, a thing one holds and a small companion that climbs all
 * ask the same question, so nothing goes through anything.
 */
import type { BodyHeader, Geometry } from '../geometry-file';
import { AT_REST, dot, home, minus, plus, times, unit, type Frame, type Vector } from './space';

export interface Volume {
  readonly low: Vector;
  readonly dims: Vector;
  readonly step: number;
  /** Counts of one unit of the model, in a byte of the grid. */
  readonly unit: number;
  readonly data: Int8Array;
}

/** Every part of the body that has a volume, by the name of its bone. */
export function readVolumes({ header, grids }: Geometry<BodyHeader>): Record<string, Volume> {
  const { step, unit: counts, of } = header.volumes;
  return Object.fromEntries(
    Object.entries(of).map(([bone, { low, dims, first }]) => [
      bone,
      {
        low,
        dims,
        step,
        unit: counts,
        data: grids.subarray(first, first + dims[0] * dims[1] * dims[2]),
      },
    ])
  );
}

/** Signed distance to a volume from a point of its own frame at rest: negative inside. */
export function distance(volume: Volume, p: Vector): number {
  const { low, dims, step, data } = volume;
  const gx = (p[0] - low[0]) / step,
    gy = (p[1] - low[1]) / step,
    gz = (p[2] - low[2]) / step;
  const cx = Math.min(Math.max(gx, 0), dims[0] - 1.001),
    cy = Math.min(Math.max(gy, 0), dims[1] - 1.001),
    cz = Math.min(Math.max(gz, 0), dims[2] - 1.001);
  const ix = Math.floor(cx),
    iy = Math.floor(cy),
    iz = Math.floor(cz);
  const fx = cx - ix,
    fy = cy - iy,
    fz = cz - iz;
  const nx = dims[0],
    up = nx * dims[1];
  const at = ix + nx * iy + up * iz;
  const row = (k: number) => data[k] + (data[k + 1] - data[k]) * fx;
  const near = row(at) + (row(at + nx) - row(at)) * fy;
  const far = row(at + up) + (row(at + up + nx) - row(at + up)) * fy;
  const inside = (near + (far - near) * fz) / volume.unit;
  const away = Math.hypot(gx - cx, gy - cy, gz - cz);
  return away > 0 ? inside + away * step : inside;
}

/** A volume where the body now holds it. */
export interface Obstacle {
  readonly volume: Volume;
  readonly frame: Frame;
}

export function clearance(obstacles: readonly Obstacle[], p: Vector): number {
  let best = 9;
  for (const one of obstacles) best = Math.min(best, distance(one.volume, home(one.frame, p)));
  return best;
}

const REACH = 0.02;
/** The way out of what is nearest. */
export function wayOut(obstacles: readonly Obstacle[], p: Vector, reach = REACH): Vector {
  const along = (axis: 0 | 1 | 2) => {
    const by: [number, number, number] = [0, 0, 0];
    by[axis] = reach;
    return clearance(obstacles, plus(p, by)) - clearance(obstacles, minus(p, by));
  };
  return unit([along(0), along(1), along(2)]);
}

/** Bring a ball out of everything it would cross. */
export function pushedOut(
  obstacles: readonly Obstacle[],
  p: Vector,
  radius: number,
  rounds = 5
): Vector {
  let at = p;
  for (let i = 0; i < rounds; i += 1) {
    const missing = radius - clearance(obstacles, at);
    if (missing < 0.002) return at;
    at = plus(at, times(wayOut(obstacles, at), missing));
  }
  return at;
}

/** Directions spread evenly all around. */
const COMPASS: readonly Vector[] = Array.from({ length: 90 }, (_, i) => {
  const z = 1 - (2 * (i + 0.5)) / 90,
    r = Math.sqrt(1 - z * z);
  return [r * Math.cos(i * 2.39996), r * Math.sin(i * 2.39996), z];
});

/** Points of the skin, the furthest in each direction: what may touch the floor. */
export function hullOf(volume: Volume): readonly Vector[] {
  const { data, dims, step, low } = volume;
  const skin: Vector[] = [];
  for (let i = 0; i < data.length; i += 1) {
    const d = data[i] / volume.unit;
    if (Math.abs(d) > step * 0.6) continue;
    const row = Math.floor(i / dims[0]);
    const p: Vector = [
      low[0] + (i % dims[0]) * step,
      low[1] + (row % dims[1]) * step,
      low[2] + Math.floor(row / dims[1]) * step,
    ];
    skin.push(minus(p, times(wayOut([{ volume, frame: AT_REST }], p), d)));
  }
  const found = new Set<Vector>();
  for (const way of COMPASS) {
    let best = -Infinity,
      at: Vector | null = null;
    for (const p of skin) {
      const far = dot(p, way);
      if (far > best) {
        best = far;
        at = p;
      }
    }
    if (at) found.add(at);
  }
  return [...found];
}

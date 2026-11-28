/**
 * Furniture drawn in its own frame, whichever way it was turned: `x` along its front, `y` from
 * its back to its front, `z` up.
 *
 * A piece lying along x (facing south or north) is drawn as it is written. A piece lying along y
 * (facing east or west: a stage opening east, a row of seats looking west) is drawn through an
 * exchange of the two ground axes: what faced south faces east and what faced east faces south,
 * so the two faces the camera sees stay the two faces the drawing paints (a rotation would hand
 * the camera a face nobody painted). The piece reads as its own mirror, which symmetric furniture
 * never shows; its decoration is mirrored with it, its lettering is not.
 */
import { project } from '../geometry';
import type { Point, WorldProp } from '../types';
import type { Painter } from './painter';

type Draw = (c: CanvasRenderingContext2D) => void;

export interface Oriented {
  readonly ctx: CanvasRenderingContext2D;
  /** The piece's measures in its own frame: along its front, and from its back to its front. */
  readonly width: number;
  readonly depth: number;
  at(x: number, y: number, z?: number): Point;
  box(x: number, y: number, z: number, w: number, d: number, h: number, color: string): void;
  softBox(
    x: number,
    y: number,
    z: number,
    w: number,
    d: number,
    h: number,
    color: string,
    bevel?: number
  ): void;
  surface(x: number, y: number, z: number, w: number, d: number, color: string): void;
  /** A flat face across the piece (`side` false) or along it (`side` true). */
  panel(x: number, y: number, z: number, w: number, h: number, color: string, side?: boolean): void;
  polygon(points: Point[], fill: string): void;
  /** Decoration in the plane of the piece's front, at (x, y, z), mirrored with the piece. */
  onFront(x: number, y: number, z: number, draw: Draw): void;
  /** Lettering in the plane of the piece's front, read left to right whichever way it faces. */
  onLettering(x: number, y: number, z: number, draw: Draw): void;
}

/** Whether a piece is drawn through the exchange of its ground axes: it lies along y. */
export function facesEast(o: Pick<WorldProp, 'facing'>): boolean {
  return o.facing === 0 || o.facing === 2;
}

/** A point of a piece's own frame, as an offset from its corner in the World. */
export function orientedOffset(o: Pick<WorldProp, 'facing'>, x: number, y: number): Point {
  return facesEast(o) ? { x: y, y: x } : { x, y };
}

/** A piece's measures in its own frame. */
export function ownMeasures(o: Pick<WorldProp, 'facing' | 'width' | 'depth'>): {
  width: number;
  depth: number;
} {
  return facesEast(o) ? { width: o.depth, depth: o.width } : { width: o.width, depth: o.depth };
}

function skewed(p: Painter, origin: Point, [a, b]: readonly [number, number], draw: Draw): void {
  const c = p.ctx;
  c.save();
  c.translate(origin.x, origin.y);
  c.transform(a, b, 0, 1, 0, 0);
  draw(c);
  c.restore();
}

export function oriented(p: Painter, o: WorldProp): Oriented {
  const { width, depth } = ownMeasures(o);
  if (!facesEast(o)) {
    const at = (x: number, y: number, z = 0) => project({ x, y }, z);
    return {
      ctx: p.ctx,
      width,
      depth,
      at,
      box: (x, y, z, w, d, h, color) => p.box(x, y, z, w, d, h, color),
      softBox: (x, y, z, w, d, h, color, bevel) => p.softBox(x, y, z, w, d, h, color, bevel),
      surface: (x, y, z, w, d, color) => p.surface(x, y, z, w, d, color),
      panel: (x, y, z, w, h, color, side = false) => p.panel(x, y, z, w, h, color, side),
      polygon: (points, fill) => p.polygon(points, fill),
      onFront: (x, y, z, draw) => skewed(p, at(x, y, z), [1, 0.5], draw),
      onLettering: (x, y, z, draw) => skewed(p, at(x, y, z), [1, 0.5], draw),
    };
  }
  const at = (x: number, y: number, z = 0) => project({ x: y, y: x }, z);
  return {
    ctx: p.ctx,
    width,
    depth,
    at,
    box: (x, y, z, w, d, h, color) => p.box(y, x, z, d, w, h, color),
    softBox: (x, y, z, w, d, h, color, bevel) => p.softBox(y, x, z, d, w, h, color, bevel),
    surface: (x, y, z, w, d, color) => p.surface(y, x, z, d, w, color),
    panel: (x, y, z, w, h, color, side = false) => p.panel(y, x, z, w, h, color, !side),
    polygon: (points, fill) => p.polygon(points, fill),
    onFront: (x, y, z, draw) => skewed(p, at(x, y, z), [-1, -0.5], draw),
    onLettering: (x, y, z, draw) => skewed(p, at(x, y, z), [1, -0.5], draw),
  };
}

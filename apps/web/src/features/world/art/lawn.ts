import { project } from '../geometry';
import type { Point } from '../types';

function lattice(x: number, y: number, seed: number): number {
  let value = Math.imul(x + seed * 7919, 374761393) ^ Math.imul(y - seed * 104729, 668265263);
  value = Math.imul(value ^ (value >>> 13), 1274126177);
  return ((value ^ (value >>> 16)) >>> 0) / 4294967295;
}
/** Smooth value noise in world tiles: broad drifts, never a step between two cells. */
export function lawnField(x: number, y: number, scale: number, seed: number): number {
  const fx = x / scale,
    fy = y / scale;
  const ix = Math.floor(fx),
    iy = Math.floor(fy);
  const ease = (t: number) => t * t * (3 - 2 * t);
  const tx = ease(fx - ix),
    ty = ease(fy - iy);
  const top = lattice(ix, iy, seed) * (1 - tx) + lattice(ix + 1, iy, seed) * tx;
  const bottom = lattice(ix, iy + 1, seed) * (1 - tx) + lattice(ix + 1, iy + 1, seed) * tx;
  return top * (1 - ty) + bottom * ty;
}
/** Signed tone of the turf at a cell centre, about -1..1: sunlit drifts and deeper green. */
export function lawnTone(x: number, y: number): number {
  const broad = lawnField(x + 0.5, y + 0.5, 11, 3),
    fine = lawnField(x + 0.5, y + 0.5, 4.5, 11);
  return Math.max(-1, Math.min(1, (broad - 0.5) * 2.4 + (fine - 0.5) * 0.6));
}
/** Where small wild flowers gather in the grass: 0 none, otherwise a sparse or a rich patch. */
export function lawnBloom(x: number, y: number): 0 | 1 | 2 {
  const field = lawnField(x + 0.5, y + 0.5, 6.5, 29);
  return field > 0.79 ? 2 : field > 0.69 ? 1 : 0;
}

const DAISY = '#fbfaf0',
  BUTTERCUP = '#f4d95c',
  CLOVER = '#4f8f4a',
  SPEEDWELL = '#9db4ee';
/** The opaque bleed of a grass tile; a tone laid on the same outline leaves no seam. */
export const LAWN_BLEED = { x: 1.06, y: 1.12 } as const;
/**
 * Dress one grass cell at its tile origin: a tone that drifts across the lawn, then the
 * small flowers of that spot. The tone covers exactly what the tile covers, bleed included:
 * a later neighbour replaces both together, so no line appears between two cells.
 */
export function paintLawnCell(
  c: CanvasRenderingContext2D,
  x: number,
  y: number,
  origin: Point
): void {
  const tone = lawnTone(x, y);
  const corners = [
    project({ x: 0, y: 0 }),
    project({ x: 1, y: 0 }),
    project({ x: 1, y: 1 }),
    project({ x: 0, y: 1 }),
  ];
  if (Math.abs(tone) > 0.04) {
    c.fillStyle =
      tone < 0
        ? `rgba(22,64,36,${(-tone * 0.13).toFixed(3)})`
        : `rgba(206,226,128,${(tone * 0.12).toFixed(3)})`;
    c.beginPath();
    corners.forEach((corner, i) => {
      const px = origin.x + corner.x * LAWN_BLEED.x,
        py = origin.y + (corner.y - 16) * LAWN_BLEED.y + 16;
      if (i) c.lineTo(px, py);
      else c.moveTo(px, py);
    });
    c.closePath();
    c.fill();
  }
  const bloom = lawnBloom(x, y);
  if (!bloom) return;
  const count = bloom === 2 ? 4 : 2;
  for (let i = 0; i < count; i++) {
    const spot = project({
      x: 0.12 + lattice(x * 7 + i, y, 41) * 0.76,
      y: 0.12 + lattice(x, y * 7 + i, 43) * 0.76,
    });
    const px = origin.x + spot.x,
      py = origin.y + spot.y;
    const pick = lattice(x + i * 3, y - i, 47);
    if (pick < 0.3) {
      // A clover knot: three darker leaves close to the ground.
      c.fillStyle = CLOVER;
      for (const [dx, dy] of [
        [-1.2, 0],
        [1.2, 0],
        [0, -1],
      ]) {
        c.beginPath();
        c.ellipse(px + dx, py + dy, 1.1, 0.7, 0, 0, Math.PI * 2);
        c.fill();
      }
      continue;
    }
    c.fillStyle = pick < 0.66 ? DAISY : pick < 0.88 ? BUTTERCUP : SPEEDWELL;
    c.beginPath();
    c.ellipse(px, py, 1.25, 0.85, 0, 0, Math.PI * 2);
    c.fill();
    if (pick < 0.66) {
      c.fillStyle = BUTTERCUP;
      c.fillRect(px - 0.4, py - 0.35, 0.8, 0.7);
    }
  }
}

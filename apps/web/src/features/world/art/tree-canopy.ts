import { project } from '../geometry';
import { Painter, shade } from './painter';

/** Repeatable leaf detail belongs to the finite sprite, never to a render frame. */
export function leafNoise(index: number, seed: number): number {
  const value = Math.sin(index * 127.1 + seed * 311.7) * 43758.5453;
  return value - Math.floor(value);
}

/** Four tones of one foliage: shaded underside, body, sunlit side and the brightest leaves. */
export interface Foliage {
  dark: string;
  mid: string;
  light: string;
  glint: string;
}
/** A leafy mass in the sprite's image plane: centre, radius and an optional vertical squash. */
export type Clump = readonly [x: number, y: number, radius: number, squash?: number];

export function tones(mid: string, warmth = 0): Foliage {
  return {
    dark: shade(mid, -34 - warmth),
    mid,
    light: shade(mid, 30 + warmth),
    glint: shade(mid, 58 + warmth),
  };
}

function blob(
  c: CanvasRenderingContext2D,
  x: number,
  y: number,
  rx: number,
  ry: number,
  seed: number
): void {
  const lobes = 11;
  const rim = Array.from({ length: lobes }, (_, i) => {
    const angle = (i / lobes) * Math.PI * 2;
    const radius = 0.88 + leafNoise(i, seed) * 0.2;
    return { x: x + Math.cos(angle) * rx * radius, y: y + Math.sin(angle) * ry * radius };
  });
  const last = rim[lobes - 1];
  c.beginPath();
  c.moveTo((last.x + rim[0].x) / 2, (last.y + rim[0].y) / 2);
  for (let i = 0; i < lobes; i++) {
    const next = rim[(i + 1) % lobes];
    c.quadraticCurveTo(rim[i].x, rim[i].y, (rim[i].x + next.x) / 2, (rim[i].y + next.y) / 2);
  }
  c.closePath();
}

/**
 * One crown from overlapping clumps, lit from the upper left like every solid of the scene:
 * a shaded underlay, the bodies from back to front, then leaves that break each contour.
 */
export function paintCrown(
  p: Painter,
  clumps: readonly Clump[],
  foliage: Foliage,
  seed: number,
  detail = 1
): void {
  const c = p.ctx;
  if (!clumps.length) return;
  const top = Math.min(...clumps.map(([, y, r, squash = 1]) => y - r * squash));
  const bottom = Math.max(...clumps.map(([, y, r, squash = 1]) => y + r * squash));
  const height = Math.max(1, bottom - top);
  // The underlay reads as depth between masses and as the crown's own shaded belly.
  c.fillStyle = shade(foliage.dark, -12);
  clumps.forEach(([x, y, r, squash = 1], i) => {
    blob(c, x + r * 0.1, y + r * 0.2 * squash, r * 1.03, r * squash * 1.03, seed + i * 3);
    c.fill();
  });
  const left = Math.min(...clumps.map(([x, , r]) => x - r));
  const right = Math.max(...clumps.map(([x, , r]) => x + r));
  const width = Math.max(1, right - left);
  clumps.forEach(([x, y, r, squash = 1], i) => {
    const ry = r * squash;
    // Height and the sunward side decide how much sky a mass receives.
    const sun = (1 - (y - top) / height) * 0.62 + (1 - (x - left) / width) * 0.38;
    const body = c.createRadialGradient(x - r * 0.34, y - ry * 0.42, r * 0.1, x, y, r * 1.08);
    body.addColorStop(0, shade(foliage.light, Math.round(sun * 22 - 16)));
    body.addColorStop(0.62, shade(foliage.mid, Math.round(sun * 20 - 12)));
    body.addColorStop(1, shade(foliage.dark, Math.round(sun * 18 - 4)));
    c.fillStyle = body;
    blob(c, x, y, r, ry, seed + i * 3 + 1);
    c.fill();
    const leaves = Math.ceil(r * r * 0.034 * detail);
    for (let leaf = 0; leaf < leaves; leaf++) {
      const angle = leafNoise(leaf * 3, seed + i) * Math.PI * 2;
      const reach = Math.sqrt(leafNoise(leaf * 3 + 1, seed + i)) * 1.03;
      const dx = Math.cos(angle) * r * reach,
        dy = Math.sin(angle) * ry * reach;
      // Lit leaves gather on the upper left of each mass, shaded ones below and right.
      const lit = (-dx / r) * 0.4 + (-dy / ry) * 0.6 + sun - 0.45;
      const size = (1.9 + leafNoise(leaf * 3 + 2, seed + i) * 1.7) * detail;
      c.fillStyle =
        lit > 0.86
          ? foliage.glint
          : lit > 0.3
            ? foliage.light
            : lit > -0.25
              ? foliage.mid
              : foliage.dark;
      c.beginPath();
      c.ellipse(x + dx, y + dy, size, size * 0.46, -0.9 + (leaf % 4) * 0.55, 0, Math.PI * 2);
      c.fill();
    }
  });
  // One light over the whole crown: the far lower side falls into its own shade.
  c.save();
  c.globalCompositeOperation = 'source-atop';
  const reach = Math.max(width, height);
  const fall = c.createRadialGradient(
    left + width * 0.22,
    top + height * 0.12,
    reach * 0.25,
    left + width * 0.3,
    top + height * 0.2,
    reach * 1.05
  );
  fall.addColorStop(0, 'rgba(18,48,40,0)');
  fall.addColorStop(0.55, 'rgba(18,48,40,.07)');
  fall.addColorStop(1, 'rgba(18,48,40,.36)');
  c.fillStyle = fall;
  c.fillRect(left, top, width, height);
  c.restore();
}

/** Shared shrub artwork uses the same leaf language at a smaller scale. */
export function foliage(
  p: Painter,
  x: number,
  y: number,
  z: number,
  radius: number,
  color: string,
  seed = 0
): void {
  const centre = project({ x, y }, z);
  const r = radius * 34;
  paintCrown(
    p,
    [
      [centre.x - r * 0.42, centre.y - r * 0.18, r * 0.62, 0.8],
      [centre.x + r * 0.4, centre.y - r * 0.12, r * 0.6, 0.8],
      [centre.x, centre.y - r * 0.5, r * 0.72, 0.82],
    ],
    tones(color),
    seed,
    0.7
  );
}

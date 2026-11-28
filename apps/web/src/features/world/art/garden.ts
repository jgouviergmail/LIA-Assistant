/** Original voxel garden artwork; all detail is baked into bounded cached sprites. */
import { project } from '../geometry';
import type { Tone, WorldProp } from '../types';
import { Painter, shade } from './painter';
import { propStyleVariant } from './prop-style';
import { seasonalPalette } from './seasonal-palette';
import { foliage } from './trees';
import { leafNoise } from './tree-canopy';

function crown(
  p: Painter,
  x: number,
  y: number,
  z: number,
  size: number,
  color: string,
  variant: number
): void {
  // Overlapping foliage volumes meet the soil; no floating stack of seven cubes.
  const seed = variant + Math.round(x * 7);
  foliage(p, x + size * 0.47, y + size * 0.5, z + size * 0.2, size * 0.42, color, seed);
  foliage(
    p,
    x + size * 0.46,
    y + size * 0.52,
    z + size * 0.57,
    size * 0.29,
    shade(color, 5),
    seed + 2
  );
}
export { paintTree as paintGardenTree } from './trees';
export function paintGardenPlant(p: Painter, o: WorldProp): void {
  const variant = propStyleVariant(o);
  const ceramic = ['#cfbca0', '#416d78', '#ac6551'][variant];
  p.softBox(0.22, 0.22, 0, 0.56, 0.56, 0.39, ceramic);
  for (let i = 0; i < 4; i++)
    p.panel(0.28 + i * 0.12, 0.781, 0.06, 0.025, 0.25, shade(ceramic, 18));
  p.softBox(0.16, 0.16, 0.35, 0.68, 0.68, 0.12, shade(ceramic, 17));
  p.surface(0.23, 0.23, 0.48, 0.54, 0.54, '#66533d');
  p.ctx.save();
  p.ctx.translate(p.reaction * 2.2, 0);
  p.box(0.47, 0.47, 0.46, 0.07, 0.07, 0.6, '#71825c');
  if (variant === 1) {
    for (let i = 0; i < 7; i++) {
      const x = 0.5 + Math.cos(i * 0.91) * 0.32,
        y = 0.5 + Math.sin(i * 0.91) * 0.31,
        z = 1.15 + (i % 3) * 0.17;
      p.polygon(
        [
          project({ x: 0.5, y: 0.5 }, 0.58),
          project({ x: x - 0.07, y }, z),
          project({ x, y: y + 0.07 }, z + 0.1),
          project({ x: x + 0.08, y }, z - 0.1),
        ],
        p.season === 'neutral'
          ? i % 2
            ? '#65a85b'
            : '#3b8552'
          : shade(seasonalPalette(p.season).leaf, i % 2 ? 12 : -8)
      );
    }
  } else if (variant === 2) {
    // Broad glossy leaves; a different silhouette from the compact shrub and blades.
    for (let i = 0; i < 6; i++) {
      const angle = i * 1.8,
        z = 0.66 + i * 0.12;
      const tip = { x: 0.5 + Math.cos(angle) * 0.4, y: 0.5 + Math.sin(angle) * 0.4 };
      const side = {
        x: Math.cos(angle + Math.PI / 2) * 0.12,
        y: Math.sin(angle + Math.PI / 2) * 0.12,
      };
      const mid = { x: (0.5 + tip.x) / 2, y: (0.5 + tip.y) / 2 };
      p.polygon(
        [
          project({ x: 0.5, y: 0.5 }, z),
          project({ x: mid.x + side.x, y: mid.y + side.y }, z + 0.25),
          project(tip, z + 0.17),
          project({ x: mid.x - side.x, y: mid.y - side.y }, z + 0.18),
        ],
        p.season === 'neutral'
          ? i % 2
            ? '#4b985b'
            : '#29754c'
          : shade(seasonalPalette(p.season).leaf, i % 2 ? 5 : -12)
      );
      const from = project({ x: 0.5, y: 0.5 }, z),
        to = project(tip, z + 0.17);
      p.ctx.beginPath();
      p.ctx.moveTo(from.x, from.y);
      p.ctx.lineTo(to.x, to.y);
      p.ctx.strokeStyle = '#91b76e';
      p.ctx.lineWidth = 0.6;
      p.ctx.stroke();
    }
  } else {
    crown(p, 0.12, 0.13, 0.88, 0.73, seasonalPalette(p.season).leaf, variant);
    p.box(0.52, 0.45, 1.32, 0.12, 0.12, 0.18, '#85b957');
  }
  p.ctx.restore();
}
export function paintGardenPlanter(p: Painter, o: WorldProp): void {
  const variant = propStyleVariant(o);
  p.softBox(0.03, 0.03, 0, o.width - 0.06, o.depth - 0.06, 0.39, '#ae9e85');
  p.softBox(0, 0, 0.34, o.width, o.depth, 0.1, '#d8cbb3', 0.025);
  p.surface(0.09, 0.09, 0.445, o.width - 0.18, o.depth - 0.18, '#675841');
  for (let x = 0.16; x < o.width - 0.4; x += 0.55)
    crown(
      p,
      x + p.reaction * 0.04,
      0.15,
      0.43,
      0.54,
      p.season === 'neutral'
        ? variant === 2
          ? '#779467'
          : '#60825d'
        : seasonalPalette(p.season).leaf,
      variant
    );
  for (let x = 0.25; x < o.width - 0.1; x += 0.45)
    p.panel(x, o.depth + 0.001, 0.11, 0.015, 0.2, '#8f826f');
}
/** What blooms in a patch follows its authored tone: one family of flower, three shades. */
type BloomForm = 'cup' | 'daisy' | 'spike';
const BLOOMS: Record<Tone, { petals: readonly string[]; form: BloomForm }> = {
  clay: { petals: ['#e4572e', '#f0803c', '#d83a4b'], form: 'cup' },
  amber: { petals: ['#f6cf47', '#f9e07a', '#f2a93b'], form: 'cup' },
  sage: { petals: ['#fbfaf0', '#ffffff', '#f3efd9'], form: 'daisy' },
  teal: { petals: ['#5c8fe0', '#7fb0f0', '#4a76c8'], form: 'daisy' },
  cream: { petals: ['#f29ac0', '#f7bcd6', '#e97aa8'], form: 'daisy' },
  violet: { petals: ['#8e6fd0', '#a98ae0', '#7359b8'], form: 'spike' },
};
interface Bloom {
  /** Head of the stem in sprite pixels, its sideways lean and its height. */
  x: number;
  y: number;
  lean: number;
  height: number;
  petal: string;
}
const BLOOM_PAINTERS: Record<BloomForm, (c: CanvasRenderingContext2D, bloom: Bloom) => void> = {
  // Lavender: florets climb the upper stem and thin towards the tip.
  spike(c, { x, y, lean, height, petal }) {
    for (let floret = 0; floret < 6; floret++) {
      const t = floret / 6;
      c.fillStyle = shade(petal, floret % 2 ? 12 : -8);
      c.beginPath();
      c.ellipse(
        x - lean * t * 0.3 + (floret % 2 ? 1 : -1),
        y + t * height * 0.5,
        1.5 - t * 0.3,
        1.2,
        0,
        0,
        Math.PI * 2
      );
      c.fill();
    }
  },
  // Tulip or poppy: a cup of three petals, the middle one catching the light.
  cup(c, { x, y, petal }) {
    for (const [dx, tint] of [
      [-1.6, -18],
      [1.6, -6],
      [0, 14],
    ] as const) {
      c.fillStyle = shade(petal, tint);
      c.beginPath();
      c.ellipse(x + dx, y - 1.6, 1.7, 3, dx * 0.12, 0, Math.PI * 2);
      c.fill();
    }
  },
  daisy(c, { x, y, petal }) {
    for (let ray = 0; ray < 7; ray++) {
      const turn = (ray / 7) * Math.PI * 2;
      c.fillStyle = shade(petal, ray < 4 ? 0 : -14);
      c.beginPath();
      c.ellipse(x + Math.cos(turn) * 2.3, y + Math.sin(turn) * 1.5, 1.6, 0.9, turn, 0, Math.PI * 2);
      c.fill();
    }
    c.fillStyle = '#f2c94c';
    c.beginPath();
    c.ellipse(x, y, 1.2, 0.9, 0, 0, Math.PI * 2);
    c.fill();
  },
};
function flowerLeaf(season: Painter['season']): string {
  if (season === 'winter') return '#6f8a78';
  return season === 'autumn' ? '#8f9a52' : '#4f8a4e';
}
/** The low leafy ground every drift is rooted in; alone, it is the patch in winter. */
function paintFlowerTufts(p: Painter, o: WorldProp, leafTone: string, seed: number): void {
  const c = p.ctx;
  for (let tuft = 0; tuft < Math.max(3, Math.round(o.width * o.depth * 5)); tuft++) {
    const spot = project({
      x: 0.12 + leafNoise(tuft, seed) * (o.width - 0.24),
      y: 0.12 + leafNoise(tuft, seed + 4) * (o.depth - 0.24),
    });
    c.fillStyle = shade(leafTone, (tuft % 3) * 9 - 12);
    c.beginPath();
    c.ellipse(spot.x, spot.y - 1.5, 6.5, 2.8, 0, 0, Math.PI * 2);
    c.fill();
  }
}
/** One stem with its pair of leaves; returns the head where the bloom opens. */
function paintFlowerStem(
  p: Painter,
  root: { x: number; y: number },
  index: number,
  tall: boolean,
  leafTone: string,
  seed: number
): Omit<Bloom, 'petal'> {
  const c = p.ctx;
  const height = (tall ? 13 : 9) + leafNoise(index, seed + 23) * 8;
  const lean = (leafNoise(index, seed + 29) - 0.5) * 5 + p.reaction * 1.5;
  const tip = { x: root.x + lean, y: root.y - height };
  c.strokeStyle = shade(leafTone, 10);
  c.lineWidth = 0.9;
  c.beginPath();
  c.moveTo(root.x, root.y);
  c.quadraticCurveTo(root.x + lean * 0.2, root.y - height * 0.6, tip.x, tip.y);
  c.stroke();
  c.fillStyle = shade(leafTone, index % 2 ? 16 : -6);
  for (const side of [-1, 1]) {
    c.beginPath();
    c.ellipse(root.x + side * 2.4, root.y - height * 0.3, 2.6, 1, side * 0.7, 0, Math.PI * 2);
    c.fill();
  }
  return { ...tip, lean, height };
}
/** A drift of flowers fills its whole authored footprint, rooted in a low leafy tuft. */
export function paintGardenFlowers(p: Painter, o: WorldProp): void {
  const { petals, form } = BLOOMS[o.tone];
  const leafTone = flowerLeaf(p.season);
  const seed = propStyleVariant(o) * 13 + o.tone.length;
  paintFlowerTufts(p, o, leafTone, seed);
  if (p.season === 'winter') return;
  const density = p.season === 'autumn' ? 4 : form === 'spike' ? 11 : 8;
  const stems = Array.from(
    { length: Math.max(3, Math.round(o.width * o.depth * density)) },
    (_, i) => ({
      x: 0.1 + leafNoise(i, seed + 11) * (o.width - 0.2),
      y: 0.1 + leafNoise(i, seed + 17) * (o.depth - 0.2),
      i,
    })
  ).sort((a, b) => a.x + a.y - b.x - b.y);
  p.ctx.lineCap = 'round';
  for (const stem of stems) {
    const head = paintFlowerStem(p, project(stem), stem.i, form === 'spike', leafTone, seed);
    BLOOM_PAINTERS[form](p.ctx, { ...head, petal: petals[stem.i % petals.length] });
  }
}

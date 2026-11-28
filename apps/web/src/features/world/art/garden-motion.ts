import { project } from '../geometry';
import type { WorldProp } from '../types';
import type { Season } from '../season';
import { seasonalPalette } from './seasonal-palette';
import { treeStyleOf } from '../tree-catalogue';
import { hasDecorScreen } from '../decor-presentation';

/** The six rooted upper stems; time changes their tips, never their roots. */
export function reedStems(
  time: number,
  reduced = false
): {
  root: { x: number; y: number };
  tip: { x: number; y: number };
  height: number;
  index: number;
}[] {
  const phase = ((time % 24) + 24) % 24;
  const breeze =
    !reduced && phase < 6 ? Math.sin((phase / 6) * Math.PI) * Math.sin(phase * 1.4) * 0.06 : 0;
  return Array.from({ length: 6 }, (_, index) => {
    const root = { x: 0.12 + (index % 3) * 0.2, y: 0.12 + Math.floor(index / 3) * 0.25 };
    return {
      root,
      tip: { x: root.x + breeze * (0.7 + index * 0.06), y: root.y },
      height: 0.55 + (index % 3) * 0.15,
      index,
    };
  });
}
function paintReeds(
  c: CanvasRenderingContext2D,
  prop: WorldProp,
  time: number,
  reduced: boolean
): void {
  c.save();
  for (const stem of reedStems(time + prop.x * 0.7 + prop.y * 0.3, reduced)) {
    const at = (x: number, y: number, z: number) => project({ x: prop.x + x, y: prop.y + y }, z);
    const root = at(stem.root.x, stem.root.y, 0.12);
    const tip = at(stem.tip.x, stem.tip.y, stem.height);
    c.strokeStyle = '#5f8746';
    c.lineWidth = 1.2;
    c.beginPath();
    c.moveTo(root.x, root.y);
    c.quadraticCurveTo(root.x, tip.y + 5, tip.x, tip.y);
    c.stroke();
    for (const direction of [-1, 1]) {
      const base = at(stem.root.x, stem.root.y, stem.height * 0.42);
      const end = at(stem.tip.x + direction * 0.14, stem.tip.y + 0.07, stem.height * 0.88);
      c.strokeStyle = direction < 0 ? '#85a651' : '#467950';
      c.lineWidth = 2;
      c.beginPath();
      c.moveTo(base.x, base.y);
      c.lineTo(end.x, end.y);
      c.stroke();
    }
    if (stem.index % 2 === 0) {
      c.fillStyle = '#8f653d';
      c.beginPath();
      c.ellipse(tip.x, tip.y - 2, 1.5, 3, 0, 0, Math.PI * 2);
      c.fill();
    }
  }
  c.restore();
}
function paintTreeFall(
  c: CanvasRenderingContext2D,
  prop: WorldProp,
  time: number,
  season: Season
): void {
  if (prop.kind !== 'tree' || season === 'winter') return;
  const species = treeStyleOf(prop).species;
  const petal = species === 'flowering' && (season === 'spring' || season === 'neutral');
  const leaf = season === 'autumn' && species !== 'conifer';
  if (!petal && !leaf) return;
  const cycle = (((time + prop.x * 1.7 + prop.y * 1.1) % 28) + 28) % 28;
  if (cycle >= 5) return;
  const phase = cycle / 5;
  const at = project(
    { x: prop.x + 0.5 + Math.sin(phase * 7) * 0.3, y: prop.y + 0.5 + phase * 0.8 },
    2.6 * (1 - phase)
  );
  c.save();
  c.fillStyle = leaf
    ? '#ca9050'
    : season === 'neutral'
      ? '#f4b0ce'
      : seasonalPalette(season).blossom;
  c.globalAlpha = Math.min(1, phase * 8, (1 - phase) * 5) * 0.8;
  c.beginPath();
  c.ellipse(at.x, at.y, 2.2, 1, Math.sin(time), 0, Math.PI * 2);
  c.fill();
  c.restore();
}
/** Bounded decorative motion is painted only for visible props. */
export function paintGardenMotion(
  c: CanvasRenderingContext2D,
  prop: WorldProp,
  time: number,
  season: Season = 'neutral',
  reduced = false
): void {
  if (prop.kind === 'reeds') paintReeds(c, prop, time, reduced);
  else if (!reduced) paintTreeFall(c, prop, time, season);
}
export function paintScreenMotion(
  c: CanvasRenderingContext2D,
  prop: WorldProp,
  time: number
): void {
  if (prop.kind !== 'desk' || !hasDecorScreen(prop)) return;
  const at = project({ x: prop.x + 0.77 + (prop.width - 1.2) / 2, y: prop.y + 0.24 }, 1.2);
  c.save();
  c.globalAlpha = 0.35 + Math.sin(time * 1.5) * 0.15;
  c.strokeStyle = '#e2fff2';
  c.lineWidth = 1.2;
  c.beginPath();
  c.moveTo(at.x, at.y);
  c.lineTo(at.x, at.y - 3);
  c.stroke();
  c.restore();
}

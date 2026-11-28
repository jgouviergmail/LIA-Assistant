import { project } from '../geometry';
import type { Camera, GroundPatch, Quality, WorldDefinition } from '../types';
const ponds = new WeakMap<WorldDefinition['grounds'], readonly GroundPatch[]>();
/** A brief ring followed by a long quiet interval. */
export function pondRippleAt(time: number, index: number): { phase: number; alpha: number } | null {
  const cycle = (((time - [0, 0.5, 8, 15][index % 4]) % 24) + 24) % 24;
  if (cycle >= 4) return null;
  const phase = cycle / 4;
  return { phase, alpha: Math.min(1, phase * 5, (1 - phase) * 3) * 0.4 };
}
/** A handful of ground-anchored ripples; no particles, timers or retained animation state. */
export function paintPondMotion(
  c: CanvasRenderingContext2D,
  world: WorldDefinition,
  camera: Camera,
  time: number,
  quality: Quality,
  reduced: boolean
): void {
  if (reduced) return;
  let patches = ponds.get(world.grounds);
  if (!patches) {
    patches = world.grounds.filter(g => g.kind === 'water');
    ponds.set(world.grounds, patches);
  }
  if (!patches.length) return;
  c.save();
  c.strokeStyle = '#c1e5d7';
  c.lineWidth = 0.75;
  const count = quality === 'low' ? 2 : 4;
  for (let i = 0; i < count; i++) {
    const patch = patches[(i * 3 + 1) % patches.length];
    const p = project({
      x: patch.x + patch.width * (0.25 + (i % 2) * 0.4),
      y: patch.y + patch.height * 0.5,
    });
    const sx = (p.x - camera.center.x) * camera.zoom + camera.width / 2,
      sy = (p.y - camera.center.y) * camera.zoom + camera.height / 2;
    if (sx < -20 || sx > camera.width + 20 || sy < -20 || sy > camera.height + 20) continue;
    const ripple = pondRippleAt(time, i);
    if (!ripple) continue;
    const { phase, alpha } = ripple;
    c.globalAlpha = alpha;
    c.beginPath();
    c.ellipse(p.x, p.y, 3 + phase * 10, 1 + phase * 3, 0, 0, Math.PI * 2);
    c.stroke();
  }
  c.restore();
}

import type { TreeSpecies } from '../types';

/**
 * A decorative breeze from the scene clock: gusts cross the plateau and leave calm between
 * them. It is never presented as measured wind; the weather payload carries no wind speed.
 * Returns a signed lean in -1..1 for a ground position.
 */
export function windAt(x: number, y: number, time: number): number {
  if (!Number.isFinite(x + y + time)) return 0;
  const travel = time * 0.5 - (x + y) * 0.08;
  const gust = Math.max(0, Math.sin(travel * 0.33)) ** 2;
  const flutter = Math.sin(travel * 2.1) * 0.62 + Math.sin(travel * 3.7 + 1.3) * 0.38;
  return flutter * (0.22 + 0.78 * gust);
}

const SUPPLENESS: Record<TreeSpecies, number> = {
  broadleaf: 1,
  birch: 1.35,
  conifer: 0.6,
  flowering: 1.05,
  willow: 1.7,
  maple: 1,
  poplar: 1.45,
  pine: 0.75,
};

/** Horizontal shear of a rooted crown; the collar stays exactly where it stands. */
export function treeSway(species: TreeSpecies, x: number, y: number, time: number): number {
  return windAt(x, y, time) * 0.011 * SUPPLENESS[species];
}

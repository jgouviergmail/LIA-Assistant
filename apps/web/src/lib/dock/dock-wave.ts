/**
 * The wave of a row of icons under the pointer (owner request, 2026-11-26): the
 * pointed icon shown large, its neighbours a little less, as a desktop dock does.
 *
 * Pure arithmetic, no DOM: what an icon looks like is a function of its distance
 * to the pointer and of how engaged the row is. Two properties are load-bearing
 * and held by `__tests__/dock-wave.test.ts` at every pointer position:
 *
 *  - the growth is a smooth bell that dies out at the wave's reach, so a glide
 *    never steps from one icon to the next;
 *  - the sideways step is the AREA under that bell, which is what keeps the
 *    icons in order and apart: space opens exactly where the icons grow.
 */

/** How the wave is drawn. Lengths are CSS pixels, durations milliseconds. */
export const DOCK_TUNING = {
  /**
   * How far the wave reaches on each side of the pointer: a slot and a half, so
   * that the pointed icon alone stands out (owner, 2026-11-26: « pour améliorer
   * l'impact », then, of its neighbours, « leur taille presque similaire porte
   * visuellement à confusion »).
   * Its neighbours are drawn 1.5 times as large, about half its size; the next
   * ones keep their own.
   */
  reach: 62,
  /** Growth of the pointed glyph: 16 px is drawn 2.75 times as large, 44 px. */
  glyphGain: 1.75,
  /**
   * Growth of the tile behind it. Smaller than the glyph's, so that two tiles
   * stay 3 px apart, the keyboard's ring keeps 1 px from the next tile, and the
   * large tile with its ring stays inside the header's 64 px.
   */
  tileGain: 0.36,
  /**
   * Share of the bell's area the neighbours step aside by: at most
   * `spread * reach / 2` (13 px). A narrow wave holds little area, so the share
   * is large: below it, a grown tile would come within 3 px of an ungrown one.
   * With the first tile's own growth it reaches 14 px past where it rests,
   * inside the 16 px that separate it from the logo below `xl`.
   */
  spread: 0.42,
  /** How far the pointed icon comes down, towards its title. */
  drop: 3,
  /** Time constant of the wave following the pointer. */
  followMs: 45,
  /** Time constant of the wave rising when the pointer comes in. */
  engageMs: 90,
  /** Time constant of the row settling back when the pointer leaves. */
  releaseMs: 140,
  /** Time constant of the title sliding from one icon to the next. */
  labelMs: 60,
} as const;

/** How one icon is drawn in a frame. */
export interface DockItemFrame {
  /** Scale of the glyph, 1 at rest. */
  glyphScale: number;
  /** Scale of the tile behind the glyph, 1 at rest. */
  tileScale: number;
  /** Sideways step away from the pointer, in pixels (negative = to the left). */
  shift: number;
  /** Step down, in pixels. */
  drop: number;
}

/**
 * The wave's profile: whole under the pointer, nothing from `reach` on.
 *
 * A raised cosine, flat at both ends, so the growth starts and stops without a
 * corner and no icon outside the reach is touched at all.
 *
 * Args:
 *   distance: Signed distance from the pointer, in pixels.
 *   reach: Half-width of the wave, in pixels.
 *
 * Returns:
 *   A value from 1 (under the pointer) down to 0 (at the reach and beyond).
 */
export function dockBell(distance: number, reach: number): number {
  const offset = Math.abs(distance);
  if (offset >= reach) return 0;
  const cosine = Math.cos((Math.PI * offset) / (2 * reach));
  return cosine * cosine;
}

/**
 * The area under the bell between the pointer and `distance`.
 *
 * Args:
 *   distance: Signed distance from the pointer, in pixels.
 *   reach: Half-width of the wave, in pixels.
 *
 * Returns:
 *   A signed length in pixels: 0 under the pointer, `±reach / 2` from the reach on.
 */
export function dockWarp(distance: number, reach: number): number {
  const offset = Math.min(Math.abs(distance), reach);
  const area = offset / 2 + (reach / (2 * Math.PI)) * Math.sin((Math.PI * offset) / reach);
  return distance < 0 ? -area : area;
}

/**
 * How an icon is drawn, from its distance to the pointer.
 *
 * Args:
 *   distance: Signed distance from the pointer to the icon's resting middle.
 *   engagement: How engaged the row is, from 0 (at rest) to 1 (the whole wave).
 *   tuning: The wave's tuning.
 *
 * Returns:
 *   The icon's scales and steps for this frame.
 */
export function dockItemFrame(
  distance: number,
  engagement: number,
  tuning: typeof DOCK_TUNING = DOCK_TUNING
): DockItemFrame {
  const lift = engagement * dockBell(distance, tuning.reach);
  return {
    glyphScale: 1 + tuning.glyphGain * lift,
    tileScale: 1 + tuning.tileGain * lift,
    shift: engagement * tuning.spread * dockWarp(distance, tuning.reach),
    drop: tuning.drop * lift,
  };
}

/**
 * One step of an approach that never overshoots, whatever the frame length.
 *
 * Args:
 *   current: The value now.
 *   target: The value aimed at.
 *   elapsedMs: Time since the previous step.
 *   timeConstantMs: Time to cover about 63 % of the remaining way.
 *
 * Returns:
 *   The value after the step, between `current` and `target`.
 */
export function easeToward(
  current: number,
  target: number,
  elapsedMs: number,
  timeConstantMs: number
): number {
  return current + (target - current) * (1 - Math.exp(-elapsedMs / timeConstantMs));
}

/**
 * The icon a position points at: the one whose resting middle is closest.
 *
 * Args:
 *   centres: Resting middles of the icons, in ascending order.
 *   position: The pointed position, in the same coordinates.
 *
 * Returns:
 *   The index of the closest icon, or null for an empty row.
 */
export function nearestIndex(centres: readonly number[], position: number): number | null {
  let nearest: number | null = null;
  let smallest = Infinity;
  centres.forEach((centre, index) => {
    const offset = Math.abs(centre - position);
    if (offset < smallest) {
      smallest = offset;
      nearest = index;
    }
  });
  return nearest;
}

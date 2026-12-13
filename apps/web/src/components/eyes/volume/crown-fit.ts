/**
 * The frost crown is worn AROUND the head (ADR-294, follow-up of 2026-12-08), as
 * the scarf is around the neck: a ring measured on each head, its front over the
 * forehead, its back behind the head. Landmarks of its woven half and the one rule
 * of its weight, shared by the native garment and the CSS fallback.
 */
import { WEATHER_PROP_SHOWN } from '../rig/ambient-prop-writer';
import type { RingShape } from './wrap-facet';

/** The drawing is HALF the circumference: the middle of the forehead at u = 0,
 * the middle of the back of the head at u = 1; the other half is its mirror
 * (`scripts/assets/frost_crown_art.py`). */
export const CROWN_ART = {
  url: '/avatars/crown/v1/crown.webp',
  /** The ice band's rows; the ring's line runs through its middle. */
  bandTop: 220 / 256,
  bandBottom: 246 / 256,
  /** Width over height: a ring keeps the drawing's aspect, so its crystals grow
   * with the head they crown. */
  aspect: 4,
  /** Facets per half; every crystal group of the drawing is centred on one. */
  facetsPerHalf: 12,
} as const;

/** Where the ring sits on one head: measured on the paint of the head with its
 * face (`volume-geometry.ts`, `CROWNS`). */
export type CrownFit = RingShape;

/** One activation/opacity rule for the native allocation and complete-avatar
 * readiness, on the announcement's own threshold: a weight the stylesheet would
 * not show draws nothing natively either. */
export function crownOpacity(freezing: number): number {
  return Number.isFinite(freezing) && freezing > WEATHER_PROP_SHOWN ? Math.min(1, freezing) : 0;
}

/** Bare expressive eyes have no measured head, but keep a bounded crown above them. */
export const DEFAULT_CROWN_FIT: CrownFit = {
  centerX: 0,
  centerY: -0.62,
  radiusX: 0.95,
  radiusZ: 0.5,
  power: 2,
  frontDrop: 0.12,
};

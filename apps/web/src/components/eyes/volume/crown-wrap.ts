/**
 * The frost crown's prepared facets, shared verbatim by the native garment and
 * its CSS fallback (ADR-294, follow-up of 2026-12-08).
 *
 * The ring is cut into facets of EQUAL ARC LENGTH from the middle of the forehead:
 * the right half first (the drawing as authored, forehead to back), then the left
 * half, its mirror. Equal lengths give every facet the same share of the drawing,
 * so its crystals keep their shape all around, and put the ring's two sides
 * exactly on facet edges: the front and rear halves never share a facet.
 */
import { CROWN_ART, type CrownFit } from './crown-fit';
import { ringPoint, wrapFacetMesh, type WrapFacet, type WrapPoint } from './wrap-facet';

/** Facets around the whole ring. */
export const CROWN_WRAP_SEGMENTS = CROWN_ART.facetsPerHalf * 2;
/** Samples of the curve its arc length is measured on. */
const ARC_SAMPLES = 720;
const BAND_MIDDLE = (CROWN_ART.bandTop + CROWN_ART.bandBottom) / 2;

/** `count + 1` points at equal arc length from the front (the last one closes it). */
function equalArcPoints(fit: CrownFit, count: number) {
  const samples: WrapPoint[] = [];
  const lengths = [0];
  for (let index = 0; index <= ARC_SAMPLES; index++) {
    samples.push(ringPoint(fit, (index / ARC_SAMPLES) * Math.PI * 2));
    if (index) {
      const a = samples[index - 1],
        b = samples[index];
      lengths.push(lengths[index - 1] + Math.hypot(b.x - a.x, b.y - a.y, b.z - a.z));
    }
  }
  const total = lengths[ARC_SAMPLES];
  const points: WrapPoint[] = [samples[0]];
  let segment = 0;
  for (let index = 1; index < count; index++) {
    const target = (total * index) / count;
    while (lengths[segment + 1] < target) segment++;
    const t = (target - lengths[segment]) / (lengths[segment + 1] - lengths[segment]);
    const a = samples[segment],
      b = samples[segment + 1];
    points.push({ x: a.x + (b.x - a.x) * t, y: a.y + (b.y - a.y) * t, z: a.z + (b.z - a.z) * t });
  }
  points.push(samples[0]);
  return { points, total };
}

const cache = new WeakMap<CrownFit, readonly WrapFacet[]>();

/** The ring's facets, front centre first, going round by the viewer's right. */
export function crownWrapFacets(fit: CrownFit): readonly WrapFacet[] {
  const cached = cache.get(fit);
  if (cached) return cached;
  const half = CROWN_ART.facetsPerHalf;
  const { points, total } = equalArcPoints(fit, CROWN_WRAP_SEGMENTS);
  // Half the circumference is the drawing's width: its height follows its aspect.
  const height = total / 2 / CROWN_ART.aspect;
  const facets = Array.from({ length: CROWN_WRAP_SEGMENTS }, (_, index): WrapFacet => {
    const a = points[index],
      b = points[index + 1];
    // The right half reads the drawing forehead to back; the left half reads it
    // back to forehead, mirrored, so both halves meet on the same texel.
    const [left, right] =
      index < half
        ? [index / half, (index + 1) / half]
        : [2 - index / half, 2 - (index + 1) / half];
    return {
      origin: { x: a.x, y: a.y - BAND_MIDDLE * height, z: a.z },
      horizontal: { x: b.x - a.x, y: b.y - a.y, z: b.z - a.z },
      height,
      uv: { left, top: 0, right, bottom: 1 },
    };
  });
  cache.set(fit, facets);
  return facets;
}

/** A facet of the ring's rear half, behind the body at rest. */
export function isRearFacet(facet: WrapFacet): boolean {
  return facet.origin.z + facet.horizontal.z / 2 < 0;
}

/** One native mesh, the rear facets first: the rear is drawn against the body's
 * depth (hidden by it), then the front over it. */
export function crownWrapMesh(fit: CrownFit) {
  const facets = crownWrapFacets(fit);
  const rear = facets.filter(isRearFacet);
  const mesh = wrapFacetMesh([...rear, ...facets.filter(facet => !isRearFacet(facet))]);
  return { mesh, rearIndices: rear.length * 6 };
}

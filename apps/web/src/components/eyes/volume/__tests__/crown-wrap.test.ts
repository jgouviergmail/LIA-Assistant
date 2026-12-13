/**
 * The frost crown goes AROUND the head (owner report 2026-12-08: it stood on top of
 * every head like two horns, where the scarf goes around the neck). These read the
 * ring the native garment and its fallback share, not the formula that builds it.
 */
import { describe, expect, it } from 'vitest';
import { WEATHER_PROP_SHOWN } from '../../rig/ambient-prop-writer';
import { CROWN_ART, crownOpacity, DEFAULT_CROWN_FIT, type CrownFit } from '../crown-fit';
import { CROWN_WRAP_SEGMENTS, crownWrapFacets, crownWrapMesh, isRearFacet } from '../crown-wrap';
import {
  CROWN_DEPTH_MARGIN,
  VOLUME_CHARACTERS,
  volumeDepth,
  volumeProfile,
} from '../volume-geometry';
import { wrapFacetMesh, wrapFacetStyle, type WrapFacet, type WrapPoint } from '../wrap-facet';

const HEADS = VOLUME_CHARACTERS.flatMap(character =>
  (['female', 'male'] as const).map(variant => ({ character, variant }))
);
const BAND_MIDDLE = (CROWN_ART.bandTop + CROWN_ART.bandBottom) / 2;

/** Where a facet's band line starts and ends: the ring itself. */
const start = (facet: WrapFacet): WrapPoint => ({
  ...facet.origin,
  y: facet.origin.y + BAND_MIDDLE * facet.height,
});
const end = (facet: WrapFacet): WrapPoint => {
  const a = start(facet);
  return { x: a.x + facet.horizontal.x, y: a.y + facet.horizontal.y, z: a.z + facet.horizontal.z };
};
const length = (facet: WrapFacet) =>
  Math.hypot(facet.horizontal.x, facet.horizontal.y, facet.horizontal.z);

function expectPoint(actual: WrapPoint, expected: WrapPoint, digits = 9) {
  expect(actual.x).toBeCloseTo(expected.x, digits);
  expect(actual.y).toBeCloseTo(expected.y, digits);
  expect(actual.z).toBeCloseTo(expected.z, digits);
}

describe('the frost crown is a closed ring around the head', () => {
  it.each(HEADS)('$character ($variant) closes every seam, the last one too', head => {
    const facets = crownWrapFacets(volumeProfile(head.character, head.variant).crown);
    expect(facets).toHaveLength(CROWN_WRAP_SEGMENTS);
    for (const [index, facet] of facets.entries()) {
      const next = facets[(index + 1) % facets.length];
      expectPoint(end(facet), start(next));
      // The drawing meets itself across every seam, the mirror lines included.
      expect(facet.uv.right).toBeCloseTo(next.uv.left, 12);
    }
  });

  it.each(HEADS)(
    '$character ($variant) shares the drawing evenly around its circumference',
    head => {
      const facets = crownWrapFacets(volumeProfile(head.character, head.variant).crown);
      const lengths = facets.map(length);
      const mean = lengths.reduce((sum, value) => sum + value, 0) / lengths.length;
      // Equal arc lengths: each facet shows the same share of the drawing. A chord is
      // a little shorter than its arc, the more where a boxy ring turns its corners.
      for (const value of lengths) expect(Math.abs(value - mean) / mean).toBeLessThan(0.06);
      for (const facet of facets)
        expect(Math.abs(facet.uv.right - facet.uv.left)).toBeCloseTo(1 / 12, 12);
      // Half the circumference is the drawing's width; its height keeps the aspect.
      const half = lengths.reduce((sum, value) => sum + value, 0) / 2;
      expect(Math.abs(facets[0].height * CROWN_ART.aspect - half) / half).toBeLessThan(0.03);
      for (const facet of facets) expect(facet.height).toBe(facets[0].height);
    }
  );

  it.each(HEADS)(
    '$character ($variant) reads the drawing forehead to back, then its mirror',
    head => {
      const fit = volumeProfile(head.character, head.variant).crown;
      const facets = crownWrapFacets(fit);
      const half = CROWN_WRAP_SEGMENTS / 2;
      // The middle of the forehead: the front of the ring, where the drawing begins.
      expectPoint(start(facets[0]), {
        x: fit.centerX,
        y: fit.centerY + fit.frontDrop,
        z: fit.radiusZ,
      });
      expect(facets[0].uv.left).toBe(0);
      expect(facets.at(-1)!.uv.right).toBeCloseTo(0, 12);
      // The middle of the back of the head: the drawing's other end, on both sides.
      expectPoint(
        end(facets[half - 1]),
        { x: fit.centerX, y: fit.centerY - fit.frontDrop, z: -fit.radiusZ },
        6
      );
      expect(facets[half - 1].uv.right).toBeCloseTo(1, 12);
      expect(facets[half].uv.left).toBeCloseTo(1, 12);
      for (const [index, facet] of facets.entries()) {
        // The right half as authored, the left half mirrored (left > right).
        expect(facet.uv.left < facet.uv.right).toBe(index < half);
        // Mirror images across the ring's middle: same heights and depths, opposite sides.
        const mirror = facets[CROWN_WRAP_SEGMENTS - 1 - index];
        expectPoint(start(facet), { ...end(mirror), x: 2 * fit.centerX - end(mirror).x }, 6);
      }
    }
  );

  it.each(HEADS)('$character ($variant) turns behind the head exactly at its sides', head => {
    const fit = volumeProfile(head.character, head.variant).crown;
    const facets = crownWrapFacets(fit);
    const quarter = CROWN_WRAP_SEGMENTS / 4;
    // The ring's sides are facet edges: no facet is half in front, half behind.
    for (const side of [quarter, 3 * quarter]) {
      const point = start(facets[side]);
      expect(Math.abs(point.x - fit.centerX)).toBeCloseTo(fit.radiusX, 6);
      expect(point.z).toBeCloseTo(0, 6);
      expect(point.y).toBeCloseTo(fit.centerY, 6);
    }
    const rear = facets.filter(isRearFacet);
    expect(rear).toHaveLength(CROWN_WRAP_SEGMENTS / 2);
    expect(rear).toEqual(facets.slice(quarter, 3 * quarter));
    // The front of the ring hangs below its sides, its back rises above them.
    for (const facet of facets) {
      const middle = start(facet).y + facet.horizontal.y / 2;
      if (isRearFacet(facet)) expect(middle).toBeLessThan(fit.centerY);
      else expect(middle).toBeGreaterThan(fit.centerY);
    }
  });

  it('cuts one ring per head, once', () => {
    const fit = volumeProfile('spirit', 'male').crown;
    expect(volumeProfile('spirit', 'male').crown).toBe(fit);
    expect(Object.isFrozen(fit)).toBe(true);
    expect(crownWrapFacets(fit)).toBe(crownWrapFacets(fit));
    // The monitor's six drawn faces share one body, so one ring.
    expect(volumeProfile('monitor', 'female').crown).toEqual(
      volumeProfile('monitor', 'male').crown
    );
  });

  it('the CSS matrices reproduce every corner of the native facets', () => {
    const facets = crownWrapFacets(volumeProfile('bip', 'female').crown);
    const vertices = wrapFacetMesh(facets).vertices;
    for (const [index, facet] of facets.entries()) {
      const style = wrapFacetStyle(facet);
      const match = style['--wrap-facet-transform'].match(
        /translate3d\(([^)]+)\) matrix3d\(([^)]+)\)/
      )!;
      const origin = match[1].split(',').map(parseFloat);
      const matrix = match[2].split(',').map(Number);
      const width = parseFloat(style['--wrap-facet-width']),
        height = parseFloat(style['--wrap-facet-height']);
      for (const [corner, [u, v]] of [
        [0, 0],
        [1, 0],
        [1, 1],
        [0, 1],
      ].entries()) {
        const i = index * 32 + corner * 8;
        for (let axis = 0; axis < 3; axis++) {
          const css = origin[axis] + matrix[axis] * width * u + matrix[4 + axis] * height * v;
          expect(css).toBeCloseTo(vertices[i + axis], 6);
        }
      }
      expect(style['--wrap-u-direction']).toBe(facet.uv.left < facet.uv.right ? 1 : -1);
    }
  });

  it('puts the rear facets first in the native mesh, so the rear is drawn against the body', () => {
    const fit = volumeProfile('nimbo', 'female').crown;
    const { mesh, rearIndices } = crownWrapMesh(fit);
    expect(mesh.indices).toHaveLength(CROWN_WRAP_SEGMENTS * 6);
    expect(rearIndices).toBe((CROWN_WRAP_SEGMENTS / 2) * 6);
    const depthOf = (facet: number) => {
      let sum = 0;
      for (let corner = 0; corner < 4; corner++) sum += mesh.vertices[(facet * 4 + corner) * 8 + 2];
      return sum / 4;
    };
    for (let facet = 0; facet < CROWN_WRAP_SEGMENTS; facet++)
      expect(depthOf(facet) < 0).toBe(facet < CROWN_WRAP_SEGMENTS / 2);
  });
});

describe('every head has its own ring, the body giving its depth', () => {
  it.each(HEADS)('$character ($variant) stands its front before the body surface', head => {
    const profile = volumeProfile(head.character, head.variant);
    const fit: CrownFit = profile.crown;
    // Derived from the body, never a second measurement of it.
    expect(fit.radiusZ).toBeCloseTo(
      volumeDepth(profile, fit.centerX, fit.centerY + fit.frontDrop) + CROWN_DEPTH_MARGIN,
      12
    );
    // Inside the frame and on the head, above its middle, near the frame's middle
    // line; a small tilt.
    expect(Math.abs(fit.centerX)).toBeLessThan(0.05);
    expect(fit.centerY).toBeLessThan(-0.4);
    expect(fit.centerY).toBeGreaterThan(-1.3);
    expect(fit.radiusX).toBeGreaterThan(0.4);
    expect(Math.abs(fit.centerX) + fit.radiusX + 0.05).toBeLessThan(1.3);
    expect(fit.frontDrop).toBeGreaterThan(0);
    expect(fit.frontDrop).toBeLessThan(0.15);
    expect(fit.power).toBeGreaterThanOrEqual(2);
  });

  it('keeps a bounded crown above bare expressive eyes', () => {
    const facets = crownWrapFacets(DEFAULT_CROWN_FIT);
    expect(facets).toHaveLength(CROWN_WRAP_SEGMENTS);
    for (const facet of facets) expect(facet.origin.y + facet.height).toBeLessThan(0);
  });
});

describe('the crown shows on the one threshold the announcement uses', () => {
  it('draws nothing at or below the announcement, its weight above it', () => {
    expect(crownOpacity(0)).toBe(0);
    expect(crownOpacity(WEATHER_PROP_SHOWN)).toBe(0);
    expect(crownOpacity(WEATHER_PROP_SHOWN + 0.001)).toBeCloseTo(WEATHER_PROP_SHOWN + 0.001, 12);
    expect(crownOpacity(0.5)).toBe(0.5);
    expect(crownOpacity(3)).toBe(1);
    expect(crownOpacity(Number.NaN)).toBe(0);
    expect(crownOpacity(Number.POSITIVE_INFINITY)).toBe(0);
  });
});

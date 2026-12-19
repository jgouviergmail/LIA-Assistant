import { describe, expect, it } from 'vitest';
import type { EyeExpression } from '../../expression-engine';
import { restChannelValues, type ChannelValues } from '../../rig/channels';
import { resolvePose } from '../../rig/poses';
import { SPIRIT_EXPRESSIONS } from '@/components/spirit/catalogue';
import { FACE, faceUniforms, placeBrow, readFace, readFeature, type Feature } from '../bip-face';

const read = (values: Partial<ChannelValues>) =>
  readFace(faceUniforms(), { ...restChannelValues(), ...values });

/** A repeatable scatter of numbers from 0 to 1. */
function scatter(seed: number) {
  let state = seed;
  return () => {
    state = (state * 16807) % 2147483647;
    return (state - 1) / 2147483646;
  };
}

/**
 * The gap between a drawn eyebrow and what the eye shows, computed apart from the rule that
 * places it: the eye is a cloud of points inside its outline and under its lid, the brow a
 * stroke with a thickness.
 */
function gapOf(feature: Feature): number {
  const [height, slope, bend, half] = placeBrow(feature);
  const radius = FACE.browRadius / feature.browStretch;
  const { eyeHalfWidth: rx, eyeHalfHeight: ry } = FACE;
  let gap = Infinity;
  for (let column = -20; column <= 20; column += 1) {
    const u = (column / 20) * rx;
    const shut = (-0.28 + 0.16 * (u / rx) ** 2) * ry;
    const lid = 1.16 * ry + feature.slant * u * 0.6;
    const outline = ry * Math.sqrt(1 - (u / rx) ** 2);
    const top = Math.min(outline, lid + (shut - lid) * feature.upper) * feature.tall;
    for (let step = -20; step <= 20; step += 1) {
      const a = step / 20;
      const stroke = height - slope * half * a - bend * a * a;
      const distance = Math.hypot(feature.browX + half * a - u * feature.wide, stroke - top);
      gap = Math.min(gap, distance - radius);
    }
  }
  return gap;
}

describe('the face of BIP, read from the rig', () => {
  it('gives each eye its own side: the rig speaks from where the viewer stands', () => {
    const face = read({ blinkL: 1, browYR: -0.1 });
    expect(face.eyes[0]).toBe(1);
    expect(face.eyes[4]).toBe(0);
    const rest = read({});
    expect(face.brows[4]).toBeGreaterThan(rest.brows[4]);
    expect(face.brows[0]).toBeLessThan(face.brows[4]);
  });

  it('closes the lids over an eye that flattens, and grows one that widens', () => {
    const flat = read({ syL: 0.4, oyL: 100 });
    expect(flat.eyes[0]).toBeGreaterThan(0.4);
    expect(flat.sockets[3]).toBe(1);
    const fromBelow = read({ syL: 0.6, oyL: 0 });
    expect(fromBelow.eyes[1]).toBeGreaterThan(0.6);
    expect(fromBelow.eyes[0]).toBe(0);
    const wide = read({ syL: 1.08, sxL: 1.05 });
    expect(wide.sockets[2]).toBeCloseTo(1.05, 5);
    expect(wide.sockets[3]).toBeCloseTo(1.08, 5);
  });

  it('looks where the rig looks, up being up', () => {
    const face = read({ gazeX: 0.5, gazeY: -0.6, hlX: 0.2, hlY: -0.3 });
    expect(face.look[0]).toBeCloseTo(0.5, 5);
    expect(face.look[1]).toBeCloseTo(0.6, 5);
    // The catch-lights trail behind the gaze: they are read from their own spring.
    expect(face.glint[0]).toBeCloseTo(0.2, 5);
    expect(face.glint[1]).toBeCloseTo(0.3, 5);
  });

  it('smiles, frowns and folds with one stroke that never opens (owner rule, 2026-12-19)', () => {
    const sag = (values: Partial<ChannelValues>) => read(values).mouth[3];
    expect(sag({ mouthCurve: 0.9 })).toBeGreaterThan(0.05);
    expect(sag({ mouthCurve: -0.9 })).toBeLessThan(-0.04);
    // What the rig parts, the stroke bends further: a laugh, a sob, the flex of a syllable.
    expect(sag({ mouthCurve: 0.9, mouthOpen: 0.4 })).toBeGreaterThan(sag({ mouthCurve: 0.9 }));
    expect(sag({ mouthCurve: -0.5, mouthOpen: 0.3 })).toBeLessThan(sag({ mouthCurve: -0.5 }));
    const spoken = sag({ mouthCurve: 0.2, mouthOpen: 0.66 }) - sag({ mouthCurve: 0.2 });
    expect(spoken).toBeGreaterThan(0.05);
    // A surprise goes neither way: short, and straight.
    const surprise = read({ mouthCurve: 0, mouthW: 0.5, mouthOpen: 0.75 });
    expect(Math.abs(surprise.mouth[3])).toBeLessThan(0.02);
    expect(surprise.mouth[2]).toBeLessThan(FACE.mouthHalf);
    // One corner up, the other down, for a doubt or a smirk.
    expect(read({ mouthSkew: 0.4 }).stroke[0]).toBeLessThan(-0.02);
    expect(read({ mouthSkew: -0.4 }).stroke[0]).toBeGreaterThan(0.02);
  });

  it('keeps the thickness of a stroke, whatever the rig opens', () => {
    for (const expression of SPIRIT_EXPRESSIONS)
      for (const mouthOpen of [0, 0.3, 0.66, 1]) {
        const pose = resolvePose(expression satisfies EyeExpression, 'billes');
        const { stroke } = read({ ...pose, mouthOpen });
        expect(stroke).toHaveLength(2);
        expect(stroke[1]).toBeGreaterThanOrEqual(Math.fround(FACE.mouthRadius));
        expect(stroke[1]).toBeLessThan(FACE.mouthRadius * 1.5);
      }
  });

  it('keeps a number a broken channel would spoil', () => {
    const face = read({ gazeX: NaN, mouthW: Infinity, browYL: NaN, stretchA: NaN, hlX: NaN });
    for (const part of Object.values(face))
      for (const value of part) expect(Number.isFinite(value)).toBe(true);
  });
});

describe('an eyebrow never touches its eye (owner rule, 2026-11-12)', () => {
  it.each([...SPIRIT_EXPRESSIONS])('%s, at rest and in the middle of a blink', expression => {
    const pose = resolvePose(expression satisfies EyeExpression, 'billes');
    for (const side of ['L', 'R'] as const)
      for (const blink of [0, 0.35, 0.7, 1]) {
        const values = { ...restChannelValues(), ...pose, [`blink${side}`]: blink };
        expect(gapOf(readFeature(values, side))).toBeGreaterThan(0.02);
      }
  });

  it('whatever the rig asks for, several times past what it plays', () => {
    const draw = scatter(20261219);
    const around = (reach: number) => (draw() * 2 - 1) * reach;
    for (let i = 0; i < 4000; i += 1) {
      const values: ChannelValues = {
        ...restChannelValues(),
        browYL: around(0.4),
        browXL: around(0.2),
        browRotL: around(40),
        browArcL: draw(),
        browSL: 0.7 + draw() * 0.7,
        blinkL: draw() < 0.5 ? 0 : draw(),
        lidTopL: draw() * 60,
        syL: 0.4 + draw() * 0.9,
        sxL: 0.8 + draw() * 0.4,
        oyL: draw() * 100,
        rotL: around(20),
        txL: around(0.2),
        tyL: around(0.2),
      };
      expect(gapOf(readFeature(values, 'L'))).toBeGreaterThan(0.018);
    }
  });

  it('stops under the edge of the glass when it is thrown up', () => {
    const thrown = { ...restChannelValues(), browYL: -0.5, browArcL: 1, tyL: -0.3 };
    const feature = readFeature(thrown, 'L');
    const [height] = placeBrow(feature);
    expect(height + feature.up).toBeLessThanOrEqual(FACE.browCeiling + 1e-6);
    expect(gapOf(feature)).toBeGreaterThan(0.02);
  });
});

/**
 * The faces of the 3D companions, read from the rig: each eye on its own side, BIP's mouth of one
 * stroke, lips that stay lips, and eyebrows that never touch an eye on any of them.
 */
import { describe, expect, it } from 'vitest';
import { SPIRIT_EXPRESSIONS } from '@/components/spirit/catalogue';
import type { EyeExpression } from '../../expression-engine';
import { restChannelValues, type ChannelValues } from '../../rig/channels';
import { resolvePose } from '../../rig/poses';
import { bipFace } from '../cast/bip';
import { castOf } from '../cast';
import { MODELS } from '../catalogue';
import {
  faceUniforms,
  placeBrow,
  readFace,
  readFeature,
  type Feature,
  type GlassFace,
  type PanelFace,
  type SkinFace,
} from '../faces';
import { INK_LASHES, LIGHT_LASHES } from '../lashes';
import { readPanelEye, showsInk, strokePoints, STROKE_POINTS } from '../panel';
import { EVERYONE, nameOf } from './published';

const BIP = bipFace(false);
const read = (values: Partial<ChannelValues>) =>
  readFace(faceUniforms(), { ...restChannelValues(), ...values }, BIP);

/** A repeatable scatter of numbers from 0 to 1. */
function scatter(seed: number) {
  let state = seed;
  return () => {
    state = (state * 16807) % 2147483647;
    return (state - 1) / 2147483646;
  };
}
/** Everything the rig may ask of one eye and its brow, several times past what it plays. */
function anything(draw: () => number): ChannelValues {
  const around = (reach: number) => (draw() * 2 - 1) * reach;
  return {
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
}

type Sculpted = GlassFace | SkinFace;

/** Points along each lash, outwards and up from the middle of the eye, and its half thickness. */
function lashPoints(spec: Sculpted, feature: Feature): (readonly [number, number, number])[] {
  if (!spec.lashes) return [];
  const { eyeHalfWidth: rx, eyeHalfHeight: ry } = spec;
  const { wide, tall, upper } = feature;
  const k = spec.kind === 'glass' ? 1 : rx / 0.25;
  return (spec.kind === 'glass' ? LIGHT_LASHES : INK_LASHES).flatMap(lash => {
    const open = 1.16 * ry + feature.slant * lash.at * rx * 0.6,
      shut = (-0.28 + 0.16 * lash.at ** 2) * ry;
    const root = Math.min(open + (shut - open) * upper, ry * Math.sqrt(1 - lash.at ** 2 * 0.985));
    const rises = lash.up - lash.falls * upper;
    return Array.from({ length: 11 }, (_, i) => {
      const t = ((i / 10) * lash.long * k) / Math.hypot(lash.out, rises);
      const thick = (lash.root + (lash.tip - lash.root) * (i / 10)) * k;
      return [(lash.at * rx + lash.out * t) * wide, (root + rises * t) * tall, thick] as const;
    });
  });
}

/**
 * The gap between a drawn eyebrow and what the eye shows, computed apart from the rule that
 * places it: the eye is a cloud of points inside its outline and under its lid, its lashes
 * included, the brow a stroke with a thickness.
 */
function sculptedGap(spec: Sculpted, values: ChannelValues, side: 'L' | 'R'): number {
  const feature = readFeature(values, side);
  const face = readFace(faceUniforms(), values, spec);
  const at = side === 'L' ? 0 : 4;
  const [height, slope, bend, half] = face.uBrows.slice(at, at + 4);
  const radius = face.uEyes[at + 3];
  const { eyeHalfWidth: rx, eyeHalfHeight: ry } = spec;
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
  for (const [x, y, thick] of lashPoints(spec, feature))
    for (let step = -20; step <= 20; step += 1) {
      const a = step / 20;
      const stroke = height - slope * half * a - bend * a * a;
      const distance = Math.hypot(feature.browX + half * a - x, stroke - y);
      gap = Math.min(gap, distance - radius - thick);
    }
  return gap;
}

/** The same on a screen, where the eye is whatever its drawing inks. */
function panelGap(spec: PanelFace, values: ChannelValues, side: 'L' | 'R'): number {
  const face = readFace(faceUniforms(), values, spec);
  const i = side === 'L' ? 0 : 1;
  const [height, slope, bend, half] = face.uBrows.slice(i * 4, i * 4 + 4);
  const middle = face.uBrowShift[i];
  const brow = Array.from({ length: 41 }, (_, n) => {
    const a = n / 20 - 1;
    return [middle + half * a, height - slope * half * a - bend * a * a] as const;
  });
  const eye = readPanelEye(values, spec, side);
  const ink: (readonly [number, number])[] = [];
  if (spec.drawing === 'stroke') {
    const path = new Float32Array(STROKE_POINTS * 2);
    const pen = strokePoints(values, side, path, 0);
    for (let n = 0; n < path.length; n += 2)
      ink.push([eye.x + path[n] * spec.em, eye.z + (path[n + 1] + pen.half) * spec.em]);
  } else {
    const reach = (eye.halfWidth + eye.halfHeight) * 1.4;
    for (let a = -30; a <= 30; a += 1)
      for (let b = -30; b <= 30; b += 1) {
        const at = [eye.x + (a / 30) * reach, eye.z + (b / 30) * reach] as const;
        if (showsInk(eye, ...at)) ink.push(at);
      }
  }
  let gap = Infinity;
  for (const [x, z] of ink)
    for (const [bx, bz] of brow) gap = Math.min(gap, Math.hypot(bx - x, bz - z));
  return gap - spec.browRadius;
}

describe('a face read from the rig', () => {
  it('gives each eye its own side: the rig speaks from where the viewer stands', () => {
    const face = read({ blinkL: 1, browYR: -0.1 });
    expect(face.uEyes[0]).toBe(1);
    expect(face.uEyes[4]).toBe(0);
    const rest = read({});
    expect(face.uBrows[4]).toBeGreaterThan(rest.uBrows[4]);
    expect(face.uBrows[0]).toBeLessThan(face.uBrows[4]);
  });

  it('closes the lids over an eye that flattens, and grows one that widens', () => {
    const flat = read({ syL: 0.4, oyL: 100 });
    expect(flat.uEyes[0]).toBeGreaterThan(0.4);
    expect(flat.uSockets[3]).toBe(1);
    const fromBelow = read({ syL: 0.6, oyL: 0 });
    expect(fromBelow.uEyes[1]).toBeGreaterThan(0.6);
    expect(fromBelow.uEyes[0]).toBe(0);
    const wide = read({ syL: 1.08, sxL: 1.05 });
    expect(wide.uSockets[2]).toBeCloseTo(1.05, 5);
    expect(wide.uSockets[3]).toBeCloseTo(1.08, 5);
  });

  it('looks where the rig looks, up being up', () => {
    const face = read({ gazeX: 0.5, gazeY: -0.6, hlX: 0.2, hlY: -0.3 });
    expect(face.uLook[0]).toBeCloseTo(0.5, 5);
    expect(face.uLook[1]).toBeCloseTo(0.6, 5);
    // The catch-lights trail behind the gaze: they are read from their own spring.
    expect(face.uGlint[0]).toBeCloseTo(0.2, 5);
    expect(face.uGlint[1]).toBeCloseTo(0.3, 5);
  });

  it.each(EVERYONE.map(one => [nameOf(one), one] as const))(
    '%s keeps a number a broken channel would spoil',
    (_name, wearer) => {
      const values = {
        ...restChannelValues(),
        ...{ gazeX: NaN, mouthW: Infinity, browYL: NaN, stretchA: NaN, hlX: NaN, rTopL: NaN },
        ...{ txL: NaN, mouthOpen: NaN, mouthCurve: NaN },
      };
      const face = readFace(faceUniforms(), values, castOf(wearer).look.face);
      for (const [name, part] of Object.entries(face))
        for (const value of part) expect(Number.isFinite(value), name).toBe(true);
    }
  );
});

describe('the mouth of BIP is one stroke that never opens (owner rule, 2026-12-19)', () => {
  it('smiles, frowns and folds', () => {
    const sag = (values: Partial<ChannelValues>) => read(values).uMouth[3];
    expect(sag({ mouthCurve: 0.9 })).toBeGreaterThan(0.05);
    expect(sag({ mouthCurve: -0.9 })).toBeLessThan(-0.04);
    // What the rig parts, the stroke bends further: a laugh, a sob, the flex of a syllable.
    expect(sag({ mouthCurve: 0.9, mouthOpen: 0.4 })).toBeGreaterThan(sag({ mouthCurve: 0.9 }));
    expect(sag({ mouthCurve: -0.5, mouthOpen: 0.3 })).toBeLessThan(sag({ mouthCurve: -0.5 }));
    const spoken = sag({ mouthCurve: 0.2, mouthOpen: 0.66 }) - sag({ mouthCurve: 0.2 });
    expect(spoken).toBeGreaterThan(0.05);
    // A surprise goes neither way: short, and straight.
    const surprise = read({ mouthCurve: 0, mouthW: 0.5, mouthOpen: 0.75 });
    expect(Math.abs(surprise.uMouth[3])).toBeLessThan(0.02);
    expect(surprise.uMouth[2]).toBeLessThan(BIP.mouthHalf);
    // One corner up, the other down, for a doubt or a smirk.
    expect(read({ mouthSkew: 0.4 }).uStroke[0]).toBeLessThan(-0.02);
    expect(read({ mouthSkew: -0.4 }).uStroke[0]).toBeGreaterThan(0.02);
  });

  it('keeps the thickness of a stroke, whatever the rig opens', () => {
    expect(MODELS.bip3d.body).toBe('bip');
    for (const expression of SPIRIT_EXPRESSIONS)
      for (const mouthOpen of [0, 0.3, 0.66, 1]) {
        const pose = resolvePose(expression satisfies EyeExpression, 'billes');
        const { uStroke } = read({ ...pose, mouthOpen });
        expect(uStroke).toHaveLength(2);
        expect(uStroke[1]).toBeGreaterThanOrEqual(Math.fround(BIP.mouthRadius));
        expect(uStroke[1]).toBeLessThan(BIP.mouthRadius * 1.5);
      }
  });
});

describe('the two BIPs', () => {
  it('have the same face, rounder eyes and finer features under their lashes for her', () => {
    const [his, hers] = [bipFace(false), bipFace(true)];
    expect([his.lashes, hers.lashes]).toEqual([false, true]);
    const round = (face: GlassFace) => face.eyeHalfHeight / face.eyeHalfWidth;
    expect(round(hers)).toBeGreaterThan(round(his) + 0.1);
    for (const finer of ['eyeX', 'browHalf', 'browRadius', 'mouthHalf'] as const)
      expect(hers[finer], finer).toBeLessThan(his[finer]);
    // the same heights: every scene says where the eyes and the mouth are
    expect([hers.eyeZ, hers.mouthZ]).toEqual([his.eyeZ, his.mouthZ]);
    // and the same stroke of a mouth, that never opens
    expect(
      readFace(faceUniforms(), { ...restChannelValues(), mouthOpen: 1 }, hers).uStroke
    ).toEqual(read({ mouthOpen: 1 }).uStroke);
  });
});

describe('a mouth with lips', () => {
  const oscar = castOf({ character: 'oscar3d', variant: 'male' }).look.face;
  const lips = (values: Partial<ChannelValues>) =>
    readFace(faceUniforms(), { ...restChannelValues(), ...values }, oscar);

  it('opens with the voice, and widens with the rig around its middle', () => {
    const gap = (face: ReturnType<typeof lips>) => face.uLipMore[1] - face.uLipMore[0];
    expect(gap(lips({ mouthOpen: 0.8 }))).toBeGreaterThan(gap(lips({ mouthOpen: 0.1 })) + 10);
    const narrow = lips({ mouthW: 0.4 }),
      wide = lips({ mouthW: 1 });
    expect(wide.uLip[1] - wide.uLip[0]).toBeGreaterThan(narrow.uLip[1] - narrow.uLip[0] + 10);
    expect((wide.uLip[0] + wide.uLip[1]) / 2).toBeCloseTo((narrow.uLip[0] + narrow.uLip[1]) / 2, 0);
  });
});

describe('an eyebrow never touches its eye, on anyone (owner rule, 2026-11-12)', () => {
  const faces = EVERYONE.map(wearer => [nameOf(wearer), wearer] as const);

  it.each(faces)(
    '%s, in every expression, at rest and in the middle of a blink',
    (_name, wearer) => {
      const { face } = castOf(wearer).look;
      const { faceStyle } = MODELS[wearer.character];
      for (const expression of SPIRIT_EXPRESSIONS) {
        const pose = resolvePose(expression satisfies EyeExpression, faceStyle);
        for (const side of ['L', 'R'] as const)
          for (const blink of [0, 0.35, 0.7, 1]) {
            const values = { ...restChannelValues(), ...pose, [`blink${side}`]: blink };
            const gap =
              face.kind === 'panel'
                ? panelGap(face, values, side)
                : sculptedGap(face, values, side);
            expect(gap, `${expression} ${side} ${blink}`).toBeGreaterThan(0.012);
          }
      }
    }
  );

  it.each(faces.filter(([, { character }]) => MODELS[character].body !== 'monitor'))(
    '%s, whatever the rig asks for',
    (_name, wearer) => {
      const { face } = castOf(wearer).look;
      if (face.kind === 'panel') throw new Error('a screen is drawn, not sculpted');
      const draw = scatter(20261219);
      for (let i = 0; i < 600; i += 1)
        // a third of a pixel at the largest size, where no performance ever goes
        expect(sculptedGap(face, anything(draw), 'L')).toBeGreaterThan(0.005);
    }
  );

  it('stops under the edge of the glass when it is thrown up', () => {
    const thrown = { ...restChannelValues(), browYL: -0.5, browArcL: 1, tyL: -0.3 };
    const feature: Feature = readFeature(thrown, 'L');
    const [height] = placeBrow(BIP, feature, () => 0);
    expect(height + feature.up).toBeLessThanOrEqual(BIP.browCeiling + 1e-6);
    expect(sculptedGap(BIP, thrown, 'L')).toBeGreaterThan(0.02);
  });
});

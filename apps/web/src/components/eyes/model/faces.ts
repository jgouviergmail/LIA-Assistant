/**
 * Where each face sits on its body, and how one frame of the rig is read into it.
 *
 * Every feature is a formula evaluated on the surface (`shaders/*-face.ts`), so it stays sharp
 * at any size and turns with the head. Units are the model's, seen from the front. The rig
 * speaks from the viewer's side: its left eye is the companion's right one.
 */
import type { ChannelValues, EyeSide } from '../rig/channels';
import { INK_LASHES, lashLine, LIGHT_LASHES, type Lash } from './lashes';
import { readLips } from './lips';
import { readPanelEye, ribbon, STROKE_POINTS, strokePoints, topOfInk } from './panel';
import { clamp, DEGREES, finite } from './scene/curves';

/** The eyes and the brows above them. */
export interface EyesSpec {
  readonly eyeX: number;
  readonly eyeZ: number;
  readonly eyeHalfWidth: number;
  readonly eyeHalfHeight: number;
  readonly browHeight: number;
  readonly browHalf: number;
  readonly browRadius: number;
  readonly browBend: number;
  /** An eyebrow never comes nearer to the eye than this (owner rule, 2026-11-12). */
  readonly browClearance: number;
  /** Nor does it climb past this, above the resting eye. */
  readonly browCeiling: number;
}

/** BIP's: light behind dark glass, its mouth one stroke that never opens. */
export interface GlassFace extends EyesSpec {
  readonly kind: 'glass';
  readonly lashes: boolean;
  /** Thickness of the line a closed eye leaves. */
  readonly shutLine: number;
  readonly mouthZ: number;
  readonly mouthHalf: number;
  readonly mouthSag: number;
  readonly mouthFold: number;
  readonly mouthDip: number;
  readonly mouthRadius: number;
}
/** A living face drawn on a body. */
export interface SkinFace extends EyesSpec {
  readonly kind: 'skin';
  readonly lashes: boolean;
  readonly mouthZ: number;
  /** Half the width and half the height of the frame the rig writes its mouth in. */
  readonly mouthHalf: number;
  readonly mouthTall: number;
  readonly browInk: string;
  readonly lashInk: string;
  readonly lipInk: string;
}
/** The bright panel of the screen, in one of its six drawings. */
export interface PanelFace extends EyesSpec {
  readonly kind: 'panel';
  readonly drawing: 'solid' | 'stroke';
  readonly panelZ: number;
  readonly panelWide: number;
  readonly panelTall: number;
  /** One em of the drawing, in units of the model. */
  readonly em: number;
  /** Radius of the pupil, zero when the style has none. */
  readonly pupil: number;
  readonly mouthZ: number;
  readonly mouthHalf: number;
  readonly mouthTall: number;
}
export type FaceSpec = GlassFace | SkinFace | PanelFace;

/** One eye and its brow, already measured. */
export interface Feature {
  /** Travel of the whole eye, brow included, then its width and height (1 at rest). */
  readonly across: number;
  readonly up: number;
  readonly wide: number;
  readonly tall: number;
  /** 0 open, 1 shut: the upper lid, then the lower one. */
  readonly upper: number;
  readonly lower: number;
  /** Slope of the upper lid, outwards. */
  readonly slant: number;
  readonly browY: number;
  readonly browX: number;
  readonly browTilt: number;
  readonly browArch: number;
  /** Raised, a brow stretches thin and long; pressed down, it thickens and shortens. */
  readonly browStretch: number;
}

type Numbers = Float32Array<ArrayBuffer>;
/** What the shaders draw, packed as they read it: the viewer's left eye first. */
export interface FaceUniforms {
  /** Upper lid, lower lid, slope, then the thickness of the brow above. */
  readonly uEyes: Numbers;
  /** Travel across and up, then width and height. */
  readonly uSockets: Numbers;
  /** Height (already lifted clear of the eye), slope, bend, half length. */
  readonly uBrows: Numbers;
  readonly uBrowShift: Numbers;
  /** Gaze across and up, pupil (on a panel, how big the drawing is), halo. */
  readonly uLook: Numbers;
  /** Where the catch-lights are: they arrive after the eye, as on something wet. */
  readonly uGlint: Numbers;
  /** How much the pair stretches along its travel, and which way it goes. */
  readonly uStretch: Numbers;
  /** A mouth of one stroke: centre across and up, half width, sag of the smile. */
  readonly uMouth: Numbers;
  /** How its corners part (the viewer's right one up), and half its thickness. */
  readonly uStroke: Numbers;
  /** A mouth with lips: left, right, corner, skew; upper, lower, corner depth, tongue. */
  readonly uLip: Numbers;
  readonly uLipMore: Numbers;
  readonly uTeeth: Numbers;
  readonly uMouthAt: Numbers;
  /** A screen's eyes: their corner radii, their lids and their blink. */
  readonly uCorners: Numbers;
  readonly uLids: Numbers;
  /** Where each box is stretched from, then the size and the presence of the pupil. */
  readonly uHold: Numbers;
  /** An eye drawn with a stroke: its points, then its thickness and its closing half. */
  readonly uPathLeft: Numbers;
  readonly uPathRight: Numbers;
  readonly uPen: Numbers;
}
export type FaceUniform = keyof FaceUniforms;

const numbers = (size: number): Numbers => new Float32Array(size);
export const faceUniforms = (): FaceUniforms => ({
  uEyes: numbers(8),
  uSockets: numbers(8),
  uBrows: numbers(8),
  uBrowShift: numbers(2),
  uLook: numbers(4),
  uGlint: numbers(2),
  uStretch: numbers(2),
  uMouth: numbers(4),
  uStroke: numbers(2),
  uLip: numbers(4),
  uLipMore: numbers(4),
  uTeeth: numbers(2),
  uMouthAt: numbers(2),
  uCorners: numbers(8),
  uLids: numbers(8),
  uHold: numbers(4),
  uPathLeft: numbers(STROKE_POINTS * 2),
  uPathRight: numbers(STROKE_POINTS * 2),
  uPen: numbers(4),
});

/** Where a panel reads the size of its drawing in `uLook`. */
export const PANEL_SIZE = 2;

/** The rig's resting mouth is drawn at this share of its full span. */
const MOUTH_AT_REST = 0.72;
/** How far BIP's stroke bends for a mouth the rig opens wide, and past which limits it never goes. */
const PART_BEND = 3;
const BEND_LIMITS = [-1.6, 1.75] as const;

export function readFeature(values: Readonly<ChannelValues>, side: EyeSide): Feature {
  // Outwards is the viewer's left for the left eye, the viewer's right for the other.
  const mirror = side === 'L' ? 1 : -1;
  const height = values[`sy${side}`];
  // An eye that flattens closes its lids over an intact iris; one that widens really grows.
  const squash = clamp(1 - height, 0, 1);
  const anchor = clamp(values[`oy${side}`] / 100, 0, 1);
  const lid = (values[`lidTop${side}`] / 100) * 1.15;
  return {
    across: clamp(values[`tx${side}`], -0.06, 0.06),
    up: clamp(-values[`ty${side}`], -0.05, 0.05),
    wide: clamp(values[`sx${side}`], 0.86, 1.1),
    tall: clamp(height, 1, 1.12),
    upper: clamp(Math.max(values[`blink${side}`], lid) + squash * anchor * 0.9, 0, 1),
    lower: clamp((values[`lidBot${side}`] / 100) * 1.3 + squash * (1 - anchor) * 2.2, 0, 1),
    slant: clamp(mirror * values[`rot${side}`] * 0.05, -1, 1),
    browY: clamp(-values[`browY${side}`], -0.12, 0.12),
    browX: clamp(-mirror * values[`browX${side}`], -0.08, 0.08),
    browTilt: clamp(mirror * values[`browRot${side}`] * DEGREES, -0.6, 0.6),
    browArch: 0.4 + clamp(values[`browArc${side}`], 0, 1) * 5,
    browStretch: clamp(values[`browS${side}`], 0.8, 1.25),
  };
}

/** Points of the eyebrow, from one end to the other, held clear of the eye. */
const BROW_SAMPLES = [-1, -0.75, -0.5, -0.25, 0, 0.25, 0.5, 0.75, 1] as const;
/** Over how much of its travel the rule takes hold of a brow. */
const SOFT = 0.03;

/** Height of the edge of the upper lid, at a distance outwards from the middle of the eye. */
function lidAt({ eyeHalfWidth: rx, eyeHalfHeight: ry }: EyesSpec, feature: Feature, at: number) {
  const open = 1.16 * ry + feature.slant * at * 0.6;
  const shut = (-0.28 + 0.16 * (at / rx) ** 2) * ry;
  return open + (shut - open) * feature.upper;
}

/** Top of what a sculpted eye shows at `x` from its centre, lid included, plus the clearance. */
function visibleTop(spec: EyesSpec, feature: Feature, x: number): number {
  const { eyeHalfWidth: rx, eyeHalfHeight: ry, browClearance: clear } = spec;
  const across = x / (rx * feature.wide + clear);
  const outline = (ry * feature.tall + clear) * Math.sqrt(Math.max(1 - across * across, 0));
  const lid = Math.max(lidAt(spec, feature, x / feature.wide), -0.2 * ry) * feature.tall + clear;
  return Math.min(outline, lid);
}

/** The lashes of a face, and the size they are drawn at. */
function lashesOf(spec: GlassFace | SkinFace): readonly [lashes: readonly Lash[], scale: number] {
  if (!spec.lashes) return [[], 1];
  return spec.kind === 'glass' ? [LIGHT_LASHES, 1] : [INK_LASHES, spec.eyeHalfWidth / 0.25];
}

/** How much wider than its clearance a brow passes over a lash, seen from the side. */
const OVER_A_LASH = 1.45;
/**
 * How high a brow must stand above the lashes at `x`: full above each of them, then falling away
 * on both sides, so that a brow that slides past one is lifted without a start.
 */
function lashTop(spec: GlassFace | SkinFace, feature: Feature): (x: number) => number {
  const [lashes, scale] = lashesOf(spec);
  const lid = {
    halfWidth: spec.eyeHalfWidth,
    halfHeight: spec.eyeHalfHeight,
    topAt: (at: number) => lidAt(spec, feature, at),
    shut: feature.upper,
  };
  const points = lashes.flatMap(lash => {
    const [root, tip] = lashLine(lash, scale, lid);
    return [0, 0.5, 1].map(
      t =>
        [
          (root[0] + (tip[0] - root[0]) * t) * feature.wide,
          (root[1] + (tip[1] - root[1]) * t) * feature.tall,
        ] as const
    );
  });
  const clear = OVER_A_LASH * spec.browClearance;
  return x => Math.max(-Infinity, ...points.map(([at, high]) => high + clear - Math.abs(x - at)));
}

/** A stroke that keeps its drawn height where it can, and rises as a whole where the eye
 * would touch it: it is never bent, so it stays the stroke the rig asked for. `topAt` says
 * how high the eye reaches at a distance from its centre, clearance included. */
export function placeBrow(
  spec: EyesSpec,
  feature: Pick<Feature, 'browTilt' | 'browStretch' | 'browY' | 'browArch' | 'browX' | 'up'>,
  topAt: (x: number) => number
): [number, number, number, number] {
  const slope = Math.tan(-feature.browTilt),
    half = spec.browHalf * feature.browStretch * Math.cos(feature.browTilt),
    height = spec.browHeight + feature.browY,
    bend = spec.browBend * feature.browArch;
  let missing = -Infinity,
    highest = -Infinity;
  for (const at of BROW_SAMPLES) {
    const stroke = height - slope * half * at - bend * at * at;
    missing = Math.max(missing, topAt(feature.browX + half * at) - stroke);
    highest = Math.max(highest, stroke);
  }
  // Rounded where the rule takes over, so that a brow never lands on a hard stop.
  const near = Math.max(SOFT - Math.abs(missing), 0) / SOFT;
  const lift = Math.max(missing, 0) + (near ** 3 * SOFT) / 6;
  // Something ends above: a brow thrown up stops under it, as far as the eye leaves room.
  const over = Math.max(highest + feature.up - spec.browCeiling, 0);
  const room = Math.max(-missing - SOFT, 0);
  return [height + lift - Math.min(over, room), slope, bend, half];
}

/** The fast-travel deformation stays subtle on a sculpted face, as it does on the others. */
const STRETCH_MAX = 0.06;

function readStroke(out: FaceUniforms, values: Readonly<ChannelValues>, spec: GlassFace) {
  // BIP's mouth is ONE stroke and never opens (owner rule, 2026-12-19). What the rig parts, the
  // stroke bends further, the way it already goes: a laugh is a deeper smile, a syllable a flex
  // of the line. A mouth that goes neither way, a surprise, stays a short straight stroke.
  const curve = clamp(values.mouthCurve, -1, 1),
    part = clamp(values.mouthOpen, 0, 1);
  const bend = 0.2 + curve * 1.05 + (curve / (Math.abs(curve) + 0.2)) * part * PART_BEND;
  out.uMouth.set([
    clamp(values.mouthX, -0.2, 0.2),
    clamp(-values.mouthY, -0.06, 0.08) - spec.mouthDip * part,
    spec.mouthHalf * clamp(values.mouthW / MOUTH_AT_REST, 0.25, 1.35),
    spec.mouthSag * clamp(bend, ...BEND_LIMITS),
  ]);
  out.uStroke.set([
    spec.mouthFold * clamp(-values.mouthSkew, -1, 1),
    spec.mouthRadius * (1 + 0.3 * part),
  ]);
}

function readMouth(out: FaceUniforms, values: Readonly<ChannelValues>) {
  const lips = readLips(values);
  // The rig's width narrows and widens the whole mouth around its middle.
  const wide = clamp(values.mouthW / MOUTH_AT_REST, 0.4, 1.5) ** 0.75;
  out.uLip.set([
    50 - (50 - lips.left) * wide,
    50 + (lips.right - 50) * wide,
    lips.corner,
    lips.skew,
  ]);
  out.uLipMore.set([lips.upper, lips.lower, lips.edgeDepth, lips.tongue]);
  out.uTeeth.set([lips.toothStart, lips.toothDepth]);
  out.uMouthAt.set([clamp(values.mouthX, -0.2, 0.2), clamp(-values.mouthY, -0.06, 0.08)]);
}

function readSculpted(
  out: FaceUniforms,
  values: Readonly<ChannelValues>,
  spec: GlassFace | SkinFace
) {
  (['L', 'R'] as const).forEach((side, i) => {
    const feature = readFeature(values, side);
    out.uEyes.set(
      [feature.upper, feature.lower, feature.slant, spec.browRadius / feature.browStretch],
      i * 4
    );
    out.uSockets.set([feature.across, feature.up, feature.wide, feature.tall], i * 4);
    const overLashes = lashTop(spec, feature);
    out.uBrows.set(
      placeBrow(spec, feature, x => Math.max(visibleTop(spec, feature, x), overLashes(x))),
      i * 4
    );
    out.uBrowShift[i] = feature.browX;
  });
}

/** Height of the ink of a stroke near `x`, as shares of one em from the eye's middle. */
function topOfStroke(points: Float32Array, half: number, x: number): number {
  let top = -Infinity;
  for (let i = 0; i < points.length; i += 2)
    if (Math.abs(points[i] - x) < half + 0.08) top = Math.max(top, points[i + 1] + half);
  return top;
}

function readPanel(out: FaceUniforms, values: Readonly<ChannelValues>, spec: PanelFace) {
  const { em } = spec;
  (['L', 'R'] as const).forEach((side, i) => {
    const eye = readPanelEye(values, spec, side);
    out.uEyes.set([eye.x, eye.z, eye.halfWidth, eye.halfHeight], i * 4);
    out.uSockets.set([eye.lean, eye.turn, eye.wide, eye.tall], i * 4);
    out.uCorners.set(eye.radii, i * 4);
    out.uLids.set([eye.lidTop, eye.lidBottom, eye.lidRound, eye.blink], i * 4);
    out.uHold[i] = eye.anchor;
    const path = side === 'L' ? out.uPathLeft : out.uPathRight;
    if (spec.drawing === 'stroke') {
      const pen = strokePoints(values, side, path, 0);
      out.uPen[i] = pen.half;
      out.uPen[i + 2] = pen.closing;
    }
    const topAt = (x: number) => {
      const top =
        spec.drawing === 'stroke'
          ? topOfStroke(path, out.uPen[i], x / em) * em
          : (topOfInk(eye, eye.x + x) ?? -Infinity) - eye.z;
      return top + spec.browClearance + spec.browRadius;
    };
    const slide = clamp(values[`browX${side}`], -0.4, 0.4) * em;
    const [height, slope, bend, half] = placeBrow(
      spec,
      {
        // The sheet turns clockwise; here a brow is read from the viewer's left to the right.
        browTilt: clamp(-values[`browRot${side}`] * DEGREES, -0.5, 0.5),
        browStretch: clamp(values[`browS${side}`], 0.8, 1.25),
        browY: -finite(values[`browY${side}`]) * em,
        browArch: 0.4 + clamp(values[`browArc${side}`], 0, 1) * 5,
        browX: slide,
        up: eye.z - spec.eyeZ,
      },
      topAt
    );
    out.uBrows.set([eye.z + height, slope, bend, half], i * 4);
    out.uBrowShift[i] = eye.x + slide;
  });
  const shown = spec.drawing === 'stroke' ? (values.strokeRoundL + values.strokeRoundR) / 2 : 1;
  out.uHold[2] = spec.pupil * clamp((values.pupilL + values.pupilR) / 2, 0.4, 1.6);
  out.uHold[3] = clamp(shown, 0, 1);
  const { upper, lower, skew } = ribbon(values);
  out.uLip.set([spec.mouthHalf * clamp(values.mouthW, 0.2, 1.5), spec.mouthTall, 32, skew]);
  out.uLipMore.set([upper, lower, 4, spec.browRadius]);
  out.uMouthAt.set([
    (clamp(values.mouthX, -0.5, 0.5) + clamp(values.headYaw, -1, 1) * 0.05) * em,
    spec.mouthZ - (clamp(values.mouthY, -0.4, 0.4) + clamp(values.mouthOpen, 0, 1) * 0.035) * em,
  ]);
}

/** Read one frame of the rig into what the face shows. */
export function readFace(
  out: FaceUniforms,
  values: Readonly<ChannelValues>,
  spec: FaceSpec
): FaceUniforms {
  out.uLook.set([
    clamp(values.gazeX, -1, 1),
    clamp(-values.gazeY, -1, 1),
    clamp((values.pupilL + values.pupilR) / 2, 0.5, 1.35),
    clamp(values.glow, 0.4, 1.8),
  ]);
  if (spec.kind === 'panel') {
    out.uLook[PANEL_SIZE] = 1;
    readPanel(out, values, spec);
    return out;
  }
  readSculpted(out, values, spec);
  out.uGlint.set([clamp(values.hlX, -1, 1), clamp(-values.hlY, -1, 1)]);
  out.uStretch.set([
    clamp(values.stretchK, 0, STRETCH_MAX),
    // The rig measures its angle downwards, the screen upwards.
    -finite(values.stretchA) * DEGREES,
  ]);
  if (spec.kind === 'glass') readStroke(out, values, spec);
  else readMouth(out, values);
  return out;
}

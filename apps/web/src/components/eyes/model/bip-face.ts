/**
 * BIP's face: what the rig says, read as a drawing on a round-cornered screen.
 *
 * Every feature is a formula evaluated on the glass (`shaders/body.ts`), so it stays sharp
 * at any size and turns with the head. Units are the model's, on the plane of the screen.
 * The rig speaks from the viewer's side: its left eye is BIP's right one.
 */
import type { ChannelValues, EyeSide } from '../rig/channels';

/** Where the features sit on the screen, read by the shader and by the rule of the brows. */
export const FACE = {
  eyeX: 0.307,
  eyeZ: 1.3395,
  eyeHalfWidth: 0.2275,
  eyeHalfHeight: 0.1823,
  /** Thickness of the line a closed eye leaves. */
  shutLine: 0.04,
  browHeight: 0.2637,
  browHalf: 0.1693,
  browRadius: 0.013,
  browBend: 0.0112,
  /** An eyebrow never comes nearer to the eye than this (owner rule, 2026-11-12). */
  browClearance: 0.043,
  /** Nor does it climb past this, above the resting eye: the black edge of the glass is near. */
  browCeiling: 0.405,
  mouthZ: 1.016,
  mouthHalf: 0.1716,
  mouthSag: 0.07,
  /** How far a corner rises above the middle of the stroke, the other one sinking as much. */
  mouthFold: 0.09,
  /** How far the stroke goes down on a syllable. */
  mouthDip: 0.022,
  mouthRadius: 0.014,
} as const;

/** One eye and its brow, already measured on the screen. */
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

/** What the shader draws, packed as it reads it: the viewer's left eye first. */
export interface FaceUniforms {
  /** Upper lid, lower lid, slope, then the thickness of the brow above. */
  readonly eyes: Float32Array<ArrayBuffer>;
  /** Travel across and up, then width and height. */
  readonly sockets: Float32Array<ArrayBuffer>;
  /** Height (already lifted clear of the eye), slope, bend, half length. */
  readonly brows: Float32Array<ArrayBuffer>;
  readonly browShift: Float32Array<ArrayBuffer>;
  /** Gaze across and up, pupil, halo. */
  readonly look: Float32Array<ArrayBuffer>;
  /** Where the catch-lights are: they arrive after the eye, as on something wet. */
  readonly glint: Float32Array<ArrayBuffer>;
  /** How much the pair stretches along its travel, and which way it goes. */
  readonly stretch: Float32Array<ArrayBuffer>;
  /** The mouth, one stroke: centre across and up, half width, sag of the smile. */
  readonly mouth: Float32Array<ArrayBuffer>;
  /** How its corners part (the viewer's right one up), and half its thickness. */
  readonly stroke: Float32Array<ArrayBuffer>;
}

export const faceUniforms = (): FaceUniforms => ({
  eyes: new Float32Array(8),
  sockets: new Float32Array(8),
  brows: new Float32Array(8),
  browShift: new Float32Array(2),
  look: new Float32Array(4),
  glint: new Float32Array(2),
  stretch: new Float32Array(2),
  mouth: new Float32Array(4),
  stroke: new Float32Array(2),
});

const DEGREES = Math.PI / 180;
/** The rig's resting mouth is drawn at this share of its full span. */
const MOUTH_AT_REST = 0.72;
/** How far the stroke bends for a mouth the rig opens wide, and past which limits it never goes. */
const PART_BEND = 3;
const BEND_LIMITS = [-1.6, 1.75] as const;

const finite = (value: number) => (Number.isFinite(value) ? value : 0);
const clamp = (value: number, low: number, high: number) =>
  Math.min(Math.max(finite(value), low), high);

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

/** Top of what the eye shows at `x` from its centre, lid included, plus the clearance. */
function visibleTop(feature: Feature, x: number): number {
  const { eyeHalfWidth: rx, eyeHalfHeight: ry, browClearance: clear } = FACE;
  const across = x / (rx * feature.wide + clear);
  const outline = (ry * feature.tall + clear) * Math.sqrt(Math.max(1 - across * across, 0));
  const at = x / feature.wide;
  const open = 1.16 * ry + feature.slant * at * 0.6;
  const shut = (-0.28 + 0.16 * (at / rx) ** 2) * ry;
  const lid = Math.max(open + (shut - open) * feature.upper, -0.2 * ry) * feature.tall + clear;
  return Math.min(outline, lid);
}

/** A stroke that keeps its drawn height where it can, and rises as a whole where the eye
 * would touch it: it is never bent, so it stays the stroke the rig asked for. */
export function placeBrow(feature: Feature): [number, number, number, number] {
  const slope = Math.tan(-feature.browTilt),
    half = FACE.browHalf * feature.browStretch * Math.cos(feature.browTilt),
    height = FACE.browHeight + feature.browY,
    bend = FACE.browBend * feature.browArch;
  let missing = -Infinity,
    highest = -Infinity;
  for (const at of BROW_SAMPLES) {
    const stroke = height - slope * half * at - bend * at * at;
    missing = Math.max(missing, visibleTop(feature, feature.browX + half * at) - stroke);
    highest = Math.max(highest, stroke);
  }
  // Rounded where the rule takes over, so that a brow never lands on a hard stop.
  const near = Math.max(SOFT - Math.abs(missing), 0) / SOFT;
  const lift = Math.max(missing, 0) + (near ** 3 * SOFT) / 6;
  // The glass ends above: a brow thrown up stops under its edge, as far as the eye leaves room.
  const over = Math.max(highest + feature.up - FACE.browCeiling, 0);
  const room = Math.max(-missing - SOFT, 0);
  return [height + lift - Math.min(over, room), slope, bend, half];
}

/** The fast-travel deformation stays subtle on a sculpted face, as it does on the others. */
const STRETCH_MAX = 0.06;

/** Read one frame of the rig into what the screen shows. */
export function readFace(out: FaceUniforms, values: Readonly<ChannelValues>): FaceUniforms {
  (['L', 'R'] as const).forEach((side, i) => {
    const feature = readFeature(values, side);
    out.eyes.set(
      [feature.upper, feature.lower, feature.slant, FACE.browRadius / feature.browStretch],
      i * 4
    );
    out.sockets.set([feature.across, feature.up, feature.wide, feature.tall], i * 4);
    out.brows.set(placeBrow(feature), i * 4);
    out.browShift[i] = feature.browX;
  });
  out.look.set([
    clamp(values.gazeX, -1, 1),
    clamp(-values.gazeY, -1, 1),
    clamp((values.pupilL + values.pupilR) / 2, 0.5, 1.35),
    clamp(values.glow, 0.4, 1.8),
  ]);
  out.glint.set([clamp(values.hlX, -1, 1), clamp(-values.hlY, -1, 1)]);
  out.stretch.set([
    clamp(values.stretchK, 0, STRETCH_MAX),
    // The rig measures its angle downwards, the screen upwards.
    -finite(values.stretchA) * DEGREES,
  ]);
  // The mouth is ONE stroke and never opens (owner rule, 2026-12-19). What the rig parts, the
  // stroke bends further, the way it already goes: a laugh is a deeper smile, a syllable a flex
  // of the line. A mouth that goes neither way, a surprise, stays a short straight stroke.
  const curve = clamp(values.mouthCurve, -1, 1),
    part = clamp(values.mouthOpen, 0, 1);
  const bend = 0.2 + curve * 1.05 + (curve / (Math.abs(curve) + 0.2)) * part * PART_BEND;
  out.mouth.set([
    clamp(values.mouthX, -0.2, 0.2),
    clamp(-values.mouthY, -0.06, 0.08) - FACE.mouthDip * part,
    FACE.mouthHalf * clamp(values.mouthW / MOUTH_AT_REST, 0.25, 1.35),
    FACE.mouthSag * clamp(bend, ...BEND_LIMITS),
  ]);
  out.stroke.set([
    FACE.mouthFold * clamp(-values.mouthSkew, -1, 1),
    FACE.mouthRadius * (1 + 0.3 * part),
  ]);
  return out;
}

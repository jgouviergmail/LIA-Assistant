/**
 * The six faces of the screen as numbers: the very drawings the page shows on its screens
 * (`styles/eyes.css`), read from the same channels, for a panel drawn by the graphics card.
 *
 * Lengths are the sheet's em, brought to the model by `PanelFace.em`; heights grow upwards. An
 * eye is a box with round corners, turned and stretched around its anchor, covered by its lids;
 * two styles are drawn with a stroke instead.
 */
import type { ChannelValues, EyeSide } from '../rig/channels';
import { strokeContours } from '../rig/stroke-geometry';
import type { PanelFace } from './faces';
import { clamp, DEGREES, finite } from './scene/curves';

type Values = Readonly<ChannelValues>;

/** One eye box as the sheet places it, in units of the model. */
export interface PanelEye {
  /** Its centre, travel and gaze included. */
  readonly x: number;
  readonly z: number;
  readonly halfWidth: number;
  readonly halfHeight: number;
  /** The lean of the style, then the one of the expression; counter-clockwise, in radians. */
  readonly lean: number;
  readonly turn: number;
  readonly wide: number;
  readonly tall: number;
  /** Corner radii: across and up, at the top then at the bottom. */
  readonly radii: readonly [number, number, number, number];
  /** Where the box is stretched from, above its centre. */
  readonly anchor: number;
  /** How far down the upper lid comes, how far up the lower one, and how round their edge is. */
  readonly lidTop: number;
  readonly lidBottom: number;
  readonly lidRound: number;
  readonly blink: number;
}

/** Corner radii never meet: a sheet shrinks them together, as here. */
function corners(values: Values, side: EyeSide, width: number, height: number, em: number) {
  const radius = (channel: 'rTop' | 'rvTop' | 'rBot' | 'rvBot') =>
    Math.max(finite(values[`${channel}${side}`]), 0) * em;
  const top = radius('rTop'),
    topUp = radius('rvTop'),
    low = radius('rBot'),
    lowUp = radius('rvBot');
  const fit = Math.min(
    1,
    width / Math.max(2 * top, 1e-6),
    width / Math.max(2 * low, 1e-6),
    height / Math.max(topUp + lowUp, 1e-6)
  );
  return [top * fit, topUp * fit, low * fit, lowUp * fit] as const;
}

export function readPanelEye(values: Values, spec: PanelFace, side: EyeSide): PanelEye {
  const { em } = spec;
  const width = spec.eyeHalfWidth * 2,
    height = spec.eyeHalfHeight * 2;
  const sign = side === 'L' ? -1 : 1;
  return {
    x:
      sign * spec.eyeX +
      (clamp(values[`tx${side}`], -0.5, 0.5) + clamp(values.gazeX, -1, 1) * 0.09) * em,
    z: spec.eyeZ - (clamp(values[`ty${side}`], -0.5, 0.5) + clamp(values.gazeY, -1, 1) * 0.07) * em,
    halfWidth: width / 2,
    halfHeight: height / 2,
    lean: -finite(values[`baseRot${side}`]) * DEGREES,
    turn: -finite(values[`rot${side}`]) * DEGREES,
    wide: clamp(values[`sx${side}`], 0.1, 1.6),
    tall: clamp(values[`sy${side}`], 0.06, 1.6),
    radii: corners(values, side, width, height, em),
    anchor: (0.5 - clamp(values[`oy${side}`], 0, 100) / 100) * height,
    lidTop: (clamp(values[`lidTop${side}`], 0, 100) / 100) * height,
    lidBottom: (clamp(values[`lidBot${side}`], 0, 100) / 100) * height,
    lidRound: Math.max(finite(values[`lidR${side}`]), 0) * em,
    // An eye already drawn as a level line has nothing left to close.
    blink:
      clamp(values[`blink${side}`], -0.3, 1) *
      (spec.drawing === 'stroke' ? 1 - clamp(values[`strokeHorizontal${side}`], 0, 1) : 1),
  };
}

/** A point of the panel in the box of an eye, before it was turned and stretched. */
function inBox(eye: PanelEye, x: number, z: number): [number, number] {
  const a = Math.cos(eye.lean),
    b = Math.sin(eye.lean);
  const dx = x - eye.x,
    dz = z - eye.z;
  const u = (a * dx + b * dz) / eye.wide,
    v = (-b * dx + a * dz - eye.anchor) / eye.tall;
  const c = Math.cos(eye.turn),
    s = Math.sin(eye.turn);
  return [c * u + s * v, -s * u + c * v + eye.anchor];
}

/** Whether the eye shows ink at this point, its sustained lids included (the shader's shape). */
export function showsInk(eye: PanelEye, x: number, z: number): boolean {
  const [u, v] = inBox(eye, x, z);
  const { halfWidth: w, halfHeight: h } = eye;
  if (Math.abs(u) > w || v > h - eye.lidTop || v < -h + eye.lidBottom) return false;
  const up = v > 0;
  const rx = up ? eye.radii[0] : eye.radii[2],
    ry = up ? eye.radii[1] : eye.radii[3];
  const cx = Math.abs(u) - (w - rx),
    cz = Math.abs(v) - (h - ry);
  if (cx <= 0 || cz <= 0 || rx <= 0 || ry <= 0) return true;
  return (cx / rx) ** 2 + (cz / ry) ** 2 <= 1;
}

/** Height of the top of the ink at `x`, or `null` where the eye shows nothing. */
export function topOfInk(eye: PanelEye, x: number): number | null {
  const reach = (eye.halfHeight + eye.halfWidth) * 1.7;
  const step = reach / 36;
  let z = eye.z + reach;
  while (z > eye.z - reach && !showsInk(eye, x, z)) z -= step;
  if (z <= eye.z - reach) return null;
  let out = z + step;
  for (let i = 0; i < 9; i += 1) {
    const middle = (z + out) / 2;
    if (showsInk(eye, x, middle)) z = middle;
    else out = middle;
  }
  return out;
}

/** How many points a stroke is sampled in. */
export const STROKE_POINTS = 16;

/** The stroke of `traits` and `anneaux`, from one end to the other, in shares of one em. */
export function strokePoints(values: Values, side: EyeSide, out: Float32Array, first: number) {
  const { upper, lowerOpacity, width } = strokeContours(values, side);
  const c = (upper.match(/-?[\d.]+/g) ?? []).map(Number);
  for (let i = 0; i < STROKE_POINTS; i += 1) {
    const t = i / (STROKE_POINTS - 1),
      k = 1 - t;
    const at = (n: number) =>
      k * k * k * c[n] + 3 * k * k * t * c[n + 2] + 3 * k * t * t * c[n + 4] + t * t * t * c[n + 6];
    out[first + i * 2] = at(0) / 100 - 0.5;
    out[first + i * 2 + 1] = 0.5 - at(1) / 100;
  }
  return { closing: lowerOpacity, half: width / 200 };
}

/** The mouth of a screen: a ribbon that thickens as it parts (`face-geometry.ts`, `mouthPath`). */
export function ribbon(values: Values) {
  const curve = clamp(values.mouthCurve, -1, 1),
    arc = clamp(values.mouthArc, 0, 1),
    open = clamp(values.mouthOpen, 0, 1);
  const upper = 32 + curve * 22 - arc * arc * 9;
  const closed = 6 + arc * arc * 32;
  return {
    upper,
    lower: upper + closed + open * (80 - upper - closed),
    skew: clamp(values.mouthSkew, -1, 1) * 7,
  };
}

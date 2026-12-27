/**
 * What a scene and the person's hand add to a living face: the rig's own channels are read,
 * moved by the numbers, and handed to the face as if the rig had said them (`faces.ts`). A few
 * tricks no channel can say are played on what the face is about to draw.
 */
import type { ChannelValues, EyeSide } from '../../rig/channels';
import { PANEL_SIZE, type FaceSpec, type FaceUniforms, type PanelFace } from '../faces';
import { mix, unit as share } from '../scene/curves';
import type { BodyNumber, Reading } from './numbers';

/** Where it looks, and how much of its own gaze that replaces. */
export interface Aim {
  readonly x: number;
  readonly y: number;
  readonly much: number;
}
export const NO_AIM: Aim = { x: 0, y: 0, much: 0 };

/** The head follows the eyes by this share, as it does under the rig. */
const HEAD_FOLLOWS = 0.35;
/** How far the lower lid comes up on an eye that smiles, in percent of it. */
const SMILING_LID = 62;

const EYES = [
  { eye: 'L', outwards: 1 },
  { eye: 'R', outwards: -1 },
] as const satisfies readonly { eye: EyeSide; outwards: number }[];

/** Write the face of this instant into `out`, which the caller keeps from one to the next. */
export function playFace(
  out: ChannelValues,
  values: Readonly<ChannelValues>,
  read: Reading,
  aims: readonly Aim[]
): ChannelValues {
  Object.assign(out, values);
  for (const aim of aims) {
    out.gazeX = mix(out.gazeX, aim.x, aim.much);
    out.gazeY = mix(out.gazeY, aim.y, aim.much);
    out.hlX = mix(out.hlX, aim.x * 0.8, aim.much);
    out.hlY = mix(out.hlY, aim.y * 0.8, aim.much);
  }
  out.headYaw += (out.gazeX - values.gazeX) * HEAD_FOLLOWS;
  out.headPitch += (out.gazeY - values.gazeY) * HEAD_FOLLOWS;
  const shut = read('lids'),
    glad = share(read('glad'));
  for (const { eye, outwards } of EYES) {
    const of = (name: 'lid' | 'open' | 'brow' | 'frown') => read(`${name}${eye}`);
    out[`blink${eye}`] = share(Math.max(values[`blink${eye}`], shut, of('lid')) - of('open'));
    out[`lidBot${eye}`] = mix(values[`lidBot${eye}`], SMILING_LID, glad);
    out[`browY${eye}`] -= read('brows') + of('brow');
    out[`browRot${eye}`] += outwards * (read('frown') + of('frown'));
    out[`pupil${eye}`] *= read('pupils');
  }
  out.mouthCurve = Math.min(Math.max(out.mouthCurve + read('curve'), -1), 1);
  out.mouthArc = Math.abs(out.mouthCurve);
  out.mouthW *= read('wide');
  out.mouthSkew += read('skew');
  out.mouthOpen = share(out.mouthOpen + read('open'));
  out.glow *= read('glow');
  return out;
}

const TRICKS: readonly BodyNumber[] = [
  'baldL',
  'baldR',
  'crookL',
  'crookR',
  'zoomL',
  'zoomR',
  'small',
  'aside',
  'above',
];
/** Out of sight: below the ground. */
const AWAY = -9;

/** One eye bigger, a brow crooked or stolen. */
function trickOne(face: FaceUniforms, i: number, eye: EyeSide, read: Reading) {
  const at = i * 4,
    zoom = read(`zoom${eye}`);
  face.uSockets[at + 2] *= zoom;
  face.uSockets[at + 3] *= zoom;
  face.uBrows[at] += read(`crookHigh${eye}`) + (zoom - 1) * 0.34;
  face.uBrows[at + 1] += read(`crook${eye}`);
  if (read(`bald${eye}`) > 0.5) face.uBrows[at] = AWAY;
}

/** The drawing of a screen, smaller and somewhere else on its panel. */
function shrink(
  face: FaceUniforms,
  { panelZ }: PanelFace,
  size: number,
  aside: number,
  above: number
) {
  const across = (x: number) => x * size + aside,
    up = (z: number) => panelZ + (z - panelZ) * size + above;
  for (const at of [0, 4]) {
    face.uEyes[at] = across(face.uEyes[at]);
    face.uEyes[at + 1] = up(face.uEyes[at + 1]);
    face.uBrows[at] = up(face.uBrows[at]);
    for (const i of [2, 3]) face.uEyes[at + i] *= size;
    for (const i of [2, 3]) face.uBrows[at + i] *= size;
    for (const i of [0, 1, 2, 3]) face.uCorners[at + i] *= size;
    for (const i of [0, 1, 2]) face.uLids[at + i] *= size;
  }
  for (const i of [0, 1]) {
    face.uBrowShift[i] = across(face.uBrowShift[i]);
    face.uLip[i] *= size;
  }
  for (const i of [0, 1, 2]) face.uHold[i] *= size;
  face.uLipMore[3] *= size;
  face.uMouthAt[0] = across(face.uMouthAt[0]);
  face.uMouthAt[1] = up(face.uMouthAt[1]);
  face.uLook[PANEL_SIZE] *= size;
}

/** Whether a scene plays one of those tricks at all. */
export const plays = (poses: (name: BodyNumber) => boolean) => TRICKS.some(poses);

export function playTricks(face: FaceUniforms, spec: FaceSpec, read: Reading) {
  trickOne(face, 0, 'L', read);
  trickOne(face, 1, 'R', read);
  if (spec.kind !== 'panel') return;
  const size = read('small'),
    aside = read('aside'),
    above = read('above');
  if (size < 0.999 || aside !== 0 || above !== 0) shrink(face, spec, size, aside, above);
}

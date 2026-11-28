/**
 * The arms of the language quarter's characters (`quarter-folk.ts`): a greeting wave, hands at
 * work on a counter, on a keyboard, on a guitar, on a canvas, a map held out, shopping carried, a
 * dog led, a chin in a hand. Each
 * gesture is two frames at most, so a character costs the bounded sprite cache a few images.
 *
 * Arms are authored as `person-arms.ts` authors them, the figure facing +y: the arm at x 0.02 is
 * its right, the one at x 0.84 its left, the side the camera sees when it faces south.
 */
import type { PersonInteraction } from '../decor-presentation';
import type { MeshBuilder } from './actor-mesh';

type FolkGesture = Extract<
  PersonInteraction,
  { kind: 'wave' | 'tend' | 'type' | 'strum' | 'paint' | 'hold' | 'carry' | 'lead' | 'chin' }
>;
interface Arm {
  readonly mesh: MeshBuilder;
  /** Where the arm hangs at rest. */
  readonly x: number;
  /** The figure's left arm, the one a wave raises. */
  readonly left: boolean;
  readonly bob: number;
  readonly cloth: string;
  readonly skin: string;
}
/** Paints one arm in a gesture; false leaves it to the ordinary swing. */
type ArmPose = (arm: Arm, phase: 0 | 1) => boolean;

const wave: ArmPose = ({ mesh, x, left, bob, cloth, skin }, phase) => {
  if (!left) return false;
  const sway = phase ? 0.1 : 0.01;
  mesh.box(x + 0.02, 0.32, 1.02 + bob, 0.17, 0.2, 0.3, cloth);
  mesh.box(x + sway, 0.33, 1.3 + bob, 0.14, 0.17, 0.27, skin);
  mesh.box(x + sway + 0.01, 0.34, 1.56 + bob, 0.12, 0.15, 0.13, skin);
  return true;
};
/**
 * Hands at work on a counter, a keyboard, a parcel, out in front of the body (over an apron's
 * bib): one reaches a little further each frame.
 */
const tend: ArmPose = ({ mesh, x, left, bob, cloth, skin }, phase) => {
  const reach = (phase === 1) === left ? 0.08 : 0;
  mesh.box(x, 0.27, 0.82 + bob, 0.17, 0.24, 0.3, cloth);
  mesh.box(x + 0.015, 0.42, 0.8 + bob, 0.14, 0.42 + reach, 0.12, skin);
  return true;
};
/**
 * Both forearms out before the chest, a hand at each side of what they hold there: a map, a
 * book, a laptop, held at arms' length and never against the body.
 */
const hold: ArmPose = ({ mesh, x, left, bob, cloth, skin }) => {
  mesh.box(x, 0.27, 0.86 + bob, 0.17, 0.3, 0.28, cloth);
  mesh.box(x + 0.015, 0.55, 0.94 + bob, 0.14, 0.4, 0.13, skin);
  mesh.box(left ? x - 0.02 : x + 0.035, 0.93, 0.95 + bob, 0.14, 0.16, 0.14, skin);
  return true;
};
/**
 * Seated, both forearms down to the laptop on the knees, the fingers on its keys: one hand taps
 * a little lower each frame.
 */
const type: ArmPose = ({ mesh, x, left, bob, cloth, skin }, phase) => {
  const tap = (phase === 1) === left ? -0.02 : 0;
  mesh.box(x, 0.3, 0.78 + bob, 0.17, 0.28, 0.32, cloth);
  mesh.box(x + 0.015, 0.5, 0.74 + bob, 0.14, 0.32, 0.1, skin);
  mesh.box(left ? x - 0.06 : x + 0.075, 0.74, 0.72 + tap + bob, 0.14, 0.16, 0.08, skin);
  return true;
};
/** Arms hanging a little out from the body, a bag in each hand. */
const carry: ArmPose = ({ mesh, x, left, bob, cloth, skin }) => {
  const out = left ? 0.03 : -0.03;
  mesh.box(x + out, 0.3, 0.76 + bob, 0.17, 0.22, 0.36, cloth);
  mesh.box(x + out + 0.015, 0.31, 0.56 + bob, 0.14, 0.19, 0.21, skin);
  return true;
};
/**
 * The right hand low at the side and a little back, on the leash of the dog that trots at heel
 * on that side; the left one swings as it walks.
 */
const lead: ArmPose = ({ mesh, x, left, bob, cloth, skin }) => {
  if (left) return false;
  mesh.box(x - 0.03, 0.22, 0.76 + bob, 0.17, 0.24, 0.36, cloth);
  mesh.box(x - 0.02, 0.14, 0.56 + bob, 0.14, 0.21, 0.21, skin);
  return true;
};
/**
 * The left hand out round the guitar's neck, the right strumming over its soundhole, in front of
 * the soundboard: up a little, then down.
 */
const strum: ArmPose = ({ mesh, x, left, bob, cloth, skin }, phase) => {
  if (left) {
    mesh.box(x, 0.27, 0.86 + bob, 0.17, 0.3, 0.26, cloth);
    mesh.box(x + 0.015, 0.55, 0.86 + bob, 0.14, 0.42, 0.12, skin);
    mesh.box(x + 0.12, 0.9, 0.8 + bob, 0.14, 0.16, 0.16, skin);
    return true;
  }
  mesh.box(x, 0.3, 0.8 + bob, 0.17, 0.4, 0.3, cloth);
  mesh.box(x + 0.06, 0.66, 0.78 + bob, 0.14, 0.44, 0.12, skin);
  mesh.box(0.2, 1.1, 0.7 + phase * 0.08 + bob, 0.24, 0.1, 0.11, skin);
  return true;
};
/** The right hand under the chin, the elbow at the side: a move pondered since Tuesday. */
const chin: ArmPose = ({ mesh, x, left, bob, cloth, skin }) => {
  if (left) return false;
  mesh.box(x, 0.3, 0.86 + bob, 0.17, 0.28, 0.28, cloth);
  mesh.box(x + 0.1, 0.56, 0.94 + bob, 0.14, 0.14, 0.3, skin);
  mesh.box(0.26, 0.7, 1.2 + bob, 0.18, 0.16, 0.1, skin);
  return true;
};
/** The right hand raised toward the canvas, the left low with the palette. */
const paint: ArmPose = ({ mesh, x, left, bob, cloth, skin }, phase) => {
  if (left) {
    mesh.box(x, 0.27, 0.82 + bob, 0.17, 0.24, 0.3, cloth);
    mesh.box(x + 0.015, 0.4, 0.78 + bob, 0.14, 0.26, 0.12, skin);
    return true;
  }
  mesh.box(x, 0.3, 0.9 + bob, 0.17, 0.3, 0.22, cloth);
  mesh.box(x + 0.015, 0.55, 0.98 + phase * 0.1 + bob, 0.14, 0.3, 0.13, skin);
  return true;
};
const POSES: Readonly<Record<FolkGesture['kind'], ArmPose>> = {
  wave,
  tend,
  type,
  hold,
  carry,
  lead,
  strum,
  paint,
  chin,
};

function isFolkGesture(interaction: PersonInteraction | undefined): interaction is FolkGesture {
  return !!interaction && Object.hasOwn(POSES, interaction.kind);
}

/**
 * Paint one arm of a character of the quarter in its gesture. Returns false when the gesture
 * leaves this arm alone (or is none of theirs), for the ordinary arm to be painted instead.
 */
export function folkArm(
  mesh: MeshBuilder,
  x: number,
  bob: number,
  cloth: string,
  skin: string,
  interaction: PersonInteraction | undefined
): boolean {
  if (!isFolkGesture(interaction)) return false;
  const phase = 'phase' in interaction ? interaction.phase : 0;
  return POSES[interaction.kind]({ mesh, x, left: x > 0.5, bob, cloth, skin }, phase);
}

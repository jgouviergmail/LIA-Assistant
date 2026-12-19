/**
 * The page carries the whole canvas when the body hops, leans or squashes (one transform
 * the browser composes alone). The sky does not jump with it: this is the inverse of that
 * transform, so a cloud drawn through it stays where it is in the room. A long walk across
 * the window takes the weather along: the sky only holds over a hop's length.
 */
import type { BodyMotionPose } from '../../body-motion-geometry';
import { CENTRE_HEIGHT, EM_PER_UNIT, type Framing } from '../framing';
import type { Matrix } from '../matrix';

export const STILL_STAGE: BodyMotionPose = { x: 0, y: 0, roll: 0, sx: 1, sy: 1 };

/** How far the body goes before the sky follows it, in em. */
const SLACK_EM = 0.6;
const held = (travel: number) => SLACK_EM * Math.tanh(travel / SLACK_EM);
const radians = (degrees: number) => ((degrees % 360) * Math.PI) / 180;

export function skyFrame(out: Matrix, stage: Readonly<BodyMotionPose>): Matrix {
  const roll = radians(stage.roll);
  const c = Math.cos(roll),
    s = Math.sin(roll);
  const x = held(stage.x) / EM_PER_UNIT,
    up = CENTRE_HEIGHT - held(stage.y) / EM_PER_UNIT;
  out.set([
    c / stage.sx,
    0,
    -s / stage.sx,
    (-c * x + s * up) / stage.sx,
    0,
    1,
    0,
    0,
    s / stage.sy,
    0,
    c / stage.sy,
    CENTRE_HEIGHT - (s * x + c * up) / stage.sy,
  ]);
  return out;
}

/** The room grows by whole steps: a canvas is not given a new size at every frame of a hop. */
const STEP_EM = 0.3;
/** Half the height of the tallest sky: what a lean swings across. */
const SWING_EM = 2.2;

/** The framing of a sky, once the body has moved the canvas under it. */
export function roomFor(framing: Framing, stage: Readonly<BodyMotionPose>): Framing {
  const lean = Math.abs(Math.sin(radians(stage.roll))) * SWING_EM;
  const steps = (travel: number) => Math.ceil((travel - 0.02) / STEP_EM) * STEP_EM;
  const across = Math.max(steps(Math.abs(held(stage.x)) + lean), 0),
    along = Math.max(steps(Math.abs(held(stage.y)) + lean / 2), 0);
  if (across === 0 && along === 0) return framing;
  return {
    left: framing.left - across,
    right: framing.right + across,
    top: framing.top - along,
    bottom: framing.bottom + along,
  };
}

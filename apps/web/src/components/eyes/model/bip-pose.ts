/**
 * The rig's movements, played by BIP's real bones.
 *
 * The rig was written for a drawing: its angles are small because a picture tears. A bone
 * has no such limit, so each one is read at the size the joint was made for. Nothing is
 * added to the performance here: same beats, same clock, same side.
 *
 * The rig speaks from the viewer's side: its left arm is BIP's right one (`arm.R`).
 */
import type { ChannelValues } from '../rig/channels';
import type { Skeleton } from './skeleton';

const DEGREES = Math.PI / 180;

/** Full turn of the head, then the share of it the shoulders follow with. */
const HEAD_YAW = 24 * DEGREES;
const HEAD_PITCH = 15 * DEGREES;
const BODY_YAW = 7 * DEGREES;
/** A degree of the drawing's joint, in radians of the bone's. */
const ARM = 3.2 * DEGREES;
const WRIST = 2.4 * DEGREES;
const FOOT = 0.8 * DEGREES;

/** The arm that holds something up: out, forward so that it clears the ear, elbow bent. */
const HOLD = { arm: -60 * DEGREES, reach: 50 * DEGREES, forearm: -40 * DEGREES } as const;

/** How much BIP's right hand holds something up, 0 to 1 (its fan in the heat). */
export function poseBip(skeleton: Skeleton, v: Readonly<ChannelValues>, held = 0): void {
  skeleton.relax();
  const breath = v.mass - 1;
  const head = skeleton.bone('head');
  head[0] = v.massX;
  head[1] = -v.massY + breath * 0.9;
  head[3] = v.headPitch * HEAD_PITCH;
  head[4] = v.headYaw * HEAD_YAW;
  head[5] = -v.tilt * DEGREES;
  head.fill(1 + breath * 0.5, 6, 9);
  const body = skeleton.bone('body');
  body[4] = v.headYaw * BODY_YAW;
  body[7] = 1 + breath * 1.6;

  const right = skeleton.bone('arm.R');
  right[3] = held * HOLD.reach;
  right[5] = -v.armL * ARM * (1 - held * 0.5) + held * HOLD.arm;
  skeleton.bone('arm.L')[5] = -v.armR * ARM;
  skeleton.bone('forearm.R')[5] = -v.wristL * WRIST * (1 - held * 0.5) + held * HOLD.forearm;
  skeleton.bone('forearm.L')[5] = -v.wristR * WRIST;
  skeleton.bone('foot.R')[5] = -(v.legL + v.footL) * FOOT;
  skeleton.bone('foot.L')[5] = -(v.legR + v.footR) * FOOT;
}

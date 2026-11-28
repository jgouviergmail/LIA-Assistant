import type { Point } from '../types';
import type { PoseSlot } from '../pose-slots';

/**
 * Where the companion's body is when it stands, sits or lies: pure geometry, with
 * no rig and no image. The atlas draws with it, and whatever is placed over the
 * companion (its name plate, its speech bubble) reads the same figures.
 */

/** Drawn height of the standing companion, in scene pixels. */
export const LIA_TALL = 70;
/**
 * How far the picture is set down so that the companion stands ON its floor point.
 * Each view is painted from above: the bottom of the picture is the toe of the near
 * foot, and the two soles meet the floor a little higher. Hung by its bottom edge the
 * figure stood above its own shadow, and seemed to float.
 */
export const LIA_SINK = 3;
/** The legs that hang in front of a seat. */
const LEGS = 12;
/** A lying body: its middle above what it lies on, and its half-height once turned. */
const LYING_REST = 18;
const LYING_HALF = 41;
/** A lying body is turned onto the axis of what it lies on; the head goes to the far end. */
const LYING_TURN = Math.atan(2);
/** Along which screen direction the seat faces: its near side for a front view. */
const SEAT_EDGE: Record<number, Point> = {
  0: { x: 7, y: 3.5 },
  1: { x: -7, y: 3.5 },
  2: { x: 0, y: 0 },
  3: { x: 0, y: 0 },
};
/** How the companion sits or lies: which view, where its feet point, and how it is turned. */
export function liaStance(pose: PoseSlot | null | undefined, facing: number) {
  if (!pose) return { view: facing, x: 0, y: LIA_SINK, turn: 0, lying: false };
  const lift = pose.elevation * 32;
  if (pose.kind === 'sit') {
    // Hips on the seat, at its near edge when it faces the viewer: the legs hang in front.
    const edge = SEAT_EDGE[pose.facing] ?? SEAT_EDGE[2];
    return { view: pose.facing, x: edge.x, y: edge.y - lift + LEGS, turn: 0, lying: false };
  }
  // Lying along the depth of the furniture, or along the width: always a front view.
  const alongDepth = pose.facing === 1 || pose.facing === 3;
  return {
    view: alongDepth ? 1 : 0,
    x: 0,
    y: -lift - LYING_REST + LIA_TALL / 2,
    turn: alongDepth ? LYING_TURN : -LYING_TURN,
    lying: true,
  };
}
/** Height of the companion's top above its ground point; the name plate sits just over it. */
export function liaHeadroom(pose: PoseSlot | null | undefined): number {
  if (!pose) return LIA_TALL - LIA_SINK;
  return pose.kind === 'sit'
    ? LIA_TALL + pose.elevation * 32 - LEGS
    : pose.elevation * 32 + LYING_REST + LYING_HALF;
}

/**
 * Where the model stands in the companion's frame, and how much of the scene one canvas
 * shows. Distances are the frame's own em from its centre, downwards, as everywhere in the
 * companions' layout; the model counts in units, upwards from the ground.
 */

/** One unit of the model, in em: a model fills the frame its drawing fills. */
export const EM_PER_UNIT = 0.97;
/** The ground under the soles, in em below the centre of the frame. */
export const GROUND_EM = 1.14;

/** Who looks at the model: ten units away, at the height of its eyes (`shaders/studio.ts`). */
export const VIEWER = { far: 10, eye: 1.31 } as const;
/** How big something is seen, this far behind the middle of the body: nearer, it is bigger. */
export const seenSize = (away: number) => VIEWER.far / (VIEWER.far + away);

export interface Framing {
  readonly left: number;
  readonly right: number;
  readonly top: number;
  readonly bottom: number;
}

/** The body alone, with the room its limbs and its leans need. */
export const BODY_FRAMING: Framing = { left: -1.7, right: 1.7, top: -1.7, bottom: 1.7 };

export function widest(a: Framing, b: Framing): Framing {
  return {
    left: Math.min(a.left, b.left),
    right: Math.max(a.right, b.right),
    top: Math.min(a.top, b.top),
    bottom: Math.max(a.bottom, b.bottom),
  };
}

export const sameFraming = (a: Framing, b: Framing) =>
  a.left === b.left && a.right === b.right && a.top === b.top && a.bottom === b.bottom;

/** The room grows by whole steps: a canvas is not given a new size at every frame of a hop. */
const STEP_EM = 0.3;
/** A little air around what moves. */
const AIR_EM = 0.12;
const steps = (way: number) => Math.ceil(way / STEP_EM - 1e-6) * STEP_EM;

/** The framing a body needs where it now is, from how far it reaches in the picture (units). */
export function roomFor(reach: { left: number; right: number; top: number }): Framing {
  const beyond = (way: number, edge: number) => edge + steps(Math.max(way + AIR_EM - edge, 0));
  return {
    left: -beyond(-reach.left * EM_PER_UNIT, -BODY_FRAMING.left),
    right: beyond(reach.right * EM_PER_UNIT, BODY_FRAMING.right),
    top: -beyond(reach.top * EM_PER_UNIT - GROUND_EM, -BODY_FRAMING.top),
    bottom: BODY_FRAMING.bottom,
  };
}

/** What the shaders need of a framing: its centre, then one over its half sizes. */
export function viewOf(out: Float32Array, framing: Framing): Float32Array {
  out[0] = (framing.left + framing.right) / 2 / EM_PER_UNIT;
  out[1] = (GROUND_EM - (framing.top + framing.bottom) / 2) / EM_PER_UNIT;
  out[2] = (2 * EM_PER_UNIT) / (framing.right - framing.left);
  out[3] = (2 * EM_PER_UNIT) / (framing.bottom - framing.top);
  return out;
}

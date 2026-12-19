/**
 * Where the model stands in the companion's frame, and how much of the scene one canvas
 * shows. Distances are the frame's own em from its centre, downwards, as everywhere in the
 * companions' layout; the model counts in units, upwards from the ground.
 */

/** One unit of the model, in em: BIP fills the frame its drawing fills. */
export const EM_PER_UNIT = 0.97;
/** The ground under the soles, in em below the centre of the frame. */
export const GROUND_EM = 1.14;
/** The same ground, in units: the height of the frame's centre. */
export const CENTRE_HEIGHT = GROUND_EM / EM_PER_UNIT;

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

/** What the shaders need of a framing: its centre, then one over its half sizes. */
export function viewOf(out: Float32Array, framing: Framing): Float32Array {
  out[0] = (framing.left + framing.right) / 2 / EM_PER_UNIT;
  out[1] = (GROUND_EM - (framing.top + framing.bottom) / 2) / EM_PER_UNIT;
  out[2] = (2 * EM_PER_UNIT) / (framing.right - framing.left);
  out[3] = (2 * EM_PER_UNIT) / (framing.bottom - framing.top);
  return out;
}

/** A height of the model, in em from the centre of the frame. */
export const emAtHeight = (units: number) => GROUND_EM - units * EM_PER_UNIT;

/**
 * What is drawn around the companion in one frame: a reused list, so that a shower of
 * thirty drops makes no garbage sixty times a second.
 */
import { compose, identity, multiply, poseAtRest, type Matrix } from '../matrix';

/** What the weather and the feelings bring (`scripts/assets/props/weather.py`). */
export const PROP_NAMES = [
  'umbrella-canopy',
  'umbrella-mast',
  'umbrella-socket',
  'cloud',
  'bolt',
  'sun-core',
  'sun-rays',
  'drop',
  'splash',
  'flake',
  'gust-wave',
  'gust-loop',
  'leaf',
  'crown',
  'scarf',
  'scarf-knot',
  'scarf-tail-long',
  'scarf-tail-short',
  'fan',
  'star',
  'mark-question',
  'mark-exclamation',
  'mark-sleep',
  'mark-dot',
  'card',
] as const;
/** Every prop of the theatre, in a file of its own (`scripts/assets/props/theatre.py`). */
export const THEATRE_PROP_NAMES = [
  'chip',
  'chip-legs',
  'chip-eye',
  'mug',
  'straw',
  'brow',
  'paper-plane',
  'note',
  'heart',
  'heart-line',
  'barbell',
  'flower',
  'battery',
  'can',
  'rainbow',
  'tie',
  'puff',
  'confetti',
] as const;
export type PropName = (typeof PROP_NAMES)[number] | (typeof THEATRE_PROP_NAMES)[number];

/** Solid things hide each other; clear ones are laid over them, in the order given. */
export type Layer = 'solid' | 'clear';

export interface PropDraw {
  part: PropName;
  layer: Layer;
  readonly place: Matrix;
  /** The colour it is seen through, then how solid it is. */
  readonly tint: Float32Array;
  /** What its own motion says (see `uBeat` in `shaders/props.ts`). */
  readonly beat: Float32Array;
}

export interface DrawList {
  /** The draws of this frame: only the first `count` are current. */
  readonly draws: readonly PropDraw[];
  readonly count: number;
  clear(): void;
  add(part: PropName, layer?: Layer): PropDraw;
}

const blank = (): PropDraw => ({
  part: 'card',
  layer: 'solid',
  place: identity(),
  tint: new Float32Array(4),
  beat: new Float32Array(4),
});

export function createDrawList(): DrawList {
  const draws: PropDraw[] = [];
  let count = 0;
  return {
    draws,
    get count() {
      return count;
    },
    clear() {
      count = 0;
    },
    add(part, layer = 'solid') {
      const draw = draws[count] ?? (draws[count] = blank());
      count += 1;
      draw.part = part;
      draw.layer = layer;
      draw.tint.fill(1);
      draw.beat.fill(0);
      return draw;
    },
  };
}

type Triple = readonly [number, number, number];
const STILL: Triple = [0, 0, 0];
const pose = poseAtRest();
const local = identity();

/** A frame standing in another: scaled, turned (around X, then Y, then Z), then moved. */
export function frameAt(
  out: Matrix,
  carrier: Readonly<Matrix>,
  at: Triple,
  turn: Triple = STILL,
  scale: number | Triple = 1
): Matrix {
  pose.set(at, 0);
  pose.set(turn, 3);
  if (typeof scale === 'number') pose.fill(scale, 6, 9);
  else pose.set(scale, 6);
  return multiply(out, carrier, compose(local, pose, 'XYZ'));
}

/** Put a prop somewhere in a frame. */
export function place(
  draw: PropDraw,
  carrier: Readonly<Matrix>,
  at: Triple,
  scale: number | Triple = 1,
  turn: Triple = STILL
): PropDraw {
  frameAt(draw.place, carrier, at, turn, scale);
  return draw;
}

/** See a prop through a colour, more or less solid. */
export function tint(draw: PropDraw, colour: Triple, solid = 1): PropDraw {
  draw.tint.set(colour, 0);
  draw.tint[3] = solid;
  return draw;
}

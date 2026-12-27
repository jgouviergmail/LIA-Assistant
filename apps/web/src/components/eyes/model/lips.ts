/**
 * The sculpted mouth as numbers: the same anatomy the drawn companions show as a path
 * (`rig/sculpted-mouth.ts`), in its frame of 100 by 80, for a face drawn by the graphics card.
 */
import type { ChannelValues } from '../rig/channels';
import { sculptedRestInfluence } from '../rig/sculpted-rest-mouth';
import { clamp } from './scene/curves';

export interface Lips {
  readonly left: number;
  readonly right: number;
  /** Height of the corners, then of the two handles the lips bend towards. */
  readonly corner: number;
  readonly upper: number;
  readonly lower: number;
  readonly edgeDepth: number;
  readonly skew: number;
  /** How far under the lip the teeth start, and how much of them shows. */
  readonly toothStart: number;
  readonly toothDepth: number;
  readonly tongue: number;
}

/** The approved resting mouth: a small open smile with its teeth. */
const REST: Lips = {
  left: 10,
  right: 90,
  corner: 29,
  upper: 32,
  lower: 51.7,
  edgeDepth: 4,
  skew: 0,
  toothStart: 1.25,
  toothDepth: 5.4,
  tongue: 0,
};

function acting(curve: number, open: number, skew: number): Lips {
  const smile = Math.max(0, curve);
  const bowl = clamp((smile - 0.4) / 0.6, 0, 1);
  const corner = 32 - smile * 10;
  const restUpper = corner + curve * 13 - open * 4;
  const closedDepth = 3 + smile * smile * 27;
  const closedLower = Math.min(72 + bowl, restUpper + closedDepth + 20 * bowl * bowl);
  const jawFloor = 72 + 6 * bowl;
  // Speech rounds O and OU; the smooth release leaves the approved grin intact.
  const speech = clamp((0.6 - smile) / 0.2, 0, 1);
  const purse = open * speech * speech * (3 - 2 * speech);
  const upper = Math.max(5, restUpper - purse * 12);
  const lower = closedLower + open * (jawFloor - closedLower);
  const left = Math.min(34, 7 + open * 8 * (1 - smile) + purse * 25);
  const reveal = clamp((Math.max(smile, open) - 0.2) / 0.6, 0, 1);
  return {
    left,
    right: 100 - left,
    corner,
    upper,
    lower,
    edgeDepth: 3 + open * 19,
    skew: skew * Math.min(5, upper, 80 - lower),
    toothStart: 1.6,
    toothDepth: Math.min(9, (lower - upper) * 0.35) * reveal,
    tongue: Math.max(open, bowl * 0.65),
  };
}

/** Read the mouth of one frame. The resting anatomy fades as the expression leaves it. */
export function readLips(values: Readonly<ChannelValues>): Lips {
  const curve = clamp(values.mouthCurve, -1, 1);
  const open = clamp(values.mouthOpen, 0, 1);
  const now = acting(curve, open, clamp(values.mouthSkew, -1, 1));
  const rest = sculptedRestInfluence(values);
  if (!rest) return now;
  const closed = acting(curve, 0, 0);
  const at = (key: keyof Lips) => now[key] + (REST[key] - closed[key]) * rest;
  return {
    left: at('left'),
    right: at('right'),
    corner: at('corner'),
    upper: at('upper'),
    lower: at('lower'),
    edgeDepth: at('edgeDepth'),
    skew: at('skew'),
    toothStart: at('toothStart'),
    toothDepth: at('toothDepth'),
    tongue: Math.max(at('tongue'), 0),
  };
}

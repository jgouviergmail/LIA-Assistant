/**
 * Oscar's own: the bow tie. Puce steals it and wears it in her hair. A butler feels his collar,
 * says nothing, and takes another one out of his pocket: he always has a spare.
 */
import { between, mix, smooth } from '../../scene/curves';
import { burst, ownly } from '../effects';
import { together } from '../moves';
import { hopping, leap, puce, type PucePose } from '../puce';
import type { GripAsk, Place, Scene, Stage } from '../scene';

const HERS: Place = [1.5, 0, 0.8],
  FOOT: Place = [1.25, 0, 0.8];
/** When the tie leaves his neck, and when the other one takes its place. */
const STOLEN = 2.95,
  REPLACED = 6.61;

/** The knot of the tie, on his collar. */
function knotOf(s: Stage): Place {
  const { light, marks, front } = s.card;
  return light ? [light.at[0], light.at[2], -light.at[1]] : [0, marks.belly, front];
}
/** A place of his chest, from the knot of the tie: across, up, forward. */
const chest = (s: Stage, across: number, up: number, forward: number): Place => {
  const [x, high, near] = knotOf(s);
  return s.on('torso', [x + across, high + up, near + forward]);
};

function thief(s: Stage): PucePose | null {
  const { t } = s;
  if (t < 1.1) return null;
  const at = chest(s, 0.05, -0.175, 0.22);
  if (t < 2)
    return {
      own: true,
      ...hopping(t, 1.1, 0.4, [[3, 0, 0.8], [2.1, 0, 0.8], FOOT], 0.28),
      yaw: -35,
      look: [-0.5, 0.8],
    };
  if (t < 2.55)
    return {
      own: true,
      ...leap(t, { from: [2.15, FOOT], to: [2.5, at], high: 0.45 }),
      yaw: -20,
      look: [0, -0.2],
    };
  if (t < STOLEN)
    return {
      own: true,
      at,
      squash: 1 + 0.18 * Math.sin((t - 2.55) * 24),
      look: [0, -0.6],
      lids: 0.3,
    };
  if (t < 3.45)
    return {
      own: true,
      ...leap(t, { from: [STOLEN, at], to: [3.4, HERS], high: 0.5 }),
      yaw: 360 * between(t, STOLEN, 3.4),
    };
  const poses = between(t, 3.7, 3.85) * (1 - between(t, 4.6, 4.75));
  const bows = Math.sin(Math.PI * between(t, 8, 8.9));
  return {
    own: true,
    at: HERS,
    yaw: mix(-10, -28, between(t, 5, 5.3)),
    lean: 14 * Math.sin((t - 3.7) * 6) * poses,
    look: t < 5 ? [0, 0] : [-0.5, 0.7],
    bow: 34 * bows,
    lids: poses * 0.4 + bows * 0.5,
  };
}

/** The two hands at the collar; one that finds the spare; an arm across the waist, to bow. */
function hands(s: Stage): Partial<Record<'l' | 'r', GripAsk>> {
  const { t } = s;
  const fixes = s.k('fix'),
    feels = s.k('feel'),
    pocket = s.k('pocket');
  const to = (across: number, up: number, forward: number, hold: number): GripAsk => ({
    at: chest(s, across, up, forward),
    hold,
    own: true,
  });
  const wiggles = Math.sin(t * 15) * 0.025;
  if (fixes > 0.001 || pocket > 0.001) {
    // the right hand carries the spare one to the collar, where the left one joins it
    const carried = smooth(between(t, 5.9, 6.6)),
      share = fixes / Math.max(fixes + pocket, 0.001);
    const r = to(
      mix(mix(0.25, 0.15, carried), 0.21, share),
      mix(mix(-0.295, -0.095, carried), -0.035 - wiggles, share),
      mix(0.12, 0.1, share),
      Math.min(fixes + pocket, 1)
    );
    return fixes > 0.001 ? { l: to(-0.21, -0.035 + wiggles, 0.1, fixes), r } : { r };
  }
  if (feels > 0.001) {
    const pats = Math.sin(t * 12) * 0.08;
    return {
      l: to(-0.14, -0.075 + pats, 0.12, feels),
      r: to(0.14, -0.075 - pats, 0.12, feels),
    };
  }
  const bows = between(t, 8, 8.35) * (1 - between(t, 8.75, 9.05));
  return bows > 0.001 ? { l: to(-0.2, -0.375, 0.12, bows) } : {};
}

export const bowtie: Scene = {
  length: 10.2,
  seen: { right: 1.8 },
  face: [
    [0, 'joy'],
    [2.5, 'question'],
    [2.95, 'surprise'],
    [3.9, 'anger'],
    [4.9, 'thinking'],
    [5.6, 'attentive'],
    [6.9, 'tender'],
    [9.1, 'joy'],
  ],
  body: together({
    leaf: '0.5:0 0.65:9 0.8:-9 0.95:7 1.1:-5 1.3:0 2.5:0 2.62:12 2.74:-12 2.86:10 2.95:0 6.7:0 6.85:-9 7.0:8 7.15:-4 7.3:0',
    bare: `2.94:0 ${STOLEN}:1h 6.60:1 ${REPLACED}:0h`,
    gazeX:
      '0:0 1.1:0 1.3:0.9 2.1:0.9 2.4:0.2 2.95:0 3.5:0.9 4.8:0.9 5.0:0.3 5.8:0.2 6.4:0 7.8:0 8.1:0.6 8.9:0.5 9.2:0 10.2:0',
    gazeY:
      '0:0.4 1.1:0.3 1.3:0.7 2.1:0.7 2.4:0.8 2.95:0.4 3.5:0.6 4.8:0.6 5.0:0.8 5.8:0.8 6.4:0.4 7.4:0 7.8:0 8.1:0.7 8.9:0.7 9.2:0 10.2:0',
    yaw: '1.1:0 1.35:20 2.1:18 2.4:0 3.3:0 3.6:26 4.8:24 5.1:0 7.8:0 8.05:18 8.9:16 9.2:0',
    nod: '0.2:0 0.5:9 1.5:9 1.9:0 2.4:8 2.95:-6o 3.3:8 3.9:2 5.0:9 6.0:6 6.5:4 7.5:-5 7.9:0',
    frown: '3.9:0 4.1:7 4.8:6 5.0:0',
    tilt: '7.4:0 7.6:5 7.9:0',
    // he bows, as one bows
    fold: '2.94:0 3.08:-11o 3.5:0 8.0:0 8.4:38 8.65:38 9.05:0',
    raiseR: '7.9:0 8.3:26 8.7:26 9.1:0',
    raiseL: '0:0 10:0',
    glad: '7.4:0 7.55:1 7.9:1 8.05:0 9.15:0 9.3:1 9.9:1',
    curve: '0:0.4 2.4:0.2 3.0:-0.1 3.9:-0.4 5.0:0 7.4:0.5 10.2:0.5',
    skew: '6.9:0 7.3:0.35 7.9:0.2 8.2:0',
  }),
  story: {
    // straightening it, both gloves at the collar
    fix: '0.1:0 0.45:1 1.5:1 1.8:0 6.35:0 6.65:1 7.45:1 7.75:0',
    feel: '3.1:0 3.35:1 3.85:1 4.1:0',
    pocket: '5.0:0 5.35:1 6.55:1 6.7:0',
  },
  grips: hands,
  things: s => {
    const { t } = s,
      own = ownly(s.put);
    const her = thief(s);
    if (her) {
      puce(s, her);
      // stolen, it makes a fine bow for the hair
      if (t >= STOLEN) {
        const worn = between(t, STOLEN, 3.6),
          [x, high, near] = her.at,
          lean = her.lean ?? 0,
          bow = her.bow ?? 0;
        own(
          'tie',
          [x + lean * 0.005, high + mix(0.42, 0.56, worn) - bow * 0.002, near + bow * 0.006],
          {
            scale: 1.05,
            turn: [0, lean + Math.sin(t * 13) * 5 * (1 - worn), her.yaw ?? 0],
          }
        );
      }
    }
    burst(own, t - STOLEN, chest(s, 0, 0, 0.2), 0.8);
    if (t > 5.45 && t < REPLACED) {
      const way = smooth(between(t, 5.9, 6.6));
      own('tie', chest(s, mix(0.21, 0, way), mix(-0.235, 0, way), mix(0.2, 0.04, way)), {
        scale: smooth(between(t, 5.45, 5.7)) * 0.98,
      });
    }
    burst(own, t - 7.42, chest(s, 0.1, 0.055, 0.2), 0.5, 5);
  },
};

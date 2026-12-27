/**
 * The coffee, taken as the drinking bird takes it. Puce brings a mug bigger than she is. Its
 * arms are far too short to bring it to its mouth, so it goes to the mug: the head is the
 * weight, the hips are the axle. The coffee is very strong.
 */
import { between, smooth, unit as share } from '../../scene/curves';
import { burst, dust, ownly, steam, whistle } from '../effects';
import { beating, bothSides, hop, rocking, together } from '../moves';
import { hopping, leap, puce, type PucePose } from '../puce';
import type { Place, Scene, Stage } from '../scene';
import { arc } from '../tracks';

/** How far it bends to reach the straw. */
const DIP = { bow: 28, nod: 10 } as const;
const mugPlace = (s: Stage): Place => [
  0,
  0.195,
  Math.max(s.mouth(DIP.bow, DIP.nod)[2] + 0.1, s.card.front + 0.24),
];
const ON_HER_HEAD = 0.7;
const ASIDE: Place = [1.36, 0, 0.8],
  SHELTER: Place = [1.95, 0, 0.6];

function waits(t: number): PucePose {
  if (t < 1.42)
    return {
      ...hopping(
        t,
        0.06,
        0.34,
        [
          [3.5, 0, 1.04],
          [2.65, 0, 1.04],
          [1.8, 0, 1.04],
          [1, 0, 1.04],
          [0.62, 0, 1.04],
        ],
        0.15
      ),
      yaw: -30,
      look: [-0.3, -0.8],
    };
  if (t < 1.8) {
    const sets = smooth(between(t, 1.46, 1.58)) * (1 - smooth(between(t, 1.66, 1.8)));
    return { at: [0.62, 0, 1.04], yaw: -42, lean: -30 * sets, look: [-0.5, 0.4] };
  }
  if (t < 2.4)
    return { ...hopping(t, 1.82, 0.28, [[0.62, 0, 1.04], [1, 0, 0.92], ASIDE], 0.16), yaw: 20 };
  if (t < 5.7) return { at: ASIDE, yaw: -34, look: [-0.5, t < 4.2 ? 0.5 : 0.8], lids: 0.1 };
  return flees(t);
}
/** She has seen this before. */
function flees(t: number): PucePose {
  if (t < 6.2)
    return {
      ...leap(t, { from: [5.72, ASIDE], to: [6.02, SHELTER], high: 0.3 }),
      yaw: -30,
      look: [-0.6, 0.9],
    };
  if (t < 9.95) {
    const laughs = smooth(between(t, 7.2, 7.4)) * (1 - smooth(between(t, 8, 8.3)));
    return {
      at: SHELTER,
      yaw: -32,
      look: [-0.5, 0.7],
      lids: t > 7 && t < 8.2 ? 0.55 : 0.1,
      lean: 8 * Math.sin((t - 7.2) * 13) * laughs,
    };
  }
  if (t < 10.5)
    return {
      ...hopping(t, 9.96, 0.26, [SHELTER, [1.3, 0, 0.95], [0.62, 0, 1.04]], 0.16),
      yaw: -32,
      look: [-0.5, 0.3],
    };
  return {
    ...hopping(
      t,
      10.78,
      0.3,
      [
        [0.62, 0, 1.04],
        [1.4, 0, 1.04],
        [2.3, 0, 1.04],
        [3.3, 0, 1.04],
      ],
      0.15
    ),
    yaw: t < 10.78 ? -42 : 30,
    look: [0, -0.8],
  };
}
/** Every step of hers is told beside the mug, whoever drinks. */
function waiter(s: Stage): PucePose {
  const pose = waits(s.t);
  const [x, high, near] = pose.at;
  const wide = Math.max(s.card.half - 1.12, 0);
  return {
    ...pose,
    own: true,
    at: [x + wide * share(x - 0.4), high, near + mugPlace(s)[2] - 1.04],
  };
}

/** On her head, on the floor, on her head again. */
function mugAt(t: number, her: PucePose, stands: Place): { at: Place; tilt: number } {
  const on: Place = [her.at[0], her.at[1] + ON_HER_HEAD * (her.squash ?? 1), her.at[2]];
  if (t < 1.52) return { at: on, tilt: Math.sin(t * 17) * 4 };
  if (t < 1.76)
    return {
      at: arc(t, [1.52, on], [1.76, stands], 0.16),
      tilt: 16 * Math.sin(Math.PI * between(t, 1.52, 1.76)),
    };
  if (t < 10.52)
    return { at: stands, tilt: 7 * Math.sin((t - 1.76) * 30) * Math.exp(-(t - 1.76) * 9) };
  if (t < 10.76) return { at: arc(t, [10.52, stands], [10.76, on], 0.22), tilt: 0 };
  return { at: on, tilt: Math.sin(t * 17) * 4 };
}

/** The last word: one small puff, from one ear. */
function lastPuff(s: Stage) {
  const late = between(s.t, 8.3, 8.95);
  if (late <= 0 || late >= 1) return;
  for (let i = 0; i < 3; i += 1) {
    const w = Math.min(late * 1.25 - i * 0.1, 1);
    if (w > 0)
      s.put('puff', [1.12 + w * 0.5, 1.36 + w * 0.3, -0.1], {
        scale: (0.05 + 0.13 * w) * (1 - between(w, 0.75, 1)),
        on: s.head,
        colour: [0.86, 0.91, 1],
      });
  }
}

const wave = '0.4:0 0.62:38 0.76:14 0.9:40 1.04:12 1.3:0';

export const coffee: Scene = {
  length: 12,
  seen: { right: 1.95 },
  face: [
    [0, 'attentive'],
    [0.75, 'excited'],
    [1.9, 'joy'],
    [2.6, 'tender'],
    [3.4, 'focused'],
    [4.5, 'joy'],
    [5, 'surprise'],
    [5.45, 'fear'],
    [7, 'neutral'],
    [9.4, 'tender'],
    [10.3, 'joy'],
  ],
  body: together(
    hop(0.55, 0.73, 0.06),
    hop(0.82, 1, 0.07, { chained: true }),
    bothSides('raise', wave),
    // the pressure: it stamps, it takes off, it hangs there, it drops
    {
      y: '5.62:0 5.68:0.05p 5.74:0q 5.80:0.06p 5.86:0q 5.92:0.07p 5.98:0q 6.04:0.08p 6.1:0q 6.16:0 6.42:0.46o 6.75:0.50 6.92:0q',
      press: '5.5:0 5.6:0.7 6.1:0.5 6.14:1 6.22:0o 6.92:0 6.99:1o 7.3:0.15 7.5:0',
      sink: '6.06:0 6.14:1 6.24:0o 6.93:0 7.03:1o 7.4:0.3 7.8:0',
      lean: '5.55:0 5.65:6 5.77:-6 5.89:7 6.01:-7 6.12:0',
    },
    bothSides('out', '6.2:0 6.42:16 6.8:20 6.92:0'),
    hop(10, 10.16, 0.07),
    {
      gazeX:
        '0:0.9 1.1:0.7 1.45:0.35 1.7:0 2.5:0 7.1:0 7.3:-0.85 7.9:-0.85 8.0:0.1 8.3:0.1 8.4:0.95o 8.75:0.9 8.9:0 10.15:0 10.3:0.4 10.8:0.5 11.4:0.9 12:0.4',
      gazeY:
        '0:0.4 1.45:0.6 1.75:0.95 2.6:0.95 3.3:0.4 3.5:0.95 5.0:0.9 5.06:0 7.1:0 7.3:-0.6 7.9:-0.6 8.0:0 8.4:0 8.75:0 8.9:0.95 9.8:0.8 10.1:0 10.3:0.6 10.8:0.6 12:0.2',
      yaw: '0:15 1.1:13 1.6:4 2.0:0 7.1:0 7.3:-11 7.9:-11 8.1:0 8.35:0 8.45:13o 8.75:12 8.95:0 10.2:0 10.4:8 12:12',
      // down to the straw and up again
      bow: '1.95:0 2.45:12 2.85:13 3.12:-6s 3.35:-5 3.55:11 3.95:12 4.1:4 4.48:28 4.96:28 5.14:-9o 5.35:-5 5.6:0 6.2:0 6.4:-4 6.9:0 8.75:0 8.95:-5 9.35:28 9.82:28 10.0:0s',
      nod: '1.95:0 2.45:5 2.85:6 3.12:-9 3.35:-9 3.55:4 3.95:4 4.1:0 4.48:10 4.96:10 5.16:-9o 5.5:-5 6.2:-4 6.9:3 7.2:0 8.95:-3 9.35:10 9.82:10 10.0:-4 10.3:0',
      tilt: '0:5 0.8:-4 1.2:4 1.9:0 2.5:-5 3.1:4 3.5:0 7.2:0 7.4:-6 7.9:-6 8.1:0 8.45:4 8.9:0 10.5:0 10.75:-12 11.6:-12 11.95:0',
      lean: '10.5:0 10.75:-7 11.6:-7 11.95:0',
      lids: '2.35:0 2.6:1 3.28:1 3.38:0 4.42:0 4.6:1 4.96:1 5.02:0l 6.92:0 6.98:1 7.12:1 7.3:0 9.3:0 9.45:1 9.9:1 10.1:0',
      wide: '3.4:1 3.55:0.4 4.0:0.4 4.2:0.45 5.0:0.45 5.1:0.7 7.1:1 7.3:0.34 8.0:0.34 8.15:1 9.2:0.6 9.9:0.6 10.1:1',
      skew: '7.1:0 7.3:-0.5 8.0:-0.5 8.15:0 8.4:0 8.5:0.5 8.8:0.4 9.0:0',
      curve:
        '4.5:0 4.6:0.3 4.98:0.3 5.05:-0.4 6.9:-0.8 7.1:0 8.38:0 8.5:0.6 8.9:0.4 9.4:0.4 10.1:0.6 12:0.4',
      pupils: '4.98:1 5.05:0.5o 5.6:0.6 6.9:0.45 7.05:1',
      brows: '5.0:0 5.06:0.05o 6.9:0.05 7.1:0 8.4:0 8.5:0.03 9:0',
      shake: '5.35:0 5.6:0.006 6.1:0.006 6.3:0.018 6.8:0.022 6.9:0',
      raiseL: `5.1:0 5.26:52 5.5:34 ${beating(5.62, 6.16, 0.09, 40, 74)} 6.3:76 6.8:70 6.95:20 7.1:0 11.0:0`,
      raiseR: `5.1:0 5.26:52 5.5:34 ${beating(5.62, 6.16, 0.09, 74, 40)} 6.3:76 6.8:70 6.95:20 7.1:0 10.5:0 10.8:112s 11.6:112 11.95:0`,
      bendR: `10.75:0 ${beating(10.84, 11.64, 0.16, 6, -44)} 11.85:0`,
      wristR: `10.8:0 ${beating(10.88, 11.68, 0.16, 24, -16)} 11.9:0`,
      glow: '5.1:1 6.2:1.5 6.8:1.6 7.0:1',
      glad: '4.5:0 4.6:1 4.97:1 5.0:0 9.4:0 9.5:1 9.95:1 10.2:0 10.6:0 10.75:1 11.6:1 11.9:0',
      // rocking on its heels, as one who has nothing to hide
      sway: `7.25:0 ${rocking(7.3, 8.1, 0.2, 3.5, -3.5)} 8.3:0`,
    }
  ),
  things: s => {
    const { t } = s;
    const her = waiter(s),
      own = ownly(s.put);
    puce(s, her);
    const { at, tilt } = mugAt(t, her, mugPlace(s));
    own('mug', at, { turn: [0, tilt, -50], scale: 1.5 });
    // the straw stands in the mug: it is the drinker who comes down to it
    const lips = s.mouth(DIP.bow, DIP.nod);
    const tall = Math.min(Math.max((lips[1] - 0.285) / 0.405, 0.5), 2.6);
    own('straw', [at[0], at[1] + 0.09, at[2] - 0.02], {
      turn: [0, tilt, -90],
      scale: [1.25, 1.25, tall],
    });
    const blown = smooth(between(t, 3.5, 3.6)) * (1 - smooth(between(t, 3.9, 4.1)));
    const hot = smooth(between(t, 0.1, 0.4)) * (1 - between(t, 8.2, 8.6));
    steam(own, t, [at[0], at[1] + 0.24, at[2]], 0.9 * hot, blown * 0.9);
    whistle(s.put, t, smooth(between(t, 5.9, 6.2)) * (1 - smooth(between(t, 6.8, 6.95))), s.head);
    dust(s.put, t - 6.2, [0, 0, 0.1], 0.8);
    dust(s.put, t - 6.92, [0, 0, 0.1], 0.9, 10);
    lastPuff(s);
    burst(s.put, t - 10.02, [0, 1.05, 1], 0.4, 5);
  },
};

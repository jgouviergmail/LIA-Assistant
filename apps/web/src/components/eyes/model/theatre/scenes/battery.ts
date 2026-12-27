/**
 * The flat battery: BIP's own scene. A great tragedian runs out of current. One eye opens to see
 * who mourns him; Puce brings a flower, then knows exactly where to land.
 */
import { between, mix, smooth } from '../../scene/curves';
import { burst, dust } from '../effects';
import { beating, hop, together } from '../moves';
import { hopping, puce, type PucePose } from '../puce';
import type { Place, Scene, Stage } from '../scene';
import { arc } from '../tracks';

/** Where the fallen one's head ends: the mourner stands there. */
const beside = (s: Stage) => 0.46 + s.card.marks.top * 0.92;

function mourner(s: Stage): PucePose | null {
  const { t } = s;
  if (t < 5) return null;
  const x = beside(s),
    here: Place = [x, 0, 0.95];
  if (t < 5.9)
    return {
      own: true,
      ...hopping(t, 5, 0.44, [[x + 1.3, 0, 0.95], [x + 0.6, 0, 0.95], here], 0.28),
      yaw: -35,
      look: [-0.4, 0],
      lids: 0.2,
    };
  if (t < 7.52) {
    const sad = between(t, 5.9, 6.2) * (1 - between(t, 7.45, 7.5));
    return {
      own: true,
      at: here,
      yaw: -24,
      look: [-0.5, mix(0.2, -0.9, sad)],
      lids: mix(0.2, 0.55, sad),
      bow: 10 * sad,
      squash: 1 - 0.06 * sad,
    };
  }
  return {
    own: true,
    ...hopping(t, 7.56, 0.26, [here, [x + 0.6, 0, 0.95], [x + 1.4, 0, 0.95]], 0.42),
    yaw: 50,
  };
}

const ON_HIM: Place = [-1.32, 1.42, 0.2],
  ON_TOP: Place = [0.2, 2.5, 0];
const SIZE = 1.25;
/** Carried, thrown on the fallen one, thrown off with him, landed on his head. */
function flower(s: Stage, her: PucePose | null) {
  const { t } = s;
  if (!her) return;
  const there = (p: Place) => s.on('head', s.fit(p));
  const thrown = (at: Place, turn: number) =>
    s.put('flower', at, { own: true, turn: [0, turn, 0], scale: SIZE });
  const worn = (at: Place, turn: number) =>
    s.put('flower', at, { on: s.head, turn: [0, turn, 0], scale: SIZE });
  if (t < 6.15) thrown([her.at[0] - 0.3, her.at[1] + 0.62, 1.1], -24);
  else if (t < 6.55)
    thrown(
      arc(t, [6.15, [beside(s) - 0.3, 0.62, 1.1]], [6.55, there(ON_HIM)], 0.55),
      mix(-24, -388, between(t, 6.15, 6.55))
    );
  else if (t < 7.4) worn(ON_HIM, -90);
  else if (t < 8.1)
    thrown(arc(t, [7.4, [0.9, 1.5, 0.4]], [8.1, there(ON_TOP)], 1.05), (t - 7.4) * 514);
  else {
    const settles = 0.05 * Math.sin(between(t, 8.1, 8.2) * Math.PI);
    worn(
      [ON_TOP[0], ON_TOP[1] - settles, ON_TOP[2]],
      12 + Math.sin(t * 5) * 5 * (1 - between(t, 9, 10.4))
    );
  }
}

export const battery: Scene = {
  length: 10.8,
  seen: { right: 1.95 },
  face: [
    [0, 'neutral'],
    [0.7, 'worried'],
    [1.5, 'sad'],
    [3.35, 'sleep'],
    [4.35, 'neutral'],
    [5, 'sleep'],
    [6.72, 'surprise'],
    [7.2, 'anger'],
    [8.6, 'neutral'],
    [9.2, 'tender'],
  ],
  body: together(hop(8, 8.16, 0.06), {
    gazeX:
      '0:0 0.5:0 1.4:0 1.6:0.4 2.2:-0.4 2.8:0 4.4:0 4.55:-0.2 4.85:-0.2 6.72:-0.6 7.2:0.9 7.8:0.95 8.4:0.9 8.8:0 10.8:0',
    gazeY:
      '0:0 0.5:0 0.65:-1o 1.35:-0.9 1.6:-0.2 2.8:0 4.4:0 6.72:-0.1 7.2:0.2 8.4:0.4 8.8:0 9.3:-0.9 9.7:-0.9 10:0',
    glow: '0:1 0.55:1 0.6:0.35 0.7:1 0.8:0.3 0.95:0.95 1.5:0.75 2.9:0.55 3.35:0.25 6.7:0.3 7.3:0.5 7.5:1.6o 8.2:1.1 8.6:1',
    nod: '0.55:0 0.75:-9 1.35:-8 1.6:-6 2.1:-9 2.7:-9 3.1:0 7.4:0 7.6:-9 8.0:0 9.2:0 9.4:-8 9.8:-7 10.1:0',
    // a tragedian: one arm thrown wide, then the other
    lean: '1.45:0 1.72:-9 1.95:-8 2.2:9 2.5:8 2.75:-6 2.95:-5 3.2:0i 7.36:0 7.56:-9 7.72:5 7.84:0',
    tilt: '1.4:0 1.75:-12 1.95:-12 2.22:12 2.5:12 2.75:-6 3.1:0 7.6:0 7.8:-10 8.4:-10 8.7:0',
    spin: '7.5:0 7.7:12 8.4:12 8.7:0',
    yaw: '0:0 7.5:0 7.7:17 8.4:17 8.75:0',
    raiseR:
      '1.45:0 1.75:116s 1.98:108 2.15:20 2.7:10 2.85:60 3.3:10 3.5:20o 3.7:6 7.38:4 7.6:96s 8.25:96 8.45:24 8.7:0',
    // the fist he shakes at her
    bendR: `7.6:0 ${beating(7.68, 8.24, 0.08, 10, -36)} 8.4:0`,
    raiseL: '2.0:0 2.25:116s 2.5:108 2.7:20 3.3:14 3.5:34o 3.7:10 7.4:6 7.55:26 8.3:22 8.7:0',
    fall: '2.75:0 3.28:1i 3.38:0.86o 3.5:1i 3.56:0.96o 3.64:1i 7.26:1 7.34:1.02 7.56:0',
    y: '7.34:0 7.50:0.42p 7.68:0q',
    press: '3.27:0 3.33:0.9o 3.5:0 7.26:0 7.33:1 7.4:0o 7.68:0 7.75:1o 7.95:0',
    sink: '3.28:0 3.36:1o 3.6:0.3 7.2:0.3 7.36:0 7.7:0 7.79:1o 8.0:0',
    // one leg still has something to say
    outL: '3.5:0 3.61:34o 3.75:0 3.88:21o 4.0:0',
    lids: '2.0:0 2.15:0.55 2.7:0.5 3.0:0.8 3.3:1 4.35:1 6.7:1 6.74:0l',
    lidR: '3.2:0 3.3:1 6.7:1 6.72:0',
    lidL: '3.2:0 3.3:1 4.35:1 4.5:0o 4.86:0 4.94:1 6.7:1 6.74:0l',
    openL: '4.35:0 4.5:1o 4.86:1 4.94:0',
    curve:
      '1.5:0 1.8:-0.7 3.2:-0.5 3.6:0 4.45:0 4.55:0.5 4.86:0.5 4.95:0 7.2:-0.2 7.5:-0.5 8.4:-0.3 8.7:0',
    wide: '3.6:1 4.5:0.55 4.9:0.6 5.0:1',
    stiff: '3.3:0 3.35:1 7.25:1 7.3:0',
    pupils: '6.7:1 6.76:0.55o 7.2:0.8 7.4:1',
  }),
  things: s => {
    const { t } = s;
    const here = smooth(between(t, 0.35, 0.55)) * (1 - smooth(between(t, 2.6, 2.9)));
    const blinks = Math.sin(t * 13) > -0.2 ? 1 : 0.35;
    s.put('battery', [0.06, 2.62 + Math.sin(t * 3) * 0.02, 0.2], {
      scale: here * 1.45,
      colour: [1, blinks, blinks],
    });
    dust(s.put, t - 3.28, [1.55, 0, 0.1]);
    dust(s.put, t - 7.68, [0.3, 0, 0.1], 0.8);
    burst(s.put, t - 7.42, [0.2, 1.3, 0.9], 1.9, 12);
    const her = mourner(s);
    if (her) puce(s, her);
    flower(s, her);
  },
};

/**
 * Boulon's own: the spring runs down. It slows, it leans, it stops in the middle of a gesture;
 * Puce climbs on the key and winds it, a little too much.
 */
import { between } from '../../scene/curves';
import { burst, dizzy, ownly, whistle } from '../effects';
import { hopping, leap, puce, type PucePose } from '../puce';
import type { Place, Scene, Stage } from '../scene';

/** When she pulls on the key: faster and faster. */
const CRANKS = [3.75, 4.35, 4.95, 5.4, 5.7, 5.95] as const;
const TURN = 150;

/** The handle of the key, this far from where its shaft is fixed. */
const HANDLE = 0.3;
function keyOf(s: Stage): Place {
  const { light } = s.card;
  if (!light) return s.on('head', [s.card.half, s.card.marks.top, 0]);
  const [x, y, z] = light.at,
    [ax, ay, az] = light.along;
  return s.on('extra', [x + ax * HANDLE, z + az * HANDLE, -(y + ay * HANDLE)]);
}

function winder(s: Stage): PucePose | null {
  const { t } = s;
  if (t < 2.1 || t > 8.2) return null;
  const key = keyOf(s),
    foot: Place = [key[0] + 0.78, 0, 0.5],
    on: Place = [key[0] + 0.02, key[1] + 0.1, key[2] + 0.32];
  if (t < 3.1)
    return {
      own: true,
      ...hopping(t, 2.1, 0.42, [[foot[0] + 1.55, 0, 0.5], [foot[0] + 0.75, 0, 0.5], foot], 0.3),
      yaw: -34,
      look: [-0.5, 0.6],
    };
  if (t < 3.5)
    return {
      own: true,
      ...leap(t, { from: [3.1, foot], to: [3.46, on], high: 0.5 }),
      yaw: -20,
      look: [0, -0.4],
    };
  if (t < 6.2) {
    const up = CRANKS.reduce(
      (all, at) => all + 0.16 * Math.sin(Math.PI * between(t, at - 0.16, at + 0.06)),
      0
    );
    return {
      own: true,
      at: [on[0], on[1] + up, on[2]],
      squash: 1 + up * 1.3,
      yaw: -14,
      look: [0, -0.8],
      lids: 0.15,
    };
  }
  return {
    own: true,
    ...hopping(t, 6.2, 0.36, [on, [2.2, 0, 0.6], [3, 0, 0.6], [3.9, 0, 0.6]], 0.34),
    yaw: 42,
    look: [-0.3, 0.5],
  };
}

const at = (time: number) => time.toFixed(2);
const winding = () => {
  const start = 194;
  const pulls = CRANKS.map(
    (pull, i) =>
      `${at(pull - 0.16)}:${start + i * TURN} ${at(pull + 0.05)}:${start + (i + 1) * TURN}b`
  );
  return `0:0 0.6:120 1.1:170 1.5:190 1.9:194 ${pulls.join(' ')} 6.2:1094 7.4:2600 8.6:2900o`;
};
const jolts = CRANKS.map(
  pull => `${at(pull - 0.1)}:0 ${at(pull + 0.03)}:0.05o ${at(pull + 0.14)}:0`
).join(' ');

export const rewind: Scene = {
  length: 9.8,
  seen: { right: 2, above: 1.7 },
  // its key is on one side only
  oneSided: true,
  face: [
    [0, 'neutral'],
    [0.9, 'tired'],
    [1.7, 'sleepy'],
    [4.4, 'neutral'],
    [5, 'attentive'],
    [5.75, 'excited'],
    [7.35, 'surprise'],
    [8.5, 'joy'],
  ],
  body: {
    key: winding(),
    lids: `1.2:0 1.7:0.62 3.6:0.66 ${CRANKS[0]}:0.50 ${CRANKS[1]}:0.30 ${CRANKS[2]}:0.12 ${CRANKS[3]}:0`,
    lean: '0.8:0 1.2:3h 1.5:6h 1.9:10o 3.6:10 4.35:5b 4.95:1b 6.1:0',
    nod: '1.0:0 1.6:7 3.6:8 4.4:2 5.0:0',
    // it stops by jerks, as a clock does
    raiseL:
      '0.4:0 0.7:46 1.1:46 1.4:34h 1.7:24h 1.9:16h 3.6:14 5.5:4 6.2:0 6.42:70s 7.3:70 7.8:10 8.5:0 8.72:74s 9.4:60 9.8:0',
    raiseR: '6.2:0 6.42:70s 7.3:70 7.8:10 8.5:0',
    y: `0:0 3.4:0 ${jolts} 8.4:0 8.55:0.10o 8.7:0i`,
    shake: '5.3:0 5.6:0.012 6.1:0.030 6.25:0',
    // the trunk turns on its boots like a turret: what BIP does with his head
    turn: '6.05:0 6.25:-20 7.35:1080 8.0:1080',
    sq: '6.05:1 6.2:0.86 6.4:1.12o 7.2:1.04 7.4:0.9 7.7:1.02 8.0:1',
    gazeX:
      '0:0 2.2:0 2.4:0.5 3.0:0.8 3.5:0.6 4.6:0.5 5.4:0 7.4:0 7.5:0.7 7.65:0 7.8:-0.7 7.95:0 8.1:0.6 8.3:0',
    gazeY: '0:0 2.2:0.3 3.4:-0.6 4.6:-0.6 5.4:0 7.4:0 7.5:0 7.65:0.6 7.8:0 7.95:-0.6 8.1:0 8.3:0',
    stiff: '1.2:0 1.4:1 4.4:1 4.6:0',
    glad: '8.5:0 8.65:1 9.5:1 9.7:0',
  },
  story: {
    steamy: '5.8:0 6.0:1 7.2:1 7.5:0',
    stars: '7.35:0 7.5:1 8.2:1 8.5:0',
  },
  things: s => {
    const { t } = s;
    const her = winder(s);
    if (her) puce(s, her);
    whistle(s.put, t, s.k('steamy') * 0.9, s.head);
    dizzy(s.put, t, s.k('stars'), s.head);
    for (const pull of CRANKS) burst(ownly(s.put), t - pull, keyOf(s), 0.45, 5);
  },
};

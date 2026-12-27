/**
 * The little spirits' own: thirsty. The leaf hangs, the body goes down with it; Puce climbs on
 * a stool of air with her watering can, and everything springs back, with a flower on top.
 */
import { between, mix, scatter, smooth } from '../../scene/curves';
import { burst, hearts } from '../effects';
import { bothSides, together } from '../moves';
import { hopping, leap, puce, type PucePose } from '../puce';
import type { Place, Scene, Stage } from '../scene';

function gardener(s: Stage): PucePose | null {
  const { t, card } = s;
  if (t < 2.3) return null;
  const x = card.half + 0.72;
  const foot: Place = [x, 0, 0.55],
    high: Place = [x - 0.18, card.marks.top + 0.42, 0.55];
  if (t < 3.35)
    return {
      own: true,
      ...hopping(t, 2.3, 0.44, [[x + 1.6, 0, 0.55], [x + 0.8, 0, 0.55], foot], 0.24),
      yaw: -38,
      look: [-0.5, 0.5],
      lids: 0.15,
    };
  if (t < 3.8)
    return {
      own: true,
      ...leap(t, { from: [3.42, foot], to: [3.78, high], high: 0.35 }),
      yaw: -30,
      look: [-0.5, -0.6],
    };
  if (t < 5.6)
    return {
      own: true,
      at: [high[0], high[1] + Math.sin(t * 9) * 0.03, high[2]],
      legs: 0.55,
      yaw: -30,
      look: [-0.5, -0.8],
      lids: 0.1,
    };
  if (t < 6)
    return {
      own: true,
      ...leap(t, { from: [5.62, high], to: [5.98, foot], high: 0.12 }),
      yaw: -30,
      look: [-0.5, 0.6],
    };
  const cheers = Math.abs(Math.sin((t - 6) * 8)) * 0.16 * (1 - between(t, 7.6, 8.2));
  return { own: true, at: [x, cheers, foot[2]], yaw: -26, look: [-0.4, 0.8] };
}

const DROPS = 14;
function waters(s: Stage, her: PucePose) {
  const { t } = s;
  if (t >= 5.9) return;
  const pours = s.k('pour');
  const can: Place = [her.at[0] - 0.42, her.at[1] + 0.34, her.at[2] + 0.12];
  s.put('can', can, { own: true, turn: [0, mix(0, -46, pours), 0], scale: 1.35 });
  const ground = s.card.marks.top * s.k('sq') * 0.92;
  for (let i = 0; i < DROPS; i += 1) {
    const u = (t * 2.1 + i / DROPS) % 1;
    const high = can[1] - 0.06 - u * u * 0.95 - u * 0.12;
    if (pours <= 0.2 || u >= 0.96 || high <= ground) continue;
    s.put('drop', [can[0] - 0.5 - scatter(i) * 0.1 - u * 0.22, high, 0.35 - scatter(i + 3) * 0.3], {
      own: true,
      clear: true,
      scale: 0.13 * pours,
    });
  }
}

export const thirsty: Scene = {
  length: 9.4,
  seen: { right: 2, above: 2 },
  room: { top: -2.9 },
  face: [
    [0, 'neutral'],
    [0.7, 'tired'],
    [1.4, 'sad'],
    [3.3, 'attentive'],
    [4.2, 'surprise'],
    [5, 'excited'],
    [5.7, 'joy'],
    [8.2, 'tender'],
  ],
  body: together(bothSides('raise', '5.0:0 5.2:80b 6.8:60 7.4:0'), {
    leaf: '0.4:0 1.3:34 1.9:58 2.6:62 4.2:60 4.9:30 5.3:-16o 5.6:8 5.9:0',
    sq: '0.4:1 1.4:0.88 2.0:0.80 4.0:0.79 4.3:0.83 4.6:0.88 4.9:0.97 5.2:1.10 5.5:0.93 5.75:1.04 6.0:1 6.2:1.02 6.5:1',
    lean: '0.8:0 1.6:-5 3.0:-4 4.0:2 5.0:0',
    nod: '0.6:0 1.6:8 3.2:8 3.8:-4 4.9:-6 5.4:0',
    y: '5.0:0 5.22:0.34o 5.5:0i 6.2:0 6.34:0.12o 6.48:0i 6.62:0.12o 6.76:0i',
    lids: '1.0:0 1.6:0.35 3.2:0.3 3.6:0',
    gazeX: '0:0 2.6:0 3.0:0.8 3.5:0.75 4.0:0.5 5.0:0 9.4:0',
    gazeY: '0:0.2 1.4:0.6 2.6:0.5 3.2:0.4 3.6:-0.7 4.9:-0.9 5.3:0 7.0:0 7.3:-1 7.9:-1 8.2:0',
    glad: '5.6:0 5.75:1 7.0:1 7.2:0 8.3:0 8.45:1 9.1:1 9.3:0',
    curve: '1.4:0 1.8:-0.6 3.2:-0.4 3.8:0 5.5:0.6 9.4:0.5',
  }),
  story: {
    pour: '3.8:0 4.0:1 5.3:1 5.5:0',
    bloom: '5.1:0 5.6:1b 9.0:1 9.3:0',
  },
  things: s => {
    const { t } = s;
    const her = gardener(s);
    if (her) {
      puce(s, her);
      waters(s, her);
    }
    const bloom = s.k('bloom');
    s.put('flower', [-0.16, s.card.marks.top - 0.08 + 0.4 * bloom, 0], {
      own: true,
      on: s.head,
      turn: [0, -10 + Math.sin(t * 3) * 7, 0],
      scale: 1.45 * bloom,
    });
    const loves = smooth(between(t, 8.2, 8.5)) * (1 - smooth(between(t, 9, 9.3)));
    hearts(s.put, t, loves);
    burst(s.put, t - 5.22, [0, 1.2, 0.9], 1.6, 10);
  },
};

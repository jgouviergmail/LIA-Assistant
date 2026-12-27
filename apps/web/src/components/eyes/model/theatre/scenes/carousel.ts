/**
 * Orbit's own: first its ring is a hoop around its hips; it slows, it drops, it is called back.
 * Then it is a merry-go-round, for one little passenger who will not walk straight after it.
 */
import { between, DEGREES, mix } from '../../scene/curves';
import { dust } from '../effects';
import { rocking, together } from '../moves';
import { hopping, leap, puce, type PucePose } from '../puce';
import type { Place, Scene, Stage } from '../scene';

const RIDE = { from: 4.9, to: 8.3, rounds: 3 } as const;
const FOOT: Place = [2.1, 0, 0.4],
  DAZED: Place = [2.35, 0, 0.5];

/** A place on the ring, wherever the ring now is. */
function seat(s: Stage, angle: number): Place {
  const { ring } = s.card;
  if (!ring) return FOOT;
  const x = ring.radius * Math.cos(angle),
    away = ring.radius * Math.sin(angle);
  const [across, high, near] = s.on('extra', [
    x,
    ring.middle[2] + away * ring.down + 0.02,
    -away * ring.near,
  ]);
  return [across, high + 0.03, near];
}

function rider(s: Stage): PucePose | null {
  const { t } = s;
  if (t < 3.6) return null;
  if (t < 4.5)
    return {
      own: true,
      ...hopping(t, 3.6, 0.42, [[3.7, 0, 0.4], [2.9, 0, 0.4], FOOT], 0.28),
      yaw: -35,
      look: [-0.5, 0.8],
    };
  if (t < RIDE.from)
    return {
      own: true,
      ...leap(t, { from: [4.52, FOOT], to: [4.88, seat(s, 0)], high: 0.45 }),
      yaw: -20,
      look: [-0.4, 0],
    };
  if (t < RIDE.to) {
    const u = between(t, RIDE.from, RIDE.to);
    const angle = -u * u * (3 - 2 * u) * Math.PI * 2 * RIDE.rounds;
    return {
      own: true,
      at: seat(s, angle),
      yaw: (-angle / DEGREES - 90) % 360,
      lean: 10,
      squash: 0.94,
      look: [0.2, 0.3],
      lids: u > 0.5 ? 0.55 : 0,
      scale: 0.92,
    };
  }
  if (t < 9)
    return {
      own: true,
      ...leap(t, { from: [RIDE.to, seat(s, 0)], to: [8.98, DAZED], high: 0.7 }),
      yaw: 400 * between(t, RIDE.to, 8.98),
    };
  return {
    own: true,
    at: DAZED,
    lean: Math.sin(t * 7) * 12 * (1 - between(t, 9.6, 10.4)),
    yaw: -10,
    look: [Math.cos(t * 9) * 0.8, Math.sin(t * 9) * 0.8],
    lids: 0.3,
    squash: 0.95,
  };
}

export const carousel: Scene = {
  length: 10.6,
  seen: { left: 1.7, right: 1.9 },
  room: { right: 2.9 },
  face: [
    [0, 'joy'],
    [2.35, 'surprise'],
    [3, 'worried'],
    [3.7, 'focused'],
    [4.3, 'attentive'],
    [5.2, 'joy'],
    [8.4, 'surprise'],
    [9.2, 'tender'],
  ],
  body: together({
    lean: `0:0 0.25:8 0.5:-8 0.75:8 1.0:-8 1.25:8 1.5:-8 1.8:7 2.1:-6 2.5:0 ${rocking(4.6, 8.2, 0.5, 4, -4)}`,
    ringLean:
      '0:0 0.2:-22 0.45:22 0.7:-22 0.95:22 1.2:-22 1.45:22 1.75:-18 2.05:16 2.3:-10 2.6:0 4.6:0 4.75:13 5.3:0',
    ringBow: '2.2:0 2.6:-21 3.6:-21 4.1:0',
    ringHigh: '2.1:0 2.62:-1.02i 2.72:-0.94 2.82:-1.02i 3.6:-1.02 3.85:-0.96 4.15:0.10o 4.35:0',
    x: '0:0 0.25:0.06 0.5:-0.06 0.75:0.06 1.0:-0.06 1.25:0.06 1.5:-0.06 1.8:0',
    sq: '3.6:1 3.85:0.96 4.15:1.04o 4.4:1',
    gazeX: '0:0 2.4:0 4.2:0 8.3:0 8.5:0.9 9.2:0.8 9.6:0 10.6:0',
    gazeY: '0:0 2.3:0 2.5:1 3.5:1 4.2:0.4 4.5:0 8.3:0 8.5:0 9.0:0.8 9.6:0 10.6:0',
    nod: '2.4:0 2.7:12 3.5:12 4.2:-4 4.6:0',
    glow: '3.5:1 3.9:1.7 4.4:1',
    shake: '3.5:0 3.8:0.010 4.1:0',
    curve: '0:0.4 2.3:0.2 2.5:-0.2 4.2:0.2 5.2:0.6 8.4:0',
  }),
  watches: s => {
    if (s.t < RIDE.from || s.t > RIDE.to) return null;
    const her = rider(s);
    return her ? { at: her.at, much: 0.85 } : null;
  },
  things: s => {
    const { t } = s;
    const her = rider(s);
    if (her) puce(s, her);
    dust(s.put, t - 2.62, [0, 0, 0.2], 1.2, 10);
    dust(s.put, t - 9, [DAZED[0], 0, 0.4], 0.6, 6);
    // what calls the ring back
    const pulls = between(t, 3.6, 4.2);
    if (pulls > 0 && pulls < 1)
      for (let i = 0; i < 10; i += 1) {
        const angle = i * 1.26;
        s.put(
          'star',
          [Math.cos(angle) * 1.5 * (1 - pulls), mix(0.1, 1.1, pulls), Math.sin(angle) * 1.3],
          { own: true, scale: 0.6 * (1 - pulls) }
        );
      }
    if (t <= 9 || t >= 10.3) return;
    for (let i = 0; i < 3; i += 1) {
      const angle = t * 5 + i * 2.1;
      s.put('star', [DAZED[0] + Math.cos(angle) * 0.34, 0.62, 0.5 + Math.sin(angle) * 0.2], {
        own: true,
        scale: 0.42 * (1 - between(t, 9.9, 10.3)),
      });
    }
  },
};

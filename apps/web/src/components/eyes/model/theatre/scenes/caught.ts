/**
 * Caught dancing. It thought nobody was there: four bars, its back turned, one arm in the air.
 * Then the music stops, its head alone comes round like an owl's, and it has never danced in
 * its life.
 */
import { between, mix, scatter, smooth } from '../../scene/curves';
import { dust } from '../effects';
import { bothSides, hop, rocking, together, type Moves } from '../moves';
import type { Scene } from '../scene';

const BEAT = 0.4;
const bars = (from: number, to: number) => Math.round((to - from) / BEAT);
/** It bounces on every beat. */
const bounces = (from: number, to: number): readonly Moves[] =>
  Array.from({ length: bars(from, to) }, (_, i) => {
    const at = from + i * BEAT;
    return hop(at + 0.08, at + BEAT - 0.06, 0.07, { chained: i > 0 });
  });
/** It rocks from one value to the other, letting go a little before each beat. */
const groove = (from: number, to: number, a: number, b: number) =>
  Array.from({ length: bars(from, to) }, (_, i) => {
    const at = from + i * BEAT,
      value = i % 2 ? b : a;
    return `${(at + BEAT * 0.5).toFixed(2)}:${value} ${(at + BEAT * 0.9).toFixed(2)}:${value * 0.7}`;
  }).join(' ');

const FIRST = [0, 1.6] as const,
  SECOND = [2.4, 3.6] as const;
const SPINS = '1.82:20 1.95:70 2.2:70 2.36:20 2.42:20';

const FROZEN = 3.84;

export const caught: Scene = {
  length: 8.8,
  seen: { left: 1.75, right: 1.75 },
  begins: 'entrance',
  room: { left: -2.1, right: 2.1, top: -2.2 },
  face: [
    [0, 'joy'],
    [4.05, 'surprise'],
    [5.35, 'fear'],
    [5.95, 'neutral'],
    [7.6, 'tender'],
  ],
  body: together(
    ...bounces(...FIRST),
    hop(1.86, 2.3, 0.26, { legs: 20 }),
    ...bounces(...SECOND),
    hop(5.46, 5.8, 0.24, { legs: 12 }),
    bothSides('raise', SPINS),
    {
      spin: '0:180 1.86:180 2.30:540 5.44:540 5.80:720 8.8:720',
      lean: `0:0 ${groove(...FIRST, 10, -10)} 1.8:0 2.42:0 ${groove(...SECOND, 10, -10)} 3.85:-10o 5.35:-10 5.6:0`,
      // seen from behind, the free arm is the one it leans away from
      tilt: `0:0 ${groove(...FIRST, -10, 10)} 1.8:0 2.42:0 ${groove(...SECOND, -10, 10)} 3.85:12o 5.35:11 5.6:0`,
      raiseL: `0:0 ${groove(...FIRST, 22, 112)} ${groove(...SECOND, 22, 112)} 3.85:112o 5.35:112 5.62:0`,
      raiseR: `0:0 ${groove(...FIRST, 112, 22)} ${groove(...SECOND, 112, 22)} 3.85:20 5.35:20 5.6:0`,
      // the head alone comes round: the body has not been told yet; then the body turns round
      // under it, and the face never leaves the person
      yaw: '0:0 4.45:0 5.02:-180 5.46:-180 5.80:-360 6.0:-360 6.25:-370 7.2:-370 7.5:-360 8.8:-360',
      nod: '0:0 4.3:0 4.5:4 4.95:-4 5.3:-4 5.65:0 6.2:-5 7.2:-5 7.5:0',
      stiff: '3.82:0 3.88:1 5.35:1 5.45:0',
      pupils: '4.8:1 5.0:0.55 5.6:0.6 6.0:1',
      gazeX: '4.4:0 5.9:0 6.2:-0.85 6.75:-0.85 6.82:0o 7.0:0 7.08:-0.85o 7.4:-0.85 7.6:0 8.8:0',
      gazeY: '4.4:0 5.9:0 6.2:-0.7 6.75:-0.7 6.82:0o 7.0:0 7.08:-0.7o 7.4:-0.7 7.6:0 8.8:0',
      wide: '5.0:1 5.1:0.5 5.6:0.6 6.0:1 6.2:0.34 7.4:0.34 7.6:1',
      skew: '6.0:0 6.2:-0.5 7.4:-0.5 7.6:0',
      curve: '7.5:0 7.7:0.6 8.8:0.5',
      sway: `6.1:0 ${rocking(6.2, 7.4, 0.2, 3, -3)} 7.6:0`,
      glad: '0:1 3.9:1 4.0:0 7.7:0 7.85:1 8.5:1 8.7:0',
    }
  ),
  // a neck of flesh: the whole of him comes round, then turns back to face you for good
  instead: {
    butler: {
      body: {
        yaw: '0:0 4.45:0 5.02:-180 5.36:-180 5.46:-190 5.80:0 6.0:0 6.25:-10 7.2:-10 7.5:0',
      },
    },
  },
  things: s => {
    const { t } = s;
    const music = 1 - smooth(between(t, 3.78, 3.88));
    for (let i = 0; i < 5; i += 1) {
      const u = (t * 0.62 + i / 5) % 1,
        side = i % 2 ? 1 : -1;
      if (music > 0.02)
        s.put(
          'note',
          [side * (1.35 + 0.4 * scatter(i)) + Math.sin(u * 8 + i) * 0.08, 1.15 + u * 1.45, 0.1],
          {
            scale: 1.15 * music * Math.sin(Math.PI * u) ** 0.5,
            turn: [0, Math.sin(u * 9 + i) * 16, 0],
          }
        );
      // the last notes fall on the floor, like its dignity
      const falls = between(t, FROZEN + i * 0.05, FROZEN + 0.56 + i * 0.05);
      if (falls > 0 && t < 5.2)
        s.put(
          'note',
          [
            side * (1.4 + 0.3 * scatter(i)),
            Math.max(1.5 + 0.3 * scatter(i + 2) - 3 * falls * falls, 0.08),
            0.3,
          ],
          { scale: 0.95 * (1 - between(t, 4.9, 5.2)), turn: [0, mix(0, side * 80, falls), 0] }
        );
    }
    dust(s.put, t - 2.3, [0, 0, 0.1], 0.5, 6);
    dust(s.put, t - 5.8, [0, 0, 0.1], 0.6, 6);
  },
};

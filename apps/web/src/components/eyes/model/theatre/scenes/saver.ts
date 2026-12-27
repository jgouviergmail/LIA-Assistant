/**
 * The screen's own: nobody moves the mouse, so its saver starts. Its face shrinks and bounces
 * from edge to edge. Puce has been waiting for years for it to hit the corner.
 */
import { between, unit as share } from '../../scene/curves';
import { burst, confetti } from '../effects';
import { hopping, puce, type PucePose } from '../puce';
import type { Place, Scene, Stage } from '../scene';

/** Back and forth between -1 and 1. */
function bouncing(t: number): number {
  const u = (((t + 1) % 2) + 2) % 2;
  return u < 1 ? u * 2 - 1 : 3 - u * 2;
}
const CORNER = 6.9;
const REACH = { x: 0.56, high: 0.27 } as const;
/** Timed backwards from the corner it finally meets. */
const logo = (t: number) => {
  const left = Math.min(t, CORNER) - CORNER;
  return [bouncing(left * 0.62), bouncing(left * 0.83)] as const;
};
const path = (axis: 0 | 1, size: number) => {
  const keys = ['0:0', '1.5:0'];
  for (let t = 2.1; t < CORNER + 0.001; t += 0.05)
    keys.push(`${t.toFixed(2)}:${(logo(t)[axis] * size).toFixed(3)}l`);
  return [...keys, `${CORNER + 0.4}:${size}`, `${CORNER + 0.85}:0`].join(' ');
};

const SEAT: Place = [1.62, 0, 0.9];
/** She leans forward each time it nears a corner. */
function spectator(s: Stage): PucePose | null {
  const { t } = s;
  if (t <= 1.6) return null;
  if (t < 2.9)
    return {
      own: true,
      ...hopping(t, 1.6, 0.42, [[3.6, 0, 0.9], [2.8, 0, 0.9], [2.1, 0, 0.9], SEAT], 0.26),
      yaw: -35,
    };
  const [x, high] = logo(t);
  const near = (value: number) => share(1 - Math.min(Math.abs(Math.abs(value) - 1), 0.4) * 2.5);
  const hopes = near(x) * near(high),
    won = between(t, CORNER, CORNER + 0.1);
  const leaps = Math.abs(Math.sin((t - CORNER) * 8.5)) * 0.42 * (1 - between(t, 9, 9.6));
  return {
    own: true,
    at: [SEAT[0], won * leaps, SEAT[2]],
    yaw: -36,
    look: [Math.min(Math.max(x * 0.5 - 0.4, -1), 1), Math.min(Math.max(0.55 + high * 0.35, -1), 1)],
    squash: 1 + 0.12 * hopes * (1 - won),
  };
}

const after = (seconds: number) => (CORNER + seconds).toFixed(2);

export const saver: Scene = {
  length: 9.8,
  seen: { right: 1.95 },
  room: { left: -3.2, right: 3.2, top: -3 },
  face: [
    [0, 'bored'],
    [0.9, 'sleepy'],
    [1.5, 'neutral'],
    [CORNER, 'excited'],
    [CORNER + 0.9, 'joy'],
  ],
  body: {
    // back to the middle first: a face that grew in its corner would leave its screen
    small: `1.5:1 2.0:0.36 ${after(0.6)}:0.36 ${after(1.15)}:1b`,
    aside: path(0, REACH.x),
    above: path(1, REACH.high),
    lids: '0.8:0 1.3:1 1.75:1 1.95:0',
    glow: `0:1 1.2:0.75 2.0:0.55 ${CORNER}:0.55 ${after(0.08)}:1.6o ${after(1.2)}:1`,
    tilt: `0.6:0 1.0:-4 1.6:0 ${CORNER}:0 ${after(0.12)}:9o ${after(0.5)}:-5 ${after(0.9)}:0`,
    y: `${CORNER}:0 ${after(0.1)}:0 ${after(0.36)}:0.42o ${after(0.66)}:0i ${after(1.2)}:0 ${after(1.36)}:0.16o ${after(1.52)}:0i`,
    sq: `0.4:1 1.2:0.90 ${CORNER}:0.92 ${after(0.1)}:0.84 ${after(0.3)}:1.12o ${after(0.7)}:0.92 ${after(1)}:1`,
    nod: `0.4:0 1.2:8 ${CORNER}:5 ${after(0.3)}:-6 ${after(1)}:0`,
    glad: `${after(0.9)}:0 ${after(1.1)}:1 9.2:1 9.5:0`,
    gazeX: '0:0 9:0',
    gazeY: '0:0 9:0',
  },
  things: s => {
    const her = spectator(s);
    if (her) puce(s, her);
    confetti(s.put, s.t - CORNER - 0.02, 40);
    burst(s.put, s.t - CORNER, [0.72, 1.62, 0.5], 1.3, 10);
  },
};

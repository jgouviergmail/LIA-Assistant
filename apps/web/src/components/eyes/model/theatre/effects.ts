/**
 * What every scene borrows: dust under a landing, a burst of sparks, steam, hearts, stars
 * around a dizzy head, confetti. None has a clock of its own: each is told its age, or the
 * time that passes.
 */
import type { Matrix } from '../matrix';
import { between, mix, scatter } from '../scene/curves';
import type { Place, Stage, ThingOptions } from './scene';

export type Put = Stage['put'];
type Colour = NonNullable<ThingOptions['colour']>;

/** The same gesture, for places that are already this body's own. */
export const ownly =
  (put: Put): Put =>
  (part, at, options) =>
    put(part, at, { ...options, own: true });

const DUST: Colour = [0.78, 0.83, 0.94];
const STEAM: Colour = [0.86, 0.91, 1];

/** Little balls that a landing pushes out along the ground. */
export function dust(put: Put, age: number, where: Place, size = 1, count = 8) {
  const t = age / 0.62;
  if (t <= 0 || t >= 1) return;
  const out = 1 - (1 - t) ** 3,
    round = Math.sin(Math.PI * Math.min(t * 1.25 + 0.12, 1)) ** 0.7;
  for (let i = 0; i < count; i += 1) {
    const side = i % 2 ? 1 : -1,
      far = (0.28 + 0.62 * scatter(i)) * size;
    const radius = (0.07 + 0.09 * scatter(i + 9)) * size * round;
    put(
      'puff',
      [
        where[0] + side * (0.25 * size + far * out),
        where[1] + radius * 0.4 + 0.1 * scatter(i + 4) * out * size,
        where[2] + (scatter(i + 2) - 0.2) * 0.5,
      ],
      { scale: radius * 1.1, colour: DUST }
    );
  }
}

export function burst(put: Put, age: number, where: Place, size = 1, count = 7) {
  const t = age / 0.55;
  if (t <= 0 || t >= 1) return;
  const far = 0.12 + 0.46 * (1 - (1 - t) ** 3);
  for (let i = 0; i < count; i += 1) {
    const angle = (i / count) * Math.PI * 2 + 0.4,
      odd = i % 2 === 1;
    const radius = far * size * (odd ? 1 : 0.74);
    put(
      'star',
      [where[0] + Math.cos(angle) * radius, where[1] + Math.sin(angle) * radius, where[2] + 0.02],
      { scale: 0.75 * size * (1 - t) ** 0.6 * (odd ? 0.8 : 1), turn: [0, i * 40 + t * 120, 0] }
    );
  }
}

/** Soft cards rising from a point, pushed sideways by the `wind`. */
export function steam(put: Put, now: number, where: Place, strength: number, wind = 0) {
  if (strength <= 0.01) return;
  for (let i = 0; i < 4; i += 1) {
    const t = (now * 0.55 + i / 4) % 1;
    put(
      'card',
      [
        where[0] + Math.sin(t * 7 + i * 2) * 0.035 + wind * t * 0.8,
        where[1] + t * (0.4 - Math.abs(wind) * 0.22),
        where[2] + 0.03 * i,
      ],
      {
        scale: [0.1 + 0.2 * t, 1, 0.14 + 0.24 * t],
        colour: [0.5, 0.62, 0.8],
        solid: strength * 0.85 * Math.sin(Math.PI * t),
        clear: true,
        beat: [i * 2.2, now * 0.4, 0.5],
      }
    );
  }
}

/** Two jets from the ears, in solid puffs: they read on a light page as on a dark one. */
export function whistle(put: Put, now: number, force: number, head: Readonly<Matrix>) {
  if (force <= 0.01) return;
  for (const side of [-1, 1])
    for (let i = 0; i < 7; i += 1) {
      const t = (now * 2.3 + i / 7) % 1;
      const radius = (0.07 + 0.25 * t) * force * (1 - between(t, 0.72, 1)) ** 0.6;
      put(
        'puff',
        [
          side * (1.08 + t * 1.05 * force),
          1.3 + t * t * 0.42 + (scatter(i + side) - 0.5) * 0.18 * t,
          -0.05,
        ],
        { scale: radius * 0.86, turn: [0, i * 70, 0], on: head, colour: STEAM }
      );
    }
}

/** What turns around a head that has been shaken. */
export function dizzy(put: Put, now: number, strength: number, head: Readonly<Matrix>) {
  if (strength <= 0.02) return;
  for (let i = 0; i < 5; i += 1) {
    const angle = now * 3.4 + (i / 5) * Math.PI * 2;
    put(
      'star',
      [Math.cos(angle) * 0.98, 2.16 + Math.sin(angle * 2) * 0.04, Math.sin(angle) * 0.62],
      { scale: 0.62 * strength, turn: [0, now * 90 + i * 30, 0], on: head }
    );
  }
}

/** Hearts that leave the head one after the other. */
export function hearts(put: Put, now: number, strength: number, across = 0) {
  if (strength <= 0.02) return;
  for (let i = 0; i < 4; i += 1) {
    const t = (now * 0.42 + i / 4) % 1,
      side = i % 2 ? 1 : -1;
    put(
      'heart',
      [across + side * (0.55 + 0.35 * scatter(i)) + Math.sin(t * 6 + i) * 0.07, 2 + t * 0.62, 0.35],
      {
        scale: strength * (0.62 + 0.3 * scatter(i + 5)) * Math.sin(Math.PI * t) ** 0.6,
        turn: [0, side * 12, Math.sin(t * 5) * 22],
      }
    );
  }
}

const PARTY: readonly Colour[] = [
  [0.95, 0.22, 0.28],
  [1, 0.62, 0.08],
  [0.1, 0.42, 0.95],
  [0.1, 0.68, 0.36],
  [0.62, 0.28, 0.92],
];
/** Paper thrown up from both sides, then falling like leaves. */
export function confetti(put: Put, age: number, count = 46) {
  if (age <= 0 || age > 3.2) return;
  const air = 1 - Math.exp(-age * 2.1);
  for (let i = 0; i < count; i += 1) {
    const side = i % 2 ? 1 : -1,
      speed = 1.5 + 1.6 * scatter(i);
    const high =
      0.35 + (2.6 + 1.6 * scatter(i + 3)) * air - 0.42 * age * age * (0.8 + 0.4 * scatter(i + 7));
    if (high < 0) continue;
    put(
      'confetti',
      [
        side * 1.35 - side * speed * air * 0.86 + Math.sin(age * 3 + i) * 0.08,
        high,
        0.75 - 1.1 * scatter(i + 11),
      ],
      {
        scale: 1.35,
        turn: [age * 260 + i * 50, age * 170 + i * 70, i * 33],
        colour: PARTY[i % PARTY.length],
      }
    );
  }
}

/** Rings that spread on something one cannot see: the side of the screen, its glass. */
export function ripple(
  put: Put,
  share: number,
  where: Place,
  size: number,
  turn: readonly [number, number, number]
) {
  if (share <= 0 || share >= 1) return;
  const wide = mix(0.1, 1, share) * size;
  put('splash', where, {
    own: true,
    scale: [wide, wide, 0.3],
    turn,
    clear: true,
    solid: (1 - share) * 0.85,
    colour: [0.55, 0.81, 1],
  });
}

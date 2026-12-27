/**
 * The weather that happens around the companion, in the room and not on it: clouds, snow,
 * lightning, wind, mist and the sun of an ordinary day (the rain is `rain.ts`).
 *
 * Every particle reads the phases the rig publishes (`ambientMotion`): no clock of its own,
 * and a path that ends where it is unseen, so that a turn of the phase never shows. The sky
 * hangs over each head at its own height. The viewer looks along +Y: a smaller Y is nearer.
 */
import type { ChannelValues } from '../../rig/channels';
import { identity, type Matrix } from '../matrix';
import { between, mix, pop, scatter, smooth, TURN, unit, visit, wrapped } from './curves';
import { place, tint, type DrawList } from './draws';
import { cloud, raindrop, WHITE, type Colour } from './particles';
import type { Places } from './places';

type Values = Readonly<ChannelValues>;
const ROOM: Readonly<Matrix> = identity();

const STORM_CLOUD: Colour = [0.3, 0.33, 0.46];
const MIST: Colour = [0.5, 0.6, 0.7];
const SUNLIGHT: Colour = [1, 0.62, 0.16];

// ------------------------------------------------------------------------------- storm

/** Two strikes a drift, each a double flash that fades: never three in one second. */
function lightning(drift: number, offset: number): number {
  const t = wrapped(drift + offset) * 12;
  return Math.max(
    between(t, 0, 0.06) * (1 - between(t, 0.06, 0.34)),
    between(t, 0.4, 0.46) * (1 - between(t, 0.46, 1.1))
  );
}

export function storm(list: DrawList, { rise }: Places, v: Values, falling: boolean) {
  const here = unit(v.weatherStorm);
  const left = falling ? lightning(v.ambientDrift, 0.1) : 0;
  const right = falling ? lightning(v.ambientDrift, 0.57) : 0;
  const body = cloud(list, ROOM, here, v.ambientDrift, [0, 0.3, 3.02 + rise], 1.2, STORM_CLOUD);
  const flash = Math.max(left, right);
  body.beat.set([flash * 0.34, flash * 0.3, flash * 0.2]);
  const strike = (x: number, y: number, size: number, light: number, lean: number) => {
    const bolt = place(
      list.add('bolt'),
      ROOM,
      [x, y, 2.83 + rise],
      [size * here, size * here, size * here * (1 + 0.16 * light)],
      [0, lean, 0]
    );
    bolt.beat[0] = light * 1.6;
  };
  strike(-0.5, 0.12, 0.92, left, 0.12);
  strike(0.56, 0.3, 0.74, right, -0.16);
  if (!falling || here < 0.6) return;
  for (let i = 0; i < 9; i += 1) {
    const side = i % 2 === 0 ? -1 : 1;
    const x = side * mix(0.2, 0.95, scatter(i + 5)),
      y = mix(0.3, 0.95, scatter(i + 25));
    const t = wrapped(v.ambientDrop + scatter(i + 50));
    raindrop(list, ROOM, t, [x, y], [2.9 + rise, 1.35], 0.1);
  }
}

// ------------------------------------------------------------------------------- snow

const FLAKES = 22;

export function snow(list: DrawList, places: Places, v: Values, falling: boolean) {
  const here = unit(v.weatherSnow);
  const { rise, top, crown } = places;
  cloud(list, ROOM, here, v.ambientDrift, [0, 0.22, 3.02 + rise], 1.16, WHITE);
  if (!falling) return;
  for (let i = 0; i < FLAKES; i += 1) {
    // Steps of irrational size spread them evenly, whatever their number.
    const x = mix(-1.5, 1.5, wrapped(i * 0.618034 + 0.2)),
      y = mix(-1.05, 0.95, wrapped(i * 0.754878 + 0.6));
    const onHead = Math.abs(x) < crown && y > -0.66 * crown && y < 0.5 * crown;
    const t = wrapped(v.ambientDrift + i * 0.56984);
    const ground = onHead ? top - 0.07 : 0;
    const way = onHead ? unit(t * 2.1) : t / 0.94;
    if (way >= 1) continue;
    const sway = 0.13 * Math.sin((v.ambientDrift * 3 + scatter(i + 60)) * TURN);
    const size = mix(0.15, 0.25, scatter(i + 90)) * here * visit(way, 0.1, onHead ? 0.06 : 0.14);
    place(
      list.add('flake'),
      ROOM,
      [x + sway, y + sway * 0.5, mix(2.86 + rise, ground, way)],
      size,
      [
        0.5 * Math.sin((v.ambientDrift * 4 + scatter(i + 7)) * TURN),
        TURN * (v.ambientDrift * (i % 2 === 0 ? 2 : -1) + scatter(i + 12)),
        0.9 * Math.sin((v.ambientDrift * 2 + scatter(i + 17)) * TURN),
      ]
    );
  }
}

// ------------------------------------------------------------------------------- wind

/** A line of wind draws itself along its path, then lets go of its tail. */
function gust(
  list: DrawList,
  part: 'gust-wave' | 'gust-loop',
  t: number,
  at: readonly [number, number, number],
  scale: number,
  solid: number
) {
  if (t >= 1) return;
  const line = place(list.add(part, 'clear'), ROOM, at, [scale, scale, scale]);
  tint(line, WHITE, solid);
  line.beat.set([mix(-0.3, 1.02, between(t, 0.36, 1)), mix(0, 1.4, between(t, 0, 0.66)), 0.28]);
}

export function wind(list: DrawList, { nearer, rise }: Places, v: Values, falling: boolean) {
  const here = unit(v.weatherWind);
  const phase = (offset: number) => (falling ? wrapped(v.ambientDrift * 2 + offset) / 0.42 : 0.5);
  gust(list, 'gust-loop', phase(0.1), [0.35, -1.05 - nearer, 2.02 + rise], 1.45, here * 0.9);
  gust(list, 'gust-wave', phase(0.04), [0.1, 0.95, 1.35], 1.75, here * 0.75);
  gust(list, 'gust-loop', phase(0.97), [0.1, -0.9 - nearer, 0.42], 1.15, here * 0.8);
  // The leaf rides the same gust, passes before the chest and loops once on its way.
  const t = falling ? phase(0.02) * 0.86 : 0.78;
  if (t >= 1) return;
  const turn = TURN * smooth(between(t, 0.3, 0.72));
  place(
    list.add('leaf'),
    ROOM,
    [
      mix(2.2, -2.2, t) + 0.3 * Math.sin(turn),
      -1.0 - nearer - 0.12 * Math.cos(turn),
      0.78 + 0.22 * (1 - Math.cos(turn)) + 0.12 * Math.sin(t * 9),
    ],
    1.15 * here * visit(t, 0.06, 0.06),
    [0.7 * Math.sin(t * 11), TURN * (0.1 - 1.5 * t), 1.1 * Math.sin(t * 8)]
  );
}

// ------------------------------------------------------------------------------- mist

/** Banks of mist around the feet: across, depth, height, width, share of the whole. */
const BANKS = [
  [-0.55, 0.75, 0.42, 2.5, 0.7],
  [0.75, 0.6, 0.3, 2.2, 0.75],
  [0.1, 0.35, 0.16, 2.6, 0.7],
  [0.62, -0.75, 0.16, 2.1, 0.62],
  [-0.7, -0.85, 0.12, 2.3, 0.66],
  [0.05, -1.05, 0.05, 2.5, 0.55],
] as const;

export function fog(list: DrawList, { nearer }: Places, v: Values) {
  const here = unit(v.weatherFog);
  BANKS.forEach(([x, depth, height, width, share], i) => {
    const side = i % 2 === 0 ? 1 : -1;
    const drift = Math.sin((v.ambientDrift + i * 0.17) * TURN) * side;
    const y = depth < 0 ? depth - nearer : depth;
    const bank = tint(
      place(
        list.add('card', 'clear'),
        ROOM,
        [
          x + drift * 0.22,
          y,
          height + 0.16 + 0.03 * Math.cos((v.ambientDrift * 2 + i * 0.3) * TURN),
        ],
        [width * (0.92 + 0.08 * here), 1, width * 0.36]
      ),
      MIST,
      here * share
    );
    // Its wisps roll inside it, slower than the bank travels.
    bank.beat.set([i * 5.3 + drift * 0.5, i * 2.1, 1]);
  });
}

// ------------------------------------------------------------------------------- sun

const SUN = [1.24, 0.85, 2.5] as const;

export function sun(list: DrawList, { rise, wider }: Places, v: Values) {
  const here = unit(v.weatherSun);
  const x = SUN[0] + wider,
    [, y] = SUN,
    z = SUN[2] + rise;
  const size = (0.75 + 0.25 * here) * pop(here) * 0.94;
  const breath = 1 + 0.05 * Math.sin(v.ambientDrift * 2 * TURN);
  tint(
    place(
      list.add('card', 'clear'),
      ROOM,
      [x, y + 0.3, z],
      [1.5 * size * breath, 1, 1.5 * size * breath]
    ),
    SUNLIGHT,
    here * 0.42
  );
  place(list.add('sun-core'), ROOM, [x, y, z], size);
  // Ten rays: a tenth of a turn per drift, so that the end of a phase is never seen.
  const turn = (v.ambientDrift * TURN) / 10;
  place(list.add('sun-rays'), ROOM, [x, y, z], size * breath, [0, turn, 0]);
  const veiled = unit(v.weatherCloud);
  if (veiled === 0) return;
  const sway = 0.17 * Math.sin(v.ambientDrift * TURN);
  cloud(list, ROOM, veiled, v.ambientDrift, [x - 0.24 + sway, y - 0.45, z - 0.24], 0.5, WHITE);
}

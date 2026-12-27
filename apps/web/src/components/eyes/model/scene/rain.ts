/**
 * Rain, and what a companion does about it. A robot opens a port in its lid, a mast rises, an
 * umbrella opens on it; the others are sheltered by one planted behind them. The drops really
 * land on the cloth, run to the tips of its ribs, hang there and fall to the ground, whatever
 * the way the umbrella leans.
 */
import type { ChannelValues } from '../../rig/channels';
import { identity, multiply, type Matrix } from '../matrix';
import {
  after,
  bowing,
  carriedBy,
  leaning,
  length,
  minus,
  writeFrame,
  type Vector,
} from '../theatre/space';
import { between, DEGREES, mix, pop, scatter, smooth, TURN, unit, wrapped } from './curves';
import { place, type DrawList } from './draws';
import { cloud, raindrop, type Colour } from './particles';
import type { Places, Shelter } from './places';

type Values = Readonly<ChannelValues>;

const RAIN_CLOUD: Colour = [0.62, 0.7, 0.8];
/** The cloth as it was cut, for one unit of scale. */
const CANOPY = { radius: 1.06, height: 0.43, ribs: 8 } as const;
const DROPS = 13;
const DROP_SIZE = 0.115;

/** How much of the rain is here. */
const arrived = (v: Values) => unit(v.weatherRain / 0.7);

/** An umbrella that stands somewhere: its axis is the third column of its frame. */
export interface Umbrella {
  readonly frame: Readonly<Matrix>;
  /** From its foot to the top of its cloth. */
  readonly long: number;
  readonly size: number;
}

const local = identity(),
  frame = identity();
const ROOM: Readonly<Matrix> = identity();

/** Where the umbrella stands in this frame: carried by the head, or standing on the ground. */
export function umbrellaAt(shelter: Shelter, head: Readonly<Matrix>, v: Values): Umbrella {
  const way = minus(shelter.top, shelter.foot),
    long = length(way);
  // it bows forward as much as its foot is behind, and rocks in the wind
  const bow = Math.atan2(-way[1], way[2]) / DEGREES,
    lean = Math.atan2(way[0], way[2]) / DEGREES + v.ambientSway * 2.6;
  writeFrame(local, { turn: after(leaning(lean), bowing(bow)), at: shelter.foot });
  multiply(frame, shelter.out === 'lid' ? head : ROOM, local);
  return { frame, long, size: shelter.size };
}

/** Height of the cloth over a place of the room: the bowl, then the way it all leans. */
export function clothHeight({ frame: m, long, size }: Umbrella, x: number, y: number): number {
  const top = carriedBy(m, [0, 0, long]);
  const share = unit(Math.hypot(x - top[0], y - top[1]) / (CANOPY.radius * size));
  const bowl = CANOPY.height * size * (1 - Math.sqrt(1 - 0.94 * share * share)) * 1.32;
  return top[2] - bowl - (m[2] * (x - top[0]) + m[6] * (y - top[1])) / Math.max(m[10], 0.5);
}

/** Opens as the rain arrives: the port, the mast, then the cloth with a snap. */
export function umbrella(list: DrawList, shelter: Shelter, its: Umbrella, v: Values) {
  const here = arrived(v);
  const rise = smooth(between(here, 0.08, 0.5)),
    open = between(here, 0.42, 1);
  if (shelter.out === 'lid')
    place(list.add('umbrella-socket'), its.frame, [0, 0, 0], smooth(between(here, 0, 0.12)));
  const reach = its.long * rise;
  place(list.add('umbrella-mast'), its.frame, [0, 0, -0.06], [1, 1, reach + 0.06]);
  const wide = mix(0.1, 1, pop(open)) * smooth(between(here, 0.04, 0.16)) * its.size;
  const tall = mix(1.35, 1, smooth(open)) * smooth(between(here, 0.04, 0.2)) * its.size;
  place(list.add('umbrella-canopy'), its.frame, [0, 0, reach], [wide, wide, tall]);
}

/** What falls: a still companion keeps its umbrella and its cloud, and no drop in the air. */
export function rain(list: DrawList, places: Places, its: Umbrella, v: Values, falling: boolean) {
  const here = arrived(v);
  const apex = places.shelter.top[2];
  cloud(list, ROOM, here, v.ambientDrift, [0.04, 0.22, apex + 0.58], 1.06 * its.size, RAIN_CLOUD);
  if (!falling || here < 0.6) return;
  const size = DROP_SIZE * between(here, 0.6, 1);
  for (let i = 0; i < DROPS; i += 1) {
    const x = mix(-0.74, 0.8, (i + 0.5) / DROPS) * its.size,
      y = mix(-0.42, 0.72, scatter(i)) * its.size;
    const t = wrapped(v.ambientDrop + scatter(i + 40));
    raindrop(list, ROOM, t, [x, y], [apex + 0.4, clothHeight(its, x, y)], size);
  }
  const rim = its.long - (CANOPY.height + 0.03) * its.size;
  for (let i = 0; i < CANOPY.ribs; i += 1) {
    const angle = (i * TURN) / CANOPY.ribs,
      radius = CANOPY.radius * its.size;
    const tip: Vector = [radius * Math.cos(angle), radius * Math.sin(angle), rim];
    const t = wrapped(v.ambientFall + scatter(i + 70));
    const [x, y, high] = carriedBy(its.frame, tip);
    raindrop(
      list,
      ROOM,
      between(t, 0.3, 1),
      [x, y],
      [high, 0],
      size * (0.35 + 0.65 * smooth(t / 0.3))
    );
  }
}

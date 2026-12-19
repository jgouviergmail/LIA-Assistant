/**
 * Rain, and what BIP does about it: a port opens in the blue lid, a mast rises, an umbrella
 * opens on it. The drops really land on the cloth, run to the tips of its ribs, hang there
 * and fall to the ground, whatever the way the head leans.
 */
import type { ChannelValues } from '../../rig/channels';
import { carried, identity, type Matrix } from '../matrix';
import { between, DEGREES, mix, pop, scatter, smooth, TURN, unit, wrapped } from './curves';
import { frameAt, place, type DrawList } from './draws';
import { cloud, raindrop, type Colour } from './particles';

const RAIN_CLOUD: Colour = [0.62, 0.7, 0.8];

/** The port in the lid, and the umbrella on top of its mast at full height. */
const PORT = [0, -0.06, 2.168] as const;
const MAST = 0.55;
const CANOPY = { radius: 1.06, height: 0.43, ribs: 8 } as const;
const DROPS = 13;
const DROP_SIZE = 0.115;
const CLOUD_FLOOR = 3.12;

/** The frame of the mast; the umbrella's axis is its third column. */
const mast = identity();

/** Height of the cloth under (x, y): the bowl, then the way the whole umbrella leans. */
function clothHeight(x: number, y: number): number {
  const ax = carried(mast, 0, 0, 0, MAST),
    ay = carried(mast, 1, 0, 0, MAST),
    az = carried(mast, 2, 0, 0, MAST);
  const share = unit(Math.hypot(x - ax, y - ay) / CANOPY.radius);
  const bowl = CANOPY.height * (1 - Math.sqrt(1 - 0.94 * share * share)) * 1.32;
  return az - bowl - (mast[2] * (x - ax) + mast[6] * (y - ay)) / Math.max(mast[10], 0.5);
}

/** Opens as the rain arrives: the port, the mast, then the cloth with a snap. */
export function umbrella(list: DrawList, head: Readonly<Matrix>, v: Readonly<ChannelValues>) {
  const here = unit(v.weatherRain / 0.7);
  frameAt(mast, head, PORT, [0, v.ambientSway * 2.6 * DEGREES, 0]);
  const rise = smooth(between(here, 0.08, 0.5));
  const open = between(here, 0.42, 1);
  place(list.add('umbrella-socket'), mast, [0, 0, 0], smooth(between(here, 0, 0.12)));
  const reach = MAST * rise;
  place(list.add('umbrella-mast'), mast, [0, 0, -0.06], [1, 1, reach + 0.06]);
  const wide = mix(0.1, 1, pop(open)) * smooth(between(here, 0.04, 0.16));
  place(
    list.add('umbrella-canopy'),
    mast,
    [0, 0, reach],
    [wide, wide, mix(1.35, 1, smooth(open)) * smooth(between(here, 0.04, 0.2))]
  );
}

/** What falls: a still companion keeps its umbrella and its cloud, and no drop in the air. */
export function rain(
  list: DrawList,
  sky: Readonly<Matrix>,
  v: Readonly<ChannelValues>,
  falling: boolean
) {
  const here = unit(v.weatherRain / 0.7);
  cloud(list, sky, here, v.ambientDrift, [0.04, 0.22, 3.3], 1.06, RAIN_CLOUD);
  if (!falling || here < 0.6) return;
  const size = DROP_SIZE * between(here, 0.6, 1);
  for (let i = 0; i < DROPS; i += 1) {
    const x = mix(-0.74, 0.8, (i + 0.5) / DROPS),
      y = mix(-0.42, 0.72, scatter(i));
    const t = wrapped(v.ambientDrop + scatter(i + 40));
    raindrop(list, sky, t, x, y, CLOUD_FLOOR, clothHeight(x, y), size);
  }
  const rim = MAST - CANOPY.height - 0.03;
  for (let i = 0; i < CANOPY.ribs; i += 1) {
    const angle = (i * TURN) / CANOPY.ribs;
    const x = CANOPY.radius * Math.cos(angle),
      y = CANOPY.radius * Math.sin(angle);
    const t = wrapped(v.ambientFall + scatter(i + 70));
    raindrop(
      list,
      sky,
      between(t, 0.3, 1),
      carried(mast, 0, x, y, rim),
      carried(mast, 1, x, y, rim),
      carried(mast, 2, x, y, rim),
      0,
      size * (0.35 + 0.65 * smooth(t / 0.3))
    );
  }
}

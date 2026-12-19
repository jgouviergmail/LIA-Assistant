/** Everything around the companion in one frame: what is drawn, and the canvas it needs. */
import type { ChannelKey, ChannelValues } from '../../rig/channels';
import { WEATHER_PROP_SHOWN } from '../../rig/ambient-prop-writer';
import type { BodyMotionPose } from '../../body-motion-geometry';
import { BODY_FRAMING, widest, type Framing } from '../framing';
import { identity, type Matrix } from '../matrix';
import type { DrawList } from './draws';
import { rain, umbrella } from './rain';
import {
  accessory,
  firstDrop,
  firstFlake,
  mark,
  type AccessoryMoment,
  type MarkMoment,
  type Perch,
} from './signs';
import { fog, SKY_FRAMINGS, snow, storm, sun, wind } from './sky';
import { roomFor, skyFrame } from './stage';
import { crown, fan, scarf, sweat } from './worn';

export interface SceneFrames {
  /** Where each bone carries what it wears or holds. */
  readonly head: Readonly<Matrix>;
  readonly body: Readonly<Matrix>;
  readonly hand: Readonly<Matrix>;
}

export interface SceneMoment extends SceneFrames {
  readonly values: Readonly<ChannelValues>;
  /** What the page does to the whole canvas: the sky is drawn without it. */
  readonly stage: Readonly<BodyMotionPose>;
  /** False for a companion that keeps still: no drop in the air, no flake falling. */
  readonly moving: boolean;
  readonly mark: MarkMoment | null;
  readonly accessory: AccessoryMoment | null;
}

type Draw = (
  list: DrawList,
  frames: SceneFrames & { sky: Readonly<Matrix> },
  v: Readonly<ChannelValues>,
  moving: boolean
) => void;

interface Weather {
  readonly channel: ChannelKey;
  readonly draw: Draw;
  readonly framing: Framing;
  /** Something falls or flies: a slow sampling would be seen. */
  readonly quick: boolean;
  /** It hangs in the room, not on the body: a hop leaves it where it is. */
  readonly inRoom?: true;
}

const HELD: Framing = { left: -1.95, right: 1.7, top: -1.7, bottom: 1.7 };
const CROWNED: Framing = { left: -1.7, right: 1.7, top: -1.75, bottom: 1.7 };
const FALLING: Framing = { left: -1.7, right: 1.7, top: -2.75, bottom: 1.7 };
const MARKED: Framing = { left: -1.7, right: 2.1, top: -2.1, bottom: 1.7 };

/** A mark floats above the middle of the head, over the frost that stands there, and
 * beside an open umbrella. */
const ABOVE: Perch = [0, -0.18, 2.27];
const OVER_FROST: Perch = [0, -0.18, 2.48];
const BESIDE_UMBRELLA: Perch = [1.36, -0.35, 1.74];
function perchOf(v: Readonly<ChannelValues>): Perch {
  if (v.weatherRain > WEATHER_PROP_SHOWN) return BESIDE_UMBRELLA;
  return v.weatherFreezing > WEATHER_PROP_SHOWN ? OVER_FROST : ABOVE;
}

/** Every weather the rig announces, the night's moon excepted: it stays a picture behind. */
const WEATHERS: readonly Weather[] = [
  {
    channel: 'weatherRain',
    framing: SKY_FRAMINGS.rain,
    inRoom: true,
    quick: true,
    draw: (list, at, v, moving) => {
      umbrella(list, at.head, v);
      rain(list, at.sky, v, moving);
    },
  },
  {
    channel: 'weatherStorm',
    framing: SKY_FRAMINGS.storm,
    inRoom: true,
    quick: true,
    draw: (list, at, v, moving) => storm(list, at.sky, v, moving),
  },
  {
    channel: 'weatherSnow',
    framing: SKY_FRAMINGS.snow,
    inRoom: true,
    quick: true,
    draw: (list, at, v, moving) => snow(list, at.sky, v, moving),
  },
  {
    channel: 'weatherWind',
    framing: SKY_FRAMINGS.wind,
    inRoom: true,
    quick: true,
    draw: (list, at, v, moving) => wind(list, at.sky, v, moving),
  },
  {
    channel: 'weatherSun',
    framing: SKY_FRAMINGS.sun,
    inRoom: true,
    quick: false,
    draw: (list, at, v) => sun(list, at.sky, v),
  },
  {
    channel: 'weatherCold',
    framing: BODY_FRAMING,
    quick: false,
    draw: (list, at, v) => scarf(list, at.body, v),
  },
  {
    channel: 'weatherFreezing',
    framing: CROWNED,
    quick: false,
    draw: (list, at, v, moving) => crown(list, at.head, v, moving),
  },
  {
    channel: 'weatherHot',
    framing: HELD,
    quick: true,
    draw: (list, at, v) => fan(list, at.hand, v),
  },
  {
    channel: 'weatherHeat',
    framing: BODY_FRAMING,
    quick: true,
    draw: (list, at, v, moving) => sweat(list, at.head, v, moving),
  },
  {
    channel: 'weatherDrop',
    framing: FALLING,
    quick: true,
    draw: (list, at, v) => firstDrop(list, at.head, v),
  },
  {
    channel: 'weatherFlake',
    framing: FALLING,
    quick: true,
    draw: (list, at, v) => firstFlake(list, at.head, v),
  },
  // The mist is laid last, over everything it veils.
  {
    channel: 'weatherFog',
    framing: SKY_FRAMINGS.fog,
    inRoom: true,
    quick: false,
    draw: (list, at, v) => fog(list, at.sky, v),
  },
];

const sky = identity();

export interface SceneNeeds {
  readonly framing: Framing;
  /** Every frame counts: something here travels too fast to be sampled now and then. */
  readonly quick: boolean;
}

export function composeScene(list: DrawList, moment: SceneMoment): SceneNeeds {
  list.clear();
  const { values, moving } = moment;
  const frames = { ...moment, sky: skyFrame(sky, moment.stage) };
  let framing = BODY_FRAMING,
    quick = false;
  for (const weather of WEATHERS) {
    if (!(values[weather.channel] > WEATHER_PROP_SHOWN)) continue;
    weather.draw(list, frames, values, moving);
    framing = widest(
      framing,
      weather.inRoom ? roomFor(weather.framing, moment.stage) : weather.framing
    );
    quick ||= weather.quick;
  }
  if (moment.accessory) {
    accessory(list, moment.head, moment.accessory);
    quick = true;
  }
  if (moment.mark) {
    mark(list, moment.head, moment.mark, perchOf(values));
    framing = widest(framing, MARKED);
    quick = true;
  }
  return { framing, quick: quick && moving };
}

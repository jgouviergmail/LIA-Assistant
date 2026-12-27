/** Everything the weather and the feelings bring around the companion in one frame: what is
 * drawn, and the canvas it needs. */
import type { ChannelKey, ChannelValues } from '../../rig/channels';
import { WEATHER_PROP_SHOWN } from '../../rig/ambient-prop-writer';
import { BODY_FRAMING, EM_PER_UNIT, GROUND_EM, widest, type Framing } from '../framing';
import type { Matrix } from '../matrix';
import type { DrawList } from './draws';
import type { Places } from './places';
import { rain, umbrella, umbrellaAt } from './rain';
import {
  accessory,
  firstDrop,
  firstFlake,
  mark,
  type AccessoryMoment,
  type MarkMoment,
} from './signs';
import { fog, snow, storm, sun, wind } from './sky';
import { breath, crown, fan, scarf, sweat, type Garments } from './worn';

export interface SceneMoment {
  readonly values: Readonly<ChannelValues>;
  /** False for a companion that keeps still: no drop in the air, no flake falling. */
  readonly moving: boolean;
  /** Where each part carries what it wears or holds. */
  readonly head: Readonly<Matrix>;
  readonly neck: Readonly<Matrix>;
  readonly hand: Readonly<Matrix>;
  readonly places: Places;
  /** What was cut to its body, once it is there. */
  readonly garments: Garments | null;
  readonly mark: MarkMoment | null;
  readonly accessory: AccessoryMoment | null;
}

export interface SceneNeeds {
  readonly framing: Framing;
  /** Every frame counts: something here travels too fast to be sampled now and then. */
  readonly quick: boolean;
}

interface Weather {
  readonly channel: ChannelKey;
  readonly draw: (list: DrawList, moment: SceneMoment) => void;
  /** How far it spreads around the middle of the frame, in em: to each side, then how high a
   * point of the sky it must show, in units over BIP's head. */
  readonly room: (places: Places) => Framing;
  /** Something falls or flies: a slow sampling would be seen. */
  readonly quick: boolean;
}

/** The canvas that shows this high, and this far on each side. */
const upTo = (units: number, left = 1.7, right = 1.7): Framing => ({
  left: -left,
  right,
  top: Math.min(GROUND_EM - units * EM_PER_UNIT, BODY_FRAMING.top),
  bottom: BODY_FRAMING.bottom,
});

/** Every weather the rig announces, the night's moon excepted: it stays a picture behind. */
const WEATHERS: readonly Weather[] = [
  {
    channel: 'weatherRain',
    room: ({ shelter }) => upTo(shelter.top[2] + 1.22, 1.7 * shelter.size, 1.7 * shelter.size),
    quick: true,
    draw: (list, { values, places, head, moving }) => {
      const its = umbrellaAt(places.shelter, head, values);
      umbrella(list, places.shelter, its, values);
      rain(list, places, its, values, moving);
    },
  },
  {
    channel: 'weatherStorm',
    room: ({ rise }) => upTo(3.8 + rise),
    quick: true,
    draw: (list, { places, values, moving }) => storm(list, places, values, moving),
  },
  {
    channel: 'weatherSnow',
    room: ({ rise }) => upTo(3.8 + rise, 1.85, 1.85),
    quick: true,
    draw: (list, { places, values, moving }) => snow(list, places, values, moving),
  },
  {
    channel: 'weatherWind',
    room: ({ rise }) => ({ ...upTo(2.98 + rise, 2.55, 2.55), bottom: 1.7 }),
    quick: true,
    draw: (list, { places, values, moving }) => wind(list, places, values, moving),
  },
  {
    channel: 'weatherSun',
    room: ({ rise, wider }) => upTo(3.44 + rise, 1.7, 2.15 + wider),
    quick: false,
    draw: (list, { places, values }) => sun(list, places, values),
  },
  {
    channel: 'weatherCold',
    room: () => BODY_FRAMING,
    quick: false,
    draw: (list, { garments, neck, values }) =>
      garments ? scarf(list, neck, garments, values) : undefined,
  },
  {
    channel: 'weatherFreezing',
    room: ({ top }) => upTo(top + 0.36),
    quick: false,
    draw: (list, { garments, head, places, values, moving }) => {
      if (garments) crown(list, head, garments, values);
      if (moving) breath(list, head, places, values);
    },
  },
  {
    channel: 'weatherHot',
    room: ({ half }) => upTo(0, Math.max(1.95, half * EM_PER_UNIT + 1)),
    quick: true,
    draw: (list, { hand, places, values }) => fan(list, hand, places, values),
  },
  {
    channel: 'weatherHeat',
    room: () => BODY_FRAMING,
    quick: true,
    draw: (list, { head, places, values, moving }) => sweat(list, head, places, values, moving),
  },
  {
    channel: 'weatherDrop',
    room: ({ top }) => upTo(top + 1.85),
    quick: true,
    draw: (list, { head, places, values }) => firstDrop(list, head, places, values),
  },
  {
    channel: 'weatherFlake',
    room: ({ nose }) => upTo(nose[2] + 1.85),
    quick: true,
    draw: (list, { head, places, values }) => firstFlake(list, head, places, values),
  },
  // The mist is laid last, over everything it veils.
  {
    channel: 'weatherFog',
    room: () => ({ ...BODY_FRAMING, left: -2.2, right: 2.2, bottom: 1.75 }),
    quick: false,
    draw: (list, { places, values }) => fog(list, places, values),
  },
];

/** Over the frost that stands on the head, and beside an open umbrella. */
function perchOf(v: Readonly<ChannelValues>, { marks }: Places) {
  if (v.weatherRain > WEATHER_PROP_SHOWN) return marks.beside;
  return v.weatherFreezing > WEATHER_PROP_SHOWN ? marks.overFrost : marks.above;
}

export function composeScene(list: DrawList, moment: SceneMoment): SceneNeeds {
  const { values, moving, places, head } = moment;
  let framing = BODY_FRAMING,
    quick = false;
  for (const weather of WEATHERS) {
    if (!(values[weather.channel] > WEATHER_PROP_SHOWN)) continue;
    weather.draw(list, moment);
    framing = widest(framing, weather.room(places));
    quick ||= weather.quick;
  }
  if (moment.accessory) {
    accessory(list, head, places, moment.accessory);
    quick = true;
  }
  if (moment.mark) {
    const perch = perchOf(values, places);
    mark(list, head, moment.mark, perch);
    // beside an umbrella, the letters of a snore climb away to the right
    const right = Math.max(2.1, (perch[0] + 1.05) * EM_PER_UNIT);
    framing = widest(framing, upTo(perch[2] + 1.02, 1.7, right));
    quick = true;
  }
  return { framing, quick: quick && moving };
}

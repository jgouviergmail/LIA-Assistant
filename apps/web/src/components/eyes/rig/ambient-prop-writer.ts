/** Asset selectors follow painted channels, including their native crossfade. */
import type { ChannelValues } from './channels';

/** The weight above which a prop is announced, so shown: the native garments
 * (the scarf, the frost crown) allocate and draw on the same threshold. */
export const WEATHER_PROP_SHOWN = 0.02;

const PROPS = {
  rain: 'weatherRain',
  storm: 'weatherStorm',
  cold: 'weatherCold',
  freezing: 'weatherFreezing',
  snow: 'weatherSnow',
  hot: 'weatherHot',
  heat: 'weatherHeat',
  fog: 'weatherFog',
  wind: 'weatherWind',
  night: 'weatherNight',
  sun: 'weatherSun',
  cloud: 'weatherCloud',
  // What a weather scene carries, announced while it travels (ADR-294, 2026-11-13).
  drop: 'weatherDrop',
  flake: 'weatherFlake',
} as const;
export function createAmbientPropWriter(root: HTMLElement) {
  const entries = Object.entries(PROPS);
  let previous = 0;
  let active = true;
  return {
    write(values: Readonly<ChannelValues>) {
      if (!active) return;
      let mask = 0;
      for (let index = 0; index < entries.length; index++)
        if (values[entries[index][1]] > WEATHER_PROP_SHOWN) mask |= 1 << index;
      if (mask === previous) return;
      previous = mask;
      const next = entries
        .filter((_, index) => mask & (1 << index))
        .map(([name]) => name)
        .join(' ');
      if (next) root.dataset.weatherProps = next;
      else delete root.dataset.weatherProps;
    },
    reset() {
      previous = -1;
      delete root.dataset.weatherProps;
    },
    dispose() {
      active = false;
      delete root.dataset.weatherProps;
    },
  };
}

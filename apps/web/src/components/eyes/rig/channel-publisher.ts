/**
 * Channels as `--rig-*` custom properties, with two filters that keep the cost near zero on
 * a widget that is on screen permanently:
 *
 *  1. a value whose change is smaller than its own display precision is not even formatted
 *     (a breathing sine moves by ~2e-5 per frame: formatting forty-odd of those every frame
 *     would be pure garbage);
 *  2. a formatted value identical to the one already on the element is not written, so a
 *     settled channel costs one float comparison per frame.
 */
import { CHANNELS, formatChannel, type ChannelKey, type ChannelValues } from './channels';

export function createChannelPublisher(element: HTMLElement, keys: readonly ChannelKey[]) {
  /** Half a display step: below this, the channel cannot change its own text. */
  const thresholds = keys.map(key => 0.5 * 10 ** -CHANNELS[key].precision);
  // NaN never compares equal, so the first frame always writes everything.
  const raw = keys.map(() => Number.NaN);
  const text = keys.map(() => '');
  return {
    write(values: Readonly<ChannelValues>) {
      for (let index = 0; index < keys.length; index += 1) {
        const key = keys[index];
        const value = values[key];
        if (Math.abs(value - raw[index]) < thresholds[index]) continue;
        raw[index] = value;
        const next = formatChannel(key, value);
        if (next === text[index]) continue;
        text[index] = next;
        element.style.setProperty(CHANNELS[key].cssVar, next);
      }
    },
    reset() {
      raw.fill(Number.NaN);
      text.fill('');
    },
  };
}

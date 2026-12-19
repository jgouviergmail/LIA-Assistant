/**
 * The age of what happens once: a mark above the head, a tear, a spark.
 *
 * The component says what is there as `data-*` on the root, as it does for every companion;
 * this reads it and counts its time on the clock that steps the rig, never on one of its
 * own. A companion that keeps still shows each sign settled, at the middle of its life.
 */
import { ACCESSORY_DURATION_MS, type EyeAccessory } from '../expression-engine';
import type { AccessoryMoment, MarkMoment } from './scene/signs';

const SETTLED_MS = 900;
const SETTLED_SHARE = 0.4;

const isAccessory = (value: string): value is EyeAccessory => value in ACCESSORY_DURATION_MS;

/** A name that is on screen, and since when. */
function sighting() {
  let name = '',
    age = 0;
  return {
    see(next: string, elapsed: number): number {
      age = next === name ? age + elapsed : 0;
      name = next;
      return age;
    },
  };
}

export function createSignClock(root: HTMLElement) {
  const mark = sighting(),
    leaving = sighting(),
    accessory = sighting();
  return {
    advance(
      elapsed: number,
      still: boolean
    ): { mark: MarkMoment | null; accessory: AccessoryMoment | null } {
      const { emote = '', emoteLeaving = '', accessory: worn = '' } = root.dataset;
      const age = mark.see(emote, elapsed);
      const left = leaving.see(emoteLeaving && emote, elapsed);
      const life = accessory.see(worn, elapsed);
      return {
        mark: emote
          ? {
              glyph: emote,
              age: still ? SETTLED_MS : age,
              leaving: emoteLeaving && !still ? left : null,
            }
          : null,
        accessory: isAccessory(worn)
          ? { kind: worn, share: still ? SETTLED_SHARE : life / ACCESSORY_DURATION_MS[worn] }
          : null,
      };
    },
  };
}

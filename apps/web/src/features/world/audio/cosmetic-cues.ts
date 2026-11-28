import type { CosmeticActionId } from '../cosmetic-interactions';
import type { FolkId } from '../quarter-folk';
import type { EffectSoundId } from './catalogue';
import { WORLD } from '../definition';
const MACHINES = new Map<string, EffectSoundId>(
  WORLD.props
    .filter(prop => prop.kind === 'machine')
    .map(prop => [
      prop.id,
      prop.tone === 'teal'
        ? 'machine-start'
        : prop.tone === 'violet'
          ? 'machine-gantry'
          : 'machine-printer',
    ])
);
const CUES: Partial<Record<CosmeticActionId, EffectSoundId>> = {
  plant: 'leaves',
  billiards: 'billiards',
  fountain: 'splash',
  pond: 'splash',
  cat: 'cat-meow',
  workout: 'workout-effort',
  // The garden's and the theatre's own turns; what already had a fitting sound reuses it.
  flamingo: 'flamingo-spin',
  saucer: 'saucer',
  mole: 'raspberry',
  hive: 'bees',
  scarecrow: 'crow',
  trunk: 'jack-in-the-box',
  gnome: 'gnome-tumble',
  spotlight: 'spotlight',
  vegetable: 'carrot-crunch',
  nudge: 'poke',
  pinwheel: 'pinwheel',
  garland: 'twinkle',
  tree: 'leaves',
  birdbath: 'splash',
  boat: 'splash',
  frog: 'splash',
};
export function cosmeticCue(action: CosmeticActionId, targetId?: string): EffectSoundId | null {
  if (action === 'machine') return targetId ? (MACHINES.get(targetId) ?? null) : null;
  return CUES[action] ?? null;
}
/**
 * What is heard when a character of the language quarter greets the person: a keeper's shop
 * bell. The residents greet with their voice alone; the street musician is heard already, playing
 * to whoever comes within earshot (`street-tunes.ts`).
 */
export function folkCue(id: FolkId): EffectSoundId | null {
  return id.startsWith('keeper.') ? 'shop-bell' : null;
}

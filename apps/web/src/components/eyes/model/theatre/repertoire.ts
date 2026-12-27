/** Every scene, by name, and who plays what. */
import type { Anatomy } from './anatomy';
import type { BodyName } from './manners';
import type { Scene } from './scene';
import { barbell } from './scenes/barbell';
import { battery } from './scenes/battery';
import { bowtie } from './scenes/bowtie';
import { carousel } from './scenes/carousel';
import { caught } from './scenes/caught';
import { coffee } from './scenes/coffee';
import { downpour } from './scenes/downpour';
import { eyebrow } from './scenes/eyebrow';
import { glass } from './scenes/glass';
import { met, offered } from './scenes/high-five';
import { itch } from './scenes/itch';
import { message } from './scenes/message';
import { rewind } from './scenes/rewind';
import { saver } from './scenes/saver';
import { arrives, triumphs, waves } from './scenes/short';
import { sulk } from './scenes/sulk';
import { thirsty } from './scenes/thirsty';

export const SCENES = {
  arrives,
  waves,
  message,
  triumphs,
  caught,
  offered,
  met,
  sulk,
  coffee,
  eyebrow,
  itch,
  glass,
  barbell,
  battery,
  rewind,
  bowtie,
  thirsty,
  downpour,
  carousel,
  saver,
} as const satisfies Record<string, Scene>;
export type SceneName = keyof typeof SCENES;

/** What a body plays alone, when nothing happens: everyone's, then its own. */
const SHARED = ['coffee', 'eyebrow', 'itch', 'glass', 'barbell', 'offered'] as const;
const OWN = {
  bip: ['battery'],
  boulon: ['rewind'],
  oscar: ['bowtie'],
  moss: ['thirsty'],
  lumen: ['thirsty'],
  spirit: ['thirsty'],
  nimbo: ['downpour'],
  orbit: ['carousel'],
  monitor: ['saver'],
} as const satisfies Record<BodyName, readonly SceneName[]>;
const FOR_ITSELF = new Set<SceneName>(Object.values(OWN).flat());

/** Everything one body may be seen playing. */
export const playedBy = ({ name }: Pick<Anatomy, 'name'>): readonly SceneName[] => {
  const own: readonly SceneName[] = OWN[name];
  return (Object.keys(SCENES) as SceneName[]).filter(
    scene => !FOR_ITSELF.has(scene) || own.includes(scene)
  );
};
/** The ones it may begin by itself. */
export const aloneWith = ({ name }: Pick<Anatomy, 'name'>): readonly SceneName[] => [
  ...SHARED,
  ...OWN[name],
];

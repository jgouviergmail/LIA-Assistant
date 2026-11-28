import type { Atmosphere } from '../atmosphere';
export const SOUND_FILES = {
  birds: 'birds',
  rain: 'rain',
  terrace: 'terrace',
  studio: 'studio',
  mystic: 'mystic',
  cafeteria: 'cafeteria',
  typewriters: 'typewriters',
  arcade: 'arcade',
  atrium: 'atrium',
  water: 'water',
  printers: 'printers',
  children: 'children',
  gym: 'gym',
  phone: 'phone',
  message: 'message',
  leaves: 'leaves',
  billiards: 'billiards',
  splash: 'splash',
  'machine-start': 'machine-start',
  'machine-gantry': 'machine-gantry',
  'machine-printer': 'machine-printer',
  'cat-meow': 'cat-meow',
  'workout-effort': 'workout-effort',
  'flamingo-spin': 'flamingo-spin',
  saucer: 'saucer',
  raspberry: 'raspberry',
  bees: 'bees',
  crow: 'crow',
  'jack-in-the-box': 'jack-in-the-box',
  'gnome-tumble': 'gnome-tumble',
  spotlight: 'spotlight',
  'carrot-crunch': 'carrot-crunch',
  poke: 'poke',
  pinwheel: 'pinwheel',
  twinkle: 'twinkle',
  market: 'market',
  'shop-bell': 'shop-bell',
  // The street musician's pieces, a whole song each (`street-tunes.ts`).
  'tune-frere-jacques': 'tune-frere-jacques',
  'tune-au-clair-de-la-lune': 'tune-au-clair-de-la-lune',
  'tune-sur-le-pont-d-avignon': 'tune-sur-le-pont-d-avignon',
  'tune-greensleeves': 'tune-greensleeves',
  'tune-drunken-sailor': 'tune-drunken-sailor',
  'tune-when-the-saints': 'tune-when-the-saints',
  'tune-la-cucaracha': 'tune-la-cucaracha',
  'tune-jarabe-tapatio': 'tune-jarabe-tapatio',
  'tune-romance': 'tune-romance',
  'tune-ode-an-die-freude': 'tune-ode-an-die-freude',
  'tune-fur-elise': 'tune-fur-elise',
  'tune-alle-meine-entchen': 'tune-alle-meine-entchen',
  'tune-santa-lucia': 'tune-santa-lucia',
  'tune-funiculi-funicula': 'tune-funiculi-funicula',
  'tune-la-donna-e-mobile': 'tune-la-donna-e-mobile',
  'tune-mo-li-hua': 'tune-mo-li-hua',
  'tune-song-bie': 'tune-song-bie',
} as const;
export type SoundId = keyof typeof SOUND_FILES;
export type EffectSoundId =
  | 'leaves'
  | 'billiards'
  | 'splash'
  | 'machine-start'
  | 'machine-gantry'
  | 'machine-printer'
  | 'cat-meow'
  | 'workout-effort'
  | 'flamingo-spin'
  | 'saucer'
  | 'raspberry'
  | 'bees'
  | 'crow'
  | 'jack-in-the-box'
  | 'gnome-tumble'
  | 'spotlight'
  | 'carrot-crunch'
  | 'poke'
  | 'pinwheel'
  | 'twinkle'
  | 'shop-bell';
/** The street musician's pieces, played whole one after another to whoever listens. */
export type TuneSoundId =
  | 'tune-frere-jacques'
  | 'tune-au-clair-de-la-lune'
  | 'tune-sur-le-pont-d-avignon'
  | 'tune-greensleeves'
  | 'tune-drunken-sailor'
  | 'tune-when-the-saints'
  | 'tune-la-cucaracha'
  | 'tune-jarabe-tapatio'
  | 'tune-romance'
  | 'tune-ode-an-die-freude'
  | 'tune-fur-elise'
  | 'tune-alle-meine-entchen'
  | 'tune-santa-lucia'
  | 'tune-funiculi-funicula'
  | 'tune-la-donna-e-mobile'
  | 'tune-mo-li-hua'
  | 'tune-song-bie';
export type Ambience = Exclude<SoundId, 'message' | EffectSoundId | TuneSoundId>;
const INDOORS: Readonly<Record<string, Ambience | null>> = {
  arrival: 'atrium',
  meeting: 'typewriters',
  multimedia: 'arcade',
  phone: 'phone',
  memory: 'children',
  cafeteria: 'cafeteria',
  engineering: 'printers',
  gym: 'gym',
  divination: 'mystic',
  home: 'studio',
  library: null,
  restroom: 'water',
};
export function soundUrl(id: SoundId): string {
  return '/world/audio/v1/' + SOUND_FILES[id] + '.mp3?v=12';
}
/** The open-air places and what each sounds like by day: anywhere else outdoors, birds. */
const OUTDOORS: Readonly<Record<string, Ambience>> = {
  garden: 'birds',
  grounds: 'birds',
  // The terrace has its own summer music by the sea; the quarter, its market.
  terrace: 'terrace',
  'language-quarter': 'market',
};
export function ambientFor(zone: string | null, a: Atmosphere): Ambience | null {
  if (zone && Object.hasOwn(INDOORS, zone)) return INDOORS[zone];
  if (zone && !Object.hasOwn(OUTDOORS, zone)) return null;
  if (a.weather === 'rain') return 'rain';
  if (a.weather === 'snow' || !['dawn', 'morning', 'noon', 'afternoon'].includes(a.phase))
    return null;
  return zone ? OUTDOORS[zone] : 'birds';
}
